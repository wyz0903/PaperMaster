"""English scientific findings linked to physical pages of a paper."""
from datetime import date
from graphlib import CycleError, TopologicalSorter
import json

from .library import CURRENT_FINDINGS, FINDINGS_FORMAT, open_pdf
from .retrieval_index import infer, models_available


def finding_text(item):
    return " ".join(filter(None, [item["claim"], item.get("conditions")]))


def check_basis(details):
    names = {}
    for item in details:
        if "detail_id" in item:
            name = item["detail_id"]
            if not isinstance(name, str) or not name.strip() or name in names:
                raise ValueError("Give each referenced finding a unique local detail_id.")
            names[name] = item
    for item in details:
        basis = item.get("basis", [])
        if not isinstance(basis, list) or any(not isinstance(key, str) or key not in names for key in basis):
            raise ValueError("List the detail_id values of findings in this analysis as the basis.")
        if len(set(basis)) != len(basis):
            raise ValueError("List each finding once in the basis.")
    try:
        TopologicalSorter({key: item.get("basis", []) for key, item in names.items()}).prepare()
    except CycleError as error:
        raise ValueError(f"Resolve the circular basis involving {error.args[1][0]}.") from error


def check_analyses(path, identifier, fingerprint, analyses):
    with open_pdf(path) as pdf:
        pages = [page.get_text(sort=False) for page in pdf]
    for analysis in analyses:
        if not isinstance(analysis, dict) or analysis.get("format") != FINDINGS_FORMAT:
            raise ValueError("Supply a structured analysis in the batch format.")
        if "sections" in analysis:
            raise ValueError("Write evidence-backed claims in details.")
        if not fingerprint or analysis.get("pdf_sha256") != fingerprint:
            raise ValueError("Check the analysis against the current PDF version.")
        for field in ("summary", "author"):
            if not isinstance(analysis.get(field), str) or not analysis[field].strip():
                raise ValueError(f"Supply a non-empty {field}.")
        check_findings(analysis, pages, identifier)


def check_findings(analysis, pages, identifier=None):
    try:
        date.fromisoformat(analysis.get("extracted_on"))
    except (TypeError, ValueError):
        raise ValueError("Set extracted_on to the extraction date in YYYY-MM-DD form.") from None
    inspected = analysis.get("coverage")
    coverage = inspected.get("inspected_pages") if isinstance(inspected, dict) else None
    if not isinstance(coverage, list) or any(type(n) is not int or not 1 <= n <= len(pages) for n in coverage):
        raise ValueError("Check the inspected physical page numbers.")
    details = analysis.get("details")
    if not isinstance(details, list) or not details or any(not isinstance(item, dict) for item in details):
        raise ValueError("Supply at least one finding.")
    check_basis(analysis["details"])
    for item in analysis["details"]:
        for field in ("claim", "attribution", "module", "conditions"):
            if field in ("module", "conditions") and field not in item:
                continue
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"Missing finding field {field}.")
        if item["attribution"] not in ("authors", "cited study", "author interpretation", "agent inference"):
            raise ValueError("Identify the source of the claim.")
        if item["attribution"] == "cited study" and not item.get("reference"):
            raise ValueError("Identify the cited study.")
        if not isinstance(item.get("evidence"), list) or not item["evidence"]:
            raise ValueError(f"Missing evidence for {item['claim']}")
        for ref in item["evidence"]:
            n = ref.get("page") if isinstance(ref, dict) else None
            if type(n) is not int or n not in coverage:
                raise ValueError(f"Page {n} is outside the inspected pages.")
            if identifier and "evidence_id" in ref and ref["evidence_id"] != f"{identifier}:page:{n}":
                raise ValueError(f"Expected evidence_id {identifier}:page:{n}.")
            if not isinstance(ref.get("quote"), str):
                raise ValueError(f"Supply a quotation from page {n}.")
            quote = " ".join(ref["quote"].split())
            if not quote or quote not in " ".join(pages[n - 1].split()):
                raise ValueError(f"Check quotation on page {n}: {quote}")


def rank(question, findings, *, linked, limit=3):
    texts = [finding_text(item) for item in findings]
    if linked:
        named = {item["detail_id"]: text for item, text in zip(findings, texts) if "detail_id" in item}
        texts = [" ".join([text, *(named[key] for key in item.get("basis", []))])
                 for item, text in zip(findings, texts)]
    scores = infer("reranker", [(question, text) for text in texts])
    return [item for _, item in sorted(zip(scores, findings), key=lambda pair: -pair[0])[:limit]]


def inspect_finding(findings, name):
    named = {item["detail_id"]: item for item in findings if "detail_id" in item}
    if not named:
        raise ValueError("This analysis has no named findings.")
    if name not in named:
        raise ValueError("Choose a finding from " + ", ".join(named))
    item = named[name]
    return {"finding": item, "basis": [named[key] for key in item.get("basis", [])],
            "used_by": [other for other in findings if name in other.get("basis", [])]}


def findings(library, identifier, question=None, finding=None):
    with library.connect() as db:
        row = db.execute(f"""SELECT a.id,a.content,a.origin FROM documents d JOIN analyses a ON {CURRENT_FINDINGS}
            WHERE d.status='active' AND d.id=? ORDER BY a.origin,a.updated_at DESC,a.id DESC LIMIT 1""",
                         (identifier,)).fetchone()
    if not row:
        raise ValueError(f"No structured analysis for the current version of {identifier}. Use read to inspect the original pages.")
    analysis = json.loads(row["content"])
    items = analysis["details"]
    result = {"paper": identifier, "analysis_id": row["id"], "author": analysis["author"], "origin": row["origin"],
              "extracted_on": analysis["extracted_on"], "coverage": analysis["coverage"]}
    if finding:
        return {**result, **inspect_finding(items, finding)}
    if question:
        if not models_available():
            raise ValueError("Install the offline retrieval models to rank findings by question.")
        return {**result, "findings": rank(question, items, linked=True)}
    return {**result, "summary": analysis["summary"], "findings": len(items),
            "detail_ids": [item["detail_id"] for item in items if "detail_id" in item]}
