"""Rank papers by passage relevance and locate excerpts on physical pages."""
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
import json
import re

from .library import doi_key, title_key, tokens
from .retrieval_index import DIMENSIONS, catalog, index_structure, infer, models_available, open_index, snapshot, synchronize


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


def size(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def add_evidence(db, library, response, records, candidates, query, keywords, count, rerank, require, scoped):
    from .evidence import evidence, rank, select, stem
    focus = re.sub(r"(?i)^(?:in|for|when)\s+[^,]+,\s+(?=(?:what|where|when|how|which|why|describe)\b)", "", query)
    split = r"(?i)\s+and\s+(?=(?:what|where|when|why|how|which|who|does)\b)|\?\s+"
    clauses = re.split(split, focus, maxsplit=count-1) if count > 1 and not require else [query]
    aspects = [(q, terms(q+" "+keywords)) for q in clauses if q.strip()] or [(query, terms(query))]
    results = response["results"]
    batches = []
    for index, item in enumerate(results):
        key = item["id"]
        if "source_error" in item or item["source"] != "stored_pages":
            continue
        if require:
            library._document_fingerprint(records[key])
        title = {stem(w) for w in terms(item["title"])}
        preview = index >= 2 and not scoped
        width = 180 if preview else (320 if scoped else 640)
        pages, groups, matching = rank(db, library, key, candidates[key], aspects, title, require,
                                       rerank, 3 if preview else 9)
        if require:
            item["matching_pages"] = matching
        batches.append((item, pages, select(groups, 1 if preview else count), width,
                        query if scoped or index == 0 else ""))
    remaining = RESPONSE_BYTES - size(response)
    for i in range(count):
        for item, pages, chosen, width, visual_query in batches:
            if i >= len(chosen):
                continue
            key = item["id"]
            hit = evidence(library, key, pages, chosen[i], width, records[key]["sources"], visual_query)
            cost = size(hit) + int(bool(item["evidence"]))
            if cost <= remaining:
                item["evidence"].append(hit)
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
                    "source": "stored_pages", "evidence": []}
            if row["issue"]:
                item["source_error"] = row["issue"]
            elif not row["pages"]:
                item["source"] = "bibliography"
            elif row["low"] != "[]":
                low = json.loads(row["low"])
                item["low_text_pages"] = low[:20]
                item["low_text_count"] = len(low)
            response["results"].append(item)
        if evidence and response["results"]:
            sources = [item["id"] for item in response["results"]
                       if item["source"] == "stored_pages" and "source_error" not in item]
            missing = [key for key in sources if not valid[key]["structured"]]
            if missing:
                db.rollback()
                for key in missing:
                    index_structure(db, library, records[key])
                db.execute("BEGIN")
                for key in sources:
                    if not db.execute("""SELECT 1 FROM papers JOIN structures USING(id)
                                         WHERE id=? AND stamp=? AND first=?""",
                                      (key, records[key]["stamp"], valid[key]["first"])).fetchone():
                        raise ValueError("The library changed during indexing. Repeat the search.")
            add_evidence(db, library, response, records, candidates, query, keywords,
                         evidence, bool(ready), " ".join(require.split()), bool(scope))
        return response
