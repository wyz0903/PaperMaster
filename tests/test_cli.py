"""Verify the command-line interface used by research agents."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from papermaster.library import Library


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.root = self.workspace / "library"

    def run_cli(self, *arguments, expected=0, root=None):
        result = subprocess.run(
            [sys.executable, "-m", "papermaster", "--library", str(root or self.root), *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, expected, msg=result.stderr or result.stdout)
        return result

    def test_outline_section_and_view(self):
        source = self.create_pdf("example.pdf", "1 Introduction")
        key = json.loads(self.run_cli("import", str(source)).stdout)["id"]
        heading = json.loads(self.run_cli("outline", key).stdout)["sections"][0]
        directory = json.loads(self.run_cli("outline", key, "--sections-only").stdout)
        self.assertNotIn("abstract", directory)
        self.assertEqual(directory["sections"], [{"section_id": heading["section_id"], "title": "1 Introduction",
                                                   "level": 1, "page": 1, "end_page": 1}])
        self.run_cli("outline", key, "--sections-only", "--page", "1", expected=2)
        section = json.loads(self.run_cli("read", key, "--section", heading["section_id"]).stdout)
        self.assertEqual(section["pages"][0]["text"].strip(), "1 Introduction")
        self.assertNotIn("action", section)
        output = self.workspace / "original.png"
        image = json.loads(self.run_cli("view", key, "--page", "1", "--output", str(output)).stdout)
        self.assertEqual(Path(image["image"]), output)
        self.assertGreater(output.stat().st_size, 0)
        self.run_cli("view", key, "--page", "0", expected=1)
        self.run_cli("read", key, "--first", "1", "--block", f"{key}:page:1:block:0", expected=1)

    def test_retrieve_and_verify_original_page(self):
        source = self.create_pdf("source.pdf", "Experimental torque was 2 Nm.")
        self.run_cli("import", str(source))
        status = json.loads(self.run_cli("library", "index").stdout)
        self.assertEqual(status["indexed"], 1)
        self.assertEqual(json.loads(self.run_cli("library", "index", "--status").stdout), status)
        results = json.loads(self.run_cli("retrieve", "torque", "--paper", "0001", "--require", "2 Nm").stdout)
        excerpt = results["results"][0]["evidence"][0]
        self.assertEqual(status["structured"], 1)
        block = json.loads(self.run_cli("read", "0001", "--block", excerpt["block_id"]).stdout)
        self.assertIn("2 Nm", block["text"])
        page = json.loads(self.run_cli("read", "0001").stdout)["pages"][0]
        self.assertEqual(page["evidence_id"], excerpt["evidence_id"])
        self.assertIn(excerpt["quote"], page["text"])

    def create_pdf(self, name, text):
        import pymupdf

        source = self.workspace / name
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), text)
            document.save(source)
        return source

    def write_json(self, name, value):
        path = self.workspace / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_publication_filters_work_without_search_terms(self):
        library = Library(self.root)
        library.add({"id": "a", "title": "Research", "year": 2022, "authors": ["M. Ho", "John Liu"],
                     "venue": "Sensors 100%"})
        library.add({"id": "b", "title": "Other", "authors": ["M. Ho", "John Liu"], "venue": "Sensors 100%"})
        result = self.run_cli("search", "--author", "liu", "--year-from", "2022", "--year-to", "2022",
                              "--venue", "sensors 100%", "--ids-only")
        self.assertEqual(json.loads(result.stdout)["results"], ["a"])
        for field, value in (("--author", "Ho John"), ("--venue", "100_"), ("--year-to", "2021")):
            self.assertEqual(json.loads(self.run_cli("search", field, value).stdout)["total"], 0)
        self.run_cli("search", "--year-from", "0", expected=1)

    def test_import_validation_and_revisioned_management(self):
        source = self.create_pdf("study.pdf", "Original research evidence")
        for field in ("categories", "tags", "collections", "projects"):
            metadata = self.write_json(f"{field}.json", {field: ["Group"]})
            result = self.run_cli("import", str(source), "--metadata", str(metadata), expected=1)
            self.assertIn("Unsupported import metadata fields", result.stderr)
        self.assertFalse((self.root / "papers").exists())

        metadata = self.write_json("metadata.json", {
            "title": "Research study",
            "source_urls": ["https://example.org/study"],
            "metadata_evidence": {"title": {"page": 1}},
        })
        imported = json.loads(self.run_cli("import", str(source), "--metadata", str(metadata)).stdout)
        identifier = imported["id"]
        record = json.loads(self.run_cli("show", identifier).stdout)
        self.assertEqual(record["revision"], 1)
        self.assertEqual(record["metadata"]["source_urls"], ["https://example.org/study"])

        changes = self.write_json("tags.json", {"tags": ["Group"]})
        result = self.run_cli("update", identifier, "--changes", str(changes), "--revision", "1", expected=1)
        self.assertIn("Provide bibliographic fields", result.stderr)

        updated = record["metadata"] | {"title_en": "Corrected title"}
        changes = self.write_json("update.json", {"metadata": updated})
        result = self.run_cli("update", identifier, "--changes", str(changes), "--revision", "1")
        self.assertEqual(json.loads(result.stdout)["revision"], 2)
        result = self.run_cli("update", identifier, "--changes", str(changes), "--revision", "1", expected=1)
        self.assertIn("revision_conflict", result.stderr)

        self.run_cli("batch", "plan", expected=2)
        self.run_cli("findings", identifier, expected=2)
        self.run_cli("search", "--scope", "analysis", expected=2)
        self.run_cli("show", identifier, "--analyses", expected=2)
        self.assertNotIn("analyses", record)

        replacement_source = self.create_pdf("replacement.pdf", "Replacement evidence")
        replacement_metadata = self.write_json("replacement.json", {"title": "Replacement"})
        replacement = json.loads(self.run_cli(
            "import", str(replacement_source), "--metadata", str(replacement_metadata)).stdout)["id"]
        result = self.run_cli("replace", identifier, replacement, "--revision", "2")
        self.assertEqual(json.loads(result.stdout)["status"], "trashed")

        pages = json.loads(self.run_cli("read", identifier, "--first", "1").stdout)
        self.assertEqual(pages["pages"][0]["evidence_id"], f"{identifier}:page:1")
        self.assertEqual(json.loads(self.run_cli("show", replacement).stdout)["status"], "active")

        result = self.run_cli("library", "purge", identifier, expected=2)
        self.assertIn("confirm", result.stderr.lower())
        self.run_cli("library", "purge", identifier, "--confirm-permanent")
        result = self.run_cli("library", "purge", "--all", "--confirm-permanent")
        self.assertEqual(json.loads(result.stdout)["deleted"], 0)

    def test_agent_corrects_a_reused_import_without_overwriting_newer_edits(self):
        source = self.create_pdf("study.pdf", "Journal of Measurement, VOL. 5, 2024")
        supplied = self.write_json("import.json", {"year": 2021, "venue": "Old Journal"})
        key = json.loads(self.run_cli("import", str(source), "--metadata", str(supplied)).stdout)["id"]
        fields = "title,authors,year,venue,abstract,revision"
        before = json.loads(self.run_cli("show", key, "--fields", fields).stdout)
        edits = {"title": "Study", "authors": ["Jo Lee", "Jill Tan"], "year": 2024,
                 "venue": "Journal of Measurement", "abstract": "Original author abstract."}
        change = self.write_json("edits.json", edits)
        command = ("update", key, "--changes", str(change), "--revision", str(before["revision"]))
        self.run_cli(*command)
        self.assertIn("revision_conflict", self.run_cli(*command, expected=1).stderr)
        duplicate = json.loads(self.run_cli("import", str(source), "--metadata", str(supplied)).stdout)
        self.assertFalse(duplicate["created"])
        self.assertEqual(json.loads(self.run_cli("show", key, "--fields", fields).stdout),
                         edits | {"id": key, "revision": before["revision"] + 1})
        self.assertIn("update", self.run_cli("library", "history", key).stdout)
        self.assertEqual(json.loads(self.run_cli("search", "Measurement", "--field", "venue").stdout)["total"], 1)
        self.assertEqual(json.loads(self.run_cli("search", "Old", "--field", "venue").stdout)["total"], 0)

    def test_partial_batch_continues_after_bad_files(self):
        good = self.create_pdf("valid.pdf", "Valid article")
        broken = self.workspace / "broken.pdf"
        broken.write_bytes(b"%PDF-incomplete")
        empty = self.workspace / "empty.pdf"
        empty.touch()
        mixed = json.loads(self.run_cli("import", str(broken), str(good), str(empty), expected=3).stdout)
        self.assertEqual((mixed["imported"], len(mixed["errors"])), (1, 2))
        failed = json.loads(self.run_cli("import", str(empty), str(broken), expected=1).stdout)
        self.assertEqual(len(failed["errors"]), 2)
        self.assertEqual([path.name for path in (self.root / "papers").iterdir()], ["0001.pdf"])

    def test_import_recognizes_moved_files_and_changed_content(self):
        source = self.create_pdf("article.pdf", "First version")
        first = json.loads(self.run_cli("import", str(source)).stdout)
        other = self.workspace / "other.pdf"
        other.write_bytes(source.read_bytes())
        moved = json.loads(self.run_cli("import", str(other)).stdout)
        self.assertEqual((moved["id"], moved["created"]), (first["id"], False))
        self.create_pdf("article.pdf", "Second version")
        second = json.loads(self.run_cli("import", str(source)).stdout)
        self.assertNotIn("previous_id", second)
        record = json.loads(self.run_cli("show", second["id"]).stdout)
        self.assertNotIn("source_path", record)
        self.assertNotIn("source_path", record["metadata"])
        self.assertNotIn("article.pdf", self.run_cli("library", "history", second["id"]).stdout)
        self.assertNotEqual(second["id"], first["id"])
        self.assertIn("First version", self.run_cli("read", first["id"]).stdout)
        self.assertIn("Second version", self.run_cli("read", second["id"]).stdout)
        self.run_cli("trash", first["id"], "--reason", "Older version")
        self.assertEqual(json.loads(self.run_cli("import", str(other)).stdout)["status"], "trashed")

    def test_selective_retrieval_and_partial_batch(self):
        first = self.create_pdf("first.pdf", "Shared term")
        second = self.create_pdf("second.pdf", "Shared term twice")
        self.run_cli("import", str(first), str(second))
        result = json.loads(self.run_cli("search", "--ids-only", "--recent", "7").stdout)
        self.assertEqual(result, {"total": 2, "results": ["0002", "0001"], "next_offset": None})
        hits = json.loads(self.run_cli("search", "Shared", "--fields", "revision,page", "--limit", "1").stdout)
        self.assertEqual(hits["total"], 2)
        self.assertEqual(hits["next_offset"], 1)
        self.assertEqual(set(hits["results"][0]), {"id", "revision", "page"})
        single = json.loads(self.run_cli("show", "0001", "--fields", "year").stdout)
        self.assertEqual(single, {"id": "0001", "year": None})
        response = self.run_cli("show", "0002", "bad", "0001", "--fields", "revision", expected=3)
        batch = json.loads(response.stdout)
        self.assertEqual(batch["results"], [{"id": key, "revision": 1} for key in ("0002", "0001")])
        self.assertEqual(batch["errors"][0]["id"], "bad")
        self.run_cli("show", "bad", "unknown", expected=1)
        self.run_cli("search", "--ids-only", "--fields", "title", expected=2)
        self.run_cli("search", "Shared", "--recent", "0", expected=1)

    def test_ranked_field_search_links_to_the_original_page(self):
        source = self.create_pdf("study.pdf", "Control policy")
        metadata = self.write_json("title.json", {"title": "Control policy"})
        self.run_cli("import", str(source), "--metadata", str(metadata))
        result = self.run_cli("search", "control policy", "--field", "title", "--phrase",
                              "--scope", "fulltext", "--fields", "match_source,page,evidence_id")
        self.assertEqual(json.loads(result.stdout)["results"], [
            {"id": "0001", "match_source": "fulltext", "page": 1, "evidence_id": "0001:page:1"}])

    def test_read_rejects_more_than_twenty_pages(self):
        source = self.create_pdf("long.pdf", "Page one")
        identifier = json.loads(self.run_cli("import", str(source)).stdout)["id"]
        result = self.run_cli("read", identifier, "--first", "1", "--last", "21", expected=1)
        self.assertIn("between 1 and 20", result.stderr)

    def test_reindex_rebuilds_all_indexes(self):
        source = self.create_pdf("study.pdf", "Indexed evidence")
        identifier = json.loads(self.run_cli("import", str(source)).stdout)["id"]
        connection = sqlite3.connect(self.root / "library.sqlite3")
        try:
            with connection:
                for table in ("metadata_fts", "page_fts"):
                    connection.execute(f"DELETE FROM {table}")
        finally:
            connection.close()
        result = json.loads(self.run_cli("library", "index", "--rebuild").stdout)
        self.assertEqual((result["active"], result["indexed"]), (1, 1))
        self.assertEqual(json.loads(self.run_cli("search", "Indexed", "--scope", "fulltext").stdout)["results"][0]["id"], identifier)

    def test_exports_protect_library_files(self):
        from papermaster.retrieval_index import INDEX

        library = Library(self.root)
        key = library.import_pdf(self.create_pdf("article.pdf", "Original evidence"))["id"]
        original = Path(library.get(key)["file_path"])
        for command in (("export",), ("share", "export")):
            for target in (original, self.root / INDEX, self.root / (INDEX + "-shm"),
                           self.root / "library.sqlite3-wal", library.database):
                with self.subTest(command=command, target=target):
                    result = self.run_cli(*command, key, "--output", str(target), expected=1)
                    self.assertIn("export destination", result.stderr)
        self.assertIn("Original evidence", library.read(key)["pages"][0]["text"])
        output = self.root / "references.bib"
        output.write_text("Old references")
        self.run_cli("export", key, "--output", str(output))
        self.assertEqual(output.read_text(encoding="utf-8"), library.export_bibtex([key]))

    def test_trash_and_restore_batch_exit_codes(self):
        library = Library(self.root)
        for key in ("a", "b"):
            library.add({"id": key, "title": "Study " + key})
        for command, options in (("trash", ("--reason", "Duplicate")), ("restore", ())):
            for ids, code in ((("x", "y"), 1), (("a", "x"), 3), (("a", "b"), 0)):
                with self.subTest(command=command, ids=ids):
                    result = json.loads(self.run_cli(command, *ids, *options, expected=code).stdout)
                    self.assertEqual([item["id"] for item in result["results"]], [i for i in ids if i in ("a", "b")])
                    self.assertEqual(len(result["errors"]), 2 - len(result["results"]))

    def test_export_bundle_command(self):
        source = self.create_pdf("share.pdf", "Shared evidence")
        identifier = json.loads(self.run_cli("import", str(source)).stdout)["id"]
        output = self.workspace / "share.papermaster"
        result = json.loads(self.run_cli("share", "export", identifier, "--output", str(output)).stdout)
        self.assertEqual(result["documents"], 1)
        self.assertTrue(output.is_file())

    def test_import_bundle_command(self):
        source = self.create_pdf("share.pdf", "Shared evidence")
        identifier = json.loads(self.run_cli("import", str(source)).stdout)["id"]
        bundle = self.workspace / "share.papermaster"
        self.run_cli("share", "export", identifier, "--output", str(bundle))
        destination = self.workspace / "destination"
        report = json.loads(self.run_cli("share", "import", str(bundle), root=destination).stdout)
        self.assertEqual(report["counts"]["new"], 1)
        imported = json.loads(self.run_cli("share", "import", str(bundle), "--apply", root=destination).stdout)
        self.assertEqual((imported["imported"], imported["skipped"], imported["errors"]), (1, 0, 0))
        records = json.loads(self.run_cli("search", root=destination).stdout)
        self.assertEqual(records["total"], 1)

    def test_import_bundle_resolution_file(self):
        source = self.create_pdf("shared.pdf", "Shared evidence")
        identifier = json.loads(self.run_cli("import", str(source)).stdout)["id"]
        Library(self.root).update(identifier, {"venue": "Shared venue"}, 1)
        bundle = self.workspace / "shared.papermaster"
        self.run_cli("share", "export", identifier, "--output", str(bundle))
        destination = self.workspace / "destination"
        local_id = json.loads(self.run_cli("import", str(source), root=destination).stdout)["id"]

        report = json.loads(self.run_cli("share", "import", str(bundle), root=destination).stdout)
        item = report["documents"][0]
        self.assertEqual(item["status"], "same_file")
        resolutions = self.write_json("resolutions.json", {item["key"]: {**item["existing"], "resolution": "keep-local"}})
        result = json.loads(self.run_cli(
            "share", "import", str(bundle), "--resolutions", str(resolutions), root=destination).stdout)
        self.assertEqual((result["merged"], result["errors"]), (1, 0))
        shown = json.loads(self.run_cli("show", local_id, root=destination).stdout)
        self.assertEqual(shown["venue"], "Shared venue")
        self.run_cli("share", "import", str(bundle), "--apply", "--resolutions", str(resolutions),
                     root=destination, expected=2)

    def test_batch_import_supports_multiple_paths_and_directories(self):
        directory = self.workspace / "batch"
        directory.mkdir()
        first = self.create_pdf("batch/first.pdf", "First evidence")
        second = self.create_pdf("batch/second.pdf", "Second evidence")
        nested = directory / "nested"
        nested.mkdir()
        self.create_pdf("batch/nested/third.pdf", "Third evidence")

        result = json.loads(self.run_cli("import", str(directory)).stdout)
        self.assertEqual((result["sources"], result["imported"], result["reused"], result["errors"]), (2, 2, 0, []))
        result = json.loads(self.run_cli("import", str(first), str(second)).stdout)
        self.assertEqual((result["imported"], result["reused"]), (0, 2))
        result = json.loads(self.run_cli("import", str(directory), "--recursive").stdout)
        self.assertEqual((result["imported"], result["reused"]), (1, 2))

        metadata = self.write_json("batch-metadata.json", {"title": "Batch metadata"})
        rejected = self.run_cli("import", str(first), str(second), "--metadata", str(metadata), expected=1)
        self.assertIn("single PDF", rejected.stderr)


if __name__ == "__main__":
    unittest.main()
