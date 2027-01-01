"""Verify imports using new article headings, dates and author lists on each run."""
from pathlib import Path
import random
import secrets
import tempfile
import unittest

import pymupdf

from papermaster.bibliography import embedded_title, publication_metadata
from papermaster.library import Library, extract_pdf, title_key


class BibliographyTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        self.library = Library(self.root / "library")

    def test_generated_article_layouts(self):
        seed = secrets.randbits(64)
        rng = random.Random(seed)
        for i in range(24):
            zh, cover = i % 2 == 0, i % 3 == 0
            year = rng.randrange(1991, 2027)
            size = rng.randrange(16, 24)
            if zh:
                venue = rng.choice(["控制工程学报", "精密测量", "工程力学"])
                header = f"第 {rng.randrange(10, 88)} 卷 第 3 期\n{' '.join(venue)}\n{year} 年 4 月"
                title = [rng.choice(["变负载下的", "基于稀疏观测的", "面向工业机器人的"]),
                         rng.choice(["多关节轨迹规划", "运动控制方法研究", "传感器测量误差分析"])]
                authors = rng.sample(["赵宁", "方晓明", "陈雨", "王立群", "郑一鸣"], rng.randrange(2, 5))
                names = "，".join(a + "１，２" for a in authors)
                body = "（某大学，实验室）\n摘要：本文研究不同负载下工业机械臂运动轨迹的跟踪性能和控制效果。\n关 键 词：控制方法；误差分析"
                keywords = ["控制方法", "误差分析"]
            else:
                venue = rng.choice(["Journal of Testing", "Journal of Measurements", "Applied Control"])
                header = f"{venue}, VOL. 12, NO. 3, APRIL {year}"
                title = [rng.choice(["Reliable Tracking", "Learning Control", "Model Selection"]),
                         rng.choice(["for Variable Loads", "in Experimental Robotics", "in Closed Loops"])]
                authors = rng.sample(["Joe Stone", "Alice Lee", "John B. Doe", "Lee Tan", "Amy Huang"], rng.randrange(2, 5))
                names = ", ".join(a + "1" for a in authors[:-1]) + " and " + authors[-1] + "2"
                body = ("Department of Science, Example University\nAbstract: We measure tracking errors in closed loops.\n"
                        "Index Terms-Tracking, model\nselection, control.\n1. Introduction")
                keywords = ["Tracking", "model selection", "control"]
            with self.subTest(seed=seed, iteration=i, title=title):
                path = self.root / f"paper-{i}.pdf"
                with pymupdf.open() as pdf:
                    if cover:
                        pdf.new_page().insert_text((48, 66), "您可能感兴趣的其他文章\n文献汇编 1988 年 第 2 期", fontname="china-s")
                    page = pdf.new_page()
                    font = "china-s" if zh else "helv"
                    page.insert_text((50, 36), header, fontname=font, fontsize=9)
                    y = rng.randrange(104, 150)
                    for line in title:
                        page.insert_text((50, y), line, fontname=font, fontsize=size)
                        y += size + 5
                    page.insert_text((50, y), names, fontname=font, fontsize=11)
                    page.insert_text((50, y+30), body, fontname=font, fontsize=9)
                    page.insert_text((50, 680), "Received: 1985. Copyright 1986. References (1981).")
                    pdf.set_metadata({"title": "Microsoft Word - incorrect title", "author": "Other Editor"})
                    pdf.save(path)
                    original = page.get_text()
                identifier = self.library.import_pdf(path)["id"]
                result = self.library.get(identifier)
                self.assertEqual(title_key(result["title"]), title_key("".join(title)))
                self.assertEqual(result["authors"], authors)
                self.assertEqual(result["venue"], venue)
                self.assertEqual(result["year"], year)
                self.assertEqual(result["metadata"]["keywords"], keywords)
                self.assertEqual(result["metadata"]["metadata_evidence"]["authors"]["page"], 1 + cover)
                self.assertEqual(self.library.read(identifier, 1 + cover)["pages"][0]["text"], original)

    def test_verified_publication_information_and_manual_precedence(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((40, 40), "Journal of Measurement, VOL. 4, MAY 2025")
            page.insert_text((40, 94), "Control With Random Noise", fontsize=19)
            page.insert_text((40, 120), "Lee Tan, Fang Chen\nExample University")
            page.insert_text((40, 170), "Published online: 12 June 2024\narXiv:2301.12345v2  [cs.RO]  1 May 2023")
            pdf.set_xml_metadata("""<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
                xmlns:prism="http://prismstandard.org/namespaces/basic/3.0/">
                <prism:publicationName>Journal of Measurement</prism:publicationName>
                <prism:coverDisplayDate>May 2025</prism:coverDisplayDate></rdf:RDF>""")
            data = pdf.tobytes()
        _, record = extract_pdf(data, supplied={})
        self.assertEqual(record["year"], 2025)
        self.assertEqual(record["metadata_evidence"]["year"]["source"], "issue_date")
        self.assertEqual(record["venue"], "Journal of Measurement")
        self.assertEqual(publication_metadata("<bad>"), {})
        path = self.root / "example.pdf"
        path.write_bytes(data)
        manual = {"title": "Selected title", "authors": [], "venue": "Edited Journal", "year": None,
                  "metadata_evidence": {"title": {"page": 2}}}
        result = self.library.get(self.library.import_pdf(path, manual)["id"])
        for field in manual:
            self.assertEqual(result["metadata"][field], manual[field])

    def test_title_preserves_mathematical_digits_and_drops_footnote_markers(self):
        title = "Tracking CO<sub>2</sub> in m<sup>3</sup> <sup>*</sup>"
        self.assertEqual(embedded_title(title, title_key("Tracking CO2 in m3")), "Tracking CO₂ in m³")

    def test_reject_templates_and_incidental_dates(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((35, 44), "JOURNAL OF LATEX CLASS FILES, VOL. 14, NO. 8, AUGUST 2021")
            page.insert_text((35, 104), "Estimation of Sensor Errors", fontsize=19)
            page.insert_text((35, 146), "School of Engineering\nReceived 2019\nCopyright 2020\nReferences\nSmith 2014")
            pdf.set_metadata({"title": "Untitled", "author": "Template Editor"})
            _, fields = extract_pdf(pdf.tobytes(), supplied={})
        self.assertEqual(fields["title"], "Estimation of Sensor Errors")
        for name in ("authors", "year", "venue"):
            self.assertNotIn(name, fields)

    def test_reconcile_embedded_authors_with_the_printed_byline(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((40, 90), "Control of Flexible Structures", fontsize=18)
            page.insert_text((40, 120), "Lara Hall, Anna Wu, Martin Grüber", fontsize=11)
            page.insert_text((40, 144), "martin.gruber@example.org", fontsize=9)
            pdf.set_metadata({"author": "Anna Wu; Martin Grüber; Lara Hall"})
            _, record = extract_pdf(pdf.tobytes(), supplied={})
            self.assertEqual(record["authors"], ["Lara Hall", "Anna Wu", "Martin Grüber"])
            pdf.set_metadata({"author": "Anna Wu; Lara Hall; Martin Gruber"})
            _, record = extract_pdf(pdf.tobytes(), supplied={})
            self.assertEqual(record["authors"], ["Lara Hall", "Anna Wu", "Martin Grüber"])
            self.assertEqual(record["metadata_evidence"]["authors"]["source"], "page_byline")

    def test_membership_line_before_the_last_author_and_labeled_identifier(self):
        suffix = secrets.randbelow(9000000) + 1000000
        doi = f"10.1109/TMECH.2024.{suffix}"
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((36, 40), "IEEE/ASME TRANSACTIONS ON MECHATRONICS, VOL. 30, NO. 2, APRIL 2025")
            page.insert_text((36, 90), "Control of Elastic Couplings", fontsize=19)
            page.insert_text((36, 130), "Alex Chen, Member, IEEE, Jane Park\n, Life Fellow, IEEE,\nand May J. Hall")
            page.insert_text((36, 200), "Abstract: Test data.\nAnother citation: 10.1109/EXAMPLE.2024.1111111")
            page.insert_text((36, 700), "Digital Object Identifier " + doi)
            data = pdf.tobytes()
            page.insert_text((36, 720), "Digital Object Identifier 10.1109/OTHER.2021.1234567")
            _, ambiguous = extract_pdf(pdf.tobytes(), supplied={})
        _, fields = extract_pdf(data, supplied={})
        self.assertEqual(fields["authors"], ["Alex Chen", "Jane Park", "May J. Hall"])
        self.assertEqual(fields["doi"], doi.lower())
        self.assertEqual(fields["version_type"], "published")
        self.assertNotIn("doi", ambiguous)
        self.assertNotIn("version_type", ambiguous)
        _, supplied = extract_pdf(data, supplied={"doi": "10.1234/manual", "version_type": "accepted"})
        self.assertNotIn("doi", supplied)
        self.assertNotIn("version_type", supplied)

    def test_preprint_version_and_keyword_search_preserve_manual_fields(self):
        path = self.root / "article.pdf"
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((40, 90), "Robust Position Estimation", fontsize=18)
            page.insert_text((40, 150), "arXiv:2211.12345v3  [cs.RO]  14 May 2024")
            pdf.save(path)
        identifier = self.library.import_pdf(path, {"keywords": ["传感器漂移"]})["id"]
        result = self.library.get(identifier)
        self.assertEqual(result["venue"], "arXiv")
        self.assertEqual(result["year"], 2024)
        self.assertEqual(result["version_type"], "preprint")
        self.assertEqual(result["metadata"]["source_urls"], ["https://arxiv.org/abs/2211.12345"])
        self.assertEqual(result["metadata"]["metadata_evidence"]["year"]["source"], "preprint_version")
        self.assertEqual(self.library.search("传感器漂移", scope="metadata", phrase=True)["total"], 1)
        self.assertNotIn("keywords", result["metadata"]["metadata_evidence"])

    def test_identifier_evidence_preserves_supplied_publisher_and_source(self):
        with pymupdf.open() as pdf:
            page = pdf.new_page()
            page.insert_text((36, 80), "Control of Elastic Couplings", fontsize=19)
            page.insert_text((36, 140), "arXiv: 2211.12345v3 [cs.RO] 14 May 2024")
            page.insert_text((36, 170), "https://doi.org/10.1234/Example")
            _, fields = extract_pdf(pdf.tobytes(), supplied={"venue": "Journal of Control",
                "source_urls": ["https://example.org/publication"], "version_type": "published"})
        self.assertEqual(fields["metadata_evidence"]["arxiv"]["identifier"], "2211.12345")
        self.assertEqual(fields["doi"], "10.1234/example")
        self.assertNotIn("source_urls", fields)
        self.assertNotIn("version_type", fields)
        self.assertNotIn("venue", fields)

    def test_cross_page_chinese_text_retains_original_positions(self):
        text = "在多种外部环境下通过变负载测试发现，轨迹跟\n踪 误差随着负载变化而"
        next_text = "逐渐减小，在静态情况下控制效果稳定。"
        self.library.add({"id": "0001", "title": "Experiment"}, [text, next_text, next_text])
        self.assertEqual(self.library.search("跟踪误差", phrase=True, scope="fulltext")["total"], 1)
        first = self.library.outline("0001", 1)["blocks"][0]["block_id"]
        before = self.library.read("0001", block=first)
        self.assertEqual(before["text"], text)
        after = self.library.read("0001", block=before["continues_to"]["block_id"])
        self.assertEqual(after["continued_from"]["block_id"], first)
        self.assertNotIn("continues_to", after)
        self.assertEqual(after["text"], next_text)
