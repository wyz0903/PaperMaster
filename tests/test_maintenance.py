"""Check read-only inspection, repair failures, and full snapshot recovery."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from unittest.mock import patch

import pymupdf

from papermaster.library import Library
from papermaster.maintenance import copy_library, doctor


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.workspace = Path(workspace.name)
        self.root = self.workspace / "source"
        self.library = Library(self.root)
        for identifier in ("0001", "0002"):
            source = self.workspace / (identifier + ".pdf")
            with pymupdf.open() as document:
                document.new_page().insert_text((72, 72), "Evidence " + identifier)
                document.save(source)
            self.library.import_pdf(source)
        self.library.trash("0002", "Older paper")

    def run_command(self, *args, expected=0):
        path = os.environ.get("PAPERMASTER_TEST_EXECUTABLE")
        command = [path] if path else [sys.executable, "-m", "papermaster"]
        result = subprocess.run([*command, "--library", str(self.root), "library", *args], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
        return json.loads(result.stdout or result.stderr)

    def test_snapshot_restores_all_records_history_and_evidence(self):
        backup, destination = self.workspace / "backup", self.workspace / "restored"
        destination.mkdir()
        self.assertEqual(self.run_command("backup", "--output", str(backup))["files"], 2)
        self.run_command("restore", str(backup), "--destination", str(destination))
        restored = Library(destination)
        for identifier in ("0001", "0002"):
            original = self.library.get(identifier)
            record = restored.get(identifier)
            self.assertEqual(Path(record["file_path"]).parent, destination / "papers")
            self.assertEqual(Path(original.pop("file_path")).stat().st_size, Path(record.pop("file_path")).stat().st_size)
            self.assertEqual(record, original)
            self.assertEqual(self.library.history(identifier), restored.history(identifier))
            self.assertEqual(self.library.read(identifier)["pages"], restored.read(identifier)["pages"])
        self.assertTrue(doctor(destination)["ok"])
        self.assertEqual(restored.reserve_identifier(), "0003")
        self.assertEqual(self.run_command("doctor")["checked"]["pages"], 2)
        with self.assertRaises(ValueError):
            copy_library(backup, destination)
        self.assertEqual(restored.get("0001")["revision"], 1)

    def test_doctor_finds_missing_and_changed_sources(self):
        Path(self.library.get("0002")["file_path"]).unlink()
        Path(self.library.get("0001")["file_path"]).write_bytes(b"changed")
        report = self.run_command("doctor", expected=1)
        self.assertEqual(report["counts"], {"missing_pdf": 1, "pdf_mismatch": 1})
        self.assertNotIn("quote", json.dumps(report))
        destination = self.workspace / "incomplete"
        with self.assertRaisesRegex(ValueError, "0002"):
            copy_library(self.root, destination)
        self.assertFalse(destination.exists())

    def test_diagnosis_leaves_indexes_and_missing_libraries_untouched(self):
        missing = self.workspace / "missing"
        with self.assertRaises(ValueError):
            doctor(missing)
        self.assertFalse(missing.exists())
        with self.library.connect() as db:
            db.execute("DELETE FROM metadata_fts WHERE document_id='0002'")
            db.execute("UPDATE page_fts SET text='stale' WHERE document_id='0001'")
        expected = {"metadata_fts": 1, "page_fts": 1}
        self.assertEqual(doctor(self.root)["counts"], expected)
        self.assertEqual(doctor(self.root)["counts"], expected)
        with patch.object(self.library, "_index", side_effect=sqlite3.OperationalError("interrupted")):
            with self.assertRaisesRegex(ValueError, "0001"):
                self.library.reindex()
        self.assertEqual(doctor(self.root)["counts"], expected)
        self.library.reindex()
        self.assertTrue(doctor(self.root)["ok"])
        self.assertEqual(self.library.get("0001")["revision"], 1)

    def test_upgrade_cleans_sources_and_preserves_pages_history_and_identifiers(self):
        private = r"C:\projects\private\paper.pdf"
        with self.library.connect() as db:
            db.execute("UPDATE settings SET value='5' WHERE key='schema_version'")
            db.execute("ALTER TABLE documents ADD COLUMN source_path TEXT NOT NULL DEFAULT ''")
            db.execute("CREATE INDEX documents_source ON documents(source_path)")
            for identifier in ("0001", "0002"):
                data = {
                    "id": identifier, "file_path": f"papers/{identifier}.pdf", "source_path": private,
                    "source_paths": ["literature/old.pdf"], "source_urls": ["https://example.org/paper"],
                    "import_provenance": {"record_path": private, "extractor": "embedded"},
                    "file_state": {"literature/old.pdf": {"size": 23}},
                    "ocr": {"path": private, "pages": {"13": "The expression ./V is source text."}},
                    "metadata_evidence": "page 1; provenance: weeks/record.json；verified",
                }
                db.execute("UPDATE documents SET metadata=?,source_path=? WHERE id=?", (json.dumps(data), private, identifier))
                db.execute("UPDATE changes SET detail=? WHERE action='import' AND document_id=?",
                           (json.dumps({"source": private, "before": {"metadata": data}}), identifier))
        with self.assertRaisesRegex(ValueError, "upgrade"):
            Library(self.root, read_only=True)
        copy_library(self.root, self.workspace / "original")
        library = Library(self.root)
        with library.connect() as db:
            self.assertNotIn("source_path", [col[1] for col in db.execute("PRAGMA table_info(documents)")])
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0], "6")
        for identifier, status in (("0001", "active"), ("0002", "trashed")):
            record = library.get(identifier)
            self.assertEqual(record["status"], status)
            self.assertIn("Evidence " + identifier, library.read(identifier)["pages"][0]["text"])
            metadata = record["metadata"]
            self.assertEqual(metadata["source_urls"], ["https://example.org/paper"])
            self.assertEqual(metadata["ocr"]["pages"]["13"], "The expression ./V is source text.")
            self.assertEqual(metadata["file_state"], [{"size": 23}])
            self.assertEqual(metadata["metadata_evidence"], "page 1; verified")
            self.assertEqual(metadata["import_provenance"], {"extractor": "embedded"})
            self.assertEqual(library.history(identifier)[-1]["detail"], {"before": {"metadata": metadata}})
            self.assertNotRegex(json.dumps(metadata), "private|source_path|literature/|weeks/")
        self.assertEqual(library.reserve_identifier(), "0003")

    def test_upgrade_rolls_back_invalid_history(self):
        with self.library.connect() as db:
            db.execute("UPDATE settings SET value='5' WHERE key='schema_version'")
            db.execute("ALTER TABLE documents ADD COLUMN source_path TEXT")
            db.execute("UPDATE changes SET detail='invalid'")
        with self.assertRaises(json.JSONDecodeError):
            Library(self.root)
        with self.library.connect() as db:
            self.assertIn("source_path", [col[1] for col in db.execute("PRAGMA table_info(documents)")])
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0], "5")

    def test_copy_rejects_nested_and_external_paths(self):
        with self.assertRaises(ValueError):
            copy_library(self.root, self.root / "backup")
        with self.library.connect() as db:
            db.execute("UPDATE documents SET file_path='../0001.pdf' WHERE id='0001'")
        with self.assertRaisesRegex(ValueError, "0001"):
            copy_library(self.root, self.workspace / "unsafe")
