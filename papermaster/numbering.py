"""Replace document identities while preserving source text and acquisition provenance."""
import json
from contextlib import closing
import sqlite3
import uuid

from .library import encode, now


def rewrite_references(value, mapping, field=""):
    if field == "quote":
        return value
    if isinstance(value, dict):
        return {mapping.get(key, key): rewrite_references(item, mapping, key) for key, item in value.items()}
    if isinstance(value, list):
        return [rewrite_references(item, mapping, field) for item in value]
    if isinstance(value, str):
        if value in mapping:
            return mapping[value]
        if field == "detail_id":
            identifier, separator, suffix = value.rpartition("-D")
            if separator and identifier in mapping:
                return mapping[identifier] + separator + suffix
        if field == "evidence_id":
            identifier, separator, suffix = value.partition(":page:")
            if separator and identifier in mapping:
                return mapping[identifier] + separator + suffix
    return value


def renumber(library):
    moved = []
    try:
        with library.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT * FROM documents ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END,year IS NULL,year,title COLLATE NOCASE,id").fetchall()
            if not rows or all(row["id"].isdigit() and len(row["id"]) >= 4 for row in rows):
                counter = db.execute("SELECT value FROM settings WHERE key='document_counter'").fetchone()
                last = max([int(row["id"]) for row in rows] + [int(counter[0]) if counter else 0])
                db.execute("INSERT OR REPLACE INTO settings VALUES ('document_counter',?)", (str(last),))
                return {"renumbered": 0, "documents": len(rows)}
            mapping = {row["id"]: f"{number:04d}" for number, row in enumerate(rows, 1)}
            targets = {}
            for row in rows:
                if not row["file_path"]:
                    continue
                source = (library.root / row["file_path"]).resolve(strict=True)
                target = library.root / "papers" / f"{mapping[row['id']]}.pdf"
                if not source.is_relative_to(library.root / "papers") or not target.is_relative_to(library.root):
                    raise ValueError("Managed document path is outside the paper directory.")
                if target.exists() and target != source:
                    raise ValueError(f"The numbered document path already exists: {target}")
                targets[row["id"]] = (source, target, source.stat().st_size)
            backup = library.root / ".backups" / f"before-renumbering-{uuid.uuid4().hex[:12]}.sqlite3"
            backup.parent.mkdir(exist_ok=True)
            with closing(sqlite3.connect(library.database.as_uri() + "?mode=ro", uri=True)) as original, closing(sqlite3.connect(backup)) as snapshot:
                original.backup(snapshot)
            db.execute("PRAGMA defer_foreign_keys=ON")
            db.execute("CREATE TEMP TABLE numbered_ids(previous TEXT PRIMARY KEY,current TEXT UNIQUE)")
            db.executemany("INSERT INTO numbered_ids VALUES (?,?)", mapping.items())
            for row in rows:
                previous, current = row["id"], mapping[row["id"]]
                metadata = rewrite_references(json.loads(row["metadata"]), mapping)
                file_path = row["file_path"]
                if previous in targets:
                    source, target, size = targets[previous]
                    source.rename(target)
                    moved.append((source, target))
                    if target.stat().st_size != size:
                        raise OSError("Renamed document size does not match its original size.")
                    file_path = str(target.relative_to(library.root))
                    metadata["file_path"] = file_path
                analysis = rewrite_references(json.loads(row["analysis"]), mapping)
                db.execute("UPDATE documents SET id=?,canonical_id=?,file_path=?,metadata=?,analysis=?,revision=revision+1,updated_at=? WHERE id=?",
                           (current, mapping.get(row["canonical_id"]), file_path, encode(metadata), encode(analysis), now(), previous))
            for table in ("pages", "page_fts", "changes"):
                db.execute(f"UPDATE {table} SET document_id=(SELECT current FROM numbered_ids WHERE previous={table}.document_id) WHERE document_id IN (SELECT previous FROM numbered_ids)")
            for change in db.execute("SELECT id,detail FROM changes").fetchall():
                detail = rewrite_references(json.loads(change["detail"]), mapping)
                db.execute("UPDATE changes SET detail=? WHERE id=?", (encode(detail), change["id"]))
            db.execute("DELETE FROM metadata_fts")
            db.execute("DELETE FROM analysis_fts")
            for previous, current in mapping.items():
                library._index(db, current)
                library._change(db, current, "renumber", {"previous_id": previous, "current_id": current})
            db.execute("INSERT OR REPLACE INTO settings VALUES ('document_counter',?)", (str(len(rows)),))
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("A document reference could not be migrated.")
        return {"renumbered": len(mapping), "first_identifier": "0001", "last_identifier": f"{len(mapping):04d}",
                "backup": str(backup)}
    except Exception:
        for source, target in reversed(moved):
            target.rename(source)
        raise
