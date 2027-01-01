"""Locate sections and paragraphs in the stored text of physical pages."""
from contextlib import nullcontext
from pathlib import Path
import re
import unicodedata

from .library import HAN_GAP, open_pdf


ENGLISH_LABEL = r"[^\S\n]*".join("abstract")
ABSTRACT = re.compile(
    rf"(?im)^[^\S\n]*(?:【\s*摘\s*要\s*】|\[\s*摘\s*要\s*\]|(?:摘\s*要|{ENGLISH_LABEL})(?=[\s.:：—–−-]|$))"
    r"[\s.:：—–−-]*")
END_ABSTRACT = re.compile(
    r"(?im)(?:^|(?<=[。！？]))[^\S\n]*(?:(?:[【\[]\s*)?[关關]\s*[键鍵]\s*[词詞]|中[图圖](?:法)?分[类類][号號]|文献标[识志]码)|"
    r"(?<=[.!?])[^\S\n]+(?:key[ -]*words?|index terms)\s*[:—]|"
    r"^[^\S\n]*(?:key[\s-]*words?\b|index\s+terms\b|note\s+to\s+practitioners\b|"
    r"(?:[01I][.)、]?\s*(?:\|\s*)?|一、\s*)?(?:[il]ntroduction\b|引\s*言|[绪緒]\s*[论論]|background[.:]?\s*$)|"
    r"abstract\s*[:：—]|contents\s*$|proceedings of the \d|& \d{4} (?:Elsevier|.{0,24}Published by)|"
    r"acknowledg[e]?ments?\b|no[ t]e[ \t]*[:：]|copyright\b|©|arXiv:|(?:fig(?:ure)?\.?|table)\s+\d+[.:]|"
    r"1\.?\s+(?-i:[A-Z])[^\n.]{0,65}$|received(?:\s*:|\s+\d)|manuscript received|"
    r"\d{1,2}(?:st|nd|rd|th) conference on\b|(?:B )?corresponding author|correspondence to\b|"
    r"[∗*†‡⋆$]+\s*(?::|equal\b|both authors|these authors|e-?mail:|"
    r"this work|work (?:was )?(?:done|performed)|corresponding author|project lead(?:er)?s?\b)|"
    r"1(?-i:[A-Z][a-z])(?=[^\n]{0,55}(?:University|Institute|Department|Laboratory| 2(?-i:[A-Z])))|"
    r"[A-Z][a-z -]{1,45} (?:is|are) with the (?:school|department|university|institute)\b|"
    r"supplementary (?:video|material)|additional material|CCS concepts|ACM reference format)")
ARTICLE_INFO = re.compile(r"(?i)(?:article history|communicated by|dataset link|key\s*words?\s*[:：])")
KEYWORD_LINE = re.compile(r"(?im)^key[^\S\n]*words?\s*[:：][^\n]*\n")
CHINESE_HEADING = r"引言|绪论|緒論|方法|方法论|方法设计|研究方法|实验方法|材料与方法|结果|实验结果|结果与讨论|讨论|结论|結論|参考文献|參考文獻"
COMMON = re.compile(r"(?i)(?:introduction|related work|background|materials and methods|methods?|"
                    r"methodology|experiments|results(?: and discussion)?|discussion|conclusions?|"
                    r"references|bibliography|acknowledg[e]?ments?|appendix(?: [A-Z])?|"
                    rf"{CHINESE_HEADING})[.:：]?")
CHINESE_NUMBERED = re.compile(r"([一二三四五六七八九十]+、|（[一二三四五六七八九十]+）|"
                              r"第[一二三四五六七八九十\d]+[章节])\s*[^，。；：！？]{0,60}$")
NUMBERED = re.compile(r"(?P<label>\d{1,2}(?:\s*[.·]\s*\d{1,2}){0,3}|[IVXL]{1,6}\.|[A-Z]\.)"
                      rf"\.?(?:\s+|(?=(?:{CHINESE_HEADING})$))(?P<name>[A-Za-z\u4e00-\u9fff][^\n]{{1,100}})$")
CAPTION = re.compile(r"^(Fig(?:ure)?\.?|Table|Tab\.|图|表)\s*([A-Z]?\d+(?:[.-]\d+)*|[IVXL]+)"
                     r"(?=$|[.:：、\s])", re.I)
MENTION = re.compile(r"(?i)(?<![a-z0-9_])(fig(?:ure)?s?\.?|tables?|tab\.|图|表)\s*"
                     r"((?:[A-Z]?\d+(?:[.-]\d+)*|[IVXL]+)(?:\s*(?:,|and|&|、)\s*(?:\d+|[IVXL]+))*)(?![a-z0-9_])")
EQUATION = re.compile(r"[(（]\d+(?:\.\d+)*[a-z]?[)）]")


def references(text):
    for match in MENTION.finditer(text):
        kind = "table" if match[1].lower().startswith(("tab", "表")) else "figure"
        for number in re.split(r"\s*(?:,|and|&|、)\s*", match[2], flags=re.I):
            yield kind, unicodedata.normalize("NFKC", number.upper())
    for match in EQUATION.finditer(text):
        if (match[0] == text or (match[0].startswith("(") and len(match[0]) < 6)
                or (match.end() == len(text) and "=" in text)
                or re.search(r"(?i)(?:eq\.?|equation|式)\s*$", text[:match.start()])):
            yield "formula", unicodedata.normalize("NFKC", match[0])


def key(text):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", text).casefold())


def location(identifier, row, start, end):
    return {"page": row["number"], "evidence_id": f"{identifier}:page:{row['number']}",
            "start": start, "end": end, "text_source": row["text_source"]}


def source_abstract(identifier, rows):
    """Only return a bounded span of author text. Keep the catalog abstract independent."""
    for row in rows[:3]:
        text = row["text"]
        for marker in ABSTRACT.finditer(text):
            start = marker.end()
            if marker[0].strip() == "abstract" and "\n" not in marker[0]:
                continue
            # Some two-column journals emit the article information before the abstract body.
            if ARTICLE_INFO.match(text, start):
                keywords = KEYWORD_LINE.search(text, start, start + 800)
                if not keywords:
                    continue
                start = keywords.end()
                for line in text[start:start + 800].splitlines(keepends=True):
                    if len(line.strip()) >= 60 or END_ABSTRACT.match(text, start):
                        break
                    start += len(line)
                if not re.match(r"[A-Z]", text[start:start+1]):
                    continue
            stop = END_ABSTRACT.search(text, start)
            end = stop.start() if stop else len(text)
            body = text[start:end].rstrip()
            # Remove detached plot labels between the final sentence and the first figure caption.
            if stop and re.match(r"(?i)fig", stop[0].strip()):
                labels = re.search(r"(?<=[.。!?])(?:\n[^\n]{1,32}){3}", body)
                if labels:
                    body = body[:labels.start()]
            if not 25 <= len(body) <= 3200:
                continue
            if not stop or re.match(r"(?i)\s*(?:arxiv:|[*∗†‡⋆$]|proceedings of|(?:B )?correspond|fig|"
                                    r"\d+(?:st|nd|rd|th) conference on|1[A-Z][a-z])", stop[0]):
                if body[-1] not in ".。．!?！？" and not re.search(r"https?://\S+$", body):
                    continue
            return location(identifier, row, start, start + len(body)) | {"text": body}
    return None


def abstract_text(text):
    """Reflow display text separately from the original page and character offsets."""
    text = re.sub(r"(?<=[\u3400-\u9fff，。；、：！？])\s*\n\s*(?=[\u3400-\u9fff])", "", text)
    text = re.sub(r"(?<=\w)-\s*\n\s*(?=\w)", "-", text)
    return " ".join(HAN_GAP.sub("", text).split())


def headings(identifier, rows, bookmarks):
    titles = {}
    root = len(bookmarks) > 1 and sum(level == 1 for level, _, _ in bookmarks) == 1
    for level, title, number in bookmarks:
        if not root or level > 1:
            titles.setdefault(number, {})[key(title)] = level - int(root)
    sections = []
    chapter = 0
    references = False
    roman = any(re.search(r"(?m)^I\.\s+(?:INTRODUCTION|Introduction)\s*$", r["text"]) for r in rows[:3])
    for row in rows:
        page = row["number"]
        lookup = titles.get(page, {})
        lines = list(re.finditer(r"\S[^\n]*", row["text"]))
        consumed = 0
        for i, line in enumerate(lines):
            title = line.group().rstrip()
            if line.start() < consumed or len(title) > 125:
                continue
            end = line.start() + len(title)
            following = i+1
            if re.fullmatch(r"(?:\d+(?:\.\d+)*|[IVXL]+|[A-Z])[.)]?", title) and i+1 < len(lines):
                title += " " + lines[i+1].group().rstrip()
                end = lines[i+1].end()
                following += 1
            if not 2 <= len(title) <= 125:
                continue
            match = NUMBERED.fullmatch(title)
            level = lookup.get(key(title))
            if match:
                level = level or lookup.get(key(match["name"]))
            # Match a wrapped bookmark before considering the first line alone.
            if lookup and not level and (match or title[0].isupper()):
                for tail in lines[following:following+2]:
                    joined = " ".join(row["text"][line.start():tail.end()].split())
                    numbered = NUMBERED.fullmatch(joined)
                    level = lookup.get(key(joined)) or (lookup.get(key(numbered["name"])) if numbered else None)
                    if level:
                        title, end, match = joined, tail.end(), numbered
                        break
            if references and not level and not re.match(r"(?i)appendix|附录", title):
                continue
            if (not level and COMMON.fullmatch(title) and not title.endswith(".") and not title.islower()
                    and (len(bookmarks) < 4 or key(title) in {"references", "bibliography", "introduction"})):
                level = 1
            if not level and (numbered := CHINESE_NUMBERED.fullmatch(title)):
                level = 2 if numbered[1].endswith(("）", "节")) else 1
            if match and not level:
                name = match["name"]
                label = match["label"]
                if name[0].islower() and not COMMON.fullmatch(name) and name != "lntroduction":
                    continue
                if re.search(r"\b(?:is|are|was|were) (?:affiliated )?with\b", name):
                    continue
                if re.search(r"[.;,:。；，：]$|https?://|[=<>@%×→“”\[\]，。]|: |,\s*[\u4e00-\u9fff]+\s+\d{6}$", name):
                    continue
                if not re.search(r"[a-zA-Z]{3}|[\u4e00-\u9fff]{2}", name):
                    continue
                if label.endswith("."):
                    if re.fullmatch(r"[IVXL]+\.", label) and (roman or name.isupper() or len(label) > 2
                                                              or COMMON.fullmatch(name)):
                        level = 1
                    elif sections and len(label) == 2 and label[0] in "ABCDEFGH":
                        level = 2
                elif not roman:
                    numbers = [int(x) for x in re.split(r"[.·]", label)]
                    if end > line.end() and not level and not COMMON.fullmatch(name) and len(name) < 10:
                        continue
                    if label == "0" and not chapter and COMMON.fullmatch(name):
                        level = 1
                    elif len(numbers) == 1 and numbers[0] == chapter + 1:
                        level = 1
                    elif len(numbers) > 1 and numbers[0] == chapter and chapter and max(numbers[1:]) <= 25:
                        level = len(numbers)
            if not level:
                continue
            if (match and not lookup and title.isupper() and len(title) >= 32
                    and following < len(lines)):
                tail = lines[following]
                if (re.fullmatch(r"[A-Z][A-Z -]{2,30}", tail[0].strip()) and not COMMON.fullmatch(tail[0])
                        and not CAPTION.match(tail[0]) and not re.search(r"\n\s*\n", row["text"][end:tail.start()])):
                    title, end = title+" "+tail[0].strip(), tail.end()
            if match and match["label"].isdigit() and level == 1:
                chapter = int(match["label"])
            references = bool(re.fullmatch(r"(?i)references|bibliography|参考文献|參考文獻", title))
            consumed = end
            sections.append({"section_id": f"{identifier}:page:{page}:section:{line.start()}",
                             "level": level, "title": title, "page": page, "start": line.start(),
                             "end": end, "text_source": row["text_source"]})
    return sections


def blocks(identifier, row, page, sections, abstract):
    """Partition the exact source string. Only assign geometry to matching native text."""
    text = row["text"]
    cuts = {0, len(text)}
    boxes = []
    if page is not None and row["text_source"] == "file_order":
        import pymupdf
        cursor = 0
        for x0, y0, x1, y1, raw, *_ in page.get_text("blocks", flags=pymupdf.TEXTFLAGS_TEXT, sort=False):
            raw = raw.strip()
            start = text.find(raw, cursor) if raw else -1
            if start < 0:
                continue
            cursor = start + len(raw)
            boxes.append((start, cursor, [round(v, 2) for v in (x0, y0, x1, y1)]))
            cuts.add(start)
    cuts.update(m.end() for m in re.finditer(r"\n[ \t]*\n+|\n(?=(?:•|\d+\))\s)", text))
    boundaries = {s["start"]: s for s in sections if s["page"] == row["number"]}
    for section in boundaries.values():
        cuts.difference_update([n for n in cuts if section["start"] < n < section["end"]])
        cuts.update((section["start"], section["end"]))
    if abstract and abstract["page"] == row["number"]:
        cuts.update((abstract["start"], abstract["end"]))
    section_id = next((s["section_id"] for s in reversed(sections) if s["page"] < row["number"]), None)
    ordered = sorted(cuts)
    result = []
    for a, b in zip(ordered, ordered[1:]):
        body = text[a:b].strip()
        if not body:
            continue
        start = a + len(text[a:b]) - len(text[a:b].lstrip())
        end = start + len(body)
        if start in boundaries:
            section_id = boundaries[start]["section_id"]
            kind = "heading"
        elif abstract and abstract["page"] == row["number"] and abstract["start"] <= start < abstract["end"]:
            kind = "abstract"
        else:
            kind = "caption" if CAPTION.match(body) else "paragraph"
        box = next((box for left, right, box in boxes if left <= start and end <= right), None)
        if kind == "heading" and not box:
            for left, right, rect in boxes:
                if left < end and right > start:
                    box = union(box, rect)
        if result and result[-1]["kind"] == "caption" and kind == "paragraph" and box:
            prior = result[-1]["bbox"]
            caption = result[-1]["text"]
            if (prior and box[1] >= prior[1]-2 and box[1]-prior[3] <= 5
                    and min(prior[2], box[2]) > max(prior[0], box[0])
                    and (CAPTION.fullmatch(caption.rstrip(".:")) or
                         caption[-1] not in ".?!。！？" and (body[0].islower() or caption.isupper() and body.isupper()))):
                result[-1].update(bbox=union(prior, box), end=end, text=text[result[-1]["start"]:end])
                continue
        # Keep a continued sentence together across a line wrap or column break.
        if result and kind == result[-1]["kind"] == "paragraph" and box and body[0].islower():
            previous = result[-1]
            prior = previous.get("bboxes", [previous["bbox"]])[-1]
            if (prior and len(previous["text"]) >= 30 and len(body) >= 12
                    and previous["text"][-1] not in ".?!;:。！？"
                    and text[previous["end"]:start].count("\n") <= 1
                    and (-3 <= box[1]-prior[3] <= 8 or box[0] > prior[2] and box[1] < prior[1])):
                previous.setdefault("bboxes", [prior]).append(box)
                previous.update(bbox=None, end=end, text=text[previous["start"]:end])
                continue
        result.append(location(identifier, row, start, end) | {
            "block_id": f"{identifier}:page:{row['number']}:block:{start}", "kind": kind,
            "section_id": section_id, "bbox": box, "text": body})
    return result


def union(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])] if a else b


def continuation_start(text):
    return text[0].islower() or "\u3400" <= text[0] <= "\u9fff"


def continuation(left, right):
    """Pair complete source spans without treating intervening captions as prose."""
    def prose(parts):
        for p in parts:
            if p["kind"] == "heading":
                return p
            if p["kind"] == "paragraph" and (len(p["text"]) >= 25 or
                                              len(re.findall(r"[\u3400-\u9fff]", p["text"])) >= 12):
                return p

    a, b = prose(reversed(left)), prose(right)
    if (a and b and a["kind"] == b["kind"] == "paragraph" and a["section_id"] == b["section_id"]
            and a["text"][-1] not in ".?!;:。！？；："
            and (b["text"][0].islower() or re.match(r"[\u3400-\u9fff，、][\u3400-\u9fff]", a["text"][-1] + b["text"][0]))):
        return a, b
    return None, None


def neighbors(parts, part, page, count, parts_on):
    """Keep links separate from the exact text and coordinates of each span."""
    links = {}
    if part["kind"] != "paragraph":
        return links
    if page > 1 and continuation_start(part["text"]):
        a, b = continuation(parts_on(page-1), parts)
        if b is part:
            links["continued_from"] = a
    if page < count and part["text"][-1] not in ".?!;:。！？；：":
        a, b = continuation(parts, parts_on(page+1))
        if a is part:
            links["continues_to"] = b
    # A figure or table may separate the last and first lines of two columns.
    for i, p in enumerate(parts):
        if not p["bbox"] or p["kind"] != "paragraph" or not continuation_start(p["text"]):
            continue
        for j in range(i-1, -1, -1):
            prev = parts[j]
            if prev["kind"] == "heading":
                break
            box = prev["bbox"]
            if box and box[2] < p["bbox"][0] and box[3] > p["bbox"][1]:
                a, b = continuation([prev], [p])
                if a is part:
                    links["continues_to"] = b
                if b is part:
                    links["continued_from"] = a
                break
            if box and box[0] >= p["bbox"][0]-10 and prev["kind"] == "paragraph" and len(prev["text"]) > 100:
                break
    return links


def reference(identifier, value, kind):
    match = re.fullmatch(re.escape(identifier) + r":page:([1-9]\d*):" + kind + r":\d+", value)
    if not match:
        raise ValueError(f"Use a {kind} identifier from outline for paper {identifier}.")
    return int(match[1])


def section_end(rows, sections, index):
    level = sections[index]["level"]
    stop = next((sections[i] for i in range(index+1, len(sections)) if sections[i]["level"] <= level), None)
    end = stop["page"] if stop else len(rows)
    if stop and not rows[end-1]["text"][:stop["start"]].strip():
        end -= 1
    return end, stop


def read_section(identifier, rows, sections, selected, first, last):
    index = next((i for i, s in enumerate(sections) if s["section_id"] == selected), None)
    if index is None:
        raise ValueError(f"Choose a section from outline for paper {identifier}.")
    section = sections[index]
    end, stop = section_end(rows, sections, index)
    first = section["page"] if first is None else first
    last = min(first+19, end) if last is None else last
    if not section["page"] <= first <= last <= end or last-first >= 20:
        raise ValueError(f"Choose up to 20 pages within this section ({section['page']} to {end}).")
    pages = []
    for row in rows[first-1:last]:
        number = row["number"]
        a = section["start"] if section["page"] == number else 0
        b = stop["start"] if stop and stop["page"] == number else len(row["text"])
        pages.append(location(identifier, row, a, b) | {"text": row["text"][a:b]})
    return {"section": section, "pages": pages, "next_page": last+1 if last < end else None}


def page_index(parts, visual):
    """Keep figure labels and table fragments out of the paragraph list."""
    from .regions import contains_block
    entries = []
    for part in parts:
        if part["kind"] == "paragraph" and any(contains_block(v, part) for v in visual):
            continue
        entries.append({"block_id": part["block_id"], "kind": part["kind"],
                        "preview": " ".join(part["text"].split())[:64]})
    for region in visual:
        if "caption" in region:
            region["caption"] = " ".join(region["caption"].split())[:96]
    return entries


def inspect_source(library, identifier, *, page=None, block=None, section=None, sections_only=False, first=None, last=None,
                   view=False, region=None, clip=None, output=None, visual_query=None):
    if block is not None:
        page = reference(identifier, block, "block")
    if region is not None:
        page = reference(identifier, region, "region")
    if view and page is None:
        raise ValueError("Choose a page or region to view.")
    with library.connect() as db:
        db.execute("BEGIN")
        doc = library._records(db, [identifier], ("id", "title", "file_path", "file_sha256")).get(identifier)
        if not doc:
            raise ValueError(f"Unknown document: {identifier}")
        library._document_fingerprint(doc)
        rows = db.execute("SELECT number,text,text_source FROM pages WHERE document_id=? ORDER BY number",
                          (identifier,)).fetchall()
    if page is not None and not 1 <= page <= len(rows):
        raise ValueError(f"Document has {len(rows)} extracted pages.")
    result = {"id": identifier, "title": doc["title"]}
    with open_pdf(Path(doc["file_path"])) if doc["file_path"] else nullcontext() as pdf:
        native = pdf[page-1] if pdf and page else None
        if view:
            from .regions import render
            result["evidence_id"] = f"{identifier}:page:{page}"
            if region is None:
                return result | render(native, output, clip=clip)
        sections = headings(identifier, rows, pdf.get_toc() if pdf else [])
        if sections_only:
            return result | {"page_count": len(rows), "sections": [
                {"section_id": s["section_id"], "title": s["title"], "level": s["level"],
                 "page": s["page"], "end_page": section_end(rows, sections, i)[0]}
                for i, s in enumerate(sections)]}
        if section is not None:
            return result | read_section(identifier, rows, sections, section, first, last)
        abstract = source_abstract(identifier, rows)
        if page is None:
            return result | {"page_count": len(rows), "abstract": abstract, "sections": sections}
        def parts_on(number):
            return blocks(identifier, rows[number-1], pdf[number-1] if pdf else None, sections, abstract)

        parts = parts_on(page)
        if block:
            for part in parts:
                if part["block_id"] == block:
                    if visual_query is None:
                        result.update(neighbors(parts, part, page, len(rows), parts_on))
                    if pdf:
                        from .regions import linked_regions
                        links = linked_regions(identifier, pdf, rows, parts_on, part, visual_query)
                        if links:
                            part["regions"] = links
                    return result | part
            raise ValueError(f"Choose a block from outline {identifier} --page {page}.")
        from .regions import bounds, coordinates, regions
        visual = regions(identifier, native, parts) if native is not None else []
        if view:
            selected = next((v for v in visual if v["region_id"] == region), None)
            if not selected:
                raise ValueError(f"Choose a region from outline {identifier} --page {page}.")
            return result | render(native, output, region=selected)
        return result | {"page": page, "evidence_id": f"{identifier}:page:{page}",
                         "bounds": coordinates(bounds(native)) if native else None,
                         "text_source": rows[page-1]["text_source"], "blocks": page_index(parts, visual),
                         "regions": visual}
