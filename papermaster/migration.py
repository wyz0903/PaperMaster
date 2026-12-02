"""Import the existing collection without changing its source files."""
from __future__ import annotations

import json
from pathlib import Path
import shutil

from .library import Library, primary_doi
from .numbering import rewrite_references


def read_json(path, default=None):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.is_file() else default


def import_existing(library: Library, source, progress=None):
    source = Path(source).resolve(strict=True)
    if not (source / "records").is_dir():
        raise ValueError("Select the existing literature directory containing records and papers.")
    project = source.parent
    records = sorted((source / "records").glob("*.json"))
    terms = read_json(source / "terms.json", {}).get("groups", [])
    if terms:
        with library.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES ('term_groups',?)", (json.dumps(terms, ensure_ascii=False),))
    report = {"source": str(source), "imported": 0, "skipped": 0, "errors": []}
    identities, imported_ids = {}, []
    for number, path in enumerate(records, 1):
        record = read_json(path)
        identifier = record["id"]
        if progress:
            progress(number, len(records), record["title"])
        try:
            if not identifier or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for c in identifier):
                raise ValueError("Invalid document identifier.")
            original = (project / record["source_paths"][0]).resolve(strict=True)
            if not original.is_relative_to(source / "papers"):
                raise ValueError("Source document is outside the registered paper directory.")
            with library.connect() as db:
                existing = db.execute("SELECT id FROM documents WHERE source_path=?", (str(original),)).fetchone()
            if existing:
                identities[identifier] = existing[0]
                report["skipped"] += 1
                continue
            current = library.reserve_identifier()
            identities[identifier] = current
            target = library.root / "papers" / f"{current}.pdf"
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(original, target)
            if target.stat().st_size != original.stat().st_size:
                raise OSError("Copied document size does not match its source.")
            cached = read_json(source / "text" / identifier / "pages.json", {})
            text = cached.get("pages", [])
            ocr = read_json(source / "text" / identifier / "ocr.json", {})
            corrections = read_json(source / "text" / identifier / "corrections.json", {})
            pages = [{"text": value, "text_source": "embedded_text"} for value in text]
            for key, value in ocr.get("pages", {}).items():
                index = int(key) - 1
                if isinstance(value, dict):
                    value = value.get("text", "")
                if value.strip() and 0 <= index < len(pages):
                    pages[index] = {"text": value, "text_source": "optical_character_recognition"}
            for patch in corrections.get("patches", []):
                page = pages[patch["page"] - 1]
                if patch["original"] in page["text"]:
                    page["text"] = page["text"].replace(patch["original"], patch["replacement"])
                    page["text_source"] += "+verified_correction"
            analysis = read_json(source / "analysis" / f"{identifier}.json", {})
            record.update(id=current, file_path=str(target.relative_to(library.root)), source_path=str(original))
            record["import_provenance"] = {"record_path": str(path), "extractor": cached.get("extractor"),
                                           "optical_character_recognition": ocr, "text_corrections": corrections}
            if "arxiv preprint" in record.get("venue", "").casefold():
                record["version_type"] = "preprint"
            library.add(record, pages, analysis)
            imported_ids.append(current)
            report["imported"] += 1
        except (OSError, ValueError, KeyError, IndexError) as error:
            identities.pop(identifier, None)
            report["errors"].append({"id": identifier, "error": str(error)})
    with library.connect() as db:
        for identifier in imported_ids:
            row = db.execute("SELECT metadata,analysis FROM documents WHERE id=?", (identifier,)).fetchone()
            metadata = rewrite_references(json.loads(row["metadata"]), identities)
            analysis = rewrite_references(json.loads(row["analysis"]), identities)
            db.execute("UPDATE documents SET metadata=?,analysis=? WHERE id=?", (json.dumps(metadata, ensure_ascii=False), json.dumps(analysis, ensure_ascii=False), identifier))
            library._index(db, identifier)
    report["related_identifiers_reclassified"] = 0
    with library.connect() as db:
        imported = db.execute("SELECT id,doi,metadata,revision FROM documents").fetchall()
    for row in imported:
        metadata = json.loads(row["metadata"])
        if row["doi"] and metadata.get("doi_source", {}).get("relation") == "related_version" and not primary_doi(metadata):
            library.update(row["id"], {"doi": ""}, row["revision"])
            report["related_identifiers_reclassified"] += 1
    return report
