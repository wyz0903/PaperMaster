"""Verify the command-line interface used by research agents."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.root = self.workspace / "library"

    def run_cli(self, *arguments, expected=0):
        result = subprocess.run(
            [sys.executable, "-m", "papermaster", "--library", str(self.root), *arguments],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(result.returncode, expected, msg=result.stderr or result.stdout)
        return result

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

        analysis = self.write_json("analysis.json", {
            "author": "Research agent",
            "summary": "Evidence on physical page 1.",
        })
        result = self.run_cli("analysis", identifier, "--file", str(analysis), "--revision", "2")
        self.assertEqual(json.loads(result.stdout)["revision"], 3)

        replacement_source = self.create_pdf("replacement.pdf", "Replacement evidence")
        replacement_metadata = self.write_json("replacement.json", {"title": "Replacement"})
        replacement = json.loads(self.run_cli(
            "import", str(replacement_source), "--metadata", str(replacement_metadata)).stdout)["id"]
        result = self.run_cli("replace", identifier, replacement, "--revision", "3")
        self.assertEqual(json.loads(result.stdout)["status"], "trashed")

        pages = json.loads(self.run_cli("read", identifier, "--first", "1").stdout)
        self.assertEqual(pages["pages"][0]["evidence_id"], f"{identifier}:page:1")
        self.assertEqual(json.loads(self.run_cli("show", replacement).stdout)["status"], "active")

        result = self.run_cli("delete", identifier, expected=1)
        self.assertIn("confirm", result.stderr.lower())
        self.run_cli("delete", identifier, "--confirm-permanent")
        result = self.run_cli("empty-trash", "--confirm-permanent")
        self.assertEqual(json.loads(result.stdout)["deleted"], 0)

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
                for table in ("metadata_fts", "page_fts", "analysis_fts"):
                    connection.execute(f"DELETE FROM {table}")
        finally:
            connection.close()
        result = json.loads(self.run_cli("reindex").stdout)
        self.assertEqual((result["documents"], result["pages"]), (1, 1))
        self.assertEqual(json.loads(self.run_cli("search", "Indexed", "--scope", "fulltext").stdout)["results"][0]["id"], identifier)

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
