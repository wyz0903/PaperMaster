"""Institutional sign-in and optional Windows Credential Manager integration."""
import argparse
import getpass
import re
import sys
from urllib.parse import parse_qs, urlsplit


INSTITUTION = "Zhejiang University of Technology"
ENTITY = "https://idp.zjut.edu.cn/idp/shibboleth"
TARGET = "PaperMaster/IEEE Xplore/oauth.zjut.edu.cn"


def supported(institution):
    return institution.strip().casefold() in (INSTITUTION.casefold(), "浙江工业大学")


def identity_provider(settings):
    if supported(settings.get("institution", "")):
        return ENTITY
    value = settings.get("entityId", "")
    if re.fullmatch(r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?:/[A-Za-z0-9_./~-]*)?", value):
        return value


def store_account(username, password):
    import win32cred

    if not username or not password:
        return False
    win32cred.CredWrite({
        "Type": win32cred.CRED_TYPE_GENERIC,
        "TargetName": TARGET,
        "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
        "UserName": username,
        "CredentialBlob": password,
    }, 0)
    return True


def prompt_account():
    """Collect credentials in the Windows dialog without passing them to the desktop."""
    import pywintypes
    import win32cred

    try:
        username, password, _ = win32cred.CredUIPromptForCredentials(
            TargetName="oauth.zjut.edu.cn", AuthError=0,
            Flags=win32cred.CREDUI_FLAGS_GENERIC_CREDENTIALS | win32cred.CREDUI_FLAGS_ALWAYS_SHOW_UI
                  | win32cred.CREDUI_FLAGS_DO_NOT_PERSIST,
            UiInfo={"CaptionText": "PaperMaster", "MessageText":
                    "Save your Zhejiang University of Technology account in Windows Credential Manager."})
    except pywintypes.error as error:
        if error.winerror == 1223:
            return False
        raise
    return store_account(username.strip(), password)


def save_account():
    if not sys.stdin.isatty():
        sys.exit("Run account setup from an interactive terminal.")
    if not store_account(getpass.getpass("University account: ").strip(), getpass.getpass("University password: ")):
        sys.exit("Account setup cancelled.")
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
