"""Verify Semantic Versioning comparison and GitHub Releases update discovery."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from urllib.error import HTTPError, URLError

from papermaster import __version__
from papermaster.__main__ import main
from papermaster.library import Library
from papermaster.updates import (
    DEFAULT_REPOSITORY,
    check_update,
    compare_versions,
    is_newer_version,
    parse_version,
)


class FakeResponse:
    def __init__(self, body: str):
        self._data = body.encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class UpdateTests(unittest.TestCase):
    def test_semver_comparison(self):
        self.assertEqual(compare_versions("0.9.2", "v0.9.2"), 0)
        self.assertEqual(compare_versions("0.9.1", "0.9.2"), -1)
        self.assertEqual(compare_versions("0.10.0", "0.9.9"), 1)
        self.assertEqual(compare_versions("1.0.0", "0.99.99"), 1)
        self.assertEqual(compare_versions("0.9.2-rc.1", "0.9.2"), -1)
        self.assertEqual(compare_versions("0.9.2-alpha.2", "0.9.2-alpha.10"), -1)
        self.assertEqual(compare_versions("0.9.2-beta.1", "0.9.2-1"), 1)
        self.assertEqual(compare_versions("0.9.2+build.1", "0.9.2+build.2"), 0)
        self.assertTrue(is_newer_version("0.9.2", "0.9.3"))
        self.assertFalse(is_newer_version("0.9.2", "0.9.2"))
        self.assertFalse(is_newer_version("0.9.2", "0.9.1"))
        with self.assertRaises(ValueError):
            parse_version("not-a-version")
        with self.assertRaises(ValueError):
            parse_version("0.9.2-")

    def test_check_update_formats_release_json_and_sends_user_agent(self):
        captured = {}
        payload = {
            "tag_name": "v0.9.3",
            "html_url": "https://github.com/wyz0903/PaperMaster/releases/tag/v0.9.3",
            "published_at": "2026-12-20T10:00:00Z",
            "body": "  Added new citation options.\n  ",
            "assets": [
                {
                    "name": "PaperMaster-0.9.3-win32-x64.zip",
                    "browser_download_url": "https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/PaperMaster-0.9.3-win32-x64.zip",
                    "size": 199000000,
                },
                {
                    "name": "papermaster.skill",
                    "browser_download_url": "https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/papermaster.skill",
                    "size": 5200,
                },
            ],
        }

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["user_agent"] = request.get_header("User-agent")
            captured["accept"] = request.get_header("Accept")
            captured["timeout"] = timeout
            return FakeResponse(json.dumps(payload))

        result = check_update(timeout=5, current_version="0.9.2", opener=opener)
        self.assertEqual(captured["url"], f"https://api.github.com/repos/{DEFAULT_REPOSITORY}/releases/latest")
        self.assertEqual(captured["user_agent"], "PaperMaster/0.9.2")
        self.assertEqual(captured["accept"], "application/vnd.github+json")
        self.assertEqual(captured["timeout"], 5)
        self.assertEqual(result, {
            "tool": "PaperMaster",
            "repo": DEFAULT_REPOSITORY,
            "current_version": "0.9.2",
            "latest_version": "0.9.3",
            "update_available": True,
            "release_url": "https://github.com/wyz0903/PaperMaster/releases/tag/v0.9.3",
            "published_at": "2026-12-20T10:00:00Z",
            "notes": "Added new citation options.",
            "assets": [
                {
                    "name": "PaperMaster-0.9.3-win32-x64.zip",
                    "download_url": "https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/PaperMaster-0.9.3-win32-x64.zip",
                    "size": 199000000,
                },
                {
                    "name": "papermaster.skill",
                    "download_url": "https://github.com/wyz0903/PaperMaster/releases/download/v0.9.3/papermaster.skill",
                    "size": 5200,
                },
            ],
        })

    def test_check_update_handles_offline_rate_limit_and_missing_release(self):
        def offline(request, timeout):
            raise URLError("Network unreachable")

        with self.assertRaisesRegex(ValueError, "Unable to reach GitHub Releases"):
            check_update(opener=offline)

        def rate_limited(request, timeout):
            raise HTTPError(request.full_url, 403, "Forbidden", {}, None)

        with self.assertRaisesRegex(ValueError, "rate limit"):
            check_update(opener=rate_limited)

        def not_found(request, timeout):
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)

        with self.assertRaisesRegex(ValueError, "No published release"):
            check_update(opener=not_found)

        with self.assertRaisesRegex(ValueError, "owner/name"):
            check_update(repo="invalid-repo", opener=offline)

    def test_cli_check_update_and_doctor_flag(self):
        fake_result = {
            "tool": "PaperMaster",
            "repo": DEFAULT_REPOSITORY,
            "current_version": __version__,
            "latest_version": __version__,
            "update_available": False,
            "release_url": f"https://github.com/{DEFAULT_REPOSITORY}/releases/tag/v{__version__}",
            "published_at": "2026-12-17T00:00:00Z",
            "notes": "Initial public release.",
            "assets": [],
        }

        stdout = io.StringIO()
        with mock.patch("papermaster.__main__.check_update", return_value=fake_result) as mocked, \
                mock.patch.object(sys, "argv", ["papermaster", "check-update", "--timeout", "4", "--repo", "acme/PaperMaster"]), \
                redirect_stdout(stdout):
            main()
        mocked.assert_called_once_with(repo="acme/PaperMaster", timeout=4.0)
        self.assertEqual(json.loads(stdout.getvalue()), fake_result)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "library"
            Library(root)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with mock.patch("papermaster.__main__.check_update", side_effect=ValueError("Unable to reach GitHub Releases: offline")), \
                    mock.patch.object(sys, "argv", ["papermaster", "--library", str(root), "doctor", "--check-update"]), \
                    redirect_stdout(stdout), redirect_stderr(stderr):
                main()
            report = json.loads(stdout.getvalue())
            self.assertTrue(report["ok"])
            self.assertIn("Unable to reach GitHub Releases", report["update"]["error"])


if __name__ == "__main__":
    unittest.main()
