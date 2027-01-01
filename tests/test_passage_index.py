"""Verify source attribution, ranking and index maintenance."""
from contextlib import closing
from pathlib import Path
import tempfile
import unittest

from unittest.mock import patch

from papermaster.library import Library, file_sha256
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

    def test_import_snapshot_is_excluded(self):
        self.library.add({"id": "01", "title": "Published"}, metadata={"note": "importonly"})
        self.assertEqual(self.library.retrieve("importonly")["results"], [])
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

    def test_page_sources_match_across_reading_retrieval_and_sharing(self):
        import pymupdf
        path = self.root / "papers" / "example.pdf"
        path.parent.mkdir()
        with pymupdf.open() as pdf:
            pdf.new_page().insert_text((72, 72), "Original text")
            pdf.new_page()
            pdf.new_page().insert_text((72, 72), "Uncorrected")
            pdf.save(path)
        pages = [
            {"text": "Original text\n", "text_source": "file_order"},
            {"text": "Scanned result", "text_source": "optical_character_recognition"},
            {"text": "Corrected value", "text_source": "embedded_text+verified_correction"},
        ]
        self.library.add({"id": "0001", "title": "Study", "file_path": "papers/example.pdf"},
                         pages, file_sha256=file_sha256(path))
        bundle = self.root / "source.papermaster"
        self.library.export_bundle(["0001"], bundle)
        other = Library(self.root / "received")
        self.assertEqual(other.import_bundle(bundle)["imported"], 1)
        for target in (self.library, other):
            self.assertFalse(target.search("Uncorrected")["results"])
            for number, expected in enumerate(pages, 1):
                page = target.read("0001", number)["pages"][0]
                self.assertEqual(page["text"], expected["text"])
                self.assertEqual(page["text_source"], expected["text_source"])
                phrase = page["text"].strip()
                hit = target.search(phrase, scope="fulltext", phrase=True)["results"][0]
                self.assertEqual((hit["page"], hit["text_source"]), (number, page["text_source"]))
                for required in ("", phrase):
                    result = target.retrieve(phrase, papers=["0001"], require=required)["results"][0]
                    excerpt = result["evidence"][0]
                    self.assertEqual(excerpt["quote"], phrase)
                    self.assertEqual(excerpt["text_source"], page["text_source"])
                    self.assertEqual(excerpt["evidence_id"], page["evidence_id"])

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

    def test_two_details_on_one_page_retain_their_own_block_locations(self):
        text = ("I. RESULTS\nSensor sampling frequency is 20 Hz.\n\n" + "Long discussion. " * 50
                + "\n\nThe actuators reached a peak load of 8 N.")
        self.library.add({"id": "01", "title": "Measurement"}, [text])
        output = self.library.retrieve("What is the sampling frequency and what peak load was reached?",
                                       papers=["01"], evidence=2)
        hits = output["results"][0]["evidence"]
        self.assertEqual(len(hits), 2)
        for e, phrase in zip(hits, ["20 Hz", "8 N"]):
            block = self.library.read("01", block=e["block_id"])
            self.assertEqual(block["section_id"], e["section_id"])
            self.assertIn(phrase, block["text"])
            self.assertIn(phrase, e["quote"])
            self.assertIn(e["quote"], " ".join(text.split()))

    def test_structure_index_is_derived_and_tracks_only_active_records(self):
        self.library.add({"id": "01", "title": "Study"}, ["A finding about the instrument."])
        self.assertEqual(index_status(self.library, build=True)["structured"], 1)
        with closing(open_index(self.library)) as db, db:
            db.execute("DELETE FROM structures")
        with patch("papermaster.retrieval_index.index_document", side_effect=self.fail):
            hit = self.library.retrieve("instrument")["results"][0]["evidence"][0]
        self.assertEqual(hit["block_id"], "01:page:1:block:0")
        self.library.trash("01", "removed")
        self.assertEqual(index_status(self.library, build=True)["structured"], 0)
        with closing(open_index(self.library)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM structures").fetchone()[0], 0)

    def test_parser_upgrade_reuses_passages_and_only_parses_selected_papers(self):
        for key in ("01", "02"):
            self.library.add({"id": key, "title": "Experiment " + key}, ["A measurement of vibration."])
        self.assertEqual(index_status(self.library, build=True)["structured"], 2)
        with closing(open_index(self.library)) as db, db:
            db.execute("PRAGMA user_version=0")
            db.execute("UPDATE structures SET data='invalid'")
        with patch("papermaster.retrieval_index.index_document", side_effect=self.fail):
            self.library.retrieve("vibration", evidence=0)
            self.assertEqual(index_status(self.library)["structured"], 0)
            hit = self.library.retrieve("vibration", papers=["01"])["results"][0]["evidence"][0]
            self.assertEqual(hit["block_id"], "01:page:1:block:0")
            self.assertEqual(index_status(self.library)["structured"], 1)
            self.assertEqual(index_status(self.library, build=True)["structured"], 2)

    def test_version_two_index_refreshes_chinese_sections_and_sparse_pages(self):
        text = "实验背景\n方法\n测量误差"
        self.library.add({"id": "01", "title": "Study"}, [text, "A" + " " * 100 + "B", "字" * 80])
        with patch("papermaster.structure.headings", return_value=[]):
            index_status(self.library, build=True)
        with closing(open_index(self.library)) as db, db:
            db.execute("PRAGMA user_version=2")
            db.execute("UPDATE papers SET low='[1]'")
        with patch("papermaster.retrieval_index.index_document", side_effect=self.fail):
            result, = self.library.retrieve("measurement", papers=["01"], require="测量")["results"]
        hit, = result["evidence"]
        method, = self.library.outline("01", sections_only=True)["sections"]
        self.assertEqual(hit["section_id"], method["section_id"])
        self.assertEqual(self.library.read("01", block=hit["block_id"])["text"], "测量误差")
        self.assertEqual(result["low_text_pages"], [1, 2])
        pages = self.library.read("01", 1, 3)["pages"]
        self.assertEqual([page["low_text"] for page in pages], [True, True, False])

    def test_exact_phrase_crosses_a_block_boundary(self):
        text = "Preceding context. " * 40 + "acceleration\n\nlimit ±0.02 followed by explanation."
        self.library.add({"id": "01", "title": "Measurement"}, [text])
        result = self.library.retrieve("sensor", papers=["01"], require="acceleration limit ±0.02")
        hit, = result["results"][0]["evidence"]
        self.assertIn("acceleration limit ±0.02", hit["quote"])
        self.assertIn(hit["quote"], " ".join(text.split()))

    def test_typographic_matches_retain_original_characters(self):
        raw = "Background. " * 120 + "We measure ﬂuctuations in the ampli-\nﬁer." + " Valid." * 80
        self.library.add({"id": "01", "title": "Study"}, [raw])
        hit = self.library.retrieve("fluctuations amplifier", papers=["01"])["results"][0]["evidence"][0]
        self.assertIn("ﬂuctuations in the ampli- ﬁer", hit["quote"])
        self.assertIn(hit["quote"], " ".join(raw.split()))
        literal = self.library.retrieve("test", papers=["01"], require="amplifier")
        self.assertEqual(literal["results"][0]["matching_pages"], 0)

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
