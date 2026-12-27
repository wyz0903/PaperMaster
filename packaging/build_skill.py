"""Build the portable PaperMaster skill from repository sources."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "SKILL.md": ROOT / "skill" / "SKILL.md",
    "agents/openai.yaml": ROOT / "skill" / "agents" / "openai.yaml",
    "scripts/find_papers.py": ROOT / "skill" / "scripts" / "find_papers.py",
    "scripts/download_papers.py": ROOT / "skill" / "scripts" / "download_papers.py",
    "scripts/paper_network.py": ROOT / "skill" / "scripts" / "paper_network.py",
    "scripts/platforms.json": ROOT / "browser" / "extension" / "platforms.json",
    "scripts/school_login.py": ROOT / "skill" / "scripts" / "school_login.py",
    "scripts/verify_papers.py": ROOT / "skill" / "scripts" / "verify_papers.py",
    "references/acquisition.md": ROOT / "skill" / "references" / "acquisition.md",
    "references/agent-usage.md": ROOT / "docs" / "agent-usage.md",
}


def build(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, source in SOURCES.items():
            archive.write(source, f"papermaster/{name}")


def install(target):
    for name, source in SOURCES.items():
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


def main():
    parser = argparse.ArgumentParser(description="Build the portable PaperMaster skill package.")
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / "papermaster.skill",
                        help="Archive path for the skill package.")
    parser.add_argument("--target", type=Path, action="append", default=[],
                        help="Install the skill into this directory. Repeat for each client.")
    arguments = parser.parse_args()
    build(arguments.output)
    print(arguments.output)
    for target in arguments.target:
        install(target)
        print(target)


if __name__ == "__main__":
    main()
