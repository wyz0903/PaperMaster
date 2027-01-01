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

from .library import (VERSION_TYPES, extract_pdf, now, strip_organization_fields, title_key,
                      version_aliases, version_keys, without_local_paths)

FORMAT = "papermaster-share"
VERSION = 3
PORTABLE_METADATA = {
    "title", "title_en", "authors", "year", "doi", "venue", "abstract", "version_type",
    "source_urls", "metadata_evidence", "doi_verification", "doi_source", "abstract_translations",
    "abstract_source", "keywords", "ocr", "text_corrections", "low_text_pages",
    "metadata_status", "metadata_candidates", "field_audit", "page_count", "extractor", "sha256",
}
LOCAL_KEYS = {"id", "document_id", "file_path", "import_provenance"}
RESOLUTIONS = {"keep-local", "keep-both"}
MANIFEST_LIMIT = 32 * 1024 * 1024
DOCUMENT_LIMIT = 128 * 1024 * 1024
PDF_LIMIT = 4 * 1024 * 1024 * 1024
TOTAL_LIMIT = 64 * 1024 * 1024 * 1024
MAX_PAGES = 100000


def _portable(value, identifier="", field=""):
    if isinstance(value, dict):
        return {key: _portable(item, identifier, key) for key, item in value.items() if key not in LOCAL_KEYS}
    if isinstance(value, list):
        return [_portable(item, identifier, field) for item in value]
    if field == "evidence_id" and isinstance(value, str) and re.fullmatch(r"(?:\d+:)?page:\d+", value):
        return (identifier + ":" if identifier else "") + value[value.index("page:"):]
    return value


def sanitize_metadata(value, identifier=""):
    fields = {key: item for key, item in value.items() if key in PORTABLE_METADATA}
    return strip_organization_fields(_portable(without_local_paths(fields), identifier))


def _record_fields(document):
    return {key: document.get(key) for key in ("title", "authors", "year", "doi", "venue", "abstract", "version_type")}


def export_bundle(library, identifiers, output):
    if not identifiers or any(not isinstance(identifier, str) for identifier in identifiers):
        raise ValueError("Provide at least one document identifier.")
    output = library.export_path(output)
    documents = []
    seen = {}
    pages_count = 0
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
            fingerprint = document["file_sha256"]
            if not fingerprint:
                raise ValueError(f"Check the source fingerprint for document {identifier}.")
            if fingerprint in seen:
                raise ValueError(f"Selected documents share the same PDF fingerprint: {seen[fingerprint]} and {identifier}")
            seen[fingerprint] = identifier
            pages = [dict(row) for row in db.execute(
                "SELECT number,text,text_source FROM pages WHERE document_id=? ORDER BY number", (identifier,))]
            record = _record_fields(document)
            document_file = {
                "format": FORMAT,
                "version": VERSION,
                "pdf_sha256": fingerprint,
                "record": record,
                "metadata": sanitize_metadata(document["metadata"]),
                "pages": pages,
            }
            documents.append({
                "manifest": {
                    "key": fingerprint,
                    "title": record["title"],
                    "document": f"documents/{fingerprint}.json",
                    "pdf": f"pdfs/{fingerprint}.pdf",
                },
                "file": document_file,
                "path": path,
            })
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
        "pages": pages_count,
        "bytes": output.stat().st_size,
    }


def _validate_document(document, key):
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
            _validate_document(document, key)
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
        active = {row["id"]: row for row in rows}
        versions = {}
        for key, identifier in version_aliases(db):
            if identifier in active:
                versions.setdefault(key, active[identifier])
    fingerprints, title_years, titles = {}, {}, {}
    for row in rows:
        fingerprint = row["file_sha256"]
        if fingerprint and fingerprint not in fingerprints:
            fingerprints[fingerprint] = row
        title = row["title_key"]
        if title:
            title_years.setdefault((title, row["year"]), row)
            titles.setdefault(title, row)
    return {"fingerprints": fingerprints, "versions": versions, "title_year": title_years, "title": titles}


def _match(document, key, index):
    record = document["record"]
    row = index["fingerprints"].get(key)
    if row:
        return "same_file", row
    identities = set(version_keys(record, document["metadata"]))
    for identity in sorted(identities, key=lambda pair: pair[0] != "doi"):
        if row := index["versions"].get(identity):
            if identity[0] == "arxiv" and row["doi"] and any(kind == "doi" for kind, _ in identities):
                return "possible", row
            return "same_paper", row
    title = title_key(record.get("title", ""))
    year = record.get("year")
    if title and (title, year) in index["title_year"]:
        return "same_paper", index["title_year"][(title, year)]
    if title and title in index["title"]:
        return "possible", index["title"][title]
    return "new", None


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


def _inspect_document(document, entry, status, row):
    record = document["record"]
    result = {
        "key": entry["key"],
        "title": record["title"],
        "status": status,
        "existing": {"id": row["id"], "title": row["title"], "revision": row["revision"]} if row else None,
        "metadata_filled": {},
        "metadata_differences": {},
        "allowed_resolutions": [],
    }
    if status == "same_file":
        result["metadata_filled"], result["metadata_differences"] = _metadata_changes(row, record)
        result["allowed_resolutions"] = ["keep-local"]
    elif status != "new":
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
                    "existing": None,
                    "metadata_filled": {},
                    "metadata_differences": {},
                    "allowed_resolutions": [],
                    "error": str(error),
                })
                continue
            status, row = _match(document, entry["key"], index)
            documents.append(_inspect_document(document, entry, status, row))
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


def _merge_document(library, document, entry, existing, bundle_name):
    identifier = existing["id"]
    record = document["record"]
    with library.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM documents WHERE id=? AND status='active'", (identifier,)).fetchone()
        if not row or row["revision"] != existing["revision"]:
            raise ValueError("revision_conflict: inspect the bundle again.")
        if library._document_fingerprint(row) != entry["key"]:
            raise ValueError("revision_conflict: inspect the bundle again.")
        filled, _ = _metadata_changes(row, record)
        fields = _apply_metadata_fill(db, identifier, filled)
        if fields:
            db.execute("UPDATE documents SET revision=revision+1,updated_at=? WHERE id=?", (now(), identifier))
            library._index(db, identifier)
            library._change(db, identifier, "share-import", {
                "bundle": bundle_name,
                "fields_filled": fields,
            })
    return {
        "key": entry["key"],
        "id": identifier,
        "status": "merged" if fields else "skipped",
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
        pages, _ = extract_pdf(part)
        if len(pages) != len(document["pages"]):
            raise ValueError("The PDF page count does not match the page list.")
        for index, page in enumerate(document["pages"]):
            if page["text"].strip() and page["text_source"] in {"optical_character_recognition", "embedded_text+verified_correction"}:
                pages[index] = page
        os.replace(part, final)
        record = dict(document["record"])
        record.update({"id": identifier, "file_path": f"papers/{identifier}.pdf", "file_sha256": key})
        metadata = sanitize_metadata(document["metadata"], identifier)
        metadata.update({"id": identifier, "file_path": record["file_path"]})
        try:
            created = library.add(record, pages, metadata=metadata, file_sha256=key)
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
                status, row = _match(item["document"], key, index)
                choice = resolutions.get(key)
                if choice and (not row or choice["id"] != row["id"] or choice["revision"] != row["revision"]):
                    raise ValueError("revision_conflict: inspect the bundle again.")
                resolution = choice["resolution"] if choice else None
                if status == "new":
                    result = _import_document(library, archive, item)
                elif status == "same_file":
                    if resolution == "keep-both":
                        raise ValueError("A matching PDF is already in the library.")
                    if resolution is None:
                        result = {"key": key, "id": row["id"], "status": "skipped", "fields_filled": []}
                    else:
                        if _pdf_hash(archive, item["pdf"]) != key:
                            raise ValueError("The PDF fingerprint does not match the manifest.")
                        result = _merge_document(library, item["document"], entry, row, bundle_name)
                else:
                    if resolution is None or resolution == "keep-local":
                        result = {"key": key, "id": row["id"], "status": "skipped", "fields_filled": []}
                    else:
                        result = _import_document(library, archive, item)
            except (OSError, ValueError, zipfile.BadZipFile, sqlite3.Error) as error:
                result = {"key": key, "id": None, "status": "error", "error": str(error), "fields_filled": []}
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
