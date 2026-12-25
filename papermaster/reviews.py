"""Evaluate answers to independent questions grounded in the original paper."""
from collections import Counter

from .findings import check_evidence, reading
from .library import content_digest


VERDICTS = ("supported", "partial", "missing", "contradicted")


def require_text(item, field):
    value = item.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Supply {field} in the review.")
    return value


def evaluate(identifier, analysis, review, pages, *, report):
    if not isinstance(review, dict) or review.get("pdf_sha256") != analysis["pdf_sha256"]:
        raise ValueError("Match the review to the assigned PDF version.")
    questions = review.get("questions")
    if not isinstance(questions, list) or not questions or any(not isinstance(q, dict) for q in questions):
        raise ValueError("Write questions from the original paper in the review.")
    key = []
    for item in questions:
        check_evidence(item.get("evidence"), pages, identifier)
        key.append({"question": require_text(item, "question"), "expected": require_text(item, "expected"),
                    "evidence": item["evidence"]})
    review_id = content_digest([identifier, analysis, key])
    if not report:
        return {"paper": identifier, "review_id": review_id, "questions": [q["question"] for q in key],
                **reading(analysis, include_support=True), "gaps": analysis["coverage"].get("gaps", [])}

    if review.get("review_id") != review_id:
        raise ValueError(f"Run batch review FOLDER {identifier} and assess the current analysis and questions.")
    reviewer = require_text(review, "reviewer")
    counts = Counter()
    issues = []
    for item in questions:
        require_text(item, "answer")
        reason = require_text(item, "reason")
        verdict = item.get("verdict")
        if verdict not in VERDICTS:
            raise ValueError("Choose a review verdict from " + ", ".join(VERDICTS) + ".")
        counts[verdict] += 1
        if verdict != "supported":
            issues.append({"question": item["question"], "verdict": verdict, "reason": reason,
                           "pages": list(dict.fromkeys(ref["page"] for ref in item["evidence"]))})
    return {"id": identifier, "reviewer": reviewer, "status": "revise" if issues else "supported",
            "counts": dict(counts), "issues": issues}
