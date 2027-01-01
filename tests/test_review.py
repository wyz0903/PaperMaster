"""Verify sequential coverage and evidence checks using isolated source documents."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from papermaster.library import Library
from tests.records import add_paper


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.library = Library(self.root / "library")
        self.command = [sys.executable, "-B", "-m", "papermaster"]
        if os.environ.get("PAPERMASTER_TEST_EXECUTABLE"):
            self.command = [os.environ["PAPERMASTER_TEST_EXECUTABLE"]]

    def run_review(self, *args, error=None, library=None):
        result = subprocess.run([*self.command, "--library", str(library or self.library.root), "review", *args],
                                env={**os.environ, "LOCALAPPDATA": str(self.root)}, capture_output=True,
                                encoding="utf-8", timeout=30)
        if error:
            self.assertEqual(result.returncode, 1, result.stdout[:120])
            self.assertIn(error, json.loads(result.stderr)["error"])
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_claim_requires_every_page_and_every_paper(self):
        pages = [f"The apparatus in trial {i} was tested under load. " * 3 for i in range(7)]
        pages[3] = "The guarantee excludes sudden contact loss. " * 3
        add_paper(self.library, {"id": "a", "title": "Broad guarantee"}, pages)
        add_paper(self.library, {"id": "b", "title": "Counterexample"}, [pages[0]])
        plan = self.run_review("plan", "a", "b", "a")
        self.assertEqual(len(plan["documents"]), 2)
        first = self.run_review("start", "a", "b", "--question", "Does the guarantee cover contact loss?")
        session = first["session"]
        self.assertEqual(first["quote_pages"], [1, 2, 3, 4, 5])
        self.assertIn("excludes", first["parts"][3]["text"])
        self.run_review("finish", session, error="incomplete")
        self.run_review("next", session, "--ack", "2", "--note", "Skipped", error="current batch")
        self.run_review("next", session, "--ack", "1", error="--note")
        self.run_review("next", session, "--ack", "1", "--note", "No exclusions",
                        "--quote", "Unsupported quotation", error="page 1")
        self.assertEqual(first, self.run_review("next", session))
        for expected in ("a", "b", None):
            args = ["next", session, "--ack", str(first["batch"]), "--note", "Check the exclusions on page four."]
            for part in first["parts"]:
                args.extend(["--quote", part["text"][:35]])
            first = self.run_review(*args)
            self.assertEqual(first.get("id"), expected)
            if expected:
                self.run_review("finish", session, error="incomplete")
                self.run_review(*args, error="current batch")
        self.assertEqual(first["coverage"], "pending_check")
        result = self.run_review("finish", session)
        self.assertEqual(result["coverage"], "complete")
        self.assertEqual([d["pages"] for d in result["documents"]], [7, 1])
        notes = self.run_review("notes", session)["notes"]
        self.assertIn("excludes", notes[0]["evidence"][3]["quote"])
        self.library.update("a", {"title": "Correction"}, 1)
        self.run_review("finish", session, error="changed")
        self.run_review("discard", session)
        self.run_review("notes", session, error="Unknown review")

    def test_visual_evidence_and_missing_sources(self):
        add_paper(self.library, {"id": "p", "title": "Image"}, ["", "Recognized words " * 15])
        with self.library.connect() as db:
            db.execute("UPDATE pages SET text_source='optical_character_recognition' WHERE number=2")
        result = self.run_review("start", "p", "--question", "What is visible?")
        self.assertEqual(result["view_pages"], [1, 2])
        session = result["session"]
        ack = ("next", session, "--ack", "1", "--note", "First page blank. Inspect the second page.")
        self.run_review(*ack, error="inspect")
        self.run_review("view", session, "3", error="current batch")
        for page in (1, 2):
            image = self.run_review("view", session, str(page), "--output", str(self.root / f"{page}.png"))
            self.assertGreater(Path(image["image"]).stat().st_size, 0)
            if page == 1:
                self.run_review(*ack, error="inspect")
        self.run_review(*ack)
        self.assertEqual(self.run_review("finish", session)["coverage"], "complete")
        self.run_review("finish", session, library=Library(self.root / "other").root, error="Unknown review")
        with self.library.connect() as db:
            db.execute("DELETE FROM pages WHERE number=2")
        self.run_review("finish", session, error="physical pages")
        self.library.add({"id": "x", "title": "Metadata only"})
        self.run_review("start", "x", "--question", "Scope?", error="complete source")

    def test_equal_length_edits_and_source_changes_invalidate_review(self):
        text = "The result is positive. " * 5
        add_paper(self.library, {"id": "p", "title": "Experiment"}, [text])
        session = self.run_review("start", "p", "--question", "Result?")["session"]
        self.run_review("next", session, "--ack", "1", "--quote", "The result is positive", "--note", "Positive")
        with self.library.connect() as db:
            db.execute("UPDATE pages SET text=?", (text.replace("positive", "negative"),))
        self.run_review("finish", session, error="changed")
        with self.library.connect() as db:
            db.execute("UPDATE pages SET text=?,text_source='optical_character_recognition'", (text,))
        self.run_review("finish", session, error="changed")

    def test_whitespace_does_not_count_toward_page_or_quotation_length(self):
        pages = ["A" + " \n\t\u3000" * 25 + "B", " ".join("abcdefghij" * 8)]
        add_paper(self.library, {"id": "p", "title": "Sparse page"}, pages)
        start = self.run_review("start", "p", "--question", "What is visible?")
        self.assertEqual(start["view_pages"], [1])
        self.assertEqual(start["quote_pages"], [2])
        session = start["session"]
        ack = ("next", session, "--ack", "1", "--note", "Two labels", "--quote")
        self.run_review(*ack, "a b c d e f g h i j a b", error="inspect")
        self.run_review("view", session, "1", "--output", str(self.root / "labels.png"))
        self.run_review(*ack, "a b c d e f g h i j a", error="12")
        self.run_review(*ack, "a b c d e f g h i j a b")
        self.assertEqual(self.run_review("finish", session)["coverage"], "complete")

    def test_long_page_preserves_unicode_and_offsets(self):
        text = '中文 "quoted" \n' * 1600
        add_paper(self.library, {"id": "p", "title": "Long page"}, [text])
        result = self.run_review("start", "p", "--question", "Coverage?")
        session = result["session"]
        seen = ""
        while result["coverage"] == "incomplete":
            part, = result["parts"]
            self.assertEqual(part["start"], len(seen))
            self.assertLessEqual(len(json.dumps(part["text"], ensure_ascii=False).encode()), 12000)
            seen += part["text"]
            result = self.run_review("next", session, "--ack", str(result["batch"]), "--note", "Text verified",
                                     "--quote", part["text"][:28])
        self.assertEqual(seen, text)
        self.assertEqual(self.run_review("finish", session)["coverage"], "complete")
