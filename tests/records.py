"""Managed paper and structured result fixtures."""
import pymupdf

from papermaster.library import FINDINGS_FORMAT, file_sha256


def add_paper(library, record, pages, analyses=()):
    path = library.root / "papers" / (record["id"] + ".pdf")
    path.parent.mkdir(exist_ok=True)
    with pymupdf.open() as document:
        for text in pages:
            document.new_page().insert_text((72, 72), text)
        document.save(path)
    fingerprint = file_sha256(path)
    content = [result(fingerprint, pages[0], **item) for item in analyses]
    return library.add(dict(record, file_path=str(path.relative_to(library.root))), pages, content,
                       file_sha256=fingerprint)


def result(fingerprint, text, summary, author="Research agent", **fields):
    return {"format": FINDINGS_FORMAT, "pdf_sha256": fingerprint, "author": author, "summary": summary,
            "extracted_on": "2026-12-23", "coverage": {"inspected_pages": [1]},
            "explanation": ["observation"],
            "details": [{"detail_id": "observation", "question": "What was observed?", "claim": summary,
                         "attribution": "authors", "evidence": [{"page": 1, "quote": text}]}],
            **fields}


def analysis(library, key, summary, author="Research agent"):
    source = library.get(key, fields=["file_sha256"])
    text = library.read(key)["pages"][0]["text"].strip()
    return result(source["file_sha256"], text, summary, author)
