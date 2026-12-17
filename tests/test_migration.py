"""Verify the one-way migration from the single-analysis schema."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from papermaster.library import Library


OLD_SCHEMA = """
CREATE TABLE documents (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, authors TEXT NOT NULL DEFAULT '[]',
    year INTEGER, doi TEXT NOT NULL DEFAULT '', venue TEXT NOT NULL DEFAULT '',
    abstract TEXT NOT NULL DEFAULT '',
    metadata TEXT NOT NULL DEFAULT '{}', analysis TEXT NOT NULL DEFAULT '{}',
    file_path TEXT NOT NULL DEFAULT '', source_path TEXT NOT NULL DEFAULT '',
    title_key TEXT NOT NULL, version_type TEXT NOT NULL DEFAULT 'unknown',
    status TEXT NOT NULL DEFAULT 'active', canonical_id TEXT REFERENCES documents(id),
    revision INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE VIRTUAL TABLE analysis_fts USING fts5(document_id UNINDEXED, text);
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "library"

    def create_old_library(self):
        self.root.mkdir()
        metadata = {"sha256": "a" * 64, "summary": "Metadata summary"}
        legacy = {"details": {"key_results": [{"pages": [1], "claim": "Finding"}]}, "summary": "Legacy marker", "sections": [{"heading": "Method", "text": "Legacy section"}], "pdf_sha256": "b" * 64}
        authored = {"author": "Alice", "summary": "Alice marker", "sections": [{"heading": "Method", "text": "Alice section"}]}
        with sqlite3.connect(self.root / "library.sqlite3") as db:
            db.executescript(OLD_SCHEMA)
            db.execute("INSERT INTO settings VALUES ('document_counter','3')")
            db.execute(
                "INSERT INTO documents(id,title,authors,metadata,analysis,file_path,source_path,title_key,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("0001", "Legacy study", "[]", json.dumps(metadata), json.dumps(legacy), "papers/0001.pdf", "C:\\old\\0001.pdf", "legacystudy", "2025-01-01T00:00:00+00:00", "2025-02-01T00:00:00+00:00"),
            )
            db.execute(
                "INSERT INTO documents(id,title,authors,metadata,analysis,file_path,source_path,title_key,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("0002", "Authored study", "[]", "{}", json.dumps(authored), "papers/0002.pdf", "", "authoredstudy", "2025-01-02T00:00:00+00:00", "2025-02-02T00:00:00+00:00"),
            )
            db.execute(
                "INSERT INTO documents(id,title,authors,metadata,analysis,file_path,source_path,title_key,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                ("0003", "Plain study", "[]", "{}", "{}", "papers/0003.pdf", "", "plainstudy", "2025-01-03T00:00:00+00:00", "2025-02-03T00:00:00+00:00"),
            )
            db.execute("INSERT INTO analysis_fts VALUES (?,?)", ("0001", "legacy marker"))
            db.execute("INSERT INTO analysis_fts VALUES (?,?)", ("0002", "alice marker"))
        db.close()
        return legacy, authored

    def test_migration_preserves_legacy_analyses_and_is_idempotent(self):
        legacy, authored = self.create_old_library()
        library = Library(self.root)

        self.assertEqual(library.get("0001")["analysis_count"], 1)
        old = library.get("0001")["analyses"][0]
        self.assertEqual(old["origin"], "legacy")
        self.assertEqual(old["author"], "")
        self.assertEqual(old["content"], legacy)
        self.assertEqual(old["source_fingerprint"], "b" * 64)
        authored_row = library.get("0002")["analyses"][0]
        self.assertEqual((authored_row["author"], authored_row["content"]), ("Alice", authored))
        self.assertEqual(library.get("0003")["analyses"], [])
        self.assertEqual((library.stats()["active_documents"], library.stats()["analyzed_documents"], library.stats()["analyses"]), (3, 2, 2))

        with library.connect() as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(documents)")}
            self.assertNotIn("analysis", columns)
            self.assertIn("file_sha256", columns)
            self.assertEqual(db.execute("SELECT file_sha256 FROM documents WHERE id='0001'").fetchone()[0], "a" * 64)
            self.assertEqual(db.execute("SELECT file_sha256 FROM documents WHERE id='0002'").fetchone()[0], "")
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0], "3")
            self.assertEqual(db.execute("SELECT count(*) FROM analysis_fts").fetchone()[0], 2)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

        self.assertEqual(library.search("Legacy marker", scope="analysis")["results"][0]["id"], "0001")
        self.assertEqual(library.search("Alice marker", scope="analysis")["results"][0]["analysis_author"], "Alice")
        self.assertEqual(library.reindex()["analyses"], 2)
        self.assertEqual(library.search("Alice marker", scope="analysis")["results"][0]["id"], "0002")

        reopened = Library(self.root)
        self.assertEqual(reopened.get("0001")["analysis_count"], 1)
        self.assertEqual(reopened.get("0002")["analysis_count"], 1)
        self.assertEqual(reopened.stats()["analyses"], 2)


if __name__ == "__main__":
    unittest.main()
