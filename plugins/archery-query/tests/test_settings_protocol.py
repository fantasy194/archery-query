"""Native settings wire contract with synthetic profiles."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import mcp_server
import settings
from profile_store import ArcheryError


def request(method, params=None):
    return mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})["result"]


class SettingsProtocolTest(unittest.TestCase):
    def setUp(self):
        self.profiles = {
            "uat": {"site": "https://uat.example.test", "issuer": "https://id.example.test/realms/uat",
                    "username": "uat-reader", "client_id": "", "has_password": True},
            "prod": {"site": "https://prod.example.test", "issuer": "https://id.example.test/realms/prod",
                     "username": "prod-reader", "client_id": "other", "has_password": False},
        }
        self.reader = patch.object(settings, "settings_values", side_effect=lambda env: self.profiles[env].copy())
        self.writer = patch.object(settings, "save_settings", side_effect=lambda env, changes: self.profiles[env].update(changes))
        self.reader.start()
        self.writer.start()
        self.addCleanup(self.reader.stop)
        self.addCleanup(self.writer.stop)

    def test_native_capability_layout_and_password_button(self):
        initialized = request("initialize", {"protocolVersion": "2025-06-18"})
        self.assertEqual(initialized["capabilities"]["experimental"]["openai/settings"],
                         {"readTool": "settings_read", "updateTool": "settings_update"})
        read = request("tools/call", {"name": "settings_read", "arguments": {}})["structuredContent"]
        self.assertEqual(set(read["values"]), {"uat__username", "prod__username"})
        self.assertEqual(set(read["schema"]["properties"]), set(read["values"]))
        self.assertNotIn("https://", json.dumps(read))
        self.assertEqual([group["title"] for group in read["layout"]], ["UAT", "PROD"])
        self.assertEqual(read["layout"][0]["items"][-1]["tool"], "configure_password__uat")
        self.assertEqual(read["layout"][0]["items"][-1]["description"], "密码已设置")
        self.assertNotIn("password", read["values"])

    def test_updates_are_scoped_and_password_is_rejected(self):
        saved = request("tools/call", {"name": "settings_update", "arguments": {
            "set": {"uat__username": "new-reader"}}})["structuredContent"]
        self.assertEqual(saved["values"]["uat__username"], "new-reader")
        self.assertEqual(saved["values"]["prod__username"], "prod-reader")
        error = request("tools/call", {"name": "settings_update", "arguments": {
            "set": {"uat__password": "synthetic-secret"}}})
        self.assertTrue(error["isError"])
        self.assertNotIn("synthetic-secret", json.dumps(error))


if __name__ == "__main__":
    unittest.main()
