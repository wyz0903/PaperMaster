"""Configure the current Windows account from the desktop installer."""
from pathlib import Path
import winreg
import zipfile


def remove_skill(folder, package):
    """Keep locally edited files and anything outside the installed package."""
    with zipfile.ZipFile(package) as skill:
        for name in skill.namelist():
            file = folder.parent / name
            if not file.is_file() or not file.resolve().is_relative_to(folder.resolve()):
                continue
            if file.read_bytes() == skill.read(name):
                file.unlink()
                if file.parent != folder and not any(file.parent.iterdir()):
                    file.parent.rmdir()


def configure(executable, install, codex, claude, *, upgrading=False):
    directory = executable.parent
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        paths = [item for item in value.split(";") if item and Path(item) != directory]
        if install:
            paths.insert(0, str(directory))
            winreg.SetValueEx(key, "PAPERMASTER_EXE", 0, winreg.REG_SZ, str(executable))
        else:
            try:
                if Path(winreg.QueryValueEx(key, "PAPERMASTER_EXE")[0]) == executable:
                    winreg.DeleteValue(key, "PAPERMASTER_EXE")
            except FileNotFoundError:
                pass
        if value != ";".join(paths):
            winreg.SetValueEx(key, "Path", 0, kind, ";".join(paths))
    if upgrading:
        return
    package = directory.parent / "papermaster.skill"
    for selected, client in [(codex, ".agents"), (claude, ".claude")]:
        folder = Path.home() / client / "skills" / "papermaster"
        owner = folder / ".papermaster-installer"
        if install and selected:
            managed = not folder.exists() or not any(folder.iterdir()) or owner.is_file()
            with zipfile.ZipFile(package) as skill:
                skill.extractall(folder.parent)
            if managed:
                owner.write_text(str(executable), encoding="utf-8")
        elif not install and owner.is_file() and Path(owner.read_text(encoding="utf-8")) == executable:
            remove_skill(folder, package)
            owner.unlink()
            if not any(folder.iterdir()):
                folder.rmdir()
