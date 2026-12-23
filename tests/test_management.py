"""Verify destructive management operations against disposable libraries."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from tests.records import analysis

from papermaster.library import Library


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.library = Library(self.root / "library")

    def document(self, name):
        import pymupdf
        source = self.root / f"{name}.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), name)
            pdf.save(source)
        identifier = self.library.import_pdf(source, {"title": name})["id"]
        return identifier, source, Path(self.library.get(identifier)["file_path"])

    def test_empty_trash_removes_managed_content_but_preserves_active_and_acquisition_files(self):
        old, source, managed = self.document("obsolete")
        current, _, current_file = self.document("current")
        self.library.save_analysis(old, analysis(self.library, old, "Original analysis", "Agent"), 1)
        self.library.trash(old, "Removed")
        with self.assertRaises(ValueError):
            self.library.empty_trash()
        self.assertTrue(managed.exists())
        self.assertEqual(self.library.empty_trash(True)["document_ids"], [old])
        self.assertFalse(managed.exists())
        self.assertTrue(source.exists())
        self.assertTrue(current_file.exists())
        self.assertEqual(self.library.get(current)["status"], "active")
        self.assertEqual(self.library.history(old), [])
        self.assertEqual(self.library.search("obsolete")["results"], [])
        with self.library.connect() as db:
            for table in ("pages", "metadata_fts", "page_fts", "analysis_fts", "analyses"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table} WHERE document_id=?", (old,)).fetchone()[0], 0)
        self.assertGreater(int(self.document("next")[0]), int(current))

    def test_active_record_in_delete_batch_restores_staged_files(self):
        old, _, managed = self.document("obsolete")
        current, _, _ = self.document("current")
        self.library.trash(old, "Removed")
        with self.assertRaises(ValueError):
            self.library.delete_documents([old, current], True)
        self.assertTrue(managed.exists())
        self.assertEqual(self.library.get(old)["status"], "trashed")

    def test_database_failure_restores_files_and_evidence(self):
        old, _, managed = self.document("obsolete")
        self.library.trash(old, "Removed")
        with self.library.connect() as db:
            db.execute("CREATE TRIGGER fail_delete BEFORE DELETE ON documents BEGIN SELECT RAISE(ABORT,'Injected failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.library.empty_trash(True)
        self.assertTrue(managed.exists())
        self.assertIn("obsolete", self.library.read(old)["pages"][0]["text"])

    def test_outside_file_is_never_deleted(self):
        old, source, managed = self.document("obsolete")
        self.library.trash(old, "Removed")
        with self.library.connect() as db:
            db.execute("UPDATE documents SET file_path=? WHERE id=?", (str(source), old))
        with self.assertRaises(ValueError):
            self.library.empty_trash(True)
        self.assertTrue(source.exists())
        self.assertTrue(managed.exists())
        with self.library.connect() as db:
            db.execute("UPDATE documents SET file_path='papers' WHERE id=?", (old,))
        with self.assertRaises(ValueError):
            self.library.empty_trash(True)
        self.assertTrue(managed.exists())

    def test_version_replacement_preserves_old_evidence_and_follows_replacement_chain(self):
        first, _, _ = self.document("first")
        second, _, _ = self.document("second")
        third, _, _ = self.document("third")
        self.library.save_analysis(first, analysis(self.library, first, "First version only", "Agent"), 1)
        before = self.library.read(first)
        with self.assertRaisesRegex(ValueError, "revision_conflict"):
            self.library.replace_document(first, second, 1)
        self.library.replace_document(first, second, 2)
        self.assertEqual(self.library.read(first), before)
        self.assertEqual(self.library.get(first)["analyses"][0]["content"]["summary"], "First version only")
        self.assertEqual(self.library.get(second)["analyses"], [])
        self.library.replace_document(second, third, 1)
        self.assertEqual(self.library.get(first)["canonical_id"], third)
        self.library.trash(third, "Removed")
        self.library.delete_documents([third], True)
        self.assertIsNone(self.library.get(first)["canonical_id"])

    def test_metadata_edit_preserves_history_and_rejects_organization_identity_and_stale_edits(self):
        identifier, _, _ = self.document("study")
        original = self.library.get(identifier)["metadata"]
        changed = original | {"title_en": "Corrected translated title", "source_urls": ["https://example.org/study"]}
        self.library.update(identifier, {"metadata": changed}, 1)
        self.assertEqual(self.library.get(identifier)["metadata"], changed)
        self.assertEqual(self.library.history(identifier)[0]["detail"]["before"]["metadata"], original)
        for metadata in ([], changed | {"id": "other"}, changed | {"nested": {"tags": ["Group"]}}):
            with self.assertRaises(ValueError):
                self.library.update(identifier, {"metadata": metadata}, 2)
        with self.assertRaisesRegex(ValueError, "revision_conflict"):
            self.library.update(identifier, {"metadata": original}, 1)
        self.assertEqual(self.library.get(identifier)["revision"], 2)
