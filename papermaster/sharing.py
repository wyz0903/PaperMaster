"""Portable share bundles for exchanging documents between libraries."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
import zipfile

from .library import check_source, doi_key, file_sha256, now, open_pdf, strip_organization_fields, title_key

FORMAT = "papermaster-share"
VERSION = 1
PORTABLE_METADATA = {
    "title", "title_en", "authors", "year", "doi", "venue", "abstract", "version_type",
    "source_urls", "metadata_evidence", "doi_verification", "doi_source", "abstract_translations",
    "abstract_source", "summary", "summary_source", "ocr", "text_corrections", "low_text_pages",
    "metadata_status", "metadata_candidates", "field_audit", "page_count", "extractor", "sha256",
}
LOCAL_KEYS = {"id", "document_id", "path", "paths", "recovered_from", "verification_image", "import_provenance"}
LOCAL_PATH = re.compile(r"(?i)(?:\b[a-z]:[\\/]|\\\\[\w.-]+\\[\w.-]+|file://|(?:^|\s)(?:/home/|/Users/|[.]{1,2}[\\/]|literature[\\/]|weeks[\\/]|\.build[\\/]))")
RESOLUTIONS = {"keep-local", "keep-shared", "keep-both"}
VERSION_TYPES = {"published", "accepted", "preprint", "unknown"}
MANIFEST_LIMIT = 32 * 1024 * 1024
DOCUMENT_LIMIT = 128 * 1024 * 1024
PDF_LIMIT = 4 * 1024 * 1024 * 1024
TOTAL_LIMIT = 64 * 1024 * 1024 * 1024
MAX_PAGES = 100000
MAX_ANALYSES = 100000


def _portable(value, identifier="", field=""):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key in LOCAL_KEYS or key.endswith(("_path", "_paths")) or LOCAL_PATH.search(key):
                continue
            cleaned = _portable(item, identifier, key)
            if cleaned is not None or item is None:
                result[key] = cleaned
        return result
    if isinstance(value, list):
        return [cleaned for item in value if (cleaned := _portable(item, identifier, field)) is not None or item is None]
    if isinstance(value, str):
        if field == "detail_id" and re.fullmatch(r"(?:\d+-)?D\d+", value):
            return (identifier + "-" if identifier else "") + value.split("-")[-1]
        if field == "evidence_id" and re.fullmatch(r"(?:\d+:)?page:\d+", value):
            return (identifier + ":" if identifier else "") + value[value.index("page:"):]
        if field not in {"quote", "text", "claim", "summary", "abstract", "content", "author"} and LOCAL_PATH.search(value):
            return "; ".join(part.strip() for part in value.split(";") if not LOCAL_PATH.search(part)) or None
    return value


def sanitize_metadata(value, identifier=""):
    fields = {key: item for key, item in value.items() if key in PORTABLE_METADATA}
    return strip_organization_fields(_portable(fields, identifier))


def sanitize_analysis_content(value, identifier=""):
    return strip_organization_fields(_portable(value, identifier))


def analysis_hash(content):
    return _content_hash(sanitize_analysis_content(content))


def _content_hash(content):
    canonical = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _record_fields(document):
    return {key: document.get(key) for key in ("title", "authors", "year", "doi", "venue", "abstract", "version_type")}


def export_bundle(library, identifiers, output):
    if not identifiers or any(not isinstance(identifier, str) for identifier in identifiers):
        raise ValueError("Provide at least one document identifier.")
    output = Path(output).resolve()
    documents = []
    seen = {}
    analyses_count = pages_count = 0
    with library.connect() as db:
        db.execute("BEGIN")
        for identifier in dict.fromkeys(identifiers):
            row = db.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone()
            if not row:
                raise ValueError(f"Unknown document: {identifier}")
            document = library._record(row)
            if document["status"] != "active":
                raise ValueError(f"Only active documents can be shared: {identifier}")
            if not document["file_path"]:
                raise ValueError(f"The document has no managed PDF: {identifier}")
            path = Path(document["file_path"]).resolve()
            if not path.is_file():
                raise ValueError(f"The managed PDF is missing: {identifier}")
            if not path.is_relative_to((library.root / "papers").resolve()):
                raise ValueError(f"The managed PDF is outside the paper directory: {identifier}")
            fingerprint = document["file_sha256"] or file_sha256(path)
            if fingerprint in seen:
                raise ValueError(f"Selected documents share the same PDF fingerprint: {seen[fingerprint]} and {identifier}")
            if not document["file_sha256"]:
                raise ValueError(f"Run verify-sources for document {identifier}.")
            seen[fingerprint] = identifier
            pages = [dict(row) for row in db.execute(
                "SELECT number,text,text_source FROM pages WHERE document_id=? ORDER BY number", (identifier,))]
            analyses = []
            for row in db.execute(
                "SELECT author,content,source_fingerprint,created_at,updated_at FROM analyses WHERE document_id=? ORDER BY id", (identifier,)):
                content = sanitize_analysis_content(json.loads(row["content"]))
                check_source(content, row["source_fingerprint"], fingerprint)
                analyses.append({
                    "author": row["author"],
                    "content": content,
                    "content_hash": analysis_hash(content),
                    "source_fingerprint": row["source_fingerprint"],
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                })
            record = _record_fields(document)
            document_file = {
                "format": FORMAT,
                "version": VERSION,
                "pdf_sha256": fingerprint,
                "record": record,
                "metadata": sanitize_metadata(document["metadata"]),
                "pages": pages,
                "analyses": analyses,
            }
            documents.append({
                "manifest": {
                    "key": fingerprint,
                    "title": record["title"],
                    "analysis_count": len(analyses),
                    "document": f"documents/{fingerprint}.json",
                    "pdf": f"pdfs/{fingerprint}.pdf",
                },
                "file": document_file,
                "path": path,
            })
            analyses_count += len(analyses)
            pages_count += len(pages)
    manifest = {
        "format": FORMAT,
        "version": VERSION,
        "created_at": now(),
        "documents": [item["manifest"] for item in documents],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=".papermaster-", suffix=".tmp", dir=output.parent)
    os.close(descriptor)
    temporary = Path(temporary)
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for item in documents:
                key = item["manifest"]["key"]
                archive.writestr(f"documents/{key}.json", json.dumps(item["file"], ensure_ascii=False, indent=2))
                member = zipfile.ZipInfo(f"pdfs/{key}.pdf")
                member.file_size = item["path"].stat().st_size
                digest = hashlib.sha256()
                with item["path"].open("rb") as source, archive.open(member, "w") as target:
                    for chunk in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(chunk)
                        target.write(chunk)
                if digest.hexdigest() != key:
                    raise ValueError(f"Restore the original PDF for document {seen[key]}.")
        os.replace(temporary, output)
    finally:
        if temporary.exists():
            temporary.unlink()
    return {
        "output": str(output),
        "documents": len(documents),
        "analyses": analyses_count,
        "pages": pages_count,
        "bytes": output.stat().st_size,
    }


def _validate_document(document, key, entry):
    if not isinstance(document, dict) or document.get("format") != FORMAT or document.get("version") != VERSION:
        raise ValueError("A share bundle document has an invalid format or version.")
    if document.get("pdf_sha256") != key:
        raise ValueError("A share bundle document fingerprint does not match its key.")
    record = document.get("record")
    if not isinstance(record, dict) or not isinstance(record.get("title"), str) or not record["title"].strip():
        raise ValueError("A share bundle record has no title.")
    authors = record.get("authors", [])
    if not isinstance(authors, list) or any(not isinstance(author, str) for author in authors):
        raise ValueError("A share bundle record has invalid authors.")
    year = record.get("year")
    if year is not None and (not isinstance(year, int) or isinstance(year, bool)):
        raise ValueError("A share bundle record has an invalid year.")
    for field in ("doi", "venue", "abstract"):
        if not isinstance(record.get(field, ""), str):
            raise ValueError(f"A share bundle record has an invalid {field}.")
    if not isinstance(record.get("version_type", "unknown"), str) or record.get("version_type", "unknown") not in VERSION_TYPES:
        raise ValueError("A share bundle record has an invalid version type.")
    if not isinstance(document.get("metadata"), dict):
        raise ValueError("A share bundle document has invalid metadata.")
    pages = document.get("pages")
    if not isinstance(pages, list) or len(pages) > MAX_PAGES:
        raise ValueError("A share bundle document has invalid pages.")
    for number, page in enumerate(pages, 1):
        if not isinstance(page, dict) or page.get("number") != number or not isinstance(page.get("text"), str) or not isinstance(page.get("text_source"), str):
            raise ValueError("A share bundle document has invalid page data.")
    analyses = document.get("analyses")
    if not isinstance(analyses, list) or len(analyses) > MAX_ANALYSES:
        raise ValueError("A share bundle document has invalid analyses.")
    if entry.get("analysis_count") != len(analyses):
        raise ValueError("A share bundle analysis count does not match its manifest.")
    for analysis in analyses:
        if not isinstance(analysis, dict) or not isinstance(analysis.get("author", ""), str):
            raise ValueError("A share bundle analysis has an invalid author.")
        content = analysis.get("content")
        if not isinstance(content, dict):
            raise ValueError("A share bundle analysis has invalid content.")
        if content.get("author", "") != analysis.get("author", ""):
            raise ValueError("Analysis author differs from the attribution in its content.")
        content_hash = analysis.get("content_hash")
        if not isinstance(content_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", content_hash) or content_hash != _content_hash(content):
            raise ValueError("A share bundle analysis has an invalid content hash.")
        source = analysis.get("source_fingerprint", "")
        check_source(content, source, key)
        analysis["content_hash"] = analysis_hash(content)


def _load_bundle(path):
    path = Path(path).resolve()
    try:
        archive = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError(f"Cannot read share bundle: {error}") from error
    with archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError("The share bundle contains duplicate members.")
        total = 0
        for info in infos:
            if info.is_dir() or info.flag_bits & 0x1:
                raise ValueError("The share bundle contains an unsupported member.")
            if (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("The share bundle contains an unsupported symbolic link.")
            member = PurePosixPath(info.filename)
            if "\\" in info.filename or member.is_absolute() or ".." in member.parts:
                raise ValueError("The share bundle contains an invalid member path.")
            total += info.file_size
        if total > TOTAL_LIMIT:
            raise ValueError("The share bundle is too large.")
        if "manifest.json" not in names:
            raise ValueError("The share bundle has no manifest.")
        if archive.getinfo("manifest.json").file_size > MANIFEST_LIMIT:
            raise ValueError("The share bundle manifest is too large.")
        try:
            manifest = json.loads(archive.read("manifest.json"))
        except (OSError, zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("The share bundle manifest is invalid.") from error
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT or manifest.get("version") != VERSION:
            raise ValueError("Unsupported share bundle format or version.")
        entries = manifest.get("documents")
        if not isinstance(entries, list) or not entries:
            raise ValueError("The share bundle contains no documents.")
        keys = [entry.get("key") for entry in entries if isinstance(entry, dict)]
        if len(keys) != len(entries) or len(set(keys)) != len(entries):
            raise ValueError("The share bundle contains duplicate or invalid document keys.")
        references = {"manifest.json"}
        documents = []
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("The share bundle document entry is invalid.")
            key = entry.get("key")
            if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
                raise ValueError("The share bundle document key is invalid.")
            document_name = entry.get("document")
            pdf_name = entry.get("pdf")
            if document_name != f"documents/{key}.json" or pdf_name != f"pdfs/{key}.pdf":
                raise ValueError("The share bundle document references are invalid.")
            if document_name not in names or pdf_name not in names:
                raise ValueError("The share bundle is missing a document or PDF member.")
            if archive.getinfo(document_name).file_size > DOCUMENT_LIMIT:
                raise ValueError("A share bundle document is too large.")
            if archive.getinfo(pdf_name).file_size > PDF_LIMIT:
                raise ValueError("A share bundle PDF is too large.")
            references.update((document_name, pdf_name))
            try:
                document = json.loads(archive.read(document_name))
            except (OSError, zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError("A share bundle document is invalid.") from error
            _validate_document(document, key, entry)
            documents.append({"entry": entry, "document": document, "pdf": pdf_name})
        if set(names) != references:
            raise ValueError("The share bundle contains unexpected members.")
    return {"path": path, "manifest": manifest, "documents": documents}


def _pdf_hash(archive, name):
    digest = hashlib.sha256()
    with archive.open(name) as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _local_index(library):
    with library.connect() as db:
        rows = [dict(row) for row in db.execute(
            "SELECT id,title,authors,doi,venue,abstract,version_type,year,title_key,file_sha256,file_path,revision "
            "FROM documents WHERE status='active' ORDER BY id",
        )]
    fingerprints, dois, title_years, titles = {}, {}, {}, {}
    for row in rows:
        fingerprint = row["file_sha256"]
        if fingerprint and fingerprint not in fingerprints:
            fingerprints[fingerprint] = row
        doi = doi_key(row["doi"])
        if doi and doi not in dois:
            dois[doi] = row
        title = row["title_key"]
        if title:
            title_years.setdefault((title, row["year"]), row)
            titles.setdefault(title, row)
    return {"fingerprints": fingerprints, "doi": dois, "title_year": title_years, "title": titles}


def _match(record, key, index):
    row = index["fingerprints"].get(key)
    if row:
        return "same_file", row
    doi = doi_key(record.get("doi", ""))
    if doi and doi in index["doi"]:
        return "same_paper", index["doi"][doi]
    title = title_key(record.get("title", ""))
    year = record.get("year")
    if title and (title, year) in index["title_year"]:
        return "same_paper", index["title_year"][(title, year)]
    if title and title in index["title"]:
        return "possible", index["title"][title]
    return "new", None


def _analysis_author(analysis):
    author = analysis.get("author", "")
    if not author:
        content = analysis.get("content", {})
        if isinstance(content, dict) and isinstance(content.get("author"), str):
            author = content["author"]
    return author


def _analysis_summary(content):
    summary = content.get("summary") or content.get("content") or ""
    if not isinstance(summary, str):
        summary = json.dumps(summary, ensure_ascii=False)
    return summary[:240]


def _local_analyses(library, identifier):
    with library.connect() as db:
        rows = [dict(row) for row in db.execute(
            "SELECT id,author,content,origin,source_fingerprint,updated_at FROM analyses WHERE document_id=? ORDER BY updated_at DESC,id DESC",
            (identifier,),
        )]
    for row in rows:
        row["content"] = json.loads(row["content"])
        row["hash"] = analysis_hash(row["content"])
    return rows


def _analysis_report(local_rows, incoming):
    additions, conflicts = [], []
    for analysis in incoming:
        author = _analysis_author(analysis)
        content = analysis["content"]
        content_hash = analysis["content_hash"]
        same = [row for row in local_rows if row["author"] == author]
        if any(row["hash"] == content_hash for row in same):
            continue
        if same:
            local = same[0]
            conflicts.append({
                "author": author,
                "summary": _analysis_summary(content),
                "local_summary": _analysis_summary(local["content"]),
                "content_hash": content_hash,
                "local_content_hash": local["hash"],
            })
        else:
            additions.append({"author": author, "summary": _analysis_summary(content), "content_hash": content_hash})
    return additions, conflicts


def _metadata_changes(row, record):
    local = {
        "title": row["title"],
        "authors": json.loads(row["authors"]),
        "year": row["year"],
        "doi": row["doi"],
        "venue": row["venue"],
        "abstract": row["abstract"],
        "version_type": row["version_type"],
    }
    shared = {key: record.get(key) for key in local}
    shared["authors"] = list(shared.get("authors") or [])
    shared["version_type"] = shared.get("version_type") or "unknown"
    filled, differences = {}, {}
    for field, value in shared.items():
        current = local[field]
        if field == "version_type":
            empty, incoming_empty = not current or current == "unknown", not value or value == "unknown"
        elif field == "authors":
            empty, incoming_empty = not current, not value
        else:
            empty, incoming_empty = current in (None, ""), value in (None, "")
        if empty and not incoming_empty:
            filled[field] = value
        elif not empty and not incoming_empty and current != value:
            differences[field] = {"local": current, "shared": value}
    return filled, differences


def _inspect_document(document, entry, status, row, local_rows):
    record = document["record"]
    result = {
        "key": entry["key"],
        "title": record["title"],
        "status": status,
        "analysis_count": len(document["analyses"]),
        "existing": {"id": row["id"], "title": row["title"], "revision": row["revision"]} if row else None,
        "analysis_additions": [],
        "analysis_conflicts": [],
        "metadata_filled": {},
        "metadata_differences": {},
        "allowed_resolutions": [],
    }
    if status == "new":
        result["analysis_additions"] = [
            {"author": _analysis_author(item), "summary": _analysis_summary(item["content"]), "content_hash": item["content_hash"]}
            for item in document["analyses"]
        ]
    elif status == "same_file":
        result["analysis_additions"], result["analysis_conflicts"] = _analysis_report(local_rows, document["analyses"])
        result["metadata_filled"], result["metadata_differences"] = _metadata_changes(row, record)
        result["allowed_resolutions"] = ["keep-local", "keep-shared", "keep-both"]
    else:
        result["metadata_differences"] = _metadata_changes(row, record)[1]
        result["allowed_resolutions"] = ["keep-local", "keep-both"]
    return result


def inspect_bundle(library, path):
    bundle = _load_bundle(path)
    index = _local_index(library)
    documents = []
    counts = {"documents": len(bundle["documents"]), "new": 0, "same_file": 0, "same_paper": 0, "possible": 0, "errors": 0}
    with zipfile.ZipFile(bundle["path"]) as archive:
        for item in bundle["documents"]:
            entry = item["entry"]
            document = item["document"]
            try:
                if _pdf_hash(archive, item["pdf"]) != entry["key"]:
                    raise ValueError("The PDF fingerprint does not match the manifest.")
            except (OSError, ValueError, zipfile.BadZipFile) as error:
                counts["errors"] += 1
                documents.append({
                    "key": entry["key"],
                    "title": document["record"]["title"],
                    "status": "error",
                    "analysis_count": len(document["analyses"]),
                    "existing": None,
                    "analysis_additions": [],
                    "analysis_conflicts": [],
                    "metadata_filled": {},
                    "metadata_differences": {},
                    "allowed_resolutions": [],
                    "error": str(error),
                })
                continue
            status, row = _match(document["record"], entry["key"], index)
            local_rows = _local_analyses(library, row["id"]) if row and status == "same_file" else []
            documents.append(_inspect_document(document, entry, status, row, local_rows))
            counts[status] += 1
    return {
        "format": FORMAT,
        "version": VERSION,
        "bundle": str(bundle["path"]),
        "counts": counts,
        "documents": documents,
    }


def _apply_metadata_fill(db, identifier, filled):
    if not filled:
        return []
    assignments, values = [], []
    for field, value in filled.items():
        if field == "authors":
            value = json.dumps(value, ensure_ascii=False)
        assignments.append(f"{field}=?")
        values.append(value)
    if "title" in filled:
        assignments.append("title_key=?")
        values.append(title_key(filled["title"]))
    assignments.append("updated_at=?")
    values.append(now())
    db.execute(f"UPDATE documents SET {','.join(assignments)} WHERE id=?", [*values, identifier])
    return list(filled)


def _merge_document(library, document, entry, existing, resolution, bundle_name):
    identifier = existing["id"]
    record = document["record"]
    with library.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM documents WHERE id=? AND status='active'", (identifier,)).fetchone()
        if not row or row["revision"] != existing["revision"]:
            raise ValueError("revision_conflict: inspect the bundle again.")
        if library._document_fingerprint(row) != entry["key"]:
            raise ValueError("revision_conflict: inspect the bundle again.")
        local_rows = [dict(item) for item in db.execute(
            "SELECT id,author,content,origin,source_fingerprint,updated_at FROM analyses WHERE document_id=? ORDER BY updated_at DESC,id DESC",
            (identifier,),
        )]
        for local in local_rows:
            local["content"] = json.loads(local["content"])
            check_source(local["content"], local["source_fingerprint"], entry["key"])
            local["hash"] = analysis_hash(local["content"])
        additions = replaced = 0
        previous = []
        for analysis in document["analyses"]:
            author = _analysis_author(analysis)
            content = sanitize_analysis_content(analysis["content"], identifier)
            content_hash = analysis["content_hash"]
            same = [local for local in local_rows if local["author"] == author]
            if any(local["hash"] == content_hash for local in same):
                continue
            if same and resolution == "keep-local":
                continue
            if same and resolution == "keep-shared":
                target = same[0]
                previous.append({"analysis_id": target["id"], "previous_content": target["content"]})
                db.execute(
                    "UPDATE analyses SET content=?,author=?,source_fingerprint=?,origin='shared',updated_at=? WHERE id=?",
                    (json.dumps(content, ensure_ascii=False), author, entry["key"], now(), target["id"]),
                )
                target["content"], target["hash"] = content, content_hash
                replaced += 1
                continue
            analysis_id = library._insert_analysis(
                db, identifier, content, "shared", entry["key"],
                analysis.get("created_at"), analysis.get("updated_at"),
            )
            local_rows.append({"id": analysis_id, "author": author, "content": content, "hash": content_hash, "origin": "shared"})
            additions += 1
        filled, _ = _metadata_changes(row, record)
        fields = _apply_metadata_fill(db, identifier, filled)
        changed = additions or replaced or fields
        if changed:
            db.execute("UPDATE documents SET revision=revision+1,updated_at=? WHERE id=?", (now(), identifier))
            library._index(db, identifier)
            library._change(db, identifier, "share-import", {
                "bundle": bundle_name,
                "analyses_added": additions,
                "analyses_replaced": replaced,
                "fields_filled": fields,
                "previous_analyses": previous,
            })
    return {
        "key": entry["key"],
        "id": identifier,
        "status": "merged" if changed else "skipped",
        "analyses_added": additions,
        "analyses_replaced": replaced,
        "fields_filled": fields,
    }


def _import_document(library, archive, item):
    entry = item["entry"]
    document = item["document"]
    key = entry["key"]
    identifier = library.reserve_identifier()
    papers = library.root / "papers"
    papers.mkdir(exist_ok=True)
    final = papers / f"{identifier}.pdf"
    part = papers / f"{identifier}.pdf.part"
    if final.exists() or part.exists():
        raise ValueError("The new document identifier already has a managed file.")
    try:
        digest = hashlib.sha256()
        with archive.open(item["pdf"]) as source, part.open("xb") as target:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
                target.write(chunk)
        if digest.hexdigest() != key:
            raise ValueError("The PDF fingerprint does not match the manifest.")
        with open_pdf(part) as pdf:
            if not pdf.is_pdf or pdf.needs_pass or not pdf.page_count:
                raise ValueError("Choose an unlocked PDF with at least one page.")
            if pdf.page_count != len(document["pages"]):
                raise ValueError("The PDF page count does not match the page list.")
        os.replace(part, final)
        record = dict(document["record"])
        record.update({"id": identifier, "file_path": f"papers/{identifier}.pdf", "source_path": "", "file_sha256": key})
        metadata = sanitize_metadata(document["metadata"], identifier)
        metadata.update({"id": identifier, "file_path": record["file_path"], "source_path": ""})
        try:
            created = library.add(
                record,
                document["pages"],
                analyses=[sanitize_analysis_content(analysis["content"], identifier) for analysis in document["analyses"]],
                metadata=metadata,
                file_sha256=key,
                analysis_origin="shared",
            )
            if not created.get("created"):
                raise ValueError(f"PDF already registered as {created['id']}. Inspect the bundle again.")
        except BaseException:
            if final.exists():
                final.unlink()
            raise
    finally:
        if part.exists():
            part.unlink()
    return {
        "key": key,
        "id": identifier,
        "status": "imported",
        "analyses_added": len(document["analyses"]),
        "analyses_replaced": 0,
        "fields_filled": [],
    }


def import_bundle(library, path, resolutions=None):
    bundle = _load_bundle(path)
    bundle_name = Path(path).name
    if resolutions is None:
        resolutions = {}
    if not isinstance(resolutions, dict):
        raise ValueError("Resolutions must be a JSON object.")
    keys = {item["entry"]["key"] for item in bundle["documents"]}
    unknown = set(resolutions) - keys
    if unknown:
        raise ValueError(f"Unknown share bundle keys: {', '.join(sorted(unknown))}")
    for choice in resolutions.values():
        if (not isinstance(choice, dict) or not isinstance(choice.get("id"), str)
                or type(choice.get("revision")) is not int or not isinstance(choice.get("resolution"), str)
                or choice["resolution"] not in RESOLUTIONS):
            raise ValueError("Provide id, revision and resolution from the bundle preview.")
    index = _local_index(library)
    results = []
    counts = {"imported": 0, "merged": 0, "skipped": 0, "errors": 0}
    with zipfile.ZipFile(bundle["path"]) as archive:
        for item in bundle["documents"]:
            entry = item["entry"]
            key = entry["key"]
            try:
                status, row = _match(item["document"]["record"], key, index)
                choice = resolutions.get(key)
                if choice and (not row or choice["id"] != row["id"] or choice["revision"] != row["revision"]):
                    raise ValueError("revision_conflict: inspect the bundle again.")
                resolution = choice["resolution"] if choice else None
                if status == "new":
                    result = _import_document(library, archive, item)
                elif status == "same_file":
                    if resolution is None:
                        result = {"key": key, "id": row["id"], "status": "skipped", "analyses_added": 0, "analyses_replaced": 0, "fields_filled": []}
                    else:
                        if _pdf_hash(archive, item["pdf"]) != key:
                            raise ValueError("The PDF fingerprint does not match the manifest.")
                        result = _merge_document(library, item["document"], entry, row, resolution, bundle_name)
                else:
                    if resolution is None or resolution == "keep-local":
                        result = {"key": key, "id": row["id"], "status": "skipped", "analyses_added": 0, "analyses_replaced": 0, "fields_filled": []}
                    elif resolution == "keep-shared":
                        raise ValueError("keep-shared is not valid for a different PDF version.")
                    else:
                        result = _import_document(library, archive, item)
            except (OSError, ValueError, zipfile.BadZipFile, sqlite3.Error) as error:
                result = {"key": key, "id": None, "status": "error", "error": str(error), "analyses_added": 0, "analyses_replaced": 0, "fields_filled": []}
            if result["status"] == "error":
                counts["errors"] += 1
            else:
                counts[result["status"]] += 1
            results.append(result)
    return {
        "imported": counts["imported"],
        "merged": counts["merged"],
        "skipped": counts["skipped"],
        "errors": counts["errors"],
        "results": results,
    }
