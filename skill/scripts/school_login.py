"""Institutional sign-in for IEEE Xplore using Windows Credential Manager."""
import argparse
import getpass
import re
import sys
from urllib.parse import parse_qs, urlsplit


INSTITUTION = "Zhejiang University of Technology"
TARGET = "PaperMaster/IEEE Xplore/oauth.zjut.edu.cn"


def supported(institution):
    return institution.strip().casefold() in (INSTITUTION.casefold(), "浙江工业大学")


def save_account():
    import win32cred

    if not sys.stdin.isatty():
        sys.exit("Run account setup from an interactive terminal.")
    username = getpass.getpass("University account: ").strip()
    password = getpass.getpass("University password: ")
    if not username or not password:
        sys.exit("Account setup cancelled.")
    win32cred.CredWrite({
        "Type": win32cred.CRED_TYPE_GENERIC,
        "TargetName": TARGET,
        "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
        "UserName": username,
        "CredentialBlob": password,
    }, 0)
    print("Saved in Windows Credential Manager.")


def account():
    import pywintypes
    import win32cred

    try:
        entry = win32cred.CredRead(TARGET, win32cred.CRED_TYPE_GENERIC)
    except pywintypes.error as error:
        if error.winerror == 1168:
            return None
        raise OSError("Windows Credential Manager is unavailable.") from None
    return entry["UserName"], entry["CredentialBlob"].decode("utf-16-le")


def school_login_url(url):
    location = urlsplit(url)
    if (location.scheme, location.netloc, location.path) != ("https", "oauth.zjut.edu.cn", "/cas/login"):
        return False
    services = parse_qs(location.query, keep_blank_values=True).get("service", [])
    return len(services) <= 1 and all(
        re.fullmatch(r"https://[a-zA-Z0-9.-]+\.zjut\.edu\.cn(?:/.*)?", service) for service in services
    )


if __name__ == "__main__":
    argparse.ArgumentParser(description="Save or replace the Zhejiang University of Technology account "
                                        "in Windows Credential Manager. Both prompts hide input.").parse_args()
    save_account()
