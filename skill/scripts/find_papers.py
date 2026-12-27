"""Find publication pages and open copies by title, topic or digital object identifier."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.parse import quote, urlencode

if __package__:
    from .paper_network import fetch_bytes
else:
    from paper_network import fetch_bytes


VERSION_ORDER = {
    "publishedVersion": 0, "published": 0,
    "earlyAccess": 1, "early access": 1,
    "acceptedVersion": 2, "accepted": 2,
    "submittedVersion": 3, "preprint": 3,
}


def version_rank(version):
    return VERSION_ORDER.get(version, 4)


def search_url(query, limit):
    query = query.strip()
    if not query:
        raise ValueError("Enter a public title, topic or digital object identifier.")
    fields = "id,doi,title,authorships,publication_year,primary_location,locations"
    doi = re.fullmatch(r"(?:https?://(?:dx\.)?doi\.org/|doi:\s*)?(10\.\d{4,9}/\S+)", query, re.I)
    base = "https://api.openalex.org/works"
    if doi:
        return base + "/https://doi.org/" + quote(doi[1]) + "?select=" + fields
    return base + "?" + urlencode({"search": query, "per_page": limit, "select": fields})


def paper(work):
    primary = work.get("primary_location") or {}
    copies = []
    for location in work.get("locations") or []:
        if not location.get("is_oa"):
            continue
        link = location.get("pdf_url") or location.get("landing_page_url")
        if link and link.startswith(("https://", "http://")):
            copies.append({
                "url": link,
                "kind": "file" if location.get("pdf_url") else "landing_page",
                "reported_version": location.get("version"),
            })
    best = {}
    for copy in sorted(copies, key=lambda item: (version_rank(item["reported_version"]), item["kind"])):
        best.setdefault(copy["url"], copy)
    result = {
        "title": work.get("title"),
        "authors": [item["author"]["display_name"] for item in work.get("authorships", [])],
        "year": work.get("publication_year"),
        "venue": (primary.get("source") or {}).get("display_name"),
        "publication": work.get("doi") or primary.get("landing_page_url") or work["id"],
        "open_copies": list(best.values()),
    }
    landing = primary.get("landing_page_url") or ""
    if landing.startswith("https://") and not landing.startswith("https://doi.org/"):
        result["landing_page"] = landing
        result["article_version"] = primary.get("version")
    match = re.fullmatch(r"https?://ieeexplore\.ieee\.org/(?:abstract/)?document/([0-9]+)/?", landing)
    if match:
        result["article"] = match[1]
        result["article_version"] = primary.get("version")
    return result


def access():
    directory = os.environ.get("APPDATA")
    if not directory:
        return {}
    path = Path(directory) / "PaperMaster" / "preferences.json"
    if not path.is_file():
        return {}
    settings = json.loads(path.read_text(encoding="utf-8")).get("access", {})
    result = {key: settings[key] for key in ("browser", "institution", "entityId", "platform") if settings.get(key)}
    if settings.get("automaticSignIn") is True:
        result["automaticSignIn"] = True
    return result


def search(query, limit=5, *, stopped=None):
    payload = json.loads(fetch_bytes(search_url(query, limit), stopped=stopped))
    return [paper(work) for work in payload.get("results", [payload])]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("query", nargs="?", help="Public search terms sent to OpenAlex")
    source.add_argument("--access", action="store_true", help="Read school access settings locally")
    parser.add_argument("--limit", type=int, default=5, help="Number of works for topic searches (1 to 25)")
    args = parser.parse_args()
    if args.access:
        return access()
    if not 1 <= args.limit <= 25:
        parser.error("Choose a limit from 1 to 25.")
    return search(args.query, args.limit)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except HTTPError as error:
        sys.exit(f"OpenAlex returned status {error.code}. Try a scholarly search or the publisher page.")
    except (OSError, ValueError) as error:
        sys.exit(str(error))
