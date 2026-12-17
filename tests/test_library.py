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

    def test_verify_sources_requires_matching_pages_and_preserves_revisions(self):
        import pymupdf
        source = self.workspace / "original.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), "Original evidence")
            document.save(source)
        identifier = self.library.import_pdf(source)["id"]
        self.library.save_analysis(identifier, {"author": "Alice", "summary": "Study"}, 1)
        record = self.library.get(identifier)
        with self.library.connect() as db:
            db.execute("UPDATE documents SET file_sha256=''")
            db.execute("UPDATE analyses SET source_fingerprint=''")
        managed = Path(record["file_path"])
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), "Different evidence")
            document.save(managed)
        self.assertEqual(self.library.verify_sources()["errors"][0]["id"], identifier)
        self.assertEqual(self.library.get(identifier)["analyses"][0]["source_fingerprint"], "")
        managed.write_bytes(source.read_bytes())
        self.assertEqual(self.library.verify_sources(), {"verified": 1, "analyses": 1, "errors": []})
        self.assertEqual(self.library.get(identifier), record)
        self.assertEqual(self.library.verify_sources()["verified"], 0)

    def test_evidence_uses_the_current_document_and_physical_pages(self):
        self.library.add({"id": "0001", "title": "Study"}, ["Evidence"])
        for reference in ({"page": 2}, {"page": 1, "evidence_id": "0002:page:1"}):
            content = {"author": "Alice", "summary": "Analysis", "details": [{"evidence": [reference]}]}
            with self.assertRaises(ValueError):
                self.library.save_analysis("0001", content, 1)
        self.assertEqual(self.library.get("0001")["revision"], 1)

    def test_search_builds_excerpts_only_for_returned_rows(self):
        from unittest.mock import patch
        from papermaster.library import matching_snippet
        for number in range(12):
            self.library.add({"title": f"Study {number}"}, ["Study on page one"])
        full = self.library.search("Study")
        with patch("papermaster.library.matching_snippet", wraps=matching_snippet) as snippet:
            page = self.library.search("Study", limit=3, offset=7)
        self.assertEqual(page["results"], full["results"][7:10])
        self.assertEqual(page["next_offset"], 10)
        self.assertEqual(snippet.call_count, 3)

    def test_current_library_can_open_during_a_write(self):
        with self.library.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            reader = Library(self.library.root)
            self.assertEqual(reader.stats()["active_documents"], 0)

    def test_concurrent_imports_keep_one_managed_copy(self):
        from concurrent.futures import ThreadPoolExecutor
        import pymupdf
        source = self.workspace / "paper.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), "Concurrent import")
            document.save(source)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(self.library.import_pdf, [source, source]))
        self.assertEqual(sum(item["created"] for item in results), 1)
        self.assertEqual(results[0]["id"], results[1]["id"])
        self.assertEqual(len(list((self.library.root / "papers").iterdir())), 1)

    def test_stale_editor_cannot_replace_newer_metadata(self):
        self.library.add({"id": "paper", "title": "Original title"})
        first_editor = self.library.get("paper")
        second_editor = self.library.get("paper")
        self.library.update("paper", {"title": "Corrected title"}, first_editor["revision"])
        with self.assertRaisesRegex(ValueError, "revision_conflict"):
            self.library.update("paper", {"title": "Stale title"}, second_editor["revision"])
        self.assertEqual(self.library.get("paper")["title"], "Corrected title")

    def test_replacing_analysis_preserves_historical_evidence(self):
        self.library.add({"id": "paper", "title": "Study"}, ["Source"])
        original = {"author": "Research agent", "summary": "Original interpretation", "sections": [{"evidence": [{"page": 1, "quote": "Source"}]}]}
        self.library.save_analysis("paper", original, 1)
        self.library.save_analysis("paper", {"author": "Research agent", "summary": "New interpretation"}, 2)
        self.assertEqual(self.library.history("paper")[0]["detail"]["previous_analysis"], original)

    def test_multiple_authors_coexist_and_same_author_updates(self):
        self.library.add({"id": "paper", "title": "Study"}, ["Source"])
        alice = {"author": "Alice", "summary": "Alice view", "sections": [{"heading": "Method", "text": "Alice marker"}]}
        bob = {"author": "Bob", "summary": "Bob view", "sections": [{"heading": "Method", "text": "Bob marker"}]}
        self.library.save_analysis("paper", alice, 1)
        self.library.save_analysis("paper", bob, 2)
        self.library.save_analysis("paper", {"author": "Alice", "summary": "Alice revised"}, 3)
        record = self.library.get("paper")
        self.assertEqual(record["analysis_count"], 2)
        analyses = {item["author"]: item["content"] for item in record["analyses"]}
        self.assertEqual(analyses["Alice"]["summary"], "Alice revised")
        self.assertEqual(analyses["Bob"]["summary"], "Bob view")
        self.assertEqual(self.library.history("paper")[0]["detail"]["previous_analysis"], alice)
        self.assertEqual(self.library.search("Alice marker", scope="analysis")["results"], [])
        self.assertEqual(self.library.search("Bob marker", scope="analysis")["results"][0]["id"], "paper")
        self.assertEqual(self.library.search("Alice revised", scope="analysis")["results"][0]["analysis_author"], "Alice")
        self.assertEqual((self.library.stats()["analyzed_documents"], self.library.stats()["analyses"]), (1, 2))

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
        self.assertEqual(result, {"query": "???", "scope": "all", "expanded_terms": [], "total": 0, "results": [], "next_offset": None})

    def test_analysis_search_indexes_content_without_json_keys(self):
        self.library.add({"id": "paper", "title": "Study"}, ["Evidence"])
        self.library.save_analysis("paper", {
            "author": "Research agent",
            "summary": "Energy tank interpretation",
            "sections": [{"heading": "Method", "text": "Passivity margin", "evidence": [{"page": 1, "quote": "Energy tank"}]}],
            "details": [{"title": "Mechanism", "claim": "Independent time steps", "conditions": "Forward diffusion"}],
        }, 1)
        self.assertEqual(self.library.search("passivity", scope="analysis")["results"][0]["id"], "paper")
        self.assertEqual(self.library.search("independent time steps", scope="analysis")["results"][0]["id"], "paper")
        for structural in ("sections", "details", "schema_version", "pdf_sha256"):
            self.assertEqual(self.library.search(structural, scope="analysis")["results"], [])

    def test_analysis_requires_summary_and_list_fields(self):
        self.library.add({"id": "paper", "title": "Study"})
        with self.assertRaisesRegex(ValueError, "summary"):
            self.library.save_analysis("paper", {"author": "Research agent", "content": "Free text"}, 1)
        with self.assertRaisesRegex(ValueError, "sections"):
            self.library.save_analysis("paper", {"author": "Research agent", "summary": "Interpretation", "sections": "Method"}, 1)
        self.library.save_analysis("paper", {"author": "Research agent", "summary": "Interpretation"}, 1)

    def test_empty_analysis_has_no_search_entry(self):
        self.library.add({"id": "empty", "title": "Empty analysis"})
        self.assertEqual(self.library.search("summary", scope="analysis")["results"], [])
        with self.library.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM analysis_fts WHERE document_id='empty'").fetchone()[0], 0)

    def test_metadata_search_covers_translations_and_summary_without_analysis(self):
        self.library.add({"id": "translated", "title": "Original title",
                          "title_en": "Translated title marker",
                          "abstract_translations": [{"language": "en", "text": "Translation marker phrase"}],
                          "summary": "Summary marker phrase"})
        for query in ("Translated title marker", "Translation marker phrase", "Summary marker phrase"):
            self.assertEqual(self.library.search(query, scope="metadata")["results"][0]["id"], "translated")

    def test_search_returns_matching_metadata_and_analysis_snippets(self):
        self.library.add({"id": "paper", "title": "Study", "abstract": "Unique bibliographic abstract phrase"})
        self.library.save_analysis("paper", {"author": "Research agent", "summary": "Unique analysis interpretation phrase"}, 1)
        metadata_hit = self.library.search("Unique bibliographic abstract phrase", scope="metadata")["results"][0]
        self.assertIn("Unique bibliographic abstract phrase", metadata_hit["snippet"])
        analysis_hit = self.library.search("Unique analysis interpretation phrase", scope="analysis")["results"][0]
        self.assertIn("Unique analysis interpretation phrase", analysis_hit["snippet"])

    def test_reindex_rebuilds_bibliographic_page_and_analysis_indexes(self):
        self.library.add({"id": "paper", "title": "Indexed title"}, ["Indexed page evidence"])
        self.library.save_analysis("paper", {"author": "Research agent", "summary": "Analysis marker"}, 1)
        with self.library.connect() as db:
            for table in ("metadata_fts", "page_fts", "analysis_fts"):
                db.execute(f"DELETE FROM {table}")
        self.assertEqual(self.library.search("Indexed", scope="metadata")["results"], [])
        self.assertEqual(self.library.search("marker", scope="analysis")["results"], [])
        result = self.library.reindex()
        self.assertEqual((result["documents"], result["pages"]), (1, 1))
        self.assertEqual(self.library.search("Indexed", scope="metadata")["results"][0]["id"], "paper")
        self.assertEqual(self.library.search("evidence", scope="fulltext")["results"][0]["id"], "paper")
        self.assertEqual(self.library.search("marker", scope="analysis")["results"][0]["id"], "paper")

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

    def test_batch_trash_and_restore_report_results(self):
        self.library.add({"id": "first", "title": "First study"})
        self.library.add({"id": "second", "title": "Second study"})
        result = self.library.trash_many(["first", "second"], "Batch cleanup")
        self.assertEqual(result["trashed"], 2)
        self.assertEqual(self.library.stats()["active_documents"], 0)
        result = self.library.restore_many(["first", "second"])
        self.assertEqual(result["restored"], 2)
        self.assertEqual(self.library.stats()["active_documents"], 2)
        result = self.library.trash_many(["first", "missing"], "Batch cleanup")
        self.assertEqual(result["trashed"], 1)
        self.assertEqual(result["errors"][0]["id"], "missing")
        with self.assertRaisesRegex(ValueError, "one identifier"):
            self.library.trash_many(["first", "second"], "Batch cleanup", "first")
        result = self.library.restore_many(["first"])
        self.assertEqual(result["id"], "first")


if __name__ == "__main__":
    unittest.main()
