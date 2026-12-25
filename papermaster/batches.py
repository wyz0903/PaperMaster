"""Prepare analysis tasks and import completed papers independently."""
from datetime import date
import json
from pathlib import Path

from .library import CURRENT_FINDINGS, FINDINGS_FORMAT


PLAN_FORMAT = "scientific-reading-v2"

INSTRUCTIONS = [
    "Read one assigned paper at a time. Match show ID --fields file_sha256 to pdf_sha256. Use read ID --first N --last M for up to 20 physical pages. Inspect diagrams, equations and captions in the original file.",
    "Write the analysis in English for a researcher new to the paper. In summary explain the problem, the obstacle and the central insight. Keep the account independent of the current project.",
    "Build a connected explanation around questions specific to this paper. Explain how each step leads to the next and why it should work. Combine the following perspectives as the contribution requires.",
    "For a method, trace a representative input through the architecture to the output. Explain what each essential component receives, does and passes on, how the components interact and which design choice addresses the obstacle. Distinguish training from inference where relevant.",
    "For theory, trace the assumptions through the decisive argument to the guarantee. For an observation, connect the measurement to the interpretation and rival explanations. For a review, explain the synthesis and disagreements. For a resource, explain how its construction shapes what it can measure.",
    "Identify the decisive evidence and the boundary of the conclusion. State what a comparison isolates or leaves unresolved. Keep measurements and protocols where they change the interpretation. Distinguish proposed mechanisms from demonstrated effects.",
    "Write results/ID.json with leading zeros, author, extracted_on (YYYY-MM-DD), pdf_sha256, summary, explanation, details and coverage. List inspected physical pages in coverage.inspected_pages and unresolved questions in coverage.gaps.",
    "In details give each finding a claim, attribution and evidence array. Use authors, author interpretation, cited study (include reference) or agent inference. Add conditions when needed. Each evidence entry needs page and an exact original quote. Add locator for a figure, table or equation. Cite multiple pages where the explanation depends on them.",
    "Set explanation to the ordered list of detail_id strings that reconstruct the method or argument. Give each of these findings a question answered by its claim. Keep supporting findings in details. Use basis for direct supporting detail_id values and explain their relevance in the claim.",
    "Read the summary and explanation alone. Can a new reader reconstruct the method or argument, explain why it works and identify what would limit its use? Check the answers against the paper and repair omissions.",
]

REVIEW_INSTRUCTIONS = [
    "For a sampled paper, read the original before the analysis. Write reviews/ID.json with pdf_sha256 and questions. Each question needs question, expected and evidence (page and quote). Probe the decisive reasoning and its limits, including important connections that might be omitted.",
    "Give a fresh reader only the output of papermaster batch review FOLDER ID. Ask them to reconstruct the method or argument from summary and explanation, consult support for evidence and identify missing information.",
    "Check each answer against the analysis and the original. Add review_id and reviewer to the review and answer, verdict and reason to each question. Use supported, partial, missing or contradicted. Identify any failed step and the source for a correction. Run batch review FOLDER ID --report.",
]


def analysis_plan(library, limit=20, output=None, identifiers=()):
    if limit < 1:
        raise ValueError("Choose a positive batch size.")
    with library.connect() as db:
        rows = db.execute(f"""SELECT d.id,d.title,d.year,d.revision,d.file_sha256 AS pdf_sha256,
            d.file_path, (SELECT count(*) FROM pages WHERE document_id=d.id) AS pages,
            EXISTS (SELECT 1 FROM analyses a WHERE {CURRENT_FINDINGS}) AS current
            FROM documents d WHERE d.status='active'
            ORDER BY CASE WHEN d.year > ? THEN 1 ELSE 0 END, d.year DESC,
                     julianday(d.created_at) DESC, length(d.id) DESC, d.id DESC""",
                          (date.today().year,)).fetchall()
    current = sum(row["current"] for row in rows)
    available = {row["id"]: row for row in rows
                 if row["file_path"] and row["pdf_sha256"] and row["id"].isdecimal()}
    pending = [row for row in available.values() if not row["current"]]
    if identifiers:
        missing = [key for key in identifiers if key not in available]
        if missing:
            raise ValueError("Choose active papers with a managed PDF. Check " + ", ".join(missing))
        selected = [available[key] for key in dict.fromkeys(identifiers)]
    else:
        selected = pending[:limit]
    tasks = [{key: row[key] for key in ("id", "title", "year", "pages", "revision", "pdf_sha256")} for row in selected]
    for task, row in zip(tasks, selected):
        if row["current"]:
            task["revisit"] = True
    summary = {"current": current, "pending": len(pending), "unavailable": len(rows) - current - len(pending),
               "selected": len(tasks), "pages": sum(task["pages"] for task in tasks)}
    if not output or not tasks:
        return {**summary, "tasks": tasks}
    folder = Path(output)
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError("Choose an empty folder for a new analysis batch.")
    (folder / "results").mkdir()
    (folder / "reviews").mkdir()
    plan = {"format": PLAN_FORMAT, "instructions": INSTRUCTIONS, "review_instructions": REVIEW_INSTRUCTIONS,
            "tasks": tasks}
    with (folder / "plan.json").open("x", encoding="utf-8") as stream:
        json.dump(plan, stream, ensure_ascii=False, indent=2)
    return {**summary, "output": str(folder.resolve())}


def load_plan(folder):
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8-sig"))
    if not isinstance(plan, dict) or plan.get("format") != PLAN_FORMAT or not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
        raise ValueError("Create a new assignment with batch plan.")
    return plan["tasks"]


def load_result(path, task):
    analysis = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(analysis, dict) or analysis.get("pdf_sha256") != task["pdf_sha256"]:
        raise ValueError("Match pdf_sha256 to the assigned paper.")
    if analysis.get("format", FINDINGS_FORMAT) != FINDINGS_FORMAT:
        raise ValueError("Omit format from the result and follow the instructions in plan.json.")
    analysis["format"] = FINDINGS_FORMAT
    analysis.pop("assessment", None)
    return analysis


def load_review(path):
    review = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(review, dict):
        raise ValueError("Supply a review object with source questions.")
    return review


def review_paper(library, folder, identifier, report=False):
    from .findings import check_analyses, current_analysis
    from .reviews import evaluate

    folder = Path(folder)
    task = next((t for t in load_plan(folder) if isinstance(t, dict) and t.get("id") == identifier), None)
    if not task or not identifier.isdecimal():
        raise ValueError("Choose a paper from plan.json.")
    record = library.get(identifier, include_analysis=False, fields=["file_path", "file_sha256", "status"])
    if record["status"] != "active" or library._document_fingerprint(record) != task.get("pdf_sha256"):
        raise ValueError("Check the active paper and PDF version against plan.json.")
    review = load_review(folder / "reviews" / f"{identifier}.json")
    path = folder / "results" / f"{identifier}.json"
    if path.exists():
        analysis = load_result(path, task)
    elif task.get("revisit"):
        _, analysis = current_analysis(library, identifier)
    else:
        raise ValueError(f"Supply results/{identifier}.json for this assignment.")
    pages = check_analyses(library.root / record["file_path"], identifier, record["file_sha256"], [analysis])
    return evaluate(identifier, analysis, review, pages, report=report)


def import_analyses(library, folder, apply=False, identifiers=None):
    folder = Path(folder)
    report = {"waiting": [], "ready": [], "imported": [], "current": [], "errors": [],
              "unreviewed": [], "reviews": [], "gaps": []}
    for task in load_plan(folder):
        key = task.get("id") if isinstance(task, dict) else None
        if identifiers is not None and key not in identifiers:
            continue
        try:
            if not isinstance(key, str) or not key.isdecimal() or type(task.get("revision")) is not int:
                raise ValueError("Check the task identifier and revision in plan.json.")
            with library.connect() as db:
                row = db.execute(f"""SELECT d.revision,d.file_sha256,
                    EXISTS (SELECT 1 FROM analyses a WHERE {CURRENT_FINDINGS}) AS current
                    FROM documents d WHERE d.id=? AND d.status='active'""", (key,)).fetchone()
            if not row or not row["file_sha256"] or row["file_sha256"] != task.get("pdf_sha256"):
                raise ValueError("Check the active paper and PDF version against plan.json.")
            if row["current"] and (not task.get("revisit") or row["revision"] != task["revision"]):
                report["current"].append(key)
                continue
            if row["revision"] != task["revision"]:
                raise ValueError("Record changed. Review the paper and prepare a new task.")
            path = folder / "results" / f"{key}.json"
            if not path.exists():
                report["waiting"].append(key)
                continue
            analysis = load_result(path, task)
            review_path = folder / "reviews" / f"{key}.json"
            review = load_review(review_path) if review_path.exists() else None
            result = library.save_analysis(key, analysis, task["revision"], preview=not apply, review=review)
            if review is None:
                report["unreviewed"].append(key)
            else:
                report["reviews"].append(result["review"])
                if result["review"]["status"] == "revise":
                    raise ValueError("Revise the analysis using the review issues and assess it again.")
            if analysis["coverage"].get("gaps"):
                report["gaps"].append({"id": key, "gaps": analysis["coverage"]["gaps"]})
            report["imported" if apply else "ready"].append(key)
        except (OSError, ValueError) as error:
            report["errors"].append({"id": key, "error": str(error)})
    return report
