"""Verify per-user integration without writing to the Windows registry."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile


@unittest.skipUnless(os.name == "nt", "Windows installer")
class SetupTests(unittest.TestCase):
    def setUp(self):
        import winreg

        home = self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        executable = self.executable = home / "Program Files" / "papermaster-agent" / "papermaster.exe"
        executable.parent.mkdir(parents=True)
        with zipfile.ZipFile(executable.parent.parent / "papermaster.skill", "w") as skill:
            skill.writestr("papermaster/SKILL.md", "PaperMaster")
            skill.writestr("papermaster/references/guide.md", "Instructions")
        self.codex = home / ".agents/skills/papermaster"
        self.claude = home / ".claude/skills/papermaster"
        self.previous = r"%USERPROFILE%\bin;C:\Tools"
        values = self.values = {"Path": (self.previous, winreg.REG_EXPAND_SZ)}
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch.object(winreg, "CreateKey"))
        self.enterContext(patch.object(winreg, "QueryValueEx", side_effect=lambda key, name: values[name]))
        self.enterContext(patch.object(winreg, "SetValueEx", side_effect=lambda key, name, reserved, kind, value:
                                       values.update({name: (value, kind)})))
        self.enterContext(patch.object(winreg, "DeleteValue", side_effect=lambda key, name: values.pop(name)))

    def test_selected_clients_and_path_round_trip(self):
        import winreg
        from papermaster.setup_user import configure

        executable, previous, values = self.executable, self.previous, self.values
        configure(executable, True, True, False)
        self.assertTrue((self.codex / "SKILL.md").is_file())
        self.assertFalse(self.claude.exists())
        configure(executable, True, False, True)
        self.assertTrue((self.claude / "SKILL.md").is_file())
        self.assertEqual(values["PAPERMASTER_EXE"][0], str(executable))
        self.assertEqual(values["Path"], (str(executable.parent) + ";" + previous, winreg.REG_EXPAND_SZ))
        configure(executable, False, False, False)
        self.assertEqual(values, {"Path": (previous, winreg.REG_EXPAND_SZ)})
        self.assertFalse(self.codex.exists())
        self.assertFalse(self.claude.exists())

    def test_uninstall_preserves_edits_and_extra_files(self):
        from papermaster.setup_user import configure

        configure(self.executable, True, True, False)
        (self.codex / "SKILL.md").write_text("PaperReader")
        (self.codex / "notes.md").write_text("Personal notes")
        configure(self.executable, False, False, False)
        self.assertEqual((self.codex / "SKILL.md").read_text(), "PaperReader")
        self.assertEqual((self.codex / "notes.md").read_text(), "Personal notes")
        self.assertFalse((self.codex / "references").exists())
        self.assertFalse((self.codex / ".papermaster-installer").exists())

    def test_manual_skill_is_not_claimed_by_the_installer(self):
        from papermaster.setup_user import configure

        self.codex.mkdir(parents=True)
        (self.codex / "SKILL.md").write_text("PaperMaster")
        configure(self.executable, True, True, False)
        configure(self.executable, False, False, False)
        self.assertTrue((self.codex / "SKILL.md").is_file())

    def test_upgrade_and_other_installation_leave_managed_skill_in_place(self):
        from papermaster.setup_user import configure

        configure(self.executable, True, True, False)
        configure(self.executable, False, False, False, upgrading=True)
        self.assertTrue((self.codex / "SKILL.md").is_file())
        configure(self.executable, True, True, False)
        configure(self.home / "Other" / "papermaster.exe", False, False, False)
        self.assertTrue((self.codex / "SKILL.md").is_file())
        configure(self.executable, False, False, False)
        self.assertFalse(self.codex.exists())
