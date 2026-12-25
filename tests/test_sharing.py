"""Verify portable share-bundle export."""
import json
from pathlib import Path
import tempfile
import unittest
import warnings
import zipfile

import pymupdf

from papermaster.library import Library, file_sha256
from papermaster.sharing import analysis_hash
from tests.records import analysis as finding, result as structured


class ShareExportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "library"
        self.library = Library(self.root)

    def add_document(self, identifier, title, text):
        papers = self.root / "papers"
        papers.mkdir(exist_ok=True)
        path = papers / f"{identifier}.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), text)
            document.save(path)
        fingerprint = file_sha256(path)
        record = {
            "id": identifier,
            "title": title,
            "authors": ["Researcher"],
            "year": 2025,
            "doi": f"10.1000/{identifier}",
            "venue": "Research Journal",
            "abstract": "Shared abstract",
            "version_type": "published",
            "file_path": f"papers/{identifier}.pdf",
            "source_path": f"C:\\private\\{identifier}.pdf",
            "source_urls": ["https://example.org/paper"],
            "note_paths": ["notes/private.html"],
            "analysis_path": "analysis/private.json",
            "import_provenance": {"record_path": "C:\\private\\record.json"},
        }
        analysis = structured(fingerprint, text, "Shared interpretation", "Alice")
        self.library.add(record, [text], analyses=[analysis], file_sha256=fingerprint)
        return path, fingerprint

    def test_export_bundle_layout_and_sanitization(self):
        path, fingerprint = self.add_document("0001", "Shared study", "Original evidence")
        output = self.root / "shared.papermaster"
        result = self.library.export_bundle(["0001"], output)
        self.assertEqual((result["documents"], result["analyses"], result["pages"]), (1, 1, 1))
        self.assertEqual(result["bytes"], output.stat().st_size)
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {
                "manifest.json",
                f"documents/{fingerprint}.json",
                f"pdfs/{fingerprint}.pdf",
            })
            manifest = json.loads(archive.read("manifest.json"))
            self.assertEqual((manifest["format"], manifest["version"]), ("papermaster-share", 2))
            self.assertEqual(manifest["documents"][0]["analysis_count"], 1)
            document = json.loads(archive.read(f"documents/{fingerprint}.json"))
            self.assertEqual(document["pdf_sha256"], fingerprint)
            self.assertNotIn("id", document["record"])
            self.assertNotIn("file_path", document["record"])
            self.assertNotIn("source_path", document["record"])
            self.assertEqual(document["metadata"]["source_urls"], ["https://example.org/paper"])
            for key in ("id", "file_path", "source_path", "note_paths", "analysis_path", "import_provenance"):
                self.assertNotIn(key, document["metadata"])
            self.assertEqual(document["pages"][0]["text"], "Original evidence")
            analysis = document["analyses"][0]
            self.assertEqual(analysis["author"], "Alice")
            self.assertEqual(analysis["source_fingerprint"], fingerprint)
            self.assertNotIn("id", analysis["content"])
            self.assertEqual(analysis["content_hash"], analysis_hash(analysis["content"]))
            self.assertEqual(archive.read(f"pdfs/{fingerprint}.pdf"), path.read_bytes())

    def test_export_rejects_missing_inactive_unknown_and_duplicate_documents(self):
        self.add_document("0001", "Shared study", "Original evidence")
        output = self.root / "existing.papermaster"
        output.write_bytes(b"existing")
        self.library.add({"id": "0002", "title": "Missing PDF", "file_path": "papers/0002.pdf"}, ["Missing"])
        with self.assertRaisesRegex(ValueError, "missing"):
            self.library.export_bundle(["0002"], output)
        self.library.add({"id": "0003", "title": "Trashed", "file_path": "papers/0001.pdf"}, ["Trashed"])
        self.library.trash("0003", "Removed")
        with self.assertRaisesRegex(ValueError, "active"):
            self.library.export_bundle(["0003"], output)
        with self.assertRaisesRegex(ValueError, "Unknown document"):
            self.library.export_bundle(["9999"], output)
        self.library.add({"id": "0004", "title": "Same file", "file_path": "papers/0001.pdf"}, ["Same"])
        with self.assertRaisesRegex(ValueError, "source fingerprint"):
            self.library.export_bundle(["0004"], output)
        with self.library.connect() as db:
            db.execute("UPDATE documents SET file_sha256=(SELECT file_sha256 FROM documents WHERE id='0001') WHERE id='0004'")
        with self.assertRaisesRegex(ValueError, "same PDF fingerprint"):
            self.library.export_bundle(["0001", "0004"], output)
        self.assertEqual(output.read_bytes(), b"existing")


class ShareImportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.source = Library(self.workspace / "source")
        self.destination = Library(self.workspace / "destination")

    def create_document(self, library, identifier, title, text, doi=None, year=2025, analyses=()):
        papers = library.root / "papers"
        papers.mkdir(parents=True, exist_ok=True)
        path = papers / f"{identifier}.pdf"
        with pymupdf.open() as document:
            document.new_page().insert_text((72, 72), text)
            document.save(path)
        fingerprint = file_sha256(path)
        library.add({
            "id": identifier,
            "title": title,
            "authors": ["Researcher"],
            "year": year,
            "doi": doi or f"10.1000/{identifier}",
            "venue": "Research Journal",
            "abstract": "Shared abstract",
            "version_type": "published",
            "file_path": f"papers/{identifier}.pdf",
        }, [text], analyses=[structured(fingerprint, text, **item) for item in analyses], file_sha256=fingerprint)
        return path, fingerprint

    def export_source(self):
        bundle = self.workspace / "share.papermaster"
        self.source.export_bundle(["0001"], bundle)
        return bundle

    def prepare_same_file(self):
        shared = {"author": "Alice", "summary": "Shared interpretation"}
        path, fingerprint = self.create_document(self.source, "0001", "Shared study", "Original evidence", analyses=[shared])
        bundle = self.export_source()
        identifier = self.destination.import_pdf(
            path, metadata={"title": "Local study", "doi": "10.1000/0001", "year": 2025},
        )["id"]
        self.destination.save_analysis(identifier, finding(self.destination, identifier, "Local interpretation", "Alice"), 1)
        return bundle, identifier, fingerprint

    def test_changed_pdf_blocks_export_and_merge(self):
        bundle, identifier, _ = self.prepare_same_file()
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        choice = {item["key"]: {**item["existing"], "resolution": "keep-shared"}}
        path = Path(self.destination.get(identifier)["file_path"])
        path.write_bytes(b"changed")
        output = self.workspace / "existing.papermaster"
        output.write_bytes(b"previous")
        with self.assertRaisesRegex(ValueError, "original PDF"):
            self.destination.export_bundle([identifier], output)
        self.assertEqual(output.read_bytes(), b"previous")
        self.assertEqual(self.destination.import_bundle(bundle, choice)["errors"], 1)
        self.assertEqual(self.destination.get(identifier)["revision"], 2)
        with self.assertRaisesRegex(ValueError, "original PDF"):
            self.destination.save_analysis(identifier, finding(self.destination, identifier, "Changed", "A"), 2)

    def test_analysis_source_mismatch_blocks_export(self):
        self.prepare_same_file()
        with self.source.connect() as db:
            db.execute("UPDATE analyses SET source_fingerprint=?", ("a" * 64,))
        with self.assertRaisesRegex(ValueError, "Analysis source"):
            self.export_source()

    def test_preview_expires_after_another_writer_changes_the_record(self):
        bundle, identifier, _ = self.prepare_same_file()
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        writer = Library(self.destination.root)
        writer.save_analysis(identifier, finding(writer, identifier, "Later result", "Alice"), 2)
        choice = {item["key"]: {**item["existing"], "resolution": "keep-shared"}}
        result = self.destination.import_bundle(bundle, choice)
        self.assertIn("revision_conflict", result["results"][0]["error"])
        self.assertEqual(writer.get(identifier)["analyses"][0]["content"]["summary"], "Later result")
        writer.trash(identifier, "Withdrawn")
        self.assertEqual(self.destination.import_bundle(bundle, choice)["errors"], 1)
        self.assertEqual(writer.stats()["active_documents"], 0)

    def test_portable_references_preserve_quotes_and_rebind_on_import_and_merge(self):
        analysis = {"author": "A", "summary": "Observation", "explanation": ["event"],
                    "generator": {"editorial_review": {"changes": "weeks/results.json"}},
                    "details": [{"detail_id": "event", "question": "What happened?", "claim": "Observation",
                                 "attribution": "authors", "evidence": [
                        {"page": 1, "evidence_id": "0001:page:1", "quote": "0001-D01 in text"}]}]}
        path, key = self.create_document(self.source, "0001", "Observation", "0001-D01 in text", analyses=[analysis])
        metadata = self.source.get("0001")["metadata"] | {
            "abstract_source": {"path": "literature/old.pdf", "pages": [1]},
            "metadata_evidence": "page 1; provenance: weeks/source.json",
            "ocr": {"file_path": r"C:\private\text.json"}, "private": "local",
            "source_urls": ["https://example.org/source", "file:///C:/private/file"]}
        self.source.update("0001", {"metadata": metadata}, 1)
        bundle = self.export_source()
        with zipfile.ZipFile(bundle) as archive:
            data = json.loads(archive.read(f"documents/{key}.json"))
        self.assertEqual(data["metadata"]["abstract_source"], {"pages": [1]})
        self.assertEqual(data["metadata"]["metadata_evidence"], "page 1")
        self.assertEqual(data["metadata"]["source_urls"], ["https://example.org/source"])
        self.assertNotIn("private", json.dumps(data))
        self.assertNotIn("weeks/", json.dumps(data))
        self.assertEqual(data["analyses"][0]["content"]["details"][0]["detail_id"], "event")
        for name in ("new", "merge"):
            receiver = Library(self.workspace / name)
            receiver.add({"id": "0001", "title": "Unrelated"})
            if name == "merge":
                receiver.import_pdf(path)
            preview = receiver.inspect_bundle(bundle)["documents"][0]
            choices = {key: {**preview["existing"], "resolution": "keep-both"}} if preview["existing"] else {}
            self.assertEqual(receiver.import_bundle(bundle, choices)["errors"], 0)
            received = receiver.get("0002")["analyses"][0]["content"]
            self.assertEqual(received["explanation"], ["event"])
            detail = received["details"][0]
            self.assertEqual(detail["detail_id"], "event")
            self.assertEqual(detail["evidence"][0]["evidence_id"], "0002:page:1")
            self.assertEqual(detail["evidence"][0]["quote"], "0001-D01 in text")
            again = receiver.inspect_bundle(bundle)["documents"][0]
            self.assertEqual(again["analysis_conflicts"], [])
            self.assertEqual(receiver.import_bundle(bundle, {key: {**again["existing"], "resolution": "keep-both"}})["skipped"], 1)

    def test_new_document_import_and_idempotent_reimport(self):
        path, fingerprint = self.create_document(
            self.source, "0001", "Shared study", "Original evidence",
            analyses=[{"author": "Alice", "summary": "Shared interpretation"}],
        )
        bundle = self.export_source()
        report = self.destination.inspect_bundle(bundle)
        self.assertEqual(report["counts"]["new"], 1)
        item = report["documents"][0]
        self.assertEqual(item["status"], "new")
        self.assertEqual(item["analysis_additions"][0]["author"], "Alice")
        self.assertEqual(item["metadata_filled"], {})
        result = self.destination.import_bundle(bundle)
        self.assertEqual((result["imported"], result["errors"]), (1, 0))
        identifier = result["results"][0]["id"]
        record = self.destination.get(identifier, include_analysis=True)
        self.assertEqual(record["file_sha256"], fingerprint)
        self.assertEqual(record["title"], "Shared study")
        self.assertEqual(record["source_path"], "")
        self.assertEqual(record["analysis_count"], 1)
        self.assertEqual(record["analyses"][0]["author"], "Alice")
        self.assertEqual(record["analyses"][0]["origin"], "shared")
        self.assertEqual(record["analyses"][0]["source_fingerprint"], fingerprint)
        self.assertEqual(record["metadata"]["id"], identifier)
        self.assertEqual(record["metadata"]["file_path"], f"papers/{identifier}.pdf")
        self.assertEqual((self.destination.root / "papers" / f"{identifier}.pdf").read_bytes(), path.read_bytes())
        self.assertEqual(self.destination.search("Shared interpretation", "analysis")["results"][0]["analysis_author"], "Alice")
        revision = record["revision"]
        again = self.destination.import_bundle(bundle)
        self.assertEqual((again["imported"], again["skipped"], again["errors"]), (0, 1, 0))
        self.assertEqual(self.destination.get(identifier)["revision"], revision)

    def test_same_file_keep_local_preserves_conflict_and_fills_empty_fields(self):
        bundle, identifier, _ = self.prepare_same_file()
        report = self.destination.inspect_bundle(bundle)
        item = report["documents"][0]
        self.assertEqual(item["status"], "same_file")
        self.assertEqual(item["allowed_resolutions"], ["keep-local", "keep-shared", "keep-both"])
        self.assertEqual([conflict["author"] for conflict in item["analysis_conflicts"]], ["Alice"])
        self.assertEqual([addition["author"] for addition in item["analysis_additions"]], [])
        for field in ("authors", "venue", "abstract", "version_type"):
            self.assertIn(field, item["metadata_filled"])
        self.assertEqual(item["metadata_differences"]["title"], {"local": "Local study", "shared": "Shared study"})
        result = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-local"}})
        self.assertEqual((result["merged"], result["errors"]), (1, 0))
        merged = result["results"][0]
        self.assertEqual((merged["analyses_added"], merged["analyses_replaced"]), (0, 0))
        self.assertIn("authors", merged["fields_filled"])
        record = self.destination.get(identifier, include_analysis=True)
        self.assertEqual(record["revision"], 3)
        self.assertEqual(record["analysis_count"], 1)
        self.assertEqual(record["analyses"][0]["content"]["summary"], "Local interpretation")
        self.assertEqual(record["authors"], ["Researcher"])
        self.assertEqual(record["venue"], "Research Journal")
        self.assertEqual(record["abstract"], "Shared abstract")
        self.assertEqual(record["title"], "Local study")
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        again = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-local"}})
        self.assertEqual(again["skipped"], 1)
        self.assertEqual(self.destination.get(identifier)["revision"], 3)

    def test_same_file_keep_shared_replaces_same_author_and_records_history(self):
        bundle, identifier, fingerprint = self.prepare_same_file()
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        result = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-shared"}})
        self.assertEqual((result["merged"], result["errors"]), (1, 0))
        merged = result["results"][0]
        self.assertEqual((merged["analyses_added"], merged["analyses_replaced"]), (0, 1))
        record = self.destination.get(identifier, include_analysis=True)
        self.assertEqual(record["analysis_count"], 1)
        self.assertEqual(record["analyses"][0]["content"]["summary"], "Shared interpretation")
        self.assertEqual(record["analyses"][0]["origin"], "shared")
        self.assertEqual(record["analyses"][0]["source_fingerprint"], fingerprint)
        history = self.destination.history(identifier)
        self.assertEqual(history[0]["action"], "share-import")
        self.assertEqual(history[0]["detail"]["analyses_replaced"], 1)
        self.assertEqual(history[0]["detail"]["previous_analyses"][0]["previous_content"]["summary"], "Local interpretation")
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        again = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-shared"}})
        self.assertEqual(again["skipped"], 1)

    def test_same_file_keep_both_adds_a_second_interpretation(self):
        bundle, identifier, _ = self.prepare_same_file()
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        result = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-both"}})
        self.assertEqual((result["merged"], result["errors"]), (1, 0))
        merged = result["results"][0]
        self.assertEqual((merged["analyses_added"], merged["analyses_replaced"]), (1, 0))
        record = self.destination.get(identifier, include_analysis=True)
        self.assertEqual(record["analysis_count"], 2)
        self.assertEqual([analysis["author"] for analysis in record["analyses"]], ["Alice", "Alice"])
        self.assertEqual(
            sorted(analysis["content"]["summary"] for analysis in record["analyses"]),
            ["Local interpretation", "Shared interpretation"],
        )
        self.assertEqual(sorted(analysis["origin"] for analysis in record["analyses"]), ["local", "shared"])
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        again = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-both"}})
        self.assertEqual(again["skipped"], 1)

    def test_different_file_same_doi_requires_a_separate_record(self):
        self.create_document(
            self.source, "0001", "Shared study", "Shared evidence", doi="10.1000/shared",
            analyses=[{"author": "Alice", "summary": "Shared interpretation"}],
        )
        bundle = self.export_source()
        self.create_document(
            self.destination, "0001", "Shared study", "Local evidence", doi="10.1000/shared",
            analyses=[{"author": "Bob", "summary": "Local interpretation"}],
        )
        report = self.destination.inspect_bundle(bundle)
        item = report["documents"][0]
        self.assertEqual(item["status"], "same_paper")
        self.assertEqual(item["existing"]["id"], "0001")
        self.assertEqual(item["allowed_resolutions"], ["keep-local", "keep-both"])
        self.assertEqual(item["analysis_additions"], [])
        self.assertEqual(item["metadata_filled"], {})
        unchanged = self.destination.import_bundle(bundle)
        self.assertEqual(unchanged["skipped"], 1)
        local = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-local"}})
        self.assertEqual(local["skipped"], 1)
        self.assertEqual(self.destination.stats()["active_documents"], 1)
        invalid = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-shared"}})
        self.assertEqual(invalid["errors"], 1)
        self.assertIn("different PDF version", invalid["results"][0]["error"])
        self.assertEqual(self.destination.stats()["active_documents"], 1)
        imported = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-both"}})
        self.assertEqual((imported["imported"], imported["errors"]), (1, 0))
        self.assertEqual(self.destination.stats()["active_documents"], 2)
        identifier = imported["results"][0]["id"]
        record = self.destination.get(identifier, include_analysis=True)
        self.assertEqual(record["analyses"][0]["content"]["summary"], "Shared interpretation")
        self.assertNotEqual(record["file_sha256"], self.destination.get("0001")["file_sha256"])

    def test_title_only_possible_duplicate_requires_a_separate_record(self):
        self.create_document(
            self.source, "0001", "Shared study", "Shared evidence", doi="10.1000/shared", year=2025,
        )
        bundle = self.export_source()
        self.create_document(
            self.destination, "0001", "Shared study", "Local evidence", doi="10.1000/local", year=2024,
        )
        item = self.destination.inspect_bundle(bundle)["documents"][0]
        self.assertEqual(item["status"], "possible")
        self.assertEqual(item["allowed_resolutions"], ["keep-local", "keep-both"])
        self.assertIn("year", item["metadata_differences"])
        self.assertIn("doi", item["metadata_differences"])
        imported = self.destination.import_bundle(bundle, {item["key"]: {**item["existing"], "resolution": "keep-both"}})
        self.assertEqual(imported["imported"], 1)
        self.assertEqual(self.destination.stats()["active_documents"], 2)

    def test_import_rejects_unknown_keys_and_invalid_resolutions(self):
        self.create_document(self.source, "0001", "Shared study", "Shared evidence")
        bundle = self.export_source()
        with self.assertRaisesRegex(ValueError, "Unknown share bundle keys"):
            self.destination.import_bundle(bundle, {"0" * 64: "keep-local"})
        key = self.destination.inspect_bundle(bundle)["documents"][0]["key"]
        with self.assertRaisesRegex(ValueError, "resolution"):
            self.destination.import_bundle(bundle, {key: "other"})
        with self.assertRaisesRegex(ValueError, "JSON object"):
            self.destination.import_bundle(bundle, ["keep-local"])

    def test_bundle_validation_rejects_invalid_members_and_format(self):
        _, fingerprint = self.create_document(self.source, "0001", "Shared study", "Shared evidence")
        bundle = self.export_source()
        with zipfile.ZipFile(bundle) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            document = json.loads(archive.read(f"documents/{fingerprint}.json"))
            pdf = archive.read(f"pdfs/{fingerprint}.pdf")
        traversal = self.workspace / "traversal.papermaster"
        with zipfile.ZipFile(traversal, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(f"documents/{fingerprint}.json", json.dumps(document))
            archive.writestr(f"../{fingerprint}.pdf", pdf)
        with self.assertRaisesRegex(ValueError, "invalid member path"):
            self.destination.inspect_bundle(traversal)
        duplicate = self.workspace / "duplicate.papermaster"
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(duplicate, "w") as archive:
                archive.writestr("manifest.json", "{}")
                archive.writestr("manifest.json", "{}")
        with self.assertRaisesRegex(ValueError, "duplicate members"):
            self.destination.inspect_bundle(duplicate)
        repeated = self.workspace / "repeated.papermaster"
        repeated_manifest = dict(manifest, documents=[manifest["documents"][0], manifest["documents"][0]])
        with zipfile.ZipFile(repeated, "w") as archive:
            archive.writestr("manifest.json", json.dumps(repeated_manifest))
            archive.writestr(f"documents/{fingerprint}.json", json.dumps(document))
            archive.writestr(f"pdfs/{fingerprint}.pdf", pdf)
        with self.assertRaisesRegex(ValueError, "duplicate or invalid document keys"):
            self.destination.inspect_bundle(repeated)
        symlink = self.workspace / "symlink.papermaster"
        info = zipfile.ZipInfo("manifest.json")
        info.external_attr = 0o120777 << 16
        with zipfile.ZipFile(symlink, "w") as archive:
            archive.writestr(info, "{}")
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            self.destination.inspect_bundle(symlink)
        version = self.workspace / "version.papermaster"
        invalid_manifest = dict(manifest, version=99)
        with zipfile.ZipFile(version, "w") as archive:
            archive.writestr("manifest.json", json.dumps(invalid_manifest))
            archive.writestr(f"documents/{fingerprint}.json", json.dumps(document))
            archive.writestr(f"pdfs/{fingerprint}.pdf", pdf)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.destination.inspect_bundle(version)
        unexpected = self.workspace / "unexpected.papermaster"
        with zipfile.ZipFile(unexpected, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(f"documents/{fingerprint}.json", json.dumps(document))
            archive.writestr(f"pdfs/{fingerprint}.pdf", pdf)
            archive.writestr("extra.txt", "extra")
        with self.assertRaisesRegex(ValueError, "unexpected members"):
            self.destination.inspect_bundle(unexpected)

    def test_bundle_validation_rejects_invalid_analysis_content_hash(self):
        _, fingerprint = self.create_document(
            self.source, "0001", "Shared study", "Shared evidence",
            analyses=[{"author": "Alice", "summary": "Shared interpretation"}],
        )
        bundle = self.export_source()
        with zipfile.ZipFile(bundle) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            document = json.loads(archive.read(f"documents/{fingerprint}.json"))
            pdf = archive.read(f"pdfs/{fingerprint}.pdf")
        document["analyses"][0]["content_hash"] = "0" * 64
        invalid = self.workspace / "invalid-analysis.papermaster"
        with zipfile.ZipFile(invalid, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(f"documents/{fingerprint}.json", json.dumps(document))
            archive.writestr(f"pdfs/{fingerprint}.pdf", pdf)
        with self.assertRaisesRegex(ValueError, "content hash"):
            self.destination.inspect_bundle(invalid)

    def test_pdf_hash_and_page_count_failures_leave_no_files(self):
        self.create_document(self.source, "0001", "Shared study", "Shared evidence")
        bundle = self.export_source()
        with zipfile.ZipFile(bundle) as archive:
            manifest = json.loads(archive.read("manifest.json"))
            fingerprint = manifest["documents"][0]["key"]
            document = json.loads(archive.read(f"documents/{fingerprint}.json"))
        wrong_pdf = self.workspace / "wrong-pdf.papermaster"
        with zipfile.ZipFile(wrong_pdf, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(f"documents/{fingerprint}.json", json.dumps(document))
            archive.writestr(f"pdfs/{fingerprint}.pdf", b"not the shared PDF")
        report = self.destination.inspect_bundle(wrong_pdf)
        self.assertEqual(report["counts"]["errors"], 1)
        self.assertEqual(report["documents"][0]["status"], "error")
        result = self.destination.import_bundle(wrong_pdf)
        self.assertEqual((result["imported"], result["errors"]), (0, 1))
        self.assertEqual(self.destination.stats()["active_documents"], 0)
        papers = self.destination.root / "papers"
        self.assertTrue(not papers.exists() or not list(papers.iterdir()))
        document["pages"].append({"number": 2, "text": "Extra page", "text_source": "embedded_text"})
        wrong_pages = self.workspace / "wrong-pages.papermaster"
        with zipfile.ZipFile(bundle) as archive:
            pdf = archive.read(f"pdfs/{fingerprint}.pdf")
        with zipfile.ZipFile(wrong_pages, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(f"documents/{fingerprint}.json", json.dumps(document))
            archive.writestr(f"pdfs/{fingerprint}.pdf", pdf)
        result = self.destination.import_bundle(wrong_pages)
        self.assertEqual((result["imported"], result["errors"]), (0, 1))
        self.assertIn("page count", result["results"][0]["error"])
        self.assertEqual(self.destination.stats()["active_documents"], 0)
        self.assertTrue(not list(papers.iterdir()))


if __name__ == "__main__":
    unittest.main()
