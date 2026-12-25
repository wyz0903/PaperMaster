"""A paper's central idea, ordered explanation and source-backed findings."""
from datetime import date
from graphlib import CycleError, TopologicalSorter
import json

from .library import CURRENT_FINDINGS, FINDINGS_FORMAT, open_pdf
from .retrieval_index import infer, models_available


def finding_text(item):
    return " ".join(filter(None, [item.get("question"), item["claim"], item.get("conditions")]))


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
    return names


def check_explanation(order, named):
    if not isinstance(order, list) or not order:
        raise ValueError("List the detail_id values that explain the paper in explanation, in reading order.")
    if any(not isinstance(key, str) or key not in named for key in order) or len(order) != len(set(order)):
        raise ValueError("Use distinct detail_id values from this analysis in explanation.")
    for key in order:
        if not named[key].get("question"):
            raise ValueError(f"State the scientific question answered by {key} in its question field.")


def check_evidence(evidence, pages, identifier, coverage=None):
    if not isinstance(evidence, list) or not evidence:
        raise ValueError("Missing evidence. Supply a physical page and exact quotation.")
    for ref in evidence:
        n = ref.get("page") if isinstance(ref, dict) else None
        if type(n) is not int or not 1 <= n <= len(pages) or (coverage is not None and n not in coverage):
            raise ValueError(f"Page {n} is outside the inspected pages.")
        if identifier and "evidence_id" in ref and ref["evidence_id"] != f"{identifier}:page:{n}":
            raise ValueError(f"Expected evidence_id {identifier}:page:{n}.")
        if "locator" in ref and (not isinstance(ref["locator"], str) or not ref["locator"].strip()):
            raise ValueError(f"Identify the figure, table or equation in locator on page {n}.")
        if not isinstance(ref.get("quote"), str):
            raise ValueError(f"Supply a quotation from page {n}.")
        quote = " ".join(ref["quote"].split())
        if not quote or quote not in " ".join(pages[n - 1].split()):
            raise ValueError(f"Check quotation on page {n}: {quote}")


def check_analyses(path, identifier, fingerprint, analyses):
    with open_pdf(path) as pdf:
        pages = [page.get_text(sort=False) for page in pdf]
    for analysis in analyses:
        if not isinstance(analysis, dict) or analysis.get("format") != FINDINGS_FORMAT:
            raise ValueError("Supply a structured analysis in the batch format.")
        if "sections" in analysis:
            raise ValueError("Write evidence-backed claims in details.")
        if "assessment" in analysis:
            assessment = analysis["assessment"]
            questions = assessment.get("questions") if isinstance(assessment, dict) else None
            if (not isinstance(questions, list) or not questions
                    or any(not isinstance(q, str) or not q.strip() for q in questions)
                    or not isinstance(assessment.get("reviewer"), str) or not assessment["reviewer"].strip()):
                raise ValueError("An assessment needs the reviewer and the questions they checked.")
        if not fingerprint or analysis.get("pdf_sha256") != fingerprint:
            raise ValueError("Check the analysis against the current PDF version.")
        for field in ("summary", "author"):
            if not isinstance(analysis.get(field), str) or not analysis[field].strip():
                raise ValueError(f"Supply a non-empty {field}.")
        check_findings(analysis, pages, identifier)
    return pages


def check_findings(analysis, pages, identifier=None):
    try:
        date.fromisoformat(analysis.get("extracted_on"))
    except (TypeError, ValueError):
        raise ValueError("Set extracted_on to the extraction date in YYYY-MM-DD form.") from None
    inspected = analysis.get("coverage")
    coverage = inspected.get("inspected_pages") if isinstance(inspected, dict) else None
    if not isinstance(coverage, list) or any(type(n) is not int or not 1 <= n <= len(pages) for n in coverage):
        raise ValueError("Check the inspected physical page numbers.")
    gaps = inspected.get("gaps", [])
    if not isinstance(gaps, list) or any(not isinstance(gap, str) or not gap.strip() for gap in gaps):
        raise ValueError("List unresolved questions as strings in coverage.gaps.")
    details = analysis.get("details")
    if not isinstance(details, list) or not details or any(not isinstance(item, dict) for item in details):
        raise ValueError("Supply at least one finding.")
    named = check_basis(details)
    if "explanation" in analysis:
        check_explanation(analysis["explanation"], named)
    for item in details:
        for field in ("claim", "attribution", "question", "conditions", "reference"):
            if field not in ("claim", "attribution") and field not in item:
                continue
            if not isinstance(item.get(field), str) or not item[field].strip():
                raise ValueError(f"Missing finding field {field}.")
        if item["attribution"] not in ("authors", "cited study", "author interpretation", "agent inference"):
            raise ValueError("Identify the source of the claim.")
        if item["attribution"] == "cited study" and not item.get("reference"):
            raise ValueError("Identify the cited study.")
        check_evidence(item.get("evidence"), pages, identifier, coverage)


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


def current_analysis(library, identifier):
    with library.connect() as db:
        row = db.execute(f"""SELECT a.id,a.content,a.origin FROM documents d JOIN analyses a ON {CURRENT_FINDINGS}
            WHERE d.status='active' AND d.id=? ORDER BY a.origin,a.updated_at DESC,a.id DESC LIMIT 1""",
                         (identifier,)).fetchone()
    if not row:
        raise ValueError(f"No structured analysis for the current version of {identifier}. Use read to inspect the original pages.")
    return row, json.loads(row["content"])


def compact_finding(item):
    fields = ("detail_id", "question", "claim", "conditions", "attribution", "reference", "basis")
    result = {field: item[field] for field in fields if field in item}
    result["pages"] = list(dict.fromkeys(ref["page"] for ref in item["evidence"]))
    return result


def reading(analysis, *, include_support=False):
    items = analysis["details"]
    named = {item["detail_id"]: item for item in items if "detail_id" in item}
    order = analysis.get("explanation", [])
    result = {"summary": analysis["summary"], "explanation": [compact_finding(named[key]) for key in order]}
    if include_support:
        result["support"] = [compact_finding(item) for item in items if item.get("detail_id") not in order]
    return result


def findings(library, identifier, question=None, finding=None):
    row, analysis = current_analysis(library, identifier)
    items = analysis["details"]
    result = {"paper": identifier, "analysis_id": row["id"], "author": analysis["author"], "origin": row["origin"],
              "extracted_on": analysis["extracted_on"], "coverage": analysis["coverage"],
              "assessment": analysis.get("assessment")}
    if finding:
        return {**result, **inspect_finding(items, finding)}
    if question:
        if not models_available():
            raise ValueError("Install the offline retrieval models to rank findings by question.")
        hits = rank(question, items, linked=True)
        references = {key for item in hits for key in item.get("basis", [])}
        premises = [compact_finding(item) for item in items if item.get("detail_id") in references and item not in hits]
        return {**result, "summary": analysis["summary"], "findings": hits, "basis": premises}
    return {**result, **reading(analysis), "findings": len(items),
            "detail_ids": [item["detail_id"] for item in items if "detail_id" in item]}
