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
        self.library.save_analysis("0001", {
            "author": "Alice", "summary": "Control",
            "sections": [{"evidence": [{"page": 1, "quote": "Evidence 0001", "evidence_id": "0001:page:1"}]}],
        }, 1)
        self.library.trash("0002", "Older paper")

    def run_command(self, *args, expected=0):
        path = os.environ.get("PAPERMASTER_TEST_EXECUTABLE")
        command = [path] if path else [sys.executable, "-m", "papermaster"]
        result = subprocess.run([*command, "--library", str(self.root), *args], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stderr or result.stdout)
        return json.loads(result.stdout or result.stderr)

    def test_snapshot_restores_all_records_history_and_evidence(self):
        backup, destination = self.workspace / "backup", self.workspace / "restored"
        destination.mkdir()
        with self.library.connect() as db:
            db.execute("INSERT INTO settings VALUES ('term_groups','[]')")
            db.commit()
            self.assertEqual(self.run_command("backup", "--output", str(backup))["files"], 2)
        self.run_command("restore-backup", str(backup), "--destination", str(destination))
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
        self.assertEqual(self.run_command("doctor")["checked"]["analyses"], 1)
        with self.assertRaises(ValueError):
            copy_library(backup, destination)
        self.assertEqual(restored.get("0001")["revision"], 2)

    def test_doctor_finds_missing_changed_and_unrelated_sources(self):
        Path(self.library.get("0002")["file_path"]).unlink()
        Path(self.library.get("0001")["file_path"]).write_bytes(b"changed")
        with self.library.connect() as db:
            db.execute("UPDATE analyses SET source_fingerprint='wrong'")
        report = self.run_command("doctor", expected=1)
        self.assertEqual(report["counts"], {"missing_pdf": 1, "pdf_mismatch": 1, "analysis_source_mismatch": 1})
        self.assertNotIn("quote", json.dumps(report))
        self.assertEqual(self.library.get("0001")["analyses"][0]["source_fingerprint"], "wrong")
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
            db.execute("INSERT INTO analysis_fts VALUES ('orphan',1,'unused')")
        expected = {"metadata_fts": 1, "page_fts": 1, "analysis_fts": 1}
        self.assertEqual(doctor(self.root)["counts"], expected)
        self.assertEqual(doctor(self.root)["counts"], expected)
        with patch.object(self.library, "_index", side_effect=sqlite3.OperationalError("interrupted")):
            with self.assertRaisesRegex(ValueError, "0001"):
                self.library.reindex()
        self.assertEqual(doctor(self.root)["counts"], expected)
        self.library.reindex()
        self.assertTrue(doctor(self.root)["ok"])
        self.assertEqual(self.library.get("0001")["revision"], 2)

    def test_historical_objects_and_page_lists(self):
        content = {"author": "Alice", "summary": "Control",
                   "sections": [{"evidence": [{"pages": [1]}]}],
                   "details": {"key_results": [{"pages": [1], "finding": "Result"}]}}
        with self.library.connect() as db:
            db.execute("UPDATE analyses SET content=?", (json.dumps(content),))
            self.library._index(db, "0001")
        self.assertTrue(doctor(self.root)["ok"])
        content["details"]["key_results"][0]["pages"] = [2]
        content["sections"][0]["evidence"].append({"page": 1, "quote": "Absent", "evidence_id": "0002:page:1"})
        with self.library.connect() as db:
            db.execute("UPDATE analyses SET content=?", (json.dumps(content),))
            self.library._index(db, "0001")
        self.assertEqual(doctor(self.root)["counts"], {"invalid_page": 1, "invalid_evidence_id": 1, "quote_mismatch": 1})

    def test_copy_rejects_nested_and_external_paths(self):
        with self.assertRaises(ValueError):
            copy_library(self.root, self.root / "backup")
        with self.library.connect() as db:
            db.execute("UPDATE documents SET file_path='../0001.pdf' WHERE id='0001'")
        with self.assertRaisesRegex(ValueError, "0001"):
            copy_library(self.root, self.workspace / "unsafe")
