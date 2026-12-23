"""Verify source attribution, ranking and index maintenance."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

from tests.records import add_paper
from unittest.mock import patch

from papermaster.library import Library
from papermaster.retrieval import fusion, size
from papermaster.retrieval_index import index_status, models_available, open_index


class PassageIndexTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.library = Library(self.root)
        absent = patch("papermaster.retrieval_index.MODELS", self.root / "missing")
        absent.start()
        self.addCleanup(absent.stop)

    def test_scope_and_exact_paper_lookup(self):
        for key in ("01", "02"):
            self.library.add({"id": key, "title": "Model " + key, "doi": "10.1234/same"},
                             ["A manipulation policy.", "Contact compliance under varying loads."])
        self.library.add({"id": "03", "title": "Model 03"}, ["Contact under uncertainty."])
        self.assertEqual(len(self.library.retrieve("contact")["results"]), 2)
        self.assertEqual(self.library.retrieve("https://doi.org/10.1234/same")["results"][0]["id"], "01")
        self.assertEqual(self.library.retrieve("Model 02")["results"][0]["id"], "02")
        scoped = self.library.retrieve("contact", papers=["02", "01"])
        self.assertEqual([item["id"] for item in scoped["results"]], ["02", "01"])
        self.assertEqual(scoped["results"][0]["evidence"][0]["evidence_id"], "02:page:2")
        self.assertEqual(self.library.retrieve("unsupported", papers=["03"])["results"][0]["evidence"], [])

    def test_metadata_change_replacement_and_removal(self):
        self.library.add({"id": "01", "title": "Old"}, ["Initial measurement"])
        self.library.add({"id": "02", "title": "Final"}, ["Corrected measurement"])
        self.assertEqual(self.library.retrieve("Initial")["results"][0]["id"], "01")
        self.library.update("02", {"title": "Published"}, 1)
        self.assertEqual(index_status(self.library)["obsolete"], 1)
        self.assertEqual(self.library.retrieve("Published")["results"][0]["id"], "02")
        self.library.replace_document("01", "02", 1)
        self.assertEqual(self.library.retrieve("Initial")["results"], [])
        with self.assertRaisesRegex(ValueError, "Unknown active document"):
            self.library.retrieve("Initial", papers=["01"])
        self.library.restore("01")
        self.assertTrue(self.library.retrieve("Initial")["results"])
        self.library.trash("01", "remove")
        self.library.empty_trash(confirm_permanent=True)
        self.assertEqual(index_status(self.library, build=True)["indexed"], 1)
        with closing(open_index(self.library)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM passages WHERE passages MATCH 'Initial'").fetchone()[0], 0)

    def test_analysis_and_import_snapshot_are_excluded(self):
        self.library.add({"id": "01", "title": "Published"}, metadata={"note": "importonly"})
        add_paper(self.library, {"id": "02", "title": "Study"}, ["Source"], [{"summary": "analysisOnly"}])
        self.assertEqual(self.library.retrieve("importonly analysisonly")["results"], [])
        self.assertEqual(self.library.retrieve("Published")["results"][0]["source"], "bibliography")

    def test_original_file_order_and_missing_file(self):
        import pymupdf
        path = self.root / "example.pdf"
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((72, 200), "Second line in visual order.")
            page.insert_text((72, 70), "First line in visual order.")
            pdf.new_page()
            pdf.save(path)
        key = self.library.import_pdf(path)["id"]
        hit = self.library.retrieve("visual")["results"][0]
        original = self.library.read(key)["pages"][0]
        self.assertTrue(original["text"].startswith("Second"))
        self.assertEqual(hit["evidence"][0]["quote"], " ".join(original["text"].split()))
        self.assertIn(2, hit["low_text_pages"])
        (self.root / self.library.get(key)["file_path"]).unlink()
        hit = self.library.retrieve("visual", papers=[key])["results"][0]
        self.assertEqual(hit["evidence"], [])
        self.assertIn("source_error", hit)

    def test_budget_repeated_pages_and_empty_question(self):
        for number in range(10):
            self.library.add({"id": str(number), "title": f"Document {number}"},
                             [f"Study {number} " + "负载 " * 450 + " compliance " * 120 for _ in range(4)])
        result = self.library.retrieve("compliance")
        self.assertLessEqual(size(result), 16000)
        self.assertEqual(len(result["results"]), 10)
        for hit in result["results"]:
            pages = [item["page"] for item in hit["evidence"]]
            self.assertTrue(pages)
            self.assertEqual(len(set(pages)), len(pages))
        for kwargs in ({"query": ""}, {"query": "contact", "limit": 12}, {"query": "force", "evidence": -1}):
            with self.assertRaises(ValueError):
                self.library.retrieve(**kwargs)

    def test_reciprocal_rank_and_ties(self):
        self.assertEqual(fusion([[8, 3, 5], [5, 3, 8], [3]]), [3, 5, 8])

    def test_embedded_null_does_not_join_nonconsecutive_text(self):
        page = "The paired test gives 2 P1 i=0 \x007 i \x012−7 = 0.125. The improvement misses the threshold."
        self.library.add({"id": "01", "title": "Measurement"}, [page])
        result = self.library.retrieve("paired test threshold")
        quote = result["results"][0]["evidence"][0]["quote"]
        self.assertIn(quote, page)
        self.assertIn("0.125", quote)

    def test_required_text_is_checked_on_the_whole_page(self):
        phrase = "±0.02 mm"
        self.library.add({"id": "01", "title": "Sensor range"},
                         ["Sensor output is measured in mm.", "word " * 400 + "±0.02\nmm"])
        result = self.library.retrieve("sensor output", papers=["01"], require=phrase)
        self.assertEqual(result["results"][0]["matching_pages"], 1)
        self.assertIn(phrase, result["results"][0]["evidence"][0]["quote"])
        result = self.library.retrieve("sensor output", papers=["01"], require="±0.20 mm")
        self.assertEqual(result["results"][0]["matching_pages"], 0)
        self.assertEqual(result["results"][0]["evidence"], [])
        with self.assertRaisesRegex(ValueError, "with --paper"):
            self.library.retrieve("sensor", require=phrase)

    def test_failed_update_rolls_back_and_retries(self):
        self.library.add({"id": "01", "title": "Original"}, ["Original source"])
        index_status(self.library, build=True)
        self.library.update("01", {"title": "Revised"}, 1)
        with patch("papermaster.retrieval_index.index_document", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.library.retrieve("Revised")
        self.assertEqual(index_status(self.library)["obsolete"], 1)
        self.assertEqual(self.library.retrieve("Revised")["results"][0]["title"], "Revised")


@unittest.skipUnless(models_available(), "Run packaging/export_models.py for the offline model integration test")
class ModelTests(unittest.TestCase):
    def test_semantic_only_match_and_resume(self):
        with tempfile.TemporaryDirectory() as root:
            library = Library(root)
            library.add({"id": "01", "title": "Manipulation"}, ["Joint torque feedback detects collisions."])
            library.add({"id": "02", "title": "Imaging"}, ["Optical lenses focus photographs."])
            result = library.retrieve("How does the arm sense unexpected physical contact?",
                                      problem="robot touch", mechanism="proprioception", constraints="no camera")
            self.assertEqual(result["mode"], "semantic")
            self.assertEqual(result["results"][0]["id"], "01")
            self.assertEqual(result["results"][0]["evidence"][0]["page"], 1)
            self.assertEqual(index_status(library, build=True, encode=self.fail)["embedded"], 2)
            self.assertEqual(library.retrieve("camera", papers=["01"], evidence=0)["results"][0]["evidence"], [])
            library.add({"id": "03", "title": "Object contact"}, ["Collision measurement."])
            result = library.retrieve("estimate external force", problem="contact", keywords="collision")
            self.assertEqual(result["mode"], "hybrid")
            self.assertEqual(index_status(library)["embedded"], 3)
