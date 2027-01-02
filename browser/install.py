"""Install the local extension files and register the current user's browser connection."""
import argparse
import json
import os
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parent
NAME = "org.papermaster.browser"
ORIGIN = "chrome-extension://akagfbddippfkomgafbhioaibfajfoml/"
EDGE_ID = "imadcnobafkadobmeccflnndmbhcfann"
EDGE_ORIGIN = f"chrome-extension://{EDGE_ID}/"
EDGE_STORE = f"https://microsoftedge.microsoft.com/addons/detail/papermaster/{EDGE_ID}"
ALLOWED_ORIGINS = (EDGE_ORIGIN, ORIGIN)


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
        "path": str(binary / "PaperMasterBrowser.exe"), "type": "stdio", "allowed_origins": ALLOWED_ORIGINS,
    }, indent=2), encoding="utf-8")
    vendor = r"Microsoft\Edge" if browser == "edge" else r"Google\Chrome"
    key = rf"Software\{vendor}\NativeMessagingHosts\{NAME}"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as registry:
        winreg.SetValueEx(registry, "", 0, winreg.REG_SZ, str(manifest))
    if browser == "edge":
        print(f"Install PaperMaster in Microsoft Edge from {EDGE_STORE}")
    else:
        print(f"Select Load unpacked in chrome://extensions and choose {extension}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("edge", "chrome"), default="edge")
    install(parser.parse_args().browser)
