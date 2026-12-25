"""Verify the command-line interface used by research agents."""
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from papermaster.library import Library
from tests.records import analysis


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

    def test_retrieve_and_verify_original_page(self):
        source = self.create_pdf("source.pdf", "Experimental torque was 2 Nm.")
        self.run_cli("import", str(source))
        status = json.loads(self.run_cli("library", "index").stdout)
        self.assertEqual(status["indexed"], 1)
        self.assertEqual(json.loads(self.run_cli("library", "index", "--status").stdout), status)
        results = json.loads(self.run_cli("retrieve", "torque", "--paper", "0001", "--require", "2 Nm").stdout)
        excerpt = results["results"][0]["evidence"][0]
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

    def test_analysis_batch_resumes_per_paper(self):
        for key in ("first", "second", "third"):
            self.run_cli("import", str(self.create_pdf(key + ".pdf", key + " observation")))
        folder = self.workspace / "tasks"
        summary = json.loads(self.run_cli("batch", "plan", "--output", str(folder)).stdout)
        self.assertEqual((summary["pending"], summary["pages"]), (3, 3))
        tasks = json.loads((folder / "plan.json").read_text(encoding="utf-8"))["tasks"]
        self.assertEqual([task["id"] for task in tasks], ["0003", "0002", "0001"])
        self.run_cli("batch", "plan", "--output", str(folder), expected=1)

        for task in tasks[1:]:
            self.write_json(f"tasks/results/{task['id']}.json", {
                "author": "Research agent", "summary": "Observed event", "extracted_on": "2026-12-23",
                "pdf_sha256": task["pdf_sha256"], "coverage": {"inspected_pages": [1]},
                "explanation": ["event"],
                "details": [{"claim": "First observation.", "detail_id": "event", "attribution": "authors",
                             "question": "What changed in the first observation?",
                             "evidence": [{"page": 1, "quote": "first observation"}]}],
            })
        preview = json.loads(self.run_cli("batch", "import", str(folder), expected=3).stdout)
        self.assertEqual((preview["ready"], preview["waiting"]), (["0001"], ["0003"]))
        self.assertIn("quotation", preview["errors"][0]["error"])
        self.assertEqual(json.loads(self.run_cli("library", "status").stdout)["analyzed_documents"], 0)
        saved = json.loads(self.run_cli("batch", "import", str(folder), "--apply", expected=3).stdout)
        self.assertEqual(saved["imported"], ["0001"])
        again = json.loads(self.run_cli("batch", "import", str(folder), "--apply", expected=3).stdout)
        self.assertEqual((again["current"], again["imported"]), (["0001"], []))
        paper = json.loads(self.run_cli("show", "0001", "--analyses").stdout)
        self.assertEqual(paper["revision"], 2)
        self.assertEqual([a["content"]["summary"] for a in paper["analyses"]], ["Observed event"])
        finding = json.loads(self.run_cli("findings", "0001", "--finding", "event").stdout)
        self.assertEqual(finding["finding"]["evidence"][0]["quote"], "first observation")
        self.assertEqual(json.loads(self.run_cli("batch", "plan", "--limit", "1").stdout)["pending"], 2)
        retry = self.workspace / "revision"
        self.run_cli("batch", "plan", "--paper", "0001", "--output", str(retry))
        content = paper["analyses"][0]["content"] | {"summary": "Revised observation"}
        self.write_json("revision/results/0001.json", content)
        self.assertEqual(json.loads(self.run_cli("batch", "import", str(retry), "--apply").stdout)["imported"], ["0001"])
        self.assertEqual(json.loads(self.run_cli("batch", "import", str(retry), "--apply").stdout)["current"], ["0001"])
        self.assertEqual(json.loads(self.run_cli("findings", "0001").stdout)["summary"], "Revised observation")
        self.run_cli("trash", "0003", "--reason", "Retired from this batch")
        changes = self.write_json("changes.json", {"year": 2024})
        self.run_cli("update", "0002", "--changes", str(changes), "--revision", "1")
        report = json.loads(self.run_cli("batch", "import", str(folder), "--apply", expected=3).stdout)
        self.assertEqual([item["id"] for item in report["errors"]], ["0003", "0002"])
        self.assertIn("Record changed", report["errors"][1]["error"])

    def test_review_existing_paper_without_rewriting_it(self):
        source = self.create_pdf("review.pdf", "Momentum carries the signal.")
        key = json.loads(self.run_cli("import", str(source)).stdout)["id"]
        library = Library(self.root)
        content = analysis(library, key, "Momentum transmits the signal.")
        library.save_analysis(key, content, 1)
        folder = self.workspace / "audit"
        self.run_cli("batch", "plan", "--paper", key, "--output", str(folder))
        question = {"question": "What carries the signal?", "expected": "Momentum",
                    "evidence": [{"page": 1, "quote": "Momentum carries the signal."}]}
        review = {"pdf_sha256": content["pdf_sha256"], "questions": [question]}
        self.write_json(f"audit/reviews/{key}.json", review)
        packet = json.loads(self.run_cli("batch", "review", str(folder), key).stdout)
        self.assertEqual(packet["questions"], [question["question"]])
        self.assertNotIn("expected", packet)
        review.update(review_id=packet["review_id"], reviewer="Examiner")
        question.update(answer="Momentum", verdict="supported", reason="The carrier matches the paper.")
        self.write_json(f"audit/reviews/{key}.json", review)
        report = json.loads(self.run_cli("batch", "review", str(folder), key, "--report").stdout)
        self.assertEqual(report["counts"], {"supported": 1})
        self.assertEqual(library.get(key)["revision"], 2)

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

        self.run_cli("analysis", identifier, expected=2)
        folder = self.workspace / "batch"
        self.run_cli("batch", "plan", "--paper", identifier, "--output", str(folder))
        self.write_json(f"batch/results/{identifier}.json", analysis(Library(self.root), identifier, "Evidence on physical page 1."))
        self.run_cli("batch", "import", str(folder), "--apply")
        shown = json.loads(self.run_cli("show", identifier, "--analyses").stdout)
        self.assertEqual(shown["analysis_count"], 1)
        self.assertEqual(shown["analyses"][0]["content"]["summary"], "Evidence on physical page 1.")
        self.assertNotIn("analyses", json.loads(self.run_cli("show", identifier).stdout))

        replacement_source = self.create_pdf("replacement.pdf", "Replacement evidence")
        replacement_metadata = self.write_json("replacement.json", {"title": "Replacement"})
        replacement = json.loads(self.run_cli(
            "import", str(replacement_source), "--metadata", str(replacement_metadata)).stdout)["id"]
        result = self.run_cli("replace", identifier, replacement, "--revision", "3")
        self.assertEqual(json.loads(result.stdout)["status"], "trashed")

        pages = json.loads(self.run_cli("read", identifier, "--first", "1").stdout)
        self.assertEqual(pages["pages"][0]["evidence_id"], f"{identifier}:page:1")
        self.assertEqual(json.loads(self.run_cli("show", replacement).stdout)["status"], "active")

        result = self.run_cli("library", "purge", identifier, expected=2)
        self.assertIn("confirm", result.stderr.lower())
        self.run_cli("library", "purge", identifier, "--confirm-permanent")
        result = self.run_cli("library", "purge", "--all", "--confirm-permanent")
        self.assertEqual(json.loads(result.stdout)["deleted"], 0)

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
        self.assertEqual(second["previous_id"], first["id"])
        self.assertNotEqual(second["id"], first["id"])
        self.assertIn("First version", self.run_cli("read", first["id"]).stdout)
        self.assertIn("Second version", self.run_cli("read", second["id"]).stdout)
        self.run_cli("trash", first["id"], "--reason", "Older version")
        self.assertEqual(json.loads(self.run_cli("import", str(other)).stdout)["status"], "trashed")

    def test_selective_retrieval_and_partial_batch(self):
        first = self.create_pdf("first.pdf", "Shared term")
        second = self.create_pdf("second.pdf", "Shared term twice")
        self.run_cli("import", str(first), str(second))
        result = json.loads(self.run_cli("search", "--ids-only", "--without-analysis", "--recent", "7").stdout)
        self.assertEqual(result, {"total": 2, "results": ["0002", "0001"], "next_offset": None})
        hits = json.loads(self.run_cli("search", "Shared", "--fields", "revision,page", "--limit", "1").stdout)
        self.assertEqual(hits["total"], 2)
        self.assertEqual(hits["next_offset"], 1)
        self.assertEqual(set(hits["results"][0]), {"id", "revision", "page"})
        single = json.loads(self.run_cli("show", "0001", "--fields", "year").stdout)
        self.assertEqual(single, {"id": "0001", "year": None})
        response = self.run_cli("show", "0002", "bad", "0001", "--fields", "revision", "--analyses", expected=3)
        batch = json.loads(response.stdout)
        self.assertEqual(batch["results"], [{"id": key, "revision": 1, "analyses": []} for key in ("0002", "0001")])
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
                for table in ("metadata_fts", "page_fts", "analysis_fts"):
                    connection.execute(f"DELETE FROM {table}")
        finally:
            connection.close()
        result = json.loads(self.run_cli("library", "index", "--rebuild").stdout)
        self.assertEqual((result["active"], result["indexed"]), (1, 1))
        self.assertEqual(json.loads(self.run_cli("search", "Indexed", "--scope", "fulltext").stdout)["results"][0]["id"], identifier)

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
        library = Library(self.root)
        library.save_analysis(identifier, analysis(library, identifier, "Shared view", "Alice"), 1)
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
        library = Library(self.root)
        library.save_analysis(identifier, analysis(library, identifier, "Shared view", "Alice"), 1)
        bundle = self.workspace / "shared.papermaster"
        self.run_cli("share", "export", identifier, "--output", str(bundle))
        destination = self.workspace / "destination"
        local_id = json.loads(self.run_cli("import", str(source), root=destination).stdout)["id"]
        library = Library(destination)
        library.save_analysis(local_id, analysis(library, local_id, "Local view", "Alice"), 1)
        report = json.loads(self.run_cli("share", "import", str(bundle), root=destination).stdout)
        item = report["documents"][0]
        self.assertEqual(item["status"], "same_file")
        self.assertEqual(item["analysis_conflicts"][0]["author"], "Alice")
        resolutions = self.write_json("resolutions.json", {item["key"]: {**item["existing"], "resolution": "keep-shared"}})
        result = json.loads(self.run_cli(
            "share", "import", str(bundle), "--resolutions", str(resolutions), root=destination).stdout)
        self.assertEqual((result["merged"], result["errors"]), (1, 0))
        shown = json.loads(self.run_cli("show", local_id, "--analyses", root=destination).stdout)
        self.assertEqual(shown["analyses"][0]["content"]["summary"], "Shared view")
        self.assertEqual(shown["analyses"][0]["origin"], "shared")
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
