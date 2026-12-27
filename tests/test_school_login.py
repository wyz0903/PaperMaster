"""Check institutional addresses and temporary Windows credential storage."""
import os
import unittest
from unittest.mock import patch
import uuid

from skill.scripts import school_login


LOGIN = "https://oauth.zjut.edu.cn/cas/login"


class LoginTests(unittest.TestCase):
    def test_exact_school_and_login_destination(self):
        self.assertTrue(school_login.supported("浙江工业大学"))
        self.assertTrue(school_login.supported(school_login.INSTITUTION))
        self.assertFalse(school_login.supported("Zhejiang University"))
        self.assertTrue(school_login.school_login_url(LOGIN + "?service=https://idp.zjut.edu.cn/login"))
        for address in ("http://oauth.zjut.edu.cn/cas/login", "https://oauth.zjut.edu.cn.example.com/cas/login",
                        "https://oauth.zjut.edu.cn@example.org/cas/login", LOGIN + "/other",
                        LOGIN + "?service=https://example.org", LOGIN + "?service=https://idp.zjut.edu.cn@elsewhere.org/",
                        LOGIN + "?service=https://idp.zjut.edu.cn/&service=https://example.org"):
            self.assertFalse(school_login.school_login_url(address))

    @unittest.skipUnless(os.environ.get("PAPERMASTER_TEST_BROWSERS"), "Requires Windows Credential Manager")
    def test_credentials_round_trip_only_in_a_temporary_entry(self):
        import win32cred

        target = "PaperMaster/SelfTest/" + uuid.uuid4().hex
        values = ("exampleStudent", uuid.uuid4().hex + "Ω")
        with patch.object(school_login, "TARGET", target), patch("sys.stdin.isatty", return_value=True), \
                patch("getpass.getpass", side_effect=values), patch("builtins.print") as output:
            self.assertIsNone(school_login.account())
            school_login.save_account()
            try:
                self.assertEqual(school_login.account(), values)
                output.assert_called_once_with("Saved in Windows Credential Manager.")
            finally:
                win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC)
