"""Build the Windows browser connection and its per-user installer."""
from pathlib import Path
import shutil
import json
import zipfile
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def build_host():
    build = ROOT / "build" / "browser"
    build.mkdir(parents=True, exist_ok=True)
    excluded = ("papermaster.retrieval", "papermaster.retrieval_index", "papermaster.regions", "papermaster.sharing", "pymupdf.layout",
                "playwright", "PySide6", "PyQt6", "PySide2", "PyQt5", "tkinter", "matplotlib", "IPython",
                "pytest", "numpy", "scipy", "pandas", "torch", "fontTools", "PIL", "lxml", "brotli", "brotlicffi")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--console",
                    "--name", "PaperMasterBrowser", "--copy-metadata", "pymupdf",
                    "--hidden-import", "win32timezone",
                    "--add-data", f"{ROOT / 'browser' / 'extension' / 'platforms.json'}:browser/extension",
                    *(option for name in excluded for option in ("--exclude-module", name)),
                    "--distpath", build / "dist", "--workpath", build / "work", "--specpath", build,
                    "--paths", ROOT, ROOT / "browser" / "host.py"], cwd=ROOT, check=True)
    return build / "dist" / "PaperMasterBrowser"


if __name__ == "__main__":
    output = build_host().parent
    shutil.copyfile(ROOT / "browser" / "install.py", output / "install.py")
    extension = ROOT / "browser" / "extension"
    shutil.copytree(extension, output / "extension", dirs_exist_ok=True)
    manifest = json.loads((extension / "manifest.json").read_text(encoding="utf-8"))
    # Partner Center assigns its own identifier. Keep the development key out of the store package.
    del manifest["key"]
    manifest["icons"] = {"128": "icon.png"}
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    with zipfile.ZipFile(dist / f"PaperMaster-Edge-{manifest['version']}.zip", "w", zipfile.ZIP_DEFLATED) as package:
        package.writestr("manifest.json", json.dumps(manifest, indent=2))
        package.write(ROOT / "assets" / "icon128.png", "icon.png")
        for name in ("batch.html", "batches.js", "platforms.json", "publisher.js", "school.js", "worker.js"):
            package.write(extension / name, name)
