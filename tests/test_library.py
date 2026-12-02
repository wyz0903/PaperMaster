"""Behavior checks for source preservation and agent-facing library operations."""
from pathlib import Path
import json
import tempfile
import unittest

from papermaster.library import Library
from papermaster.migration import import_existing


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

    def test_organization_removal_preserves_records_and_removes_category_indexing(self):
        self.library.add({"id": "paper", "title": "Research study", "tags": ["obsoletecategorytoken"]}, ["Original evidence"])
        with self.library.connect() as db:
            db.execute("ALTER TABLE documents ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")
            db.execute("CREATE TABLE collections(name TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE membership(collection TEXT,document_id TEXT)")
            db.execute("INSERT INTO collections VALUES ('Historical project')")
            db.execute("INSERT INTO membership VALUES ('Historical project','paper')")
            db.execute("INSERT INTO metadata_fts VALUES ('paper','obsoletecategorytoken')")
        migrated = Library(self.library.root)
        self.assertEqual(migrated.stats()["active_documents"], 1)
        self.assertEqual(migrated.read("paper", 1)["pages"][0]["text"], "Original evidence")
        self.assertEqual(migrated.search("obsoletecategorytoken")["results"], [])
        with migrated.connect() as db:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            columns = {row["name"] for row in db.execute("PRAGMA table_info(documents)")}
        self.assertFalse({"collections", "membership"} & tables)
        self.assertNotIn("tags", columns)

    def test_organization_purge_removes_source_and_history_values_without_changing_scientific_content(self):
        analysis = {"author": "Researcher", "content": "Reported classification accuracy is 90 percent."}
        self.library.add({"id": "paper", "title": "Classification methods"}, ["Original evidence"], analysis)
        metadata = {"id": "paper", "title": "Classification methods", "categories": ["Obsolete subject"],
                    "tags": ["Obsolete label"], "classification_source": {"basis": "Obsolete classification rationale"},
                    "field_audit": {"collection_notes": "Obsolete collection audit", "title": "Verified"},
                    "import_provenance": {"record_path": "original/record.json", "snapshot": {"tags": ["Old tag"]}}}
        with self.library.connect() as db:
            db.execute("UPDATE documents SET metadata=? WHERE id='paper'", (json.dumps(metadata),))
            self.library._change(db, "paper", "update", {
                "before": {"tags": ["Historical tag"], "title": "Old title"},
                "after": {"categories": ["Historical subject"], "title": "Classification methods"},
                "previous_analysis": analysis})
            self.library._change(db, "paper", "remove_organization_metadata", {"removed_fields": {"tags": ["Removed tag"]}})
            db.execute("DELETE FROM settings WHERE key='organization_data_purged'")
        migrated = Library(self.library.root)
        record = migrated.get("paper")
        self.assertEqual(record["metadata"], {"id": "paper", "title": "Classification methods",
            "field_audit": {"title": "Verified"},
            "import_provenance": {"record_path": "original/record.json", "snapshot": {}}})
        self.assertEqual(record["analysis"], analysis)
        self.assertEqual(migrated.read("paper", 1)["pages"][0]["text"], "Original evidence")
        history = migrated.history("paper")
        self.assertNotIn("remove_organization_metadata", [item["action"] for item in history])
        edit = next(item for item in history if item["action"] == "update")
        self.assertEqual(edit["detail"], {"before": {"title": "Old title"},
            "after": {"title": "Classification methods"}, "previous_analysis": analysis})
        self.assertEqual(Library(self.library.root).get("paper")["revision"], record["revision"])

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

    def test_import_identifier_cannot_escape_managed_paper_directory(self):
        source = self.create_pdf()
        with self.assertRaises(ValueError):
            self.library.import_pdf(source, {"id": "../../escaped", "title": "Unsafe identifier"})
        self.assertFalse((self.workspace / "escaped.pdf").exists())
        self.assertEqual(self.library.stats()["active_documents"], 0)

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

    def test_migration_retains_corrections_recognition_and_analysis_provenance(self):
        source = self.workspace / "project" / "literature"
        for directory in ("records", "papers", "text/OLD", "analysis"):
            (source / directory).mkdir(parents=True)
        original = source / "papers" / "OLD.pdf"
        original.write_bytes(b"Original document retained during migration")
        original_size = original.stat().st_size
        correction = {"page": 1, "original": "frequency times 2", "replacement": "frequency times square root of 2",
                      "verification": {"kind": "visual_pdf_page", "locator": "Physical page 1"}}
        recognition = {"engine": "Windows.Media.Ocr", "status": "machine_ocr_unverified",
                       "pages": {"2": "Text recovered from a scanned page"}}
        analysis = {"summary": "Historical analysis", "coverage": {"pages_supplied": [1, 2]},
                    "sections": [{"heading": "Method", "evidence": [{"page": 1, "quote": correction["replacement"]}]}]}
        files = {
            "records/OLD.json": {"id": "OLD", "title": "Imported study", "authors": ["Researcher"],
                                 "source_paths": ["literature/papers/OLD.pdf"], "categories": ["Control"]},
            "text/OLD/pages.json": {"extractor": "poppler-layout", "pages": ["frequency times 2", ""]},
            "text/OLD/corrections.json": {"patches": [correction]},
            "text/OLD/ocr.json": recognition,
            "analysis/OLD.json": analysis,
        }
        for name, content in files.items():
            (source / name).write_text(json.dumps(content), encoding="utf-8")
        report = import_existing(self.library, source)
        self.assertEqual((report["imported"], report["errors"]), (1, []))
        pages = self.library.read("0001", 1, 2)["pages"]
        self.assertEqual(pages[0]["text"], correction["replacement"])
        self.assertEqual(pages[1]["text"], recognition["pages"]["2"])
        imported = self.library.get("0001")
        self.assertEqual(imported["analysis"], analysis)
        provenance = imported["metadata"]["import_provenance"]
        self.assertNotIn("categories", imported["metadata"])
        self.assertEqual(provenance["text_corrections"]["patches"], [correction])
        self.assertEqual(provenance["optical_character_recognition"]["status"], "machine_ocr_unverified")
        self.assertEqual(original.stat().st_size, original_size)
        repeated = import_existing(self.library, source)
        self.assertEqual((repeated["imported"], repeated["skipped"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
