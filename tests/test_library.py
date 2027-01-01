"""Behavior checks for source preservation and agent-facing library operations."""
from pathlib import Path
import tempfile
import unittest

from papermaster.library import Library
from tests.records import add_paper


class LibraryBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.library = Library(self.workspace / "managed")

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

    def test_unsupported_schema_is_rejected_without_conversion(self):
        with self.library.connect() as db:
            db.execute("UPDATE settings SET value='4' WHERE key='schema_version'")
        for read_only in (True, False):
            with self.assertRaisesRegex(ValueError, "schema 6"):
                Library(self.library.root, read_only=read_only)
        with self.library.connect() as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='schema_version'").fetchone()[0], "4")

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

    def test_renamed_preprint_reuses_retained_publication(self):
        import pymupdf

        def manuscript(name, heading, metadata):
            path = self.workspace / name
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((40, 60), heading)
                pdf.save(path)
            return self.library.import_pdf(path, metadata)

        old = manuscript("old.pdf", "First study", {"title": "First study", "version_type": "preprint",
                         "doi": "10.48550/arXiv.2312.12345"})
        final = manuscript("final.pdf", "Published study", {"title": "Published study", "version_type": "published",
                           "doi": "10.1111/final", "source_urls": ["https://arxiv.org/abs/2312.12345v2"]})
        self.assertTrue(final["created"])
        self.assertEqual(self.library.duplicates()[0]["match"], "arxiv")
        self.library.replace_document(old["id"], final["id"], 1)
        renamed = manuscript("new.pdf", "New study\narXiv:2312.12345v3 [cs.RO] 10 Jan 2024", {})
        self.assertEqual(renamed["id"], final["id"])
        self.assertFalse(renamed["created"])
        extra = manuscript("extended.pdf", "New study", {"title": "New study", "doi": "10.1111/extended",
                           "version_type": "published", "source_urls": ["https://arxiv.org/abs/2312.12345"]})
        self.assertTrue(extra["created"])

    def test_previous_identifier_links_to_the_active_copy_only_after_replacement(self):
        source = self.create_pdf()
        self.library.add({"id": "old", "title": "Old title", "doi": "10.48550/arxiv.2312.12345"})
        final = self.library.import_pdf(source, {"title": "Published title", "version_type": "published"})
        self.library.replace_document("old", final["id"], 1)
        import pymupdf
        path = self.workspace / "renamed.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((30, 60), "Updated title")
            pdf.save(path)
        result = self.library.import_pdf(path, {"title": "Updated title", "source_urls": [
            "https://arxiv.org/pdf/2312.12345v3.pdf"]})
        self.assertEqual(result["id"], final["id"])
        self.assertEqual(self.library.stats()["active_documents"], 1)
        self.assertEqual(len(list((self.library.root / "papers").glob("*.pdf"))), 1)

    def test_revised_abstract_requires_matching_authors_and_consistent_identifiers(self):
        import pymupdf
        abstract = " ".join(f"Feedback control experiment number {number} used fixed sampling." for number in range(12))
        first = self.library.import_pdf(self.create_pdf(), {"title": "Published title",
            "authors": ["Anne Lin", "Tao Lee"], "abstract": abstract, "version_type": "published",
            "doi": "10.1234/publication", "source_urls": ["https://arxiv.org/abs/2301.10000"]})
        second = self.workspace / "other.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((30, 60), "Another study")
            pdf.save(second)
        metadata = {"title": "Original title", "authors": ["Lee, Tao", "Lin, Anne"], "abstract": abstract}
        self.assertEqual(self.library.import_pdf(second, metadata)["id"], first["id"])
        metadata["abstract"] = abstract.replace("fixed", "constant", 2)
        self.assertEqual(self.library.import_pdf(second, metadata)["id"], first["id"])
        self.assertTrue(self.library.import_pdf(second, metadata | {"doi": "10.48550/arxiv.2301.20000"})["created"])
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((30, 60), "Unrelated research")
            pdf.save(second)
        metadata["authors"] = ["Anne Lin", "Yun Wang"]
        self.assertTrue(self.library.import_pdf(second, metadata)["created"])

    def test_digital_object_identifier_does_not_block_an_upgrade(self):
        import pymupdf
        old = self.library.import_pdf(self.create_pdf(), {"title": "Working title", "version_type": "accepted",
            "doi": "10.1234/accepted", "source_urls": ["https://doi.org/10.1234/unrelated"]})
        path = self.workspace / "published.pdf"
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((30, 60), "Renamed publication")
            pdf.save(path)
        final = self.library.import_pdf(path, {"title": "Renamed publication", "version_type": "published",
            "doi": "https://doi.org/10.1234/ACCEPTED"})
        self.assertTrue(final["created"])
        self.library.replace_document(old["id"], final["id"], 1)
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((30, 60), "Different heading\nDOI: 10.1234/accepted")
            pdf.save(path)
        self.assertEqual(self.library.import_pdf(path)["id"], final["id"])
        address = "https://example.org/en/article/doi/10.1234/ACCEPTED?lang=en"
        linked = self.library.import_pdf(path, {"title": "Translated heading", "doi": "", "source_urls": [address]})
        self.assertEqual(linked["id"], final["id"])
        self.assertTrue(self.library.import_pdf(path, {"doi": "10.1234/unrelated"})["created"])

    def test_stale_editor_cannot_replace_newer_metadata(self):
        self.library.add({"id": "paper", "title": "Original title"})
        first_editor = self.library.get("paper")
        second_editor = self.library.get("paper")
        self.library.update("paper", {"title": "Corrected title"}, first_editor["revision"])
        with self.assertRaisesRegex(ValueError, "revision_conflict"):
            self.library.update("paper", {"title": "Stale title"}, second_editor["revision"])
        self.assertEqual(self.library.get("paper")["title"], "Corrected title")

    def test_related_preprint_identifier_is_not_publisher_identifier(self):
        self.library.add({"id": "paper", "title": "Published study", "doi": "10.48550/arXiv.1234.56789",
                          "venue": "Research Conference", "doi_source": {"relation": "related_version"}})
        record = self.library.get("paper")
        self.assertEqual(record["doi"], "")
        self.assertEqual(record["metadata"]["doi"], "10.48550/arXiv.1234.56789")
        self.assertEqual(self.library.search("1234.56789", scope="metadata")["results"][0]["id"], "paper")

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

    def test_import_indexes_source_abstract_without_rereading_the_file(self):
        from unittest.mock import patch
        import pymupdf
        from papermaster.library import open_pdf

        source = self.workspace / "study.pdf"
        body = "本文根据机械臂末端轨迹\n分析不同负载条件下的运动误差，并对两种算法进行比较。"
        with pymupdf.open() as doc:
            doc.new_page()
            page = doc.new_page()
            page.insert_text((50, 60), "摘要：" + body + "\n关键词：控制", fontname="china-s")
            doc.save(source)
        with patch("papermaster.library.open_pdf", wraps=open_pdf) as read:
            key = self.library.import_pdf(source)["id"]
            self.assertEqual(read.call_count, 1)
            record = self.library.get(key, include_source_abstract=True)
            self.assertEqual(read.call_count, 1)
        self.assertEqual(record["abstract"], body.replace("\n", ""))
        self.assertEqual(record["source_abstract"]["text"], record["abstract"])
        span = record["metadata"]["abstract_source"]
        self.assertEqual(span["page"], 2)
        self.assertEqual(span["text_source"], "file_order")
        raw = self.library.read(key, first=2)["pages"][0]["text"]
        self.assertEqual(raw[span["start"]:span["end"]], body)
        self.assertEqual(self.library.search("轨迹分析", field="abstract", phrase=True)["total"], 1)
        self.library.update(key, {"abstract": "Edited catalog text."}, 1)
        self.assertFalse(self.library.import_pdf(source)["created"])
        self.assertEqual(self.library.get(key)["abstract"], "Edited catalog text.")

    def test_import_preserves_supplied_abstract(self):
        import pymupdf

        source = self.workspace / "summary.pdf"
        body = "A controlled experiment compares three alternative methods."
        with pymupdf.open() as doc:
            doc.new_page().insert_text((50, 60), "Abstract\n" + body + "\nKeywords: control")
            doc.save(source)
        key = self.library.import_pdf(source, {"abstract": "Supplied text."})["id"]
        record = self.library.get(key, include_source_abstract=True)
        self.assertEqual(record["abstract"], "Supplied text.")
        self.assertNotIn("abstract_source", record["metadata"])
        self.assertEqual(record["source_abstract"]["text"], body)

    def test_search_without_searchable_tokens_returns_empty_result(self):
        self.library.add({"id": "paper", "title": "Study"}, ["Evidence"])
        result = self.library.search("???", scope="all")
        self.assertEqual(result, {"query": "???", "scope": "all", "total": 0, "results": [], "next_offset": None})

    def test_catalog_indexes_only_authoritative_fields(self):
        self.library.add({"id": "translated", "title": "Original title",
                          "title_en": "Translated title marker",
                          "abstract_translations": [{"language": "en", "text": "Translation marker phrase"}],
                          "summary": "Summary marker phrase"})
        for query in ("Translated title marker", "Translation marker phrase", "Summary marker phrase"):
            self.assertEqual(self.library.search(query, scope="metadata")["total"], 0)

    def test_search_returns_matching_metadata_snippets(self):
        add_paper(self.library, {"id": "paper", "title": "Study", "abstract": "Unique bibliographic abstract phrase"}, ["Evidence"])
        metadata_hit = self.library.search("Unique bibliographic abstract phrase", scope="metadata")["results"][0]
        self.assertIn("Unique bibliographic abstract phrase", metadata_hit["snippet"])

    def test_reindex_rebuilds_bibliographic_and_page_indexes(self):
        add_paper(self.library, {"id": "paper", "title": "Indexed title"}, ["Indexed page evidence"])
        with self.library.connect() as db:
            for table in ("metadata_fts", "page_fts"):
                db.execute(f"DELETE FROM {table}")
        self.assertEqual(self.library.search("Indexed", scope="metadata")["results"], [])
        result = self.library.reindex()
        self.assertEqual((result["documents"], result["pages"]), (1, 1))
        self.assertEqual(self.library.search("Indexed", scope="metadata")["results"][0]["id"], "paper")
        self.assertEqual(self.library.search("evidence", scope="fulltext")["results"][0]["id"], "paper")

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
