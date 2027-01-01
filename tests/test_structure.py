"""Exercise navigation and source images on small original documents."""
from pathlib import Path
import tempfile
import unittest

import pymupdf

from papermaster.library import Library
from papermaster.regions import equations, ruled_table
from papermaster.structure import references


class StructureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.library = Library(self.root / "library")

    def test_nested_sections_read_exact_text_up_to_next_peer(self):
        pages = [
            "Paper\nAbstract—This is an original abstract describing the controller.\n"
            "Index Terms—control\nI. INTRODUCTION\nThe motivation.\nII. RESULTS\nThe result.",
            "A. First measurement\n\nValues from the first test.\nB. Second measurement\nMore results.",
            "Remaining results.\nIII. CONCLUSION\nFinal paragraph.",
        ]
        self.library.add({"id": "0001", "title": "Study", "abstract": "Catalog abstract"}, pages)
        info = self.library.outline("0001")
        abstract = info["abstract"]
        self.assertEqual(abstract["text"], "This is an original abstract describing the controller.")
        self.assertEqual(pages[0][abstract["start"]:abstract["end"]], abstract["text"])
        self.assertEqual(self.library.get("0001")["abstract"], "Catalog abstract")
        self.assertEqual([s["level"] for s in info["sections"]], [1, 1, 2, 2, 1])
        parent, child = info["sections"][1:3]
        section = self.library.read("0001", section=parent["section_id"])
        self.assertEqual(len(section["pages"]), 3)
        for p in section["pages"]:
            self.assertEqual(p["text"], pages[p["page"]-1][p["start"]:p["end"]])
        self.assertTrue(section["pages"][0]["text"].startswith("II. RESULTS"))
        self.assertEqual(section["pages"][-1]["text"].strip(), "Remaining results.")
        one = self.library.read("0001", section=child["section_id"])
        self.assertNotIn("Second", one["pages"][0]["text"])
        parts = self.library.outline("0001", 2)["blocks"]
        part = self.library.read("0001", block=parts[1]["block_id"])
        self.assertEqual(part["section_id"], child["section_id"])
        self.assertEqual(part["text"], "Values from the first test.")

    def test_localized_abstract_recognized_text_and_identifier_checks(self):
        abstract = "在不同刚度条件下进行了三组实验，比较了三种控制算法的性能和适用范围。"
        self.library.add({"id": "0001", "title": "Study"}, [{
            "text": f"题名\n摘 要：{abstract}\n关键词：控制\n1 引言\n实验结果",
            "text_source": "optical_character_recognition"}])
        info = self.library.outline("0001")
        self.assertEqual(info["abstract"]["text"], abstract)
        self.assertEqual(info["sections"][0]["title"], "1 引言")
        page = self.library.outline("0001", 1)
        for part in page["blocks"]:
            self.assertIsNone(self.library.read("0001", block=part["block_id"])["bbox"])
        self.assertEqual(page["regions"], [])
        self.assertEqual(page["text_source"], "optical_character_recognition")
        for block in ("0002:page:1:block:0", "0001:page:1:block:999", "0001:page:12:block:0"):
            with self.assertRaises(ValueError):
                self.library.read("0001", block=block)
        with self.assertRaises(ValueError):
            self.library.read("0001", section="0002:page:1:section:0")

    def test_chinese_abstract_boundaries_keep_source_offsets(self):
        body = "本文研究机械臂轨迹跟踪误差的变化规律，\n并在多种负载下验证控制方法的有效性。"
        for number, (label, end) in enumerate([
            ("摘\u00a0\u00a0要\u00a0", "\n关 键 词：控制"),
            ("摘\n要：", "\n關鍵詞：控制"),
            ("摘　要：", "\n中图分类号：TP"),
            ("【摘要】", "【关键词】控制"),
            ("[摘要]", "\n0 引言"),
        ]):
            identifier = str(number)
            page = "题名\n" + label + body + end + "\nAbstract: An alternative English summary follows here.\nKeywords: control"
            self.library.add({"id": identifier, "title": "Study"}, ["Cover", page])
            span = self.library.outline(identifier)["abstract"]
            self.assertEqual(span["page"], 2)
            self.assertEqual(page[span["start"]:span["end"]], body)
            self.assertEqual(span["text"], body)

    def test_abstract_ignores_article_information_and_trailing_sections(self):
        body = ("The experiment compares the measured positions under several load conditions.\n"
                "The same procedure was repeated for each observation.")
        for n, (prefix, suffix) in enumerate([
            ("A B S T R A C T\nCommunicated by an editor\nKeywords:\nPosition\nRobotics\n", "\n1. Introduction"),
            ("Abstract\nArticle history:\nReceived 8 June\nKeywords:\nRobotics\n", "\nContents\n1 Introduction"),
            ("Abstract: ", "\nIndex\nTerms—position"),
            ("Abstract—", "\nNote to Practitioners—Other details."),
            ("Abstract\n", "\n1 |\nIntroduction\nThe paper starts here."),
            ("Abstract\n", "\n1\u2003Introduction"),
        ]):
            self.library.add({"id": str(n), "title": "Study"}, [prefix + body + suffix])
            self.assertEqual(self.library.outline(str(n))["abstract"]["text"], body)

    def test_abstract_rejects_incidental_words_and_interrupted_text(self):
        self.library.add({"id": "01", "title": "Study"}, [
            "The experiments\nabstract visual features for a new procedure.\n1 Introduction",
            "Abstract—The device tracks the measured position of the\narXiv:1234.01234",
            "ABSTRACT\nCommunicated by an associate editor\nKeywords:\nMotion\n1. Introduction\nBody.",
            "Abstract: This abstract is too late in the document.\nKeywords: test"])
        self.assertIsNone(self.library.outline("01")["abstract"])

    def test_abstract_retains_counts_lists_and_wrapped_prose(self):
        body = ("Our collection includes over\n1 million examples. We estimate the following:\n"
                "1) the direction and 2) the amplitude. Given the\nbackground, we find consistent trends.")
        self.library.add({"id": "01", "title": "Study"}, ["Abstract—" + body + "\nI. INTRODUCTION"])
        self.assertEqual(self.library.outline("01")["abstract"]["text"], body)

    def test_author_footer_does_not_turn_a_partial_abstract_into_a_complete_one(self):
        self.library.add({"id": "01", "title": "Test"}, [
            "Abstract\nThe results on the proposed controller show a significant\n"
            "1Example University, London\nimprovement over prior work.\n1. Introduction"])
        self.assertIsNone(self.library.outline("01")["abstract"])
        body = "We studied performance on a new test set."
        self.library.add({"id": "02", "title": "Test"}, [
            "Abstract\n" + body + "\n‡Project Lead. *Equal contribution.\n9th Conference on Experiments"])
        self.assertEqual(self.library.outline("02")["abstract"]["text"], body)

    def test_bookmark_title_file_order_and_page_coordinates(self):
        source = self.root / "study.pdf"
        with pymupdf.open() as doc:
            p = doc.new_page()
            p.insert_text((55, 180), "Controller synthesis")
            p.insert_text((55, 208), "Lower paragraph is first in file order.")
            p.insert_text((345, 100), "Upper paragraph is second.")
            doc.set_toc([[1, "Controller synthesis", 1]])
            doc.save(source)
        key = self.library.import_pdf(source)["id"]
        outline = self.library.outline(key)
        self.assertEqual(outline["sections"][0]["title"], "Controller synthesis")
        page = self.library.outline(key, 1)
        parts = [self.library.read(key, block=p["block_id"]) for p in page["blocks"]]
        self.assertEqual([p["kind"] for p in parts], ["heading", "paragraph", "paragraph"])
        self.assertGreater(parts[1]["bbox"][1], parts[2]["bbox"][1])
        raw = self.library.read(key)["pages"][0]["text"]
        for part in parts:
            self.assertEqual(part["text"], raw[part["start"]:part["end"]])
        Path(self.library.get(key)["file_path"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "original PDF"):
            self.library.outline(key)

    def test_mixed_case_headings_without_bookmarks(self):
        for key, titles in (("0001", ["I. Introduction", "II. Methods", "V. Conclusion"]),
                            ("0002", ["1. introduction", "2. results", "3. conclusion"])):
            self.library.add({"id": key, "title": "Study"},
                             ["\nText.\nB. Smith is with the School of Engineering\n".join(titles)])
            sections = self.library.outline(key)["sections"]
            self.assertEqual([s["title"] for s in sections], titles)
            self.assertEqual([s["level"] for s in sections], [1, 1, 1])

    def test_section_directory_matches_method_boundaries(self):
        pages = ["引言\n动机。\n方法论\n设计。\n（一）参数\n参数选择。",
                 "继续说明。\n（二）步骤\n执行步骤。", "结果\n比较。"]
        self.library.add({"id": "m", "title": "Study"}, pages)
        sections = self.library.outline("m", sections_only=True)["sections"]
        self.assertEqual([(s["title"], s["page"], s["end_page"]) for s in sections],
                         [("引言", 1, 1), ("方法论", 1, 2), ("（一）参数", 1, 2), ("（二）步骤", 2, 2), ("结果", 3, 3)])
        method = self.library.read("m", section=sections[1]["section_id"])
        self.assertEqual([p["text"] for p in method["pages"]], [pages[0][pages[0].index("方法论"):], pages[1]])
        self.assertIsNone(method["next_page"])

    def test_numeric_rows_are_not_sections_and_long_sections_are_paged(self):
        pages = ["1 Introduction\n20 FPS\n78.2 Accuracy\n2 Methods\nUnlabeled text"] + ["More"]*23
        self.library.add({"id": "0001", "title": "Study"}, pages)
        info = self.library.outline("0001")
        self.assertIsNone(info["abstract"])
        self.assertEqual([s["title"] for s in info["sections"]], ["1 Introduction", "2 Methods"])
        section = info["sections"][1]["section_id"]
        first = self.library.read("0001", section=section)
        self.assertEqual(first["next_page"], 21)
        tail = self.library.read("0001", section=section, first=first["next_page"])
        self.assertEqual(len(tail["pages"]), 4)
        self.assertIsNone(tail["next_page"])

    def test_chinese_headings_and_inline_visual_references(self):
        self.library.add({"id": "01", "title": "Study"}, [
            "1 工程研究院, 北京 100000\n0 引言\n1研究方法\n2号单元\n2 实验结果\n参考文献"])
        headings = self.library.outline("01")["sections"]
        self.assertEqual([s["title"] for s in headings], ["0 引言", "1研究方法", "2 实验结果", "参考文献"])
        self.library.add({"id": "02", "title": "Study"}, [
            "一、试验设计\n（一）实验对象\n二、结果与讨论\n第一章 绪论\n第二节 实验方法"])
        self.assertEqual([s["level"] for s in self.library.outline("02")["sections"]], [1, 2, 1, 1, 2])
        self.assertEqual(list(references("如图1所示，见表２。由式（3）可得。")),
                         [("figure", "1"), ("table", "2"), ("formula", "(3)")])
        self.assertEqual(list(references("（一）实验对象（2024）\nmyTable1 Fig. 2nd")), [])

    def test_fragmented_rules_and_grouped_equations(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            for y in (72, 105, 130):
                for x in (60, 160, 260):
                    page.draw_rect((x, y, x+100, y+1), fill=(0, 0, 0))
            box = ruled_table(page, pymupdf.Rect(160, 40, 260, 54))
            self.assertLessEqual(box.x0, 60)
            self.assertGreaterEqual(box.x1, 360)
            for y, label in [(230, "(16)"), (270, "(17)")]:
                page.insert_text((330, y), label)
            equations_found = list(equations(page, [pymupdf.Rect(60, 210, 350, 286)]))
            self.assertEqual([label for _, label in equations_found], ["(16)", "(17)"])
            self.assertLessEqual(equations_found[0][0].y1, equations_found[1][0].y0)

    def test_wrapped_bookmark_caption_and_continuation_after_a_figure(self):
        path = self.root / "wrapped.pdf"
        with pymupdf.open() as doc:
            p = doc.new_page()
            p.insert_text((70, 75), "I. INTRODUCTION")
            p.insert_text((70, 740), "The signal travels from the sensor to the")
            p = doc.new_page()
            p.insert_text((70, 75), "Fig. 1. The signal path")
            p.insert_text((70, 130), "controller that drives both actuators.")
            p.insert_text((70, 170), "II. Design of the")
            p.insert_text((110, 190), "feedback controller")
            p.insert_text((80, 260), "TABLE I", fontsize=8)
            p.insert_text((72, 271), "COMPARISON OF TWO", fontsize=8)
            p.insert_text((77, 282), "CONTROLLERS.", fontsize=8)
            doc.set_toc([[1, "Introduction", 1], [1, "Design of the feedback controller", 2]])
            doc.save(path)
        key = self.library.import_pdf(path)["id"]
        sections = self.library.outline(key)["sections"]
        self.assertEqual(sections[-1]["title"], "II. Design of the feedback controller")
        last = self.library.outline(key, 1)["blocks"][-1]
        before = self.library.read(key, block=last["block_id"])
        after = self.library.read(key, block=before["continues_to"]["block_id"])
        self.assertEqual(after["continued_from"]["block_id"], before["block_id"])
        self.assertEqual(after["page"], 2)
        self.assertTrue(after["text"].startswith("controller"))
        blocks = self.library.outline(key, 2)["blocks"]
        self.assertEqual(blocks[-1]["preview"], "TABLE I COMPARISON OF TWO CONTROLLERS.")
        self.assertEqual(blocks[-2]["kind"], "heading")

    def test_fragmented_equation_keeps_both_sides_and_excludes_other_column(self):
        with pymupdf.open() as doc:
            p = doc.new_page()
            p.insert_text((50, 80), "The model follows from (4).")
            for x, text in [(310, "A ="), (330, "x +"), (350, "y"), (365, "(5)")]:
                p.insert_text((x, 80), text)
            matches = list(equations(p, []))
            self.assertEqual([label for _, label in matches], ["(5)"])
            self.assertAlmostEqual(matches[0][0].x0, 310)
            self.assertGreater(matches[0][0].x1, 365)

    def test_original_rotated_page_and_explicit_crop(self):
        source = self.root / "rotated.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=200, height=300)
            page.draw_rect((20, 30, 80, 60), color=None, fill=(1, 0, 0))
            page.set_rotation(90)
            doc.save(source)
        key = self.library.import_pdf(source)["id"]
        output = self.root / "crop.png"
        result = self.library.view(key, page=1, clip=(20, 30, 80, 60), output=output)
        self.assertEqual((result["width"], result["height"]), (90, 180))
        self.assertEqual(pymupdf.Pixmap(result["image"]).pixel(45, 90), (255, 0, 0))
        with self.assertRaises(FileExistsError):
            self.library.view(key, page=1, output=output)
        for clip in ((1, 1, 1, 3), (-2, 0, 10, 10), (1, 2, 3, float("inf"))):
            with self.assertRaises(ValueError):
                self.library.view(key, page=1, clip=clip)
        with self.assertRaises(ValueError):
            self.library.view(key, region="another:page:1:region:1")

    def test_image_only_region_can_be_viewed_without_text(self):
        source = self.root / "image.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=240, height=240)
            picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 120, 80), False)
            picture.clear_with(50)
            page.insert_image((60, 80, 180, 160), pixmap=picture)
            doc.save(source)
        key = self.library.import_pdf(source)["id"]
        index = self.library.outline(key, 1)
        self.assertEqual(index["blocks"], [])
        region, = index["regions"]
        self.assertEqual(region["kind"], "figure")
        result = self.library.view(key, region=region["region_id"], output=self.root / "figure.png")
        self.assertEqual(result["bbox"], region["bbox"])
        self.assertEqual(result["evidence_id"], f"{key}:page:1")
        self.assertTrue(Path(result["image"]).is_file())

    def test_retrieve_formula_and_read_reference_resolve_the_same_image(self):
        path = self.root / "balance.pdf"
        with pymupdf.open() as doc:
            p = doc.new_page()
            p.insert_text((72, 72), "I. RESULTS")
            p.insert_text((72, 130), "Equation (5) describes the balance between both forces.")
            p.insert_text((140, 190), "a = b + c     (5)")
            doc.save(path)
        key = self.library.import_pdf(path)["id"]
        page = self.library.outline(key, 1)
        part = next(b for b in page["blocks"] if "describes" in b["preview"])
        reference = self.library.read(key, block=part["block_id"])["regions"][0]
        result = self.library.retrieve("Equation (5)", papers=[key], evidence=1)["results"][0]
        hit = result["evidence"][0]
        self.assertEqual(reference["region_id"], hit["region_id"])
        view = self.library.view(key, region=hit["region_id"], output=self.root / "equation.png")
        self.assertEqual(view["label"], "(5)")
