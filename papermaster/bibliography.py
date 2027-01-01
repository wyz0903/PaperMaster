"""Read bibliographic fields from the article heading and embedded publication metadata."""
import html
import re
import unicodedata
from xml.etree import ElementTree

from .library import LOCAL_PATH, title_key


HAN = r"[\u3400-\u9fff]"
YEAR = r"\b((?:19|20)\d{2})(?!\d)"
MEMBERSHIP = re.compile(r"(?i)(?:^|[, ]+)(?:Life )?(?:(?:Senior |Student |Graduate Student |Associate )?"
                        r"Member|Fellow),? IEEE\b")
DIGITS = {"sup": str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹"), "sub": str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")}
AFFILIATION = re.compile(
    r"(?i)@|https?://|\b(?:university|institute|college|department|school|laboratory|labs?|research|"
    r"center|centre|robotics|technolog\w*|engineering|academy|correspond\w*|equal|abstract|introduction|"
    r"keywords|received|published|preprint|anonymous|et al|authors?|arxiv|project|google|science|"
    r"universiteit|group|intelligence|learning|computing|systems|technologies|collective|dynamics|"
    r"foundation|inc|tech|incorporated|limited|solutions|[a-z]*lab|models?)\b|"
    r"大学|学院|研究所|实验室|摘\s*要|关键|引言|通讯作者")


def clean(value):
    return " ".join(unicodedata.normalize("NFKC", value).replace("\u00ad", "").split())


def cover_page(text):
    return (len(title_key(text)) < 12 or "您可能感兴趣的其他文章" in text
            or "Citation for published version (APA)" in text[:550]
            or "Document Version" in text[:300] and "Citation (APA)" in text[:600]
            or "Open Access added to" in text[:100] or "series editor" in text[:150] and len(text) < 450
            or len(text) < 900 and "Copyright may be transferred" in text)


def publication_metadata(xml):
    if not xml or "<!DOCTYPE" in xml or len(xml) > 1_000_000:
        return {}
    try:
        root = ElementTree.fromstring(xml)
    except (ElementTree.ParseError, ValueError):
        return {}
    fields = {}
    for node in root.iter():
        namespace, _, name = node.tag.partition("}")
        if "prismstandard.org/" in namespace and name in ("publicationName", "coverDisplayDate", "doi"):
            fields[name] = clean(node.text or "")
        elif "purl.org/dc/" in namespace and name in ("title", "creator"):
            fields[name] = [clean(s) for s in node.itertext() if s.strip()]
    return fields


def embedded_title(value, page):
    title = html.unescape(clean(value))
    title = re.sub(r"\s*<sup>[*†‡]+</sup>$", "", title)
    title = re.sub(r"<(sup|sub)>([0-9]+)</\1>", lambda m: m[2].translate(DIGITS[m[1]]), title)
    title = re.sub(r"</?(?:i|italic|sub|sup|b)>", "", title)
    if title_key(title) not in page:
        title = re.sub(r" \[[^]]+\]$", "", title)
    if (LOCAL_PATH.search(title) or re.search(r"(?i)^(?:pii:|proceedings of the\.\.|microsoft word|untitled)", title)
            or len(title_key(title)) < 6 or len(title) > 350 or title_key(title) not in page):
        return ""
    return title


def heading_lines(layout):
    """Order horizontal lines by position, giving small affiliation marks little weight."""
    rows = []
    for block in layout["blocks"]:
        for line in block["lines"]:
            if line["dir"][0] < 0.9:
                continue
            spans = line["spans"]
            text = clean("".join((" " if s["flags"] & 1 and re.match("[a-z]", s["text"]) else "")
                                 + s["text"] for s in spans))
            if text:
                size = max(spans, key=lambda s: len(s["text"].strip()))["size"]
                x, y, _, bottom = line["bbox"]
                rows.append((round((y + bottom) / 2), x, size, text))
    # Superscripts can shift the vertical center of adjacent names on the same baseline.
    result = []
    for y, x, size, text in sorted(rows):
        if result and y - result[-1][0] <= 2:
            y = result[-1][0]
        result.append((y, x, size, text))
    return sorted(result)


def heading(rows, height, embedded, journal):
    journal_key = title_key(journal)
    candidates = [(i, size) for i, (y, _, size, text) in enumerate(rows)
                  if y < height * .45 and (len(title_key(text)) >= 6 or text.endswith(":")
                                           or re.fullmatch(HAN + "{4,5}", text)) and title_key(text) != journal_key
                  and not (text.isascii() and text.isalpha() and len(text) < 16 and not text.isupper())
                  and not re.search(r"(?i)^(?:abstract\b|摘\s*要|www\.|https?://|preprint\b|"
                                   r"review article|research article|open access|contents lists|published as|"
                                   r"university of |.*research portal$|"
                                   r"journal homepage|doi\b)|\bvol\.\s*\d|第\s*\d+\s*卷", text)]
    if not candidates:
        return "", []
    largest = max(size for _, size in candidates)
    first, size = next(pair for pair in candidates if pair[1] >= .96 * largest)
    if first and rows[first][0] - rows[first-1][0] < size * .4 and rows[first-1][2] >= size * .8:
        first -= 1
    title, last = [], first
    for i in range(first, min(len(rows), first + 9)):
        y, _, font, text = rows[i]
        if title and not title[-1].endswith(":") and y > rows[last][0] and abs(font-size) < .1 and "," in text and names(text):
            break
        aligned = abs(rows[last][1] - rows[i][1]) < 2
        if y - rows[last][0] > size * (4 if aligned and font == size else 1.9):
            continue
        if re.match(r"(?i)^(?:abstract\b|摘\s*要|作者[ :])", text):
            break
        if title and title[-1].endswith(":") and size * .55 <= font < size and len(text) > 15:
            size = font
        if abs(font - size) <= .12 * size or (text.isupper() and font >= size * .78 and not re.search("[,∗]", text)):
            title.append(text)
            last = i
    value = re.sub(rf"(?<={HAN}) +(?={HAN})|(?<=-) +", "", " ".join(title))
    value = re.sub(r"^(?:题名|标题|Title)\s*:\s*", "", value)
    key = title_key(value)
    labeled = re.match(r"(?i)^(?:题名|标题|title)\s*:", rows[first][3])
    if ((size < 11.4 and not labeled and not (embedded and title_key(embedded) in key)) or len(value) > 330
            or "@" in value or sum(ch.isalpha() for ch in value) < 4 or re.search(r"[\x00-\x1f\ufffd]", value)):
        value = ""
    lines = []
    for y, _, font, text in rows[last+1:last+45]:
        if y >= rows[last][0] + height * .26 or re.match(r"(?i)^(?:abstract\b|摘\s*要|introduction\b)", text):
            break
        if lines and y == lines[-1][0] and re.search(HAN, text) and re.search(HAN, lines[-1][2]):
            lines[-1] = (y, font, lines[-1][2] + " " + text)
        else:
            lines.append((y, font, text))
    return value, lines


def names(text):
    text = re.sub(r"(?i)^(?:作者|authors?)\s*[:：]\s*", "", text).strip(" |")
    text = unicodedata.normalize("NFC", re.sub(r" ([\u0300-\u0308])([a-zA-Z])", r"\2\1", text))
    text = re.sub(r"(?<=\w) [a-z](?:,[a-z])*(?=,|$)", "", text)
    text = MEMBERSHIP.sub("", text)
    text = re.sub(r"(?:\d+(?:\s*,\s*\d+)*|[*†‡∗⋆✉☯\ue000-\uf8ff])+", "  ", text)
    if re.search(HAN, text):
        text = text.partition("(")[0]
        text = re.sub(rf"(?<!{HAN})({HAN}) (?={HAN}(?!{HAN}))", r"\1", text)
        parts = re.split(r"[,、; ]+", text.strip(" ,;"))
        return parts if all(re.fullmatch(HAN + "{2,4}", s) for s in parts) else []
    text = re.sub(r"\s*[,;|][,;| ]*", ", ", text.strip(" ,;"))
    text = re.sub(r"(?i)^and ", "", text)
    pieces = re.split(r"[,;·] *(?:and )?|\s+(?:and|&)\s+|\s{2,}", text, flags=re.I)
    for name in pieces:
        if (not 2 <= len(name.split()) <= 5 or not name[0].isupper() or AFFILIATION.search(name)
                or not re.fullmatch(r"[^\W\d_](?:[^\W\d_]|[.'’\- ])+", name)
                or any(s.isupper() and len(s) >= 2 for s in name.split() if s.isalpha()) and not name.isupper()
                or not name.split()[-1][0].isupper()):
            return []
    return pieces


def byline(lines):
    result = []
    name_size = 0
    address = False
    for index, (_, font, text) in enumerate(lines):
        if address:
            address = "@" not in text
            continue
        if not re.search(r"[^\W\d_]", MEMBERSHIP.sub("", text)) or font < name_size * .93:
            continue
        if result and (re.match(r"^\d+[A-Za-z]", text) or text.isupper() and "," not in text):
            break
        text = re.split(r"\s*[(（]\s*(?=.*(?:大学|研究所|学院))", text)[0]
        if re.match(r"(?i)^authors?\s*:", text):
            text = text.partition(":")[2].strip()
        parsed = [] if AFFILIATION.search(text) else names(text)
        if not parsed:
            # Address and email rows can separate multiple rows of authors.
            if result and any("@" in row[2] for row in lines[index:index+6]):
                address = "@" not in text
                continue
            break
        result.extend(parsed)
        name_size = font
    return result


def printed_order(creators, lines):
    """Use the printed sequence only when each name is unambiguous in the heading."""
    def words(text):
        return " " + " ".join(re.findall(r"[^\W\d_]+", text.casefold())) + " "

    heading = words(" ".join(text for _, _, text in lines if "@" not in text))
    positions = []
    for name in creators:
        needle = words(name)
        if heading.count(needle) != 1:
            return creators
        positions.append((heading.index(needle), name))
    return [name for _, name in sorted(positions)]


def issue(rows):
    header = [row[3] for row in rows[:9]]
    chinese = "\n".join(t.replace(" ", "") for t in header)
    if re.search(r"第?\d+[卷期]", chinese):
        date = re.search(r"((?:19|20)\d{2})年", chinese)
        for line in chinese.splitlines():
            journal = re.fullmatch(r"([\u3400-\u9fff]{2,20})(?:(?:\d{4}年|第?\d+卷).*)?", line)
            if journal and journal[1] not in ("封面文章", "研究论文", "学术论文"):
                return journal[1], int(date[1]) if date else None
    for i, line in enumerate(header):
        if i and re.match(r"(?i)^vol\.? \d", line) and re.search(r"(?i)journal|transactions|letters", header[i-1]):
            line = header[i-1] + ", " + " ".join(header[i:i+3])
        if "latex class" in line.lower():
            continue
        match = re.match(r"(?i)^(?:\d+ )?([A-Z][\w ,.&:/–-]{2,105}?)(?:,? vol\.? \d.*?|\s+\d+ \(|\s*\| *\()"
                         + YEAR, line)
        if match:
            return match[1].strip(", "), int(match[2])
    for *_, line in rows[:5] + rows[-8:]:
        match = re.match(r"^([A-Z][\w ,.&:/-]{2,85}?) (?:\| *)?\(" + YEAR + r"\) \d+:", line)
        if match:
            return match[1], int(match[2])
        match = re.fullmatch(r"([A-Z][A-Za-z. &-]{2,45}) " + YEAR + r", \d+, \d+", line)
        if match:
            return match[1], int(match[2])
    return "", None


def conference_info(raw):
    meeting = re.search(r"(?im)^(?:published as a conference paper at |\d+(?:st|nd|rd|th) )"
                        r"([A-Z]{3,12}|[^.\n]{0,40}conference [^.\n]{3,80}?) (?:\([\w-]+ )?" + YEAR, raw)
    if not meeting:
        meeting = re.search(r"(?i)\bproceedings of the \d+ *(?:st|nd|rd|th) "
                            r"([^,]{0,60}conference on [^,]{2,55}),.{0,100}?PMLR \d+, " + YEAR, raw.replace("\n", " "))
    if not meeting:
        meeting = re.search(r"(?im)^((?:Findings|Proceedings) of the [^\n]{5,95}?) " + YEAR + r", pages", raw)
    if meeting:
        return clean(meeting[1]), int(meeting[2])
    short = re.search(r"(?m)^The [A-Za-z-]+ ([A-Z]{3,8} Conference on [\w ]+) \([A-Z]{3,8}-(\d\d)\)$", raw)
    if short and int(short[2]) < 50:
        return short[1], 2000 + int(short[2])
    return "", None


def keyword_list(raw):
    match = re.search(r"(?im)^[^\S\n]*(?:[【\[]?\s*[关關]\s*[键鍵]\s*[词詞][^\S\n]*[】\]]?|key[ -]*words?|index terms)"
                      r"(?:[^\S\n]*[:：—–-][^\S\n]*|[^\S\n]+)([^\n]{2,300})$", raw)
    if not match:
        return []
    text = clean(match[1])
    for line in raw[match.end():match.end()+350].strip().splitlines()[:3]:
        following = clean(line)
        if not following or text.endswith((".", "。")) or re.match(r"(?i)^(?:introduction|引言|绪论|中图|引用|摘要|文献)", following):
            break
        if re.search(HAN, text) and re.fullmatch(HAN + "{1,15}", following):
            text += following
        elif (following[0].islower() or text.endswith((",", ";", "-", "·"))) and len(following) < 100:
            text += ("" if text.endswith("-") else " ") + following
        else:
            break
    if text.endswith((",", ";", "-", "、")) or text.count(". ") > 1:
        return []
    words = [s.strip() for s in re.split(r"[,;、·]", text.rstrip(".。"))]
    return words if all(1 < len(s) <= 70 for s in words) else []


def extract_fields(rows, height, raw, properties, xml, number, supplied):
    """Keep page-supported values separate from caller-provided catalog fields."""
    fields, evidence = {}, {}
    data = publication_metadata(xml)
    page = title_key(raw)

    def put(field, value, source):
        if value and field not in supplied and field not in fields:
            fields[field] = value
            evidence[field] = {"source": source, "page": number}

    embedded = embedded_title(properties.get("title") or next(iter(data.get("title", [])), ""), page)
    venue, year = issue(rows)
    identifiers = {match[1].lower() for *_, line in rows
                   if (match := re.fullmatch(r"(?i)(?:(?:Digital Object Identifier|DOI)\s*[:：]?\s*|https?://doi\.org/)"
                                             r"(10\.\d{4,9}/[-._;()/:a-z0-9]+[a-z0-9])", line))}
    if len(identifiers) == 1:
        put("doi", identifiers.pop(), "identifier_label")
        if (year and venue.upper().startswith(("IEEE ", "IEEE/ASME ")) and re.search(r"(?i)\bvol\. \d+, no\. \d+", raw[:400])
                and not re.search(r"(?i)author.s? accepted manuscript|accepted for (?:future )?publication|preprint", raw[:500])):
            put("version_type", "published", "issue_heading")
    journal = data.get("publicationName", "")
    title, lines = heading(rows, height, embedded, journal or venue)
    if embedded and not (title_key(embedded) in title_key(title) and len(title) > len(embedded) * 1.15):
        put("title", embedded, "embedded_title")
    else:
        put("title", title, "page_heading")
    if title or embedded:
        authors = byline(lines)
        creators = data.get("creator") or [clean(properties.get("author") or "")]
        if len(creators) > 1 and not any(re.search(r"[,;@]| and |\bet al\b", s, re.I) for s in creators):
            listed = creators
        else:
            listed = names("; ".join(creators))
        printed = title_key(" ".join(line for line in raw.splitlines() if "@" not in line)) if "@" in raw else page
        if (listed and (len(listed) >= len(authors) or len(listed) >= 2 and listed == authors[:len(listed)])
                and all(len(title_key(s)) >= 2 and title_key(s) in printed for s in listed)):
            put("authors", printed_order(listed, lines), "embedded_authors")
        else:
            put("authors", authors, "page_byline")

    date = re.search(YEAR, data.get("coverDisplayDate", ""))
    if journal and (title_key(journal) in page or data.get("doi") and data["doi"].casefold() in raw.casefold()):
        put("venue", journal, "publication_name")
        if date:
            put("year", int(date[1]), "issue_date")
    put("venue", venue, "issue_heading")
    put("year", year, "issue_heading")
    if "venue" not in fields:
        venue, year = conference_info(raw)
        put("venue", venue, "conference")
        put("year", year, "conference")
    if "year" not in fields:
        published = re.search(r"(?i)(?:\bdate of publication|\bpublished(?: online)?|(?:在线)?出版日期)\s*[:：]?\s*(?:\d{1,2} )?"
                              r"(?:[a-z]{3,9}\.? )?(?:\d{1,2},? )?" + YEAR, raw)
        if published:
            put("year", int(published[1]), "publication_date")
    stamp = re.search(r"(?im)^\s*arxiv:\s*(\d{4}\.\d{4,5})(?:v\d+)?\s+\[[\w.-]+\]\s+\d{1,2} [a-z]{3} " + YEAR, raw)
    if stamp:
        if "metadata_evidence" not in supplied:
            evidence["arxiv"] = {"source": "preprint_version", "page": number, "identifier": stamp[1]}
            put("source_urls", ["https://arxiv.org/abs/" + stamp[1]], "preprint_version")
        if not (fields.get("venue") or supplied.get("venue")) and supplied.get("version_type", "unknown") in ("unknown", "preprint"):
            put("venue", "arXiv", "preprint_version")
            put("year", int(stamp[2]), "preprint_version")
            put("version_type", "preprint", "preprint_version")
    put("keywords", keyword_list(raw), "keyword_list")
    if evidence and isinstance(supplied.get("metadata_evidence", {}), dict):
        fields["metadata_evidence"] = evidence | supplied.get("metadata_evidence", {})
    return fields
