"""Behavior checks for replacing document identities and their internal references."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from papermaster.library import Library
from papermaster.numbering import renumber


class NumberingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.library = Library(self.workspace / "managed")

    def add_legacy_document(self, identifier, title, year):
        original = self.workspace / "sources" / f"{identifier}.pdf"
        managed = self.library.root / "papers" / f"{identifier}.pdf"
        original.parent.mkdir(exist_ok=True)
        managed.parent.mkdir(exist_ok=True)
        content = b"Source PDF retained during identity migration"
        original.write_bytes(content)
        managed.write_bytes(content)
        source_path = f"literature/papers/{identifier}.pdf"
        analysis = {
            "id": identifier,
            "summary": "An energy tank interpretation",
            "generator": {"recovered_from": f".build/raw/{identifier}.json"},
            "details": [{"detail_id": f"{identifier}-D01", "claim": "An evidence-backed statement",
                         "evidence": [{"page": 1, "quote": identifier, "source_segment": "P1S1",
                                       "evidence_id": f"{identifier}:page:1"}]}],
        }
        record = {
            "id": identifier, "title": title, "year": year,
            "file_path": str(managed.relative_to(self.library.root)), "source_path": str(original),
            "source_paths": [source_path], "file_state": {source_path: {"size": len(content)}},
            "import_provenance": {"record_path": str(self.workspace / "sources" / f"{identifier}.json")},
        }
        self.library.add(record, [f"The source contains {identifier} and energy tank evidence."], analysis)
        return self.library.get(identifier)

    def test_renumber_migrates_versions_history_knowledge_and_indexes(self):
        second = self.add_legacy_document("OLD-A", "Later research", 2001)
        retired = self.add_legacy_document("OLD-TRASH", "Early draft", 1990)
        first = self.add_legacy_document("OLD-Z", "Earlier research", 2000)
        with self.library.connect() as db:
            metadata = json.loads(db.execute("SELECT metadata FROM documents WHERE id='OLD-Z'").fetchone()[0])
            metadata["field_audit"] = {"related_versions": [{"id": "OLD-A"}]}
            db.execute("UPDATE documents SET metadata=? WHERE id='OLD-Z'", (json.dumps(metadata),))
        updated_analysis = dict(first["analysis"], author="Research agent", content="Updated interpretation")
        self.library.save_analysis("OLD-Z", updated_analysis, first["revision"])
        self.library.trash("OLD-TRASH", "Publisher version retained", "OLD-Z")

        result = renumber(self.library)

        self.assertEqual(result["renumbered"], 3)
        self.assertEqual([item["id"] for item in self.library.list()["results"]], ["0001", "0002"])
        self.assertEqual(self.library.get("0003")["canonical_id"], "0001")
        current = self.library.get("0001")
        self.assertEqual(current["title"], first["title"])
        self.assertEqual(current["metadata"]["id"], "0001")
        self.assertEqual(current["metadata"]["field_audit"]["related_versions"][0]["id"], "0002")
        self.assertEqual(current["analysis"]["id"], "0001")
        detail = current["analysis"]["details"][0]
        self.assertEqual(detail["detail_id"], "0001-D01")
        self.assertEqual(detail["evidence"][0]["evidence_id"], "0001:page:1")
        self.assertEqual(detail["evidence"][0]["quote"], "OLD-Z")
        self.assertEqual(self.library.read("0001", 1)["pages"][0]["text"],
                         "The source contains OLD-Z and energy tank evidence.")
        self.assertEqual(current["source_path"], first["source_path"])
        self.assertEqual(current["metadata"]["source_paths"], first["metadata"]["source_paths"])
        self.assertEqual(current["metadata"]["file_state"], first["metadata"]["file_state"])
        self.assertEqual(current["analysis"]["generator"], first["analysis"]["generator"])
        previous = next(change for change in self.library.history("0001") if change["action"] == "analysis")
        self.assertEqual(previous["detail"]["previous_analysis"]["id"], "0001")
        removed = next(change for change in self.library.history("0003") if change["action"] == "trash")
        self.assertEqual(removed["detail"]["retained_document"], "0001")
        for identifier, original in (("0001", first), ("0002", second), ("0003", retired)):
            document = self.library.get(identifier)
            self.assertEqual(Path(document["file_path"]).name, identifier + ".pdf")
            self.assertEqual(Path(document["file_path"]).stat().st_size, Path(original["source_path"]).stat().st_size)
        self.assertIn("@article{0001,", self.library.export_bibtex(["0001"]))
        for scope in ("metadata", "fulltext", "analysis"):
            query = "0001" if scope == "metadata" else "energy tank"
            self.assertTrue(self.library.search(query, scope=scope)["results"])
        with self.library.connect() as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            for table in ("pages", "metadata_fts", "page_fts", "analysis_fts", "changes"):
                unresolved = db.execute(f"SELECT count(*) FROM {table} WHERE document_id NOT IN (SELECT id FROM documents)").fetchone()[0]
                self.assertEqual(unresolved, 0, table)
        with self.assertRaises(ValueError):
            self.library.get("OLD-Z")

    def test_database_failure_restores_original_names_and_references(self):
        original = self.add_legacy_document("OLD", "Research", 2000)
        with patch.object(self.library, "_index", side_effect=ValueError("Forced index failure")):
            with self.assertRaisesRegex(ValueError, "Forced index failure"):
                renumber(self.library)
        self.assertEqual(self.library.get("OLD")["analysis"], original["analysis"])
        self.assertTrue(Path(original["file_path"]).is_file())
        self.assertFalse((self.library.root / "papers/0001.pdf").exists())
        self.assertEqual([change["action"] for change in self.library.history("OLD")], ["import"])
        with self.library.connect() as db:
            self.assertIsNone(db.execute("SELECT value FROM settings WHERE key='document_counter'").fetchone())

    def test_destination_collision_stops_before_changing_the_library(self):
        original = self.add_legacy_document("OLD", "Research", 2000)
        destination = self.library.root / "papers/0001.pdf"
        destination.write_bytes(b"Existing managed file must remain")
        size = destination.stat().st_size
        with self.assertRaisesRegex(ValueError, "already exists"):
            renumber(self.library)
        self.assertTrue(Path(original["file_path"]).is_file())
        self.assertEqual(destination.stat().st_size, size)
        self.assertEqual(self.library.get("OLD")["revision"], original["revision"])

    def test_repeated_renumbering_does_not_change_identity_or_reuse_numbers(self):
        self.add_legacy_document("OLD", "Research", 2000)
        renumber(self.library)
        first = self.library.get("0001")
        result = renumber(self.library)
        self.assertEqual(result["renumbered"], 0)
        self.assertEqual(self.library.get("0001")["revision"], first["revision"])
        self.library.trash("0001", "Unwanted document")
        self.assertEqual(self.library.reserve_identifier(), "0002")

    def test_numeric_library_without_counter_resumes_after_highest_identifier(self):
        self.library.add({"id": "0001", "title": "First record"})
        self.library.add({"id": "0010", "title": "Later record"})
        self.assertEqual(renumber(self.library)["renumbered"], 0)
        self.assertEqual(self.library.reserve_identifier(), "0011")


if __name__ == "__main__":
    unittest.main()
