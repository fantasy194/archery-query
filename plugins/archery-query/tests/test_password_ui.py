"""Exercise encrypted password entry without using real profiles or credentials."""
import base64
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import password_ui
from profile_store import ArcheryError


def encrypt(session, password):
    encode = lambda value: base64.b64encode(value).decode("ascii")
    key = bytes(range(32))
    iv = bytes(range(12))
    public = serialization.load_der_public_key(base64.b64decode(session["public_key_spki"]))
    wrapped = public.encrypt(key, padding.OAEP(
        mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None))
    ciphertext = AESGCM(key).encrypt(iv, password.encode("utf-8"), session["session_id"].encode("utf-8"))
    return {"session_id": session["session_id"], "encrypted_key": encode(wrapped),
            "iv": encode(iv), "ciphertext": encode(ciphertext)}


class PasswordUiTest(unittest.TestCase):
    def setUp(self):
        password_ui._sessions.clear()
        self.revision = patch.object(password_ui.profile_store, "profile_revision", return_value="revision-1")
        self.save = patch.object(password_ui.profile_store, "save_settings")
        self.revision.start()
        self.saved = self.save.start()

    def tearDown(self):
        self.revision.stop()
        self.save.stop()
        password_ui._sessions.clear()

    def start(self, environment="uat"):
        result = password_ui.call("begin_password_save", {"environment": environment, "revision": "revision-1"})
        return result["structuredContent"]

    def test_encrypt_save_and_replay(self):
        action = password_ui.call("configure_password__uat", {})
        self.assertEqual(action["structuredContent"], {"action": "set_password", "environment": "uat", "revision": "revision-1"})
        args = encrypt(self.start(), "synthetic-password")
        self.assertNotIn("synthetic-password", repr(args))
        result = password_ui.call("save_password_secure", args)
        self.assertEqual(result["structuredContent"], {"saved": True, "environment": "uat"})
        self.assertNotIn("synthetic-password", repr(result))
        self.saved.assert_called_once_with("uat", {"password": "synthetic-password"}, expected_revision="revision-1")
        self.assertTrue(password_ui.call("save_password_secure", args)["isError"])
        self.saved.assert_called_once()

    def test_tampering_and_expired_session_are_rejected(self):
        args = encrypt(self.start("prod"), "synthetic-password")
        args["ciphertext"] = base64.b64encode(b"x" * 20).decode("ascii")
        self.assertTrue(password_ui.call("save_password_secure", args)["isError"])
        args = encrypt(self.start(), "synthetic-password")
        password_ui._sessions[args["session_id"]]["expires"] = 0
        self.assertTrue(password_ui.call("save_password_secure", args)["isError"])
        self.saved.assert_not_called()

    def test_revision_conflict_preserves_password(self):
        args = encrypt(self.start(), "synthetic-password")
        self.saved.side_effect = ArcheryError("环境配置已改变")
        result = password_ui.call("save_password_secure", args)
        self.assertTrue(result["isError"])
        self.assertNotIn("synthetic-password", repr(result))
        self.assertTrue(password_ui.call("begin_password_save", {"environment": "uat", "revision": "stale"})["isError"])

    def test_app_resource_and_tool_visibility(self):
        for tool in password_ui.TOOLS.values():
            self.assertEqual(tool["_meta"]["ui"]["visibility"], ["app"])
        result = password_ui.resource()["contents"][0]
        self.assertEqual(result["uri"], password_ui.URI)
        self.assertIn('type="password"', result["text"])
        self.assertEqual(result["_meta"]["ui"]["csp"]["connectDomains"], [])


if __name__ == "__main__":
    unittest.main()
