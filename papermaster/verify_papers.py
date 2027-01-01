"""Compare selected PaperMaster records with public registration metadata."""
import html
import json
import re
import unicodedata
from urllib.error import HTTPError
from urllib.parse import quote, urlencode

from .paper_network import fetch_bytes


def key(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def identifier(value):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I).casefold()


def fetch(url):
    return json.loads(fetch_bytes(url))


def crossref(work):
    def year(field):
        return work.get(field, {}).get("date-parts", [[None]])[0][0]

    authors = []
    for person in work.get("author", []):
        name = person.get("name") or " ".join(filter(None, (person.get("given"), person.get("family"))))
        if not name:
            authors = []
            break
        authors.append(name)
    printed, online = year("published-print"), year("published-online")
    title = next(iter(work.get("title", [])), "")
    return {
        "source": "Crossref", "doi": identifier(work["DOI"]),
        "title": html.unescape(re.sub(r"<[^>]+>", "", title)),
        "authors": authors, "venue": next(iter(work.get("container-title", [])), ""),
        "year": printed or year("published") or online, "print_year": printed, "online_year": online,
        "type": work.get("type"), "volume": work.get("volume"), "issue": work.get("issue"),
    }


def lookup(record):
    doi = identifier(record["doi"])
    base = "https://api.crossref.org/works"
    if doi:
        if not re.fullmatch(r"10\.\d{4,9}/\S+", doi):
            raise ValueError("Check the digital object identifier against the article.")
        if doi.startswith("10.48550/"):
            data = fetch("https://api.datacite.org/dois/" + quote(doi))["data"]["attributes"]
            return [{
                "source": "DataCite", "doi": identifier(data["doi"]), "title": data["titles"][0]["title"],
                "authors": [" ".join(filter(None, (item.get("givenName"), item.get("familyName"))))
                            or item["name"] for item in data["creators"]],
                "venue": "arXiv", "year": data["publicationYear"], "type": "preprint",
            }]
        return [crossref(fetch(base + "/" + quote(doi))["message"])]
    params = urlencode({"query.title": record["title"], "rows": 5})
    works = fetch(base + "?" + params)["message"]["items"]
    return [candidate for candidate in map(crossref, works) if key(candidate["title"]) == key(record["title"])]


def compare(record, candidates):
    report = {"id": record["id"], "revision": record["revision"], "version_type": record["version_type"]}
    if len(candidates) != 1:
        return {**report, "status": "ambiguous" if candidates else "no_match", "candidates": candidates}
    candidate = candidates[0]
    doi = identifier(record["doi"])
    report.update(source=candidate["source"], publication="https://doi.org/" + candidate["doi"], reference=candidate)
    if (doi and doi != candidate["doi"]) or not key(record["title"]) or key(record["title"]) != key(candidate["title"]):
        return {**report, "status": "identity_conflict", "local_title": record["title"]}
    missing, conflicts, unavailable = {}, {}, []
    for field in ("doi", "authors", "year", "venue"):
        local, remote = record[field], candidate.get(field)
        if not remote:
            unavailable.append(field)
            continue
        if not local:
            missing[field] = remote
        elif field == "authors" and list(map(key, local)) != list(map(key, remote)):
            conflicts[field] = local
        elif (field == "venue" and key(local) != key(remote)) or (field == "year" and local != remote):
            conflicts[field] = local
    report.update(missing=missing, conflicting_local_values=conflicts, unavailable=unavailable)
    if not doi:
        return {**report, "status": "title_match_review"}
    if unavailable:
        return {**report, "status": "review"}
    if record["version_type"] not in ("published", "published version") or candidate["type"] != "journal-article":
        return {**report, "status": "version_review" if missing or conflicts else "consistent"}
    if conflicts:
        return {**report, "status": "conflict"}
    if not missing:
        return {**report, "status": "consistent"}
    if record["revision"] != 1 or not (candidate.get("volume") or candidate.get("issue")):
        return {**report, "status": "review"}
    return {**report, "status": "can_fill"}


def verify(library, document, apply_missing):
    fields = "title,authors,year,doi,venue,version_type,revision,status"
    record = library.get(document, fields)
    if record["status"] != "active":
        raise ValueError("Select an active paper.")
    report = compare(record, lookup(record))
    if apply_missing and report["status"] == "can_fill":
        updated = library.update(document, report["missing"], record["revision"])
        report.update(status="filled", updated_revision=updated["revision"])
    return report


def verify_records(library, args):
    failed = False
    for document in dict.fromkeys(args.documents):
        try:
            report = verify(library, document, args.apply_missing)
        except (OSError, ValueError, KeyError, IndexError) as error:
            failed = True
            report = {"id": document, "status": "error", "reason": str(error)}
            if isinstance(error, HTTPError) and error.code in (403, 429):
                print(json.dumps(report))
                break
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return int(failed)
