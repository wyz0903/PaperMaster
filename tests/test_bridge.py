"""Exercise the Electron database connection through real subprocess streams."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from papermaster.library import Library


class BridgeIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="papermaster-bridge-")
        self.addCleanup(self.temporary.cleanup)
        self.library_path = Path(self.temporary.name) / "literature"
        self.library = Library(self.library_path)
        self.title = "Contact study: 接触控制\nAn original title"
        self.page_text = "Original evidence: 无源性分析\nThe controller uses an energy tank."
        self.library.add({"id": "fixture", "title": self.title, "authors": ["Researcher"]}, [self.page_text])

    def run_connection(self, requests, executable=None):
        command = [str(executable)] if executable else [sys.executable, "-m", "papermaster"]
        command.extend(["--library", str(self.library_path), "bridge"])
        payload = "".join((item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)) + "\n" for item in requests)
        working_directory = self.temporary.name if executable else Path(__file__).resolve().parents[1]
        result = subprocess.run(command, input=payload, capture_output=True, text=True, encoding="utf-8",
                                cwd=working_directory, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def test_damaged_import_keeps_the_connection_open(self):
        path = self.library_path / "broken.pdf"
        path.write_bytes(b"%PDF-broken")
        replies = self.run_connection([
            {"id": "broken", "operation": "import_pdf", "arguments": {"path": str(path)}},
            {"id": "alive", "operation": "stats"},
        ], executable=os.environ.get("PAPERMASTER_TEST_EXECUTABLE"))
        self.assertIn("Cannot read PDF", replies[0]["error"])
        self.assertEqual(replies[1]["result"]["active_documents"], 1)

    def test_catalog_filters_and_selection_use_the_same_records(self):
        filters = {"recent": 7, "without_analysis": True}
        replies = self.run_connection([
            {"id": 1, "operation": "list", "arguments": {**filters, "fields": ["title", "year"]}},
            {"id": 2, "operation": "search", "arguments": {**filters, "query": "energy", "fields": ["page"]}},
            {"id": 3, "operation": "search", "arguments": {**filters, "query": "energy", "ids_only": True}},
        ], executable=os.environ.get("PAPERMASTER_TEST_EXECUTABLE"))
        self.assertEqual(replies[0]["result"]["results"], [{"id": "fixture", "title": self.title, "year": None}])
        self.assertEqual(replies[1]["result"]["results"], [{"id": "fixture", "page": 1}])
        self.assertEqual(replies[2]["result"]["results"], ["fixture"])

    def test_requests_preserve_correlation_unicode_and_embedded_newlines(self):
        replies = self.run_connection([
            {"id": "metadata", "operation": "get", "arguments": {"identifier": "fixture"}},
            {"id": 42, "operation": "read", "arguments": {"identifier": "fixture", "first": 1}},
            {"id": "search", "operation": "search", "arguments": {"query": "energy tank", "scope": "fulltext"}},
            {"id": "counts", "operation": "stats"},
        ])
        self.assertEqual([reply["id"] for reply in replies], ["metadata", 42, "search", "counts"])
        self.assertEqual(replies[0]["result"]["title"], self.title)
        self.assertEqual(replies[1]["result"]["pages"][0]["text"], self.page_text)
        self.assertEqual(replies[2]["result"]["results"][0]["id"], "fixture")
        self.assertEqual(replies[3]["result"]["active_documents"], 1)

    def test_malformed_requests_do_not_break_subsequent_requests(self):
        invalid = ["not valid JSON", [], None, 3, '"a JSON string"',
                   {"id": "unknown", "operation": "unsupported"},
                   {"id": "arguments", "operation": "get", "arguments": []}]
        replies = self.run_connection([*invalid, {"id": "after-errors", "operation": "stats"}])
        self.assertEqual(len(replies), len(invalid) + 1)
        self.assertTrue(all("error" in reply for reply in replies[:-1]))
        self.assertEqual(replies[-1]["id"], "after-errors")
        self.assertEqual(replies[-1]["result"]["active_documents"], 1)

    def test_missing_request_identifier_cannot_apply_a_mutation(self):
        replies = self.run_connection([
            {"operation": "update", "arguments": {"identifier": "fixture", "changes": {"title": "Uncorrelated change"}, "expected_revision": 1}},
            {"id": "check", "operation": "get", "arguments": {"identifier": "fixture"}},
        ])
        self.assertIn("error", replies[0])
        self.assertEqual(replies[1]["result"]["title"], self.title)
        self.assertEqual(replies[1]["result"]["revision"], 1)

    def test_mutation_persists_and_conflict_does_not_close_connection(self):
        replies = self.run_connection([
            {"id": "edit", "operation": "update", "arguments": {"identifier": "fixture", "changes": {"title": "Corrected title"}, "expected_revision": 1}},
            {"id": "stale", "operation": "update", "arguments": {"identifier": "fixture", "changes": {"title": "Stale title"}, "expected_revision": 1}},
            {"id": "current", "operation": "get", "arguments": {"identifier": "fixture"}},
        ])
        self.assertEqual(replies[0]["result"]["revision"], 2)
        self.assertIn("revision_conflict", replies[1]["error"])
        self.assertEqual(replies[2]["result"]["title"], "Corrected title")
        reopened = self.run_connection([{"id": "reopened", "operation": "get", "arguments": {"identifier": "fixture"}}])
        self.assertEqual(reopened[0]["result"]["title"], "Corrected title")

    def test_end_of_input_exits_without_protocol_output(self):
        self.assertEqual(self.run_connection([]), [])

    def test_share_bundle_operations(self):
        import pymupdf

        from papermaster.library import file_sha256

        papers = self.library_path / "papers"
        papers.mkdir(exist_ok=True)
        path = papers / "shareable.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), "Shareable evidence")
            document.save(path)
        fingerprint = file_sha256(path)
        self.library.add(
            {"id": "shareable", "title": "Shareable study", "file_path": "papers/shareable.pdf"},
            ["Shareable evidence"], file_sha256=fingerprint,
        )
        bundle = Path(self.temporary.name) / "share.papermaster"
        replies = self.run_connection([
            {"id": "export", "operation": "export_bundle", "arguments": {"identifiers": ["shareable"], "output": str(bundle)}},
            {"id": "inspect", "operation": "inspect_bundle", "arguments": {"path": str(bundle)}},
            {"id": "import", "operation": "import_bundle", "arguments": {"path": str(bundle)}},
        ])
        self.assertEqual(replies[0]["result"]["documents"], 1)
        self.assertEqual(replies[1]["result"]["counts"]["same_file"], 1)
        self.assertEqual((replies[2]["result"]["imported"], replies[2]["result"]["skipped"]), (0, 1))

    @unittest.skipUnless(os.environ.get("PAPERMASTER_TEST_EXECUTABLE"), "Set PAPERMASTER_TEST_EXECUTABLE to test the packaged database executable.")
    def test_packaged_connection_runs_from_an_explicit_library_path(self):
        replies = self.run_connection([
            {"id": "packaged", "operation": "get", "arguments": {"identifier": "fixture"}},
            {"id": "chinese", "operation": "search", "arguments": {"query": "无源性分析", "ids_only": True}},
            {"id": "invalid", "operation": "read", "arguments": {"identifier": "fixture", "first": -1}},
            {"id": "alive", "operation": "stats"},
        ], executable=os.environ["PAPERMASTER_TEST_EXECUTABLE"])
        self.assertEqual(replies[0]["result"]["title"], self.title)
        self.assertEqual(replies[1]["result"]["results"], ["fixture"])
        self.assertIn("error", replies[2])
        self.assertEqual(replies[3]["result"]["active_documents"], 1)


if __name__ == "__main__":
    unittest.main()
