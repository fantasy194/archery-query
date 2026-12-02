"""Windows DPAPI storage checks with temporary synthetic profiles."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import profile_store


DEFAULTS = {"site": "https://archery.example.test", "issuer": "https://identity.example.test/realms/test", "client_id": "archery"}


class ProfileStorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path_patch = patch.object(profile_store, "profile_path", side_effect=lambda env: self.root / (env + ".clixml"))
        self.defaults_patch = patch.object(profile_store, "_environment_defaults", return_value=DEFAULTS.copy())
        self.path_patch.start()
        self.defaults_patch.start()

    def tearDown(self):
        self.defaults_patch.stop()
        self.path_patch.stop()
        self.tmp.cleanup()

    def test_partial_updates_encrypt_and_preserve_password(self):
        empty = profile_store.settings_values("uat")
        self.assertEqual(empty["client_id"], "archery")
        self.assertEqual(empty["site"], DEFAULTS["site"])
        profile_store.save_settings("uat", {"username": "test-user"})
        saved = profile_store.save_settings("uat", {"password": "synthetic password"})
        self.assertTrue(saved["has_password"])
        self.assertNotIn("password", saved)
        path = self.root / "uat.clixml"
        contents = path.read_bytes()
        self.assertNotIn("synthetic password".encode(), contents)
        self.assertNotIn("synthetic password".encode("utf-16-le"), contents)
        profile_store.save_settings("uat", {"password": ""})
        loaded = profile_store.load_profile(path)
        self.assertEqual(loaded["password"], "synthetic password")
        self.assertEqual(loaded["username"], "test-user")
        self.assertEqual(loaded["client_id"], "archery")

    def test_identity_or_destination_changes_clear_password(self):
        profile_store.save_settings("uat", {"username": "test-user", "password": "synthetic"})
        self.assertTrue(profile_store.save_settings("uat", {"username": "test-user"})["has_password"])
        self.assertFalse(profile_store.save_settings("uat", {"username": "new-user"})["has_password"])
        with self.assertRaises(profile_store.ArcheryError):
            profile_store.load_profile(self.root / "uat.clixml")

    def test_stale_password_form_cannot_overwrite_profile(self):
        profile_store.save_settings("uat", {"username": "test-user"})
        revision = profile_store.profile_revision("uat")
        profile_store.save_settings("uat", {"username": "changed-user"})
        with self.assertRaisesRegex(profile_store.ArcheryError, "changed"):
            profile_store.save_settings("uat", {"password": "synthetic"}, expected_revision=revision)
        self.assertFalse(profile_store.settings_values("uat")["has_password"])

    def test_legacy_credential_is_preserved_when_settings_are_updated(self):
        path = self.root / "uat.clixml"
        script = (
            "$s=[Security.SecureString]::new();"
            "foreach($c in 'synthetic'.ToCharArray()){$s.AppendChar($c)};"
            "$s.MakeReadOnly();"
            "[pscustomobject]@{site='https://archery.example.test';"
            "issuer='https://identity.example.test/realms/test';"
            "credential=[pscredential]::new('legacy-user',$s)}"
            "|Export-Clixml -LiteralPath $env:ARCHERY_TEST_PROFILE"
        )
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=dict(os.environ, ARCHERY_TEST_PROFILE=str(path)), check=True, capture_output=True,
        )
        before = profile_store.settings_values("uat")
        self.assertEqual(before["username"], "legacy-user")
        self.assertTrue(before["has_password"])
        profile_store.save_settings("uat", {"username": "legacy-user"})
        loaded = profile_store.load_profile(path)
        self.assertEqual(loaded["username"], "legacy-user")
        self.assertEqual(loaded["password"], "synthetic")
        self.assertEqual(loaded["client_id"], "archery")

    def test_mismatched_legacy_destination_requires_password_again(self):
        profile_store.save_settings("uat", {"username": "test-user", "password": "synthetic"})
        path = self.root / "uat.clixml"
        profile_store._run_store("Save", path, {"changes": {
            "site": "https://other.example.test",
            "issuer": "https://other.example.test/realms/other",
        }})
        # Recreate an old profile with a password at a different destination.
        profile_store._run_store("Save", path, {"changes": {"password": "old-password"}})
        self.assertFalse(profile_store.settings_values("uat")["has_password"])
        with self.assertRaisesRegex(profile_store.ArcheryError, "different destination"):
            profile_store.load_profile(path)
        profile_store.save_settings("uat", {"username": "test-user"})
        self.assertFalse(profile_store.settings_values("uat")["has_password"])
        profile_store.save_settings("uat", {"password": "new-password"})
        self.assertEqual(profile_store.load_profile(path)["password"], "new-password")

    def test_incomplete_legacy_destination_requires_password_again(self):
        path = self.root / "uat.clixml"
        profile_store._run_store("Save", path, {"changes": {
            "username": "test-user", "password": "old-password",
        }})
        self.assertFalse(profile_store.settings_values("uat")["has_password"])
        with self.assertRaisesRegex(profile_store.ArcheryError, "different destination"):
            profile_store.load_profile(path)
        profile_store.save_settings("uat", {"username": "test-user"})
        self.assertFalse(profile_store.settings_values("uat")["has_password"])

    def test_external_destination_update_is_rejected(self):
        with self.assertRaises(profile_store.ArcheryError):
            profile_store.save_settings("uat", {"site": "https://other.example.test"})
        self.assertFalse((self.root / "uat.clixml").exists())


if __name__ == "__main__":
    unittest.main()
