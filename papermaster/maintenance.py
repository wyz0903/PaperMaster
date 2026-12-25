"""Inspect a library snapshot and copy it to a separate directory."""
from collections import Counter
from contextlib import closing
from itertools import groupby
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile

from .findings import check_analyses
from .library import Library, analysis_text, file_sha256, metadata_text, tokens


def managed_path(root, relative):
    paper = Path(relative)
    directory = (root / "papers").resolve()
    path = (root / paper).resolve()
    if (paper.is_absolute() or paper.drive or ".." in paper.parts or directory.parent != root
            or not path.is_relative_to(directory) or path.suffix.lower() != ".pdf"):
        raise ValueError("Invalid managed PDF path.")
    return path


def copy_library(source, destination):
    library = Library(source, read_only=True)
    source, destination = library.root, Path(destination).resolve()
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Choose a destination separate from the source library.")
    if destination.exists() and (not destination.is_dir() or any(destination.iterdir())):
        raise ValueError("Choose a new or empty destination directory.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        stage = Path(temporary) / "library"
        (stage / "papers").mkdir(parents=True)
        with library.connect() as db:
            db.execute("BEGIN")
            rows = db.execute("SELECT id,file_path FROM documents ORDER BY id").fetchall()
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Database integrity check failed.")
            with closing(sqlite3.connect(stage / "library.sqlite3")) as output:
                db.backup(output)
            files = 0
            for row in rows:
                if not row["file_path"]:
                    continue
                try:
                    path = managed_path(source, row["file_path"])
                    target = managed_path(stage, row["file_path"])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(path, target)
                    if target.stat().st_size != path.stat().st_size:
                        raise OSError("Incomplete PDF copy.")
                except (ValueError, OSError) as error:
                    raise ValueError(f"Document {row['id']}: {error}") from error
                files += 1
        empty = destination.exists()
        if empty:
            destination.rmdir()
        try:
            stage.rename(destination)
        except OSError:
            if empty:
                destination.mkdir(exist_ok=True)
            raise
    return {"directory": str(destination), "documents": len(rows), "files": files}


def index_rows(db, table, columns):
    rows = db.execute(f"SELECT document_id,{columns} FROM {table} ORDER BY document_id")
    for identifier, group in groupby(rows, key=lambda row: row[0]):
        yield identifier, Counter(tuple(row)[1:] for row in group)


def doctor(root):
    library = Library(root, read_only=True)
    issues, counts = [], Counter()
    checked = {"documents": 0, "files": 0, "pages": 0, "analyses": 0}

    def report(identifier, code, analysis_id=None, count=1):
        issue = {"id": identifier, "issue": code}
        if analysis_id is not None:
            issue["analysis_id"] = analysis_id
        if count > 1:
            issue["count"] = count
        issues.append(issue)
        counts[code] += count

    with library.connect() as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            report(None, "database_integrity")
        for row in db.execute("PRAGMA foreign_key_check"):
            report(row[1], "foreign_key")
        indexes = {}
        for table, columns in (("metadata_fts", "text"), ("page_fts", "number,text"), ("analysis_fts", "analysis_id,text")):
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name=?", (table,)).fetchone():
                report(None, "missing_" + table)
                continue
            indexes[table] = index_rows(db, table, columns)
        current = {table: next(stream, None) for table, stream in indexes.items()}
        for row in db.execute("SELECT * FROM documents ORDER BY id"):
            checked["documents"] += 1
            identifier = row["id"]
            fingerprint = row["file_sha256"]
            source = None
            if row["file_path"]:
                try:
                    path = managed_path(library.root, row["file_path"])
                    if not path.is_file():
                        report(identifier, "missing_pdf")
                    elif not fingerprint:
                        report(identifier, "missing_fingerprint")
                    else:
                        checked["files"] += 1
                        if file_sha256(path) != fingerprint:
                            report(identifier, "pdf_mismatch")
                        else:
                            source = path
                except (ValueError, OSError):
                    report(identifier, "unreadable_pdf")
            elif fingerprint:
                report(identifier, "missing_pdf")
            pages = dict(db.execute("SELECT number,text FROM pages WHERE document_id=? ORDER BY number", (identifier,)))
            checked["pages"] += len(pages)
            if list(pages) != list(range(1, len(pages) + 1)):
                report(identifier, "page_sequence")
            analyses = db.execute("SELECT * FROM analyses WHERE document_id=?", (identifier,)).fetchall()
            checked["analyses"] += len(analyses)
            expected = {"page_fts": Counter((n, tokens(text)) for n, text in pages.items()),
                        "analysis_fts": Counter(), "metadata_fts": Counter()}
            try:
                record = library._record(row)
                expected["metadata_fts"][(tokens(metadata_text(record)),)] += 1
            except (ValueError, TypeError, AttributeError):
                report(identifier, "invalid_metadata")
            for analysis in analyses:
                aid = analysis["id"]
                try:
                    content = json.loads(analysis["content"])
                    if not isinstance(content, dict) or content.get("format") != analysis["format"]:
                        raise ValueError("Invalid analysis.")
                except ValueError:
                    report(identifier, "invalid_analysis", aid)
                    continue
                if analysis["source_fingerprint"] != fingerprint or (content.get("pdf_sha256") and content["pdf_sha256"] != fingerprint):
                    report(identifier, "analysis_source_mismatch", aid)
                text = analysis_text(content)
                if text:
                    expected["analysis_fts"][(aid, tokens(text))] += 1
                if source:
                    try:
                        check_analyses(source, identifier, fingerprint, [content])
                    except (ValueError, OSError):
                        report(identifier, "invalid_analysis", aid)
            for table, stream in indexes.items():
                while current[table] and current[table][0] < identifier:
                    report(current[table][0], table)
                    current[table] = next(stream, None)
                actual = Counter()
                if current[table] and current[table][0] == identifier:
                    actual = current[table][1]
                    current[table] = next(stream, None)
                if actual != expected[table]:
                    report(identifier, table)
        for table, stream in indexes.items():
            while current[table]:
                report(current[table][0], table)
                current[table] = next(stream, None)
    return {"ok": not issues, "checked": checked, "counts": dict(counts), "issues": issues}
