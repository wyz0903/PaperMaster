"""Build the Windows browser connection and its per-user installer."""
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def build_host():
    build = ROOT / "build" / "browser"
    build.mkdir(parents=True, exist_ok=True)
    excluded = ("papermaster.retrieval", "papermaster.regions", "papermaster.sharing", "pymupdf.layout",
                "playwright", "PySide6", "PyQt6", "PySide2", "PyQt5", "tkinter", "matplotlib", "IPython",
                "pytest", "numpy", "scipy", "pandas", "torch", "fontTools", "PIL", "lxml", "brotli", "brotlicffi")
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onedir", "--console",
                    "--name", "PaperMasterBrowser", "--copy-metadata", "pymupdf",
                    "--hidden-import", "win32timezone",
                    "--add-data", f"{ROOT / 'browser' / 'extension' / 'platforms.json'}:skill/scripts",
                    *(option for name in excluded for option in ("--exclude-module", name)),
                    "--distpath", build / "dist", "--workpath", build / "work", "--specpath", build,
                    "--paths", ROOT, ROOT / "browser" / "host.py"], cwd=ROOT, check=True)
    return build / "dist" / "PaperMasterBrowser"


if __name__ == "__main__":
    output = build_host().parent
    shutil.copyfile(ROOT / "browser" / "install.py", output / "install.py")
    shutil.copytree(ROOT / "browser" / "extension", output / "extension", dirs_exist_ok=True)
