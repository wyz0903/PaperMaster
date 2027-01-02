"""Handle individual browser requests and the extension's download queue."""
import json
from pathlib import Path
import re
import sqlite3
import struct
import sys

from browser.install import ALLOWED_ORIGINS, install
from papermaster import find_papers, school_login


def import_download(filename):
    from papermaster.library import Library

    path = Path(filename)
    if (not path.is_absolute() or path.drive.startswith("\\") or path.parent.name != "PaperMaster"
            or not re.fullmatch(r"Paper-[0-9a-f-]{36}\.pdf", path.name)
            or path.resolve() != path or not path.is_file()):
        return {"status": "invalid_path"}
    with path.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            return {"status": "invalid_file"}
        stream.seek(max(0, path.stat().st_size - 1024))
        if b"%%EOF" not in stream.read():
            return {"status": "invalid_file"}
    record = Library().import_pdf(path)
    if record.get("status") == "trashed":
        return {"status": "trashed", "id": record["id"]}
    return {"status": "complete", "id": record["id"], "created": record["created"]}


def respond(request):
    action = request.get("type")
    if action == "check":
        return {"status": "connected"}
    if action == "school" and school_login.school_login_url(request.get("url", "")):
        if not school_login.supported(find_papers.access().get("institution", "")):
            return {"status": "check_institution"}
        credentials = school_login.account()
        if not credentials:
            return {"status": "account_not_configured"}
        return {"status": "ready", "account": credentials[0], "password": credentials[1]}
    if action == "import":
        return import_download(request["path"])
    return {"status": "unsupported"}


def receive():
    header = sys.stdin.buffer.read(4)
    if len(header) != 4:
        raise EOFError
    size, = struct.unpack("<I", header)
    if not 0 < size <= 1024 * 1024:
        raise ValueError("Invalid message size.")
    data = sys.stdin.buffer.read(size)
    if len(data) != size:
        raise EOFError
    return json.loads(data)


def send(response):
    data = json.dumps(response).encode()
    sys.stdout.buffer.write(struct.pack("<I", len(data)) + data)
    sys.stdout.buffer.flush()


def main():
    if sys.argv[1:] in (["--install", "edge"], ["--install", "chrome"]):
        install(sys.argv[2], Path(sys.executable).parent.parent)
        return
    if sys.argv[1:] == ["--save-school-account"]:
        if not school_login.prompt_account():
            sys.exit(2)
        return
    if len(sys.argv) < 2 or sys.argv[1] not in ALLOWED_ORIGINS or sys.stdin.isatty() or sys.stdout.isatty():
        return
    try:
        request = receive()
        if request.get("type") == "watch" and re.fullmatch("[0-9a-f-]{36}", request.get("owner", "")):
            from browser.collection import watch
            watch(request["owner"], send, receive, request.get("institutionalSignIn") is True,
                  "chrome" if request.get("browser") == "chrome" else "edge", sys.argv[1])
        else:
            send(respond(request))
    except (EOFError, BrokenPipeError):
        return
    except (OSError, ValueError, KeyError, sqlite3.Error):
        send({"status": "local_error"})


if __name__ == "__main__":
    main()
