"""Prepare analysis tasks and import completed papers independently."""
from datetime import date
import json
from pathlib import Path

from .library import CURRENT_FINDINGS, FINDINGS_FORMAT


INSTRUCTIONS = [
    "Work on one assigned paper at a time. Match papermaster show ID --fields file_sha256 to the task's pdf_sha256. Read up to 20 physical pages at a time with papermaster read ID --first N --last M. Inspect figures and tables in the file.",
    "Write results/ID.json in English, keeping leading zeros. Include author, extracted_on (YYYY-MM-DD), pdf_sha256 from the task, summary, coverage.inspected_pages (integer array) and details (array of findings). List unresolved issues in coverage.gaps.",
    "Explain the scientific problem, the central idea and how the argument supports the conclusion. Preserve assumptions, comparisons, alternative explanations and limits that affect interpretation.",
    "For experiments, identify what changed and what was held fixed. Keep data and architecture where they affect the claim. For proofs, explain the decisive step. For reviews, distinguish the synthesis from the cited studies.",
    "Each finding needs a claim, attribution and an evidence array. Use authors, cited study (include reference), author interpretation or agent inference. Each evidence entry needs a physical page and an exact quote in the original language.",
    "Add conditions where needed. Give supporting findings a unique detail_id and reference them in the dependent finding's basis array. Keep project relevance in the conversation.",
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
    plan = {"format": FINDINGS_FORMAT, "instructions": INSTRUCTIONS, "tasks": tasks}
    with (folder / "plan.json").open("x", encoding="utf-8") as stream:
        json.dump(plan, stream, ensure_ascii=False, indent=2)
    return {**summary, "output": str(folder.resolve())}


def import_analyses(library, folder, apply=False, identifiers=None):
    folder = Path(folder)
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8-sig"))
    if not isinstance(plan, dict) or plan.get("format") != FINDINGS_FORMAT or not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
        raise ValueError("Choose a folder created by batch plan.")
    report = {"waiting": [], "ready": [], "imported": [], "current": [], "errors": []}
    for task in plan["tasks"]:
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
            analysis = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(analysis, dict) or analysis.get("pdf_sha256") != task["pdf_sha256"]:
                raise ValueError("Match pdf_sha256 to the assigned paper.")
            if analysis.get("format", FINDINGS_FORMAT) != FINDINGS_FORMAT:
                raise ValueError("Use the analysis format in plan.json.")
            analysis["format"] = FINDINGS_FORMAT
            library.save_analysis(key, analysis, task["revision"], preview=not apply)
            report["imported" if apply else "ready"].append(key)
        except (OSError, ValueError) as error:
            report["errors"].append({"id": key, "error": str(error)})
    return report
