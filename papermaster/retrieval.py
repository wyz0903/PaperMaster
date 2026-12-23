"""Rank papers by passage relevance and locate excerpts on physical pages."""
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
import json
import re

from .library import doi_key, title_key, tokens
from .retrieval_index import DIMENSIONS, catalog, infer, models_available, open_index, snapshot, source_pages, synchronize


PREFIX = "Represent this sentence for searching relevant passages: "
POOL = 1500
RESPONSE_BYTES = 16000
COMMON = set("""a an the in of to on at out up by for from and or be been being is are was were as
             these those which who what where when why with that this there it its into using use used
             can could would should may how do does did have has had i we my our their they them about
             between through such paper papers study studies show shows report reports proposed""".split())


def terms(query):
    words = dict.fromkeys(tokens(query).split())
    return [word for word in words if word not in COMMON][:48]


def lexical(db, words, scope):
    if not words:
        return []
    expression = " OR ".join(f'"{word}"' for word in words)
    ranges = " OR ".join("rowid BETWEEN ? AND ?" for _ in scope)
    condition = f"AND ({ranges})" if ranges else ""
    bounds = [position for row in scope for position in (row["first"], row["last"])]
    rows = db.execute(f"""SELECT rowid FROM passages WHERE passages MATCH ? {condition}
                          ORDER BY rank,rowid LIMIT ?""", [expression, *bounds, POOL])
    return [row[0] for row in rows]


def semantic(db, queries, papers):
    import numpy as np

    queries = infer("encoder", [PREFIX + query for query in queries])
    scores, identifiers = [], []
    for paper in papers:
        if not paper["ready"]:
            continue
        data = db.execute("SELECT vectors FROM papers WHERE id=?", (paper["id"],)).fetchone()[0]
        vectors = np.frombuffer(data, dtype="<f2").reshape(-1, DIMENSIONS).astype(np.float32)
        scores.append(np.einsum("ij,kj->ki", vectors, queries))
        identifiers.append(np.arange(paper["first"], paper["last"] + 1))
    ids = np.concatenate(identifiers)
    # Match the precision and stable passage order of the reference retrieval experiment.
    return [ids[np.argsort(-row, kind="stable")[:POOL]].tolist()
            for row in np.concatenate(scores, axis=1).astype("<f2")]


def fusion(rankings):
    scores = defaultdict(float)
    for order in rankings:
        for rank, identifier in enumerate(order, 1):
            scores[identifier] += 1 / (60 + rank)
    return sorted(scores, key=lambda key: (-scores[key], key))


def select_papers(query, records, papers, order, limit):
    starts = [row["first"] for row in papers]
    candidates = defaultdict(list)
    for identifier in order:
        row = papers[bisect_right(starts, identifier) - 1]
        candidates[row["id"]].append(identifier)
    title, doi = title_key(query), doi_key(query)
    exact = [key for key, row in records.items() if key == query or
             (doi and doi == doi_key(row["doi"])) or (title and title == title_key(row["title"]))]
    selected, seen = [], set()
    openings = {row["id"]: row["opening"] for row in papers}
    for key in dict.fromkeys([*exact, *candidates]):
        row = records[key]
        identity = {("id", key)}
        if row["doi"]:
            identity.add(("doi", doi_key(row["doi"])))
        if len(openings[key]) == 500:
            identity.add(("opening", openings[key]))
        if identity.isdisjoint(seen):
            selected.append(key)
            if len(selected) == limit:
                break
        seen.update(identity)
    return selected, candidates


def passages(db, row, candidates, words, width):
    expression = " OR ".join(f'"{word}"' for word in words)
    matches = db.execute("""SELECT rowid,page,snippet(passages,0,'','','',48),text FROM passages
                            WHERE passages MATCH ? AND rowid BETWEEN ? AND ? AND page>0
                            ORDER BY rank,rowid LIMIT 80""",
                         (expression, row["first"], row["last"])) if expression else []
    excerpts = {key: (page, quote, text) for key, page, quote, text in matches}
    selected = {}
    for identifier in dict.fromkeys([*excerpts, *candidates]):
        if identifier in excerpts:
            page, quote, text = excerpts[identifier]
        else:
            page, text = db.execute("SELECT page,text FROM passages WHERE rowid=?", (identifier,)).fetchone()
            quote = text[:350]
        if page and page not in selected:
            # SQLite snippets can skip text after an embedded null in a formula.
            if quote not in text:
                start = max(0, text.find(quote[:32]))
                quote = text[start:start + 350]
            selected[page] = quote[:width].strip() if width <= 350 else context(text, quote, width)
            if len(selected) == 12:
                break
    return selected


def context(text, quote, width):
    center = text.find(quote) + len(quote) // 2
    start = max(0, min(center - width // 2, len(text) - width))
    end = start + width
    if start and (boundary := text.find(" ", start, start + 32)) >= 0:
        start = boundary + 1
    if end < len(text) and (boundary := text.rfind(" ", end - 32, end)) >= 0:
        end = boundary
    return text[start:end].strip()


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def add_evidence(db, library, response, valid, records, candidates, words, count, rerank, require):
    groups, pairs = [], []
    width = min(1200, 10500 // (max(1, len(response["results"])) * count))
    for item in response["results"]:
        key = item["id"]
        title = set(terms(item["title"]))
        focus = [word for word in words if word not in title] or words
        group = passages(db, valid[key], candidates[key], focus, width)
        if require and not valid[key]["issue"]:
            matching = {}
            pattern = re.compile(re.escape(require), re.I)
            for page, original in source_pages(library, records[key]):
                text = " ".join(original.split())
                if match := pattern.search(text):
                    matching[page] = context(text, match.group(), width)
            item["matching_pages"] = len(matching)
            group = {page: matching[page] for page in dict.fromkeys([*group, *matching]) if page in matching}
            group = dict(list(group.items())[:12])
        groups.append(group)
        pairs.extend((" ".join(focus), quote) for quote in group.values())
    if pairs and rerank:
        scores = iter(infer("reranker", pairs))
        for index, group in enumerate(groups):
            relevance = dict(zip(group, scores))
            order = fusion([group, sorted(group, key=relevance.get, reverse=True)])
            groups[index] = {page: group[page] for page in order}
    remaining = RESPONSE_BYTES - size(response)
    for rank in range(count):
        for item, group in zip(response["results"], groups):
            if rank >= len(group):
                continue
            page, quote = list(group.items())[rank]
            evidence = {"page": page, "evidence_id": f"{item['id']}:page:{page}", "quote": quote}
            cost = size(evidence) + int(rank > 0)
            if cost <= remaining:
                item["evidence"].append(evidence)
                remaining -= cost


def retrieve(library, query, *, problem="", mechanism="", constraints="", keywords="", papers=(),
             limit=10, evidence=3, require=""):
    parts = [query, problem, mechanism, constraints, keywords]
    if any(not isinstance(part, str) or len(part) > 1000 for part in parts) or not tokens(query):
        raise ValueError("Provide a research question and up to 1,000 characters per search field.")
    if type(limit) is not int or not 1 <= limit <= 10 or type(evidence) is not int or not 0 <= evidence <= 3:
        raise ValueError("Request 1 to 10 papers and 0 to 3 excerpts per paper.")
    if not isinstance(papers, (list, tuple)) or any(not isinstance(key, str) for key in papers):
        raise ValueError("Provide a list of document identifiers.")
    scope = list(dict.fromkeys(papers))
    if len(scope) > limit:
        raise ValueError("Request at most as many document identifiers as the paper limit.")
    if require and (not scope or not evidence or not isinstance(require, str) or not 1 <= len(require.strip()) <= 160):
        raise ValueError("Use --require with --paper, 1 to 160 characters of source text and at least one excerpt.")
    query = query.strip()
    plan = ", ".join(part.strip() for part in (problem, mechanism, constraints) if part.strip())
    with closing(open_index(library)) as db:
        db.execute("BEGIN")
        records = catalog(library)
        valid, obsolete = snapshot(db, records)
        available = models_available()
        if obsolete or len(valid) != len(records) or (available and any(not row["ready"] for row in valid.values())):
            db.rollback()
            synchronize(db, library)
            db.execute("BEGIN")
            records = catalog(library)
            valid, obsolete = snapshot(db, records)
        if obsolete or len(valid) != len(records):
            raise ValueError("The library changed during indexing. Repeat the search.")
        if missing := [key for key in scope if key not in valid]:
            raise ValueError(f"Unknown active document: {missing[0]}")
        rows = sorted((valid[key] for key in scope or valid), key=lambda row: row["first"])
        ready = sum(row["ready"] for row in rows) if available else 0
        rankings, mode = [], "semantic"
        if keywords or not plan or ready < len(rows) or not ready:
            mode = "hybrid" if ready else "lexical"
            rankings.append(lexical(db, terms(keywords or query), rows if scope else []))
        if ready:
            rankings.extend(semantic(db, [query, plan] if plan and plan != query else [query], rows))
        order = fusion(rankings)
        selected, candidates = select_papers(query, {row["id"]: records[row["id"]] for row in rows},
                                              rows, order, limit)
        response = {"mode": mode, "results": []}
        if ready < len(rows):
            response["pending_papers"] = len(rows) - ready
            response["action"] = "Run papermaster library index." if available else "Install the build with retrieval models."
        for key in scope or selected:
            paper, row = records[key], valid[key]
            item = {"id": key, "title": paper["title"][:300], "year": paper["year"],
                    "source": "file_order" if paper["file_path"] else "stored_pages", "evidence": []}
            if row["issue"]:
                item["source_error"] = row["issue"]
            elif not row["pages"]:
                item["source"] = "bibliography"
            elif row["low"] != "[]":
                low = json.loads(row["low"])
                item["low_text_pages"] = low[:20]
                item["low_text_count"] = len(low)
            response["results"].append(item)
        if evidence:
            add_evidence(db, library, response, valid, records, candidates, terms(query + " " + keywords),
                         evidence, bool(ready), " ".join(require.split()))
        return response
