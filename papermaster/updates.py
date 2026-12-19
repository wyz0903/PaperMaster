"""Check GitHub Releases for newer PaperMaster versions."""
from __future__ import annotations

import json
import re

from . import __version__

DEFAULT_REPOSITORY = "wyz0903/PaperMaster"
REPOSITORY_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
VERSION_PATTERN = re.compile(
    r"^[vV]?(?P<core>\d+(?:\.\d+)*)(?:-(?P<prerelease>[0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$"
)


def parse_version(value: str) -> tuple[tuple[int, ...], tuple[tuple[int, int | str], ...]]:
    """Parse a Semantic Versioning string into comparable core and pre-release tuples."""
    if not isinstance(value, str):
        raise ValueError(f"Invalid version: {value!r}")
    match = VERSION_PATTERN.fullmatch(value.strip())
    if not match:
        raise ValueError(f"Invalid Semantic Versioning string: {value!r}")
    core = tuple(int(part) for part in match.group("core").split("."))
    prerelease_raw = match.group("prerelease")
    if not prerelease_raw:
        return core, ()
    identifiers = []
    for part in prerelease_raw.split("."):
        if not part:
            raise ValueError(f"Invalid pre-release identifier in version: {value!r}")
        if part.isdigit():
            identifiers.append((0, int(part)))
        else:
            identifiers.append((1, part))
    return core, tuple(identifiers)


def compare_versions(left: str, right: str) -> int:
    """Return -1 if left < right, 0 if equal, and 1 if left > right."""
    left_core, left_pre = parse_version(left)
    right_core, right_pre = parse_version(right)
    length = max(len(left_core), len(right_core))
    left_padded = left_core + (0,) * (length - len(left_core))
    right_padded = right_core + (0,) * (length - len(right_core))
    if left_padded != right_padded:
        return -1 if left_padded < right_padded else 1
    if not left_pre and not right_pre:
        return 0
    if not left_pre:
        return 1
    if not right_pre:
        return -1
    if left_pre != right_pre:
        return -1 if left_pre < right_pre else 1
    return 0


def is_newer_version(current: str, candidate: str) -> bool:
    """Return True when candidate is strictly newer than current."""
    return compare_versions(candidate, current) > 0


def normalize_version(value: str) -> str:
    """Strip a leading 'v' or 'V' prefix and surrounding whitespace."""
    text = value.strip()
    if len(text) > 1 and text[0] in ("v", "V") and text[1].isdigit():
        return text[1:]
    return text


def format_release(payload: dict, repo: str = DEFAULT_REPOSITORY, current_version: str = __version__) -> dict:
    """Build the structured update check response from a GitHub release payload."""
    if not isinstance(payload, dict):
        raise ValueError("Invalid GitHub Releases response.")
    raw_version = payload.get("tag_name") or payload.get("name") or ""
    latest_version = normalize_version(str(raw_version))
    if not latest_version:
        raise ValueError("Latest GitHub release is missing a version tag.")
    update_available = is_newer_version(current_version, latest_version)
    assets = []
    for asset in payload.get("assets") or []:
        if not isinstance(asset, dict):
            continue
        name = asset.get("name")
        download_url = asset.get("browser_download_url")
        if name and download_url:
            assets.append({
                "name": str(name),
                "download_url": str(download_url),
                "size": int(asset.get("size") or 0),
            })
    return {
        "tool": "PaperMaster",
        "repo": repo,
        "current_version": current_version,
        "latest_version": latest_version,
        "update_available": update_available,
        "release_url": str(payload.get("html_url") or f"https://github.com/{repo}/releases"),
        "published_at": str(payload.get("published_at") or ""),
        "notes": str(payload.get("body") or "").strip(),
        "assets": assets,
    }


def check_update(
    repo: str = DEFAULT_REPOSITORY,
    timeout: float = 8.0,
    current_version: str = __version__,
    opener=None,
) -> dict:
    """Query GitHub Releases for the latest release and compare versions."""
    from urllib.error import HTTPError, URLError
    from urllib.request import Request, urlopen
    if not isinstance(repo, str) or not REPOSITORY_PATTERN.fullmatch(repo):
        raise ValueError("Repository must use the 'owner/name' format.")
    if timeout <= 0:
        raise ValueError("Timeout must be greater than zero.")
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    request = Request(
        url,
        headers={
            "User-Agent": f"PaperMaster/{current_version}",
            "Accept": "application/vnd.github+json",
        },
    )
    fetch = opener or urlopen
    try:
        with fetch(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except HTTPError as error:
        code = error.code
        error.close()
        if code == 404:
            raise ValueError(f"No published release found for {repo}.") from error
        if code in (403, 429):
            raise ValueError("GitHub Application Programming Interface rate limit exceeded. Try again later.") from error
        raise ValueError(f"GitHub Releases request failed with status {code}.") from error
    except (URLError, TimeoutError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise ValueError(f"Unable to reach GitHub Releases: {reason}") from error
    try:
        payload = json.loads(raw)
    except ValueError as error:
        raise ValueError("GitHub Releases returned invalid JSON.") from error
    return format_release(payload, repo=repo, current_version=current_version)
