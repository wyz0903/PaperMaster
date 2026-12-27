"""Install the local extension files and register the current user's browser connection."""
import argparse
import json
import os
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent
NAME = "org.papermaster.browser"
ORIGIN = "chrome-extension://akagfbddippfkomgafbhioaibfajfoml/"


def install(browser, root=ROOT):
    import winreg

    destination = Path(os.environ["LOCALAPPDATA"]) / "PaperMaster"
    binary = destination / "browser-host"
    shutil.copytree(root / "PaperMasterBrowser", binary, dirs_exist_ok=True)
    extension = destination / "extension"
    shutil.copytree(root / "extension", extension, dirs_exist_ok=True)
    manifest = binary / "host.json"
    manifest.write_text(json.dumps({
        "name": NAME, "description": "PaperMaster local browser connection",
        "path": str(binary / "PaperMasterBrowser.exe"), "type": "stdio", "allowed_origins": [ORIGIN],
    }, indent=2), encoding="utf-8")
    vendor = r"Microsoft\Edge" if browser == "edge" else r"Google\Chrome"
    key = rf"Software\{vendor}\NativeMessagingHosts\{NAME}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as registry:
        winreg.SetValueEx(registry, "", 0, winreg.REG_SZ, str(manifest))
    print(f"Select Load unpacked in {browser}://extensions and choose {extension}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("edge", "chrome"), default="edge")
    install(parser.parse_args().browser)
