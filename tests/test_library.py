"""Behavior checks for source preservation and agent-facing library operations."""
from pathlib import Path
import json
import tempfile
import unittest

from papermaster.library import Library


class LibraryBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.library = Library(self.workspace / "managed")

    def test_stale_editor_cannot_replace_newer_metadata(self):
        self.library.add({"id": "paper", "title": "Original title"})
        first_editor = self.library.get("paper")
        second_editor = self.library.get("paper")
        self.library.update("paper", {"title": "Corrected title"}, first_editor["revision"])
        with self.assertRaisesRegex(ValueError, "revision_conflict"):
            self.library.update("paper", {"title": "Stale title"}, second_editor["revision"])
        self.assertEqual(self.library.get("paper")["title"], "Corrected title")

    def test_replacing_analysis_preserves_historical_evidence(self):
        original = {"summary": "Original interpretation", "sections": [{"evidence": [{"page": 1, "quote": "Source"}]}]}
        self.library.add({"id": "paper", "title": "Study"}, ["Source"], original)
        self.library.save_analysis("paper", {"author": "Research agent", "content": "New interpretation"}, 1)
        self.assertEqual(self.library.history("paper")[0]["detail"]["previous_analysis"], original)

    def test_related_preprint_identifier_is_not_publisher_identifier(self):
        self.library.add({"id": "paper", "title": "Published study", "doi": "10.48550/arXiv.1234.56789",
                          "venue": "Research Conference", "doi_source": {"relation": "related_version"}})
        record = self.library.get("paper")
        self.assertEqual(record["doi"], "")
        self.assertEqual(record["metadata"]["doi"], "10.48550/arXiv.1234.56789")
        self.assertEqual(self.library.search("1234.56789", scope="metadata")["results"][0]["id"], "paper")

    def test_bilingual_search_returns_original_physical_page(self):
        self.library.add({"id": "vibration", "title": "A control study"},
                         ["Introduction", "无源性分析 uses an energy tank controller."])
        for query in ("无源性", "energy tank"):
            result = self.library.search(query, scope="fulltext")["results"][0]
            self.assertEqual((result["id"], result["page"]), ("vibration", 2))
        page = self.library.read("vibration", 2)["pages"][0]
        self.assertIn("energy tank", page["text"])
        self.assertEqual(page["evidence_id"], "vibration:page:2")

    def test_document_pagination_does_not_hide_less_repeated_sources(self):
        self.library.add({"id": "a", "title": "First study"}, ["controller evidence"] * 40)
        self.library.add({"id": "b", "title": "Second study"}, ["controller evidence"])
        self.library.add({"id": "c", "title": "Third study"}, ["controller evidence"])
        identifiers = []
        offset = 0
        while offset is not None:
            result = self.library.search("controller", scope="all", limit=2, offset=offset)
            identifiers.extend(item["id"] for item in result["results"])
            next_offset = result["next_offset"]
            self.assertTrue(next_offset is None or next_offset > offset)
            offset = next_offset
        self.assertEqual(set(identifiers), {"a", "b", "c"})
        self.assertEqual(len(identifiers), 3)

    def test_imported_terminology_supports_cross_language_queries_and_literal_search(self):
        self.library.add({"id": "paper", "title": "Control study"}, ["The controller preserves passivity."])
        with self.library.connect() as db:
            db.execute("INSERT INTO settings VALUES ('term_groups',?)", (json.dumps([["无源性", "passivity"]]),))
        result = self.library.search("无源性", scope="fulltext")
        self.assertEqual(result["results"][0]["id"], "paper")
        self.assertIn("passivity", result["expanded_terms"])
        self.assertEqual(self.library.search("无源性", scope="fulltext", literal=True)["results"], [])

    def create_pdf(self):
        import pymupdf

        source = self.workspace / "selected.pdf"
        with pymupdf.open() as document:
            page = document.new_page()
            page.insert_text((72, 72), "Original research document")
            document.save(source)
        return source

    def test_import_preserves_source_and_reuses_registered_source(self):
        source = self.create_pdf()
        original_size = source.stat().st_size
        first = self.library.import_pdf(source, {"title": "Selected study"})
        second = self.library.import_pdf(source)
        self.assertEqual(first["id"], second["id"])
        record = self.library.get(first["id"])
        self.assertEqual(source.stat().st_size, original_size)
        self.assertEqual(Path(record["file_path"]).stat().st_size, original_size)
        self.assertNotIn("collections", record)
        self.assertEqual(self.library.stats()["active_documents"], 1)

    def test_search_without_searchable_tokens_returns_empty_result(self):
        self.library.add({"id": "paper", "title": "Study"}, ["Evidence"])
        result = self.library.search("???", scope="all")
        self.assertEqual(result, {"query": "???", "scope": "all", "expanded_terms": [], "results": [], "next_offset": None})

    def test_import_metadata_rejects_managed_identity(self):
        source = self.create_pdf()
        with self.assertRaisesRegex(ValueError, "Unsupported import metadata fields"):
            self.library.import_pdf(source, {"id": "../../escaped", "title": "Unsafe identifier"})
        self.assertEqual(self.library.stats()["active_documents"], 0)
        self.assertFalse((self.library.root / "papers").exists())

    def test_import_rejects_organization_fields_before_writing_or_reusing_source(self):
        source = self.create_pdf()
        for field in ("categories", "tags", "collections", "projects"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Unsupported import metadata fields"):
                self.library.import_pdf(source, {"title": "Study", field: ["Unwanted grouping"]})
        self.assertEqual(self.library.stats()["active_documents"], 0)
        self.assertFalse((self.library.root / "papers").exists())
        imported = self.library.import_pdf(source, {"title": "Study", "source_urls": ["https://example.org/paper"],
                                                    "metadata_evidence": {"title": {"page": 1}}})
        with self.assertRaisesRegex(ValueError, "Unsupported import metadata fields"):
            self.library.import_pdf(source, {"tags": ["Unwanted grouping"]})
        record = self.library.get(imported["id"])
        self.assertEqual(record["metadata"]["source_urls"], ["https://example.org/paper"])
        self.assertEqual(record["revision"], 1)

    def test_cleanup_keeps_old_page_evidence_and_can_be_reversed(self):
        self.library.add({"id": "published", "title": "Published study"}, ["Published content"])
        self.library.add({"id": "preprint", "title": "Earlier study"}, ["Earlier content"])
        before = self.library.read("preprint", 1)["pages"]
        self.library.trash("preprint", "Published version retained", "published")
        self.assertEqual(self.library.stats()["active_documents"], 1)
        self.assertEqual(self.library.read("preprint", 1)["pages"], before)
        self.assertEqual(self.library.get("preprint")["canonical_id"], "published")
        self.library.restore("preprint")
        self.assertEqual(self.library.stats()["active_documents"], 2)
        self.assertEqual(self.library.read("preprint", 1)["pages"], before)
        self.assertEqual([item["action"] for item in self.library.history("preprint")],
                         ["restore", "trash", "import"])


if __name__ == "__main__":
    unittest.main()
