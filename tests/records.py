"""Managed paper fixtures."""
import pymupdf

from papermaster.library import file_sha256


def add_paper(library, record, pages):
    path = library.root / "papers" / (record["id"] + ".pdf")
    path.parent.mkdir(exist_ok=True)
    with pymupdf.open() as document:
        for text in pages:
            document.new_page().insert_text((72, 72), text)
        document.save(path)
    fingerprint = file_sha256(path)
    return library.add(dict(record, file_path=str(path.relative_to(library.root))), pages,
                       file_sha256=fingerprint)
