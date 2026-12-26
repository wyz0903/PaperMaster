"""Rank original passages within a paper and resolve the selected source spans."""
from bisect import bisect_right
from collections import Counter
import json
import math
import re
import unicodedata

from .library import literal_pattern
from .retrieval_index import infer
from .structure import inspect_source, references


def normalize(text):
    return " ".join(text.split())


def excerpt(text, start, end, width):
    left = max(0, min((start+end-width)//2, len(text)-width))
    right = min(len(text), max(left+width, end))
    if left and text[left-1] != " " and (boundary := text.find(" ", left, min(left+30, start))) >= 0:
        left = boundary+1
    if right < len(text) and text[right] != " " and (boundary := text.rfind(" ", max(end, right-30), right)) >= 0:
        right = boundary
    return text[left:right].strip()


def source_pages(db, library, key):
    sections, spans = json.loads(db.execute("SELECT data FROM structures WHERE id=?", (key,)).fetchone()[0])
    by_start = {(s["page"], s["start"]): s for s in sections}
    section = None
    with library.connect() as catalog:
        for page, raw in catalog.execute("SELECT number,text FROM pages WHERE document_id=? ORDER BY number", (key,)):
            starts, blocks = [], []
            offset = last = 0
            for a, b, kind in spans[str(page)]:
                section = by_start.get((page, a), section)
                if last and a > last:
                    offset += 1
                starts.append(offset)
                blocks.append((a, kind, section))
                offset += len(normalize(raw[a:b]))
                last = b
            if blocks:
                yield page, (normalize(raw), starts, blocks)


def stem(word):
    return re.sub(r"(?<=[a-z]{4})(?:ing|ed|s)$", "", word)


def matches(pattern, text, words):
    """Match ligatures and wrapped words while retaining source offsets."""
    fragments, changes = [], []
    last = shift = 0
    for match in re.finditer(r"[\ufb00-\ufb06]|(?<=[a-z])- (?=[a-z\ufb00-\ufb06])", text):
        value = "" if match[0] == "- " else unicodedata.normalize("NFKC", match[0])
        fragments.extend((text[last:match.start()], value))
        last = match.end()
        shift += len(match[0])-len(value)
        changes.append((last-shift, shift))
    fragments.append(text[last:])
    positions = [p for p, _ in changes]
    shifts = [0]+[s for _, s in changes]
    for hit in pattern.finditer("".join(fragments)):
        word = hit[1].lower()
        if word in words:
            yield (hit.start()+shifts[bisect_right(positions, hit.start())],
                   hit.end()+shifts[bisect_right(positions, hit.end())], word)


def labeled_spans(text, starts, blocks, wanted):
    for i, (_, kind, _) in enumerate(blocks):
        start = starts[i]
        end = starts[i+1]-1 if i+1 < len(starts) else len(text)
        if kind == "caption":
            label = next(references(text[start:end]), None)
            if label in wanted:
                yield start, min(start+100, end)
        elif text[end-1] in ")）":
            for label_type, label in wanted:
                if label_type == "formula" and unicodedata.normalize("NFKC", text[max(start, end-len(label)):end]) == label:
                    yield max(start, end-60), end


def candidates(pages, terms, title, prior, require, query):
    """Keep nearby terms together even across boundaries between passage windows."""
    if require:
        literal = literal_pattern(require)
        return [(0, page, m.start(), m.end()) for page, (text, _, _) in pages.items()
                if (m := literal.search(text))]
    words = {stem(w) for w in terms}
    if not words:
        return []
    wanted = set(references(query))
    alternatives = "|".join(map(re.escape, sorted(words, key=lambda w: (-len(w), w))))
    pattern = re.compile(r"\b("+alternatives+r")(?:s|ed|ing)?\b", re.I)
    hits = {page: list(matches(pattern, text, words)) for page, (text, _, _) in pages.items()}
    freq = Counter(w for row in hits.values() for _, _, w in row)
    weights = {w: (1+math.log(1+len(pages)/(1+freq[w]))) * (.6 if w in title else 1) for w in words}
    for name in re.findall(r"\b[A-Z][A-Z0-9]{2,}\b", query):
        word = stem(name.lower())
        if word in weights and word not in title and freq[word] <= len(pages):
            weights[word] += 8
    pairs = set(zip(map(stem, terms), map(stem, terms[1:])))
    ranked = []
    for page, row in hits.items():
        text, starts, blocks = pages[page]
        if wanted:
            ranked.extend((sum(weights.values())+10, page, a, b)
                          for a, b in labeled_spans(text, starts, blocks, wanted))
        for i, (a, b, w) in enumerate(row):
            seen = {w}
            score = weights[w]
            for x, y, word in row[i+1:i+18]:
                if y-a > 165:
                    break
                if word not in seen:
                    score += weights[word] * (1-(x-a)/550)
                    if x-b <= 4 and (w, word) in pairs:
                        score += 1
                    seen.add(word)
                    b, w = y, word
            _, kind, section = blocks[bisect_right(starts, a)-1]
            if section:
                score += .35*len(words.intersection(section["title"].lower().split()))
            if kind == "caption" and {"table", "figure", "plot", "fig"} & words:
                score += 1
            score += prior.get(page, 0)
            ranked.append((score, page, a, b))
    return sorted(ranked, key=lambda x: -x[0])


def rank(db, library, key, passage_ids, aspects, title, require, rerank, depth):
    pages = dict(source_pages(db, library, key))
    prior, fallback = {}, []
    for rowid in passage_ids[:20]:
        page, passage = db.execute("SELECT page,text FROM passages WHERE rowid=?", (rowid,)).fetchone()
        if page not in pages:
            continue
        prior.setdefault(page, 1/(1+len(prior)))
        start = pages[page][0].find(passage)
        if start >= 0:
            fallback.append((0, page, start, start+min(300, len(passage))))
    groups, pairs = [], []
    matching = 0
    for query, words in aspects:
        ranked = candidates(pages, words, title, prior, require, query)
        if require:
            matching = len(ranked)
        group = []
        for score, page, a, b in ranked:
            if any(page == p and abs(a+b-x-y) < 360 for _, p, x, y in group):
                continue
            group.append((score, page, a, b))
            if len(group) >= depth:
                break
        if not require:
            for item in fallback[:2]:
                _, page, a, b = item
                if not any(page == p and abs(a+b-x-y) < 360 for _, p, x, y in group):
                    group.append(item)
        groups.append(group)
        for _, page, a, b in group:
            text, starts, blocks = pages[page]
            section = blocks[bisect_right(starts, a)-1][2]
            heading = section["title"]+" " if section else ""
            pairs.append((query, heading+excerpt(text, a, b, 380)))
    if pairs and rerank:
        scores = iter(infer("reranker", pairs))
        for group in groups:
            group[:] = sorted(((score+float(next(scores)), p, a, b) for score, p, a, b in group),
                              key=lambda item: -item[0])
    return pages, groups, matching


def select(groups, count):
    """Give each requested detail a turn before adding another matching passage."""
    chosen = []
    for round_number in range(count):
        for group in groups:
            for _, page, a, b in group:
                if any(p == page and (round_number or abs(a+b-x-y) < 500) for p, x, y in chosen):
                    continue
                chosen.append((page, a, b))
                if len(chosen) == count:
                    return chosen
                break
        # Spend spare slots on the least decisive ranking.
        groups = sorted(groups, key=lambda g: g[0][0]-g[1][0] if len(g) > 1 else math.inf)
    return chosen


def evidence(library, key, pages, position, width, sources, query):
    page, a, b = position
    text, starts, blocks = pages[page]
    i = bisect_right(starts, a)-1
    offset, kind, section = blocks[i]
    if kind == "heading":
        if i+1 < len(starts) and starts[i+1] < b:
            offset, kind, section = blocks[i+1]
        text, a, b = text[starts[i]:], a-starts[i], b-starts[i]
    result = {"page": page, "evidence_id": f"{key}:page:{page}", "text_source": sources.get(page, "file_order"),
              "block_id": f"{key}:page:{page}:block:{offset}", "quote": excerpt(text, a, b, width)}
    if section:
        result["section_id"] = section["section_id"]
    wanted = set(references(query))
    if wanted and not wanted.intersection(references(pages[page][0])):
        return result
    if query and (kind == "caption" or wanted or re.search(r"(?i)\b(?:tables?|figures?|equations?|plots?)\b", query)
                  or re.search(r"(?i)\b(?:table|fig(?:ure)?\.?)\s*(?:[IVXL]+|\d+)\b", result["quote"])):
        part = inspect_source(library, key, block=result["block_id"], visual_query=query)
        if part.get("regions"):
            result["region_id"] = part["regions"][0]["region_id"]
    return result
