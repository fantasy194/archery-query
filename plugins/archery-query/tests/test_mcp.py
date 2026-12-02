"""Offline regression checks using synthetic identities and responses."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch


SERVER = Path(__file__).resolve().parents[1] / "server"
sys.path.insert(0, str(SERVER))

from archery_client import Archery  # noqa: E402
from profile_store import ArcheryError  # noqa: E402
import mcp_server  # noqa: E402


SITE = "https://archery.example.test"
ISSUER = "https://id.example.test/realms/test"
PROFILE = {"username": "test-user", "password": "test-password"}


class Response:
    def __init__(self, url, status=200, headers=None, text="", body=None):
        self.url = url
        self.status_code = status
        self.headers = headers or {}
        self.text = text
        self.body = body
        self.is_redirect = status in (301, 302, 303, 307, 308) and "Location" in self.headers

    def json(self):
        return self.body


def ok(url, body=None):
    return Response(url, headers={"Content-Type": "application/json"},
                    body=body or {"status": 0, "code": "OK"})


class LoginTests(unittest.TestCase):
    def setUp(self):
        self.client = Archery(SITE, ISSUER)
        self.client.session = Mock()
        self.client.session.cookies = MagicMock()

    def test_login_and_post_query_with_csrf(self):
        auth = ISSUER + "/protocol/openid-connect/auth?client_id=archery&redirect_uri=" + SITE + "/oidc/callback/"
        form_url = ISSUER + "/login-actions/authenticate?session_code=synthetic"
        self.client.session.get.side_effect = [
            Response(SITE + "/oidc/authenticate/", 302, {"Location": auth}),
            Response(auth, text='<form id="kc-form-login" action="' + form_url + '"></form>'),
            Response(SITE + "/oidc/callback/", 302, {"Location": SITE + "/"}),
            Response(SITE + "/"),
            Response(SITE + "/sqlquery/", text='<input name="csrfmiddlewaretoken" value="csrf-synthetic">'),
        ]
        self.client.session.post.return_value = Response(form_url, 302, {"Location": SITE + "/oidc/callback/"})
        self.client.login(PROFILE)
        self.client.session.post.assert_called_once()
        self.assertEqual(self.client.session.post.call_args.args[0], form_url)
        self.assertEqual(self.client.session.post.call_args.kwargs["data"], PROFILE)
        self.client.session.request.return_value = ok(SITE + "/api/v1/query/")
        payload = {"instance_name": "instance", "db_name": "database", "sql_content": "SELECT 1"}
        self.client.api("", payload, lambda: PROFILE)
        kwargs = self.client.session.request.call_args.kwargs
        self.assertEqual(kwargs["json"], payload)
        self.assertEqual(kwargs["headers"]["X-CSRFToken"], "csrf-synthetic")
        self.assertEqual(kwargs["headers"]["Origin"], SITE)
        self.assertEqual(kwargs["headers"]["Referer"], SITE + "/sqlquery/")

    def test_form_action_cannot_send_credentials_to_another_origin(self):
        auth = ISSUER + "/protocol/openid-connect/auth?client_id=archery&redirect_uri=" + SITE + "/oidc/callback/"
        self.client.session.get.side_effect = [
            Response(SITE + "/oidc/authenticate/", 302, {"Location": auth}),
            Response(auth, text='<form id="kc-form-login" action="https://other.example.test/login"></form>'),
        ]
        with self.assertRaises(ArcheryError):
            self.client.login(PROFILE)
        self.client.session.post.assert_not_called()

    def test_custom_client_must_match(self):
        entry = SITE + "/oidc/authenticate/"
        auth = ISSUER + "/protocol/openid-connect/auth?client_id=archery"
        self.client.session.get.return_value = Response(entry, 302, {"Location": auth})
        with self.assertRaisesRegex(ArcheryError, "client ID"):
            self.client.login(dict(PROFILE, client_id="custom"))
        self.client.session.post.assert_not_called()

    def test_expired_session_reauthenticates_once(self):
        self.client.csrf = "old"
        self.client.session.request.side_effect = [
            Response(SITE + "/api/v1/query/", 401),
            ok(SITE + "/api/v1/query/"),
        ]
        self.client.login = Mock(side_effect=lambda _: setattr(self.client, "csrf", "new"))
        loader = Mock(return_value=PROFILE)
        self.client.api("", {"sql_content": "SELECT 1"}, loader)
        self.client.login.assert_called_once_with(PROFILE)
        self.assertEqual(self.client.session.request.call_count, 2)
        self.assertEqual(self.client.session.request.call_args.kwargs["headers"]["X-CSRFToken"], "new")

    def test_forbidden_does_not_retry_query(self):
        self.client.csrf = "csrf"
        self.client.session.request.return_value = Response(SITE + "/api/v1/query/", 403)
        self.client.login = Mock()
        with self.assertRaises(ArcheryError):
            self.client.api("", {"sql_content": "SELECT 1"}, lambda: PROFILE)
        self.client.login.assert_not_called()
        self.client.session.request.assert_called_once()


class ServerTests(unittest.TestCase):
    def setUp(self):
        mcp_server.clients.clear()

    def tearDown(self):
        mcp_server.clients.clear()

    def test_rejects_invalid_query_and_incomplete_schema_before_authentication(self):
        with patch.object(mcp_server, "load_profile") as load:
            with self.assertRaises(ArcheryError):
                mcp_server.call("archery_query", {"environment": "uat", "instance_name": "i",
                                                 "db_name": "d", "sql_content": "SELECT 1; DROP TABLE t"})
            with self.assertRaises(ArcheryError):
                mcp_server.call("archery_schema", {"environment": "uat", "instance_name": "i",
                                                  "resource_type": "column", "db_name": "d"})
            load.assert_not_called()

    def test_environment_cache_and_query_payload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "uat.clixml").touch()
            (root / "prod.clixml").touch()
            fake_profile = {"site": SITE, "issuer": ISSUER, **PROFILE}
            with patch.object(mcp_server, "profile_path", side_effect=lambda env: root / (env + ".clixml")), \
                 patch.object(mcp_server, "load_profile", return_value=fake_profile), \
                 patch.object(mcp_server, "Archery") as factory:
                factory.side_effect = lambda *args: Mock(api=Mock(return_value={"status": 0, "code": "OK"}))
                args = {"environment": "uat", "instance_name": "i", "db_name": "d", "sql_content": "SELECT 1"}
                mcp_server.call("archery_query", args)
                uat = mcp_server.clients["uat"][1]
                mcp_server.call("archery_query", args)
                mcp_server.call("archery_query", dict(args, environment="prod"))
                self.assertEqual(factory.call_count, 2)
                self.assertIsNot(uat, mcp_server.clients["prod"][1])
                self.assertEqual(uat.login.call_count, 1)
                self.assertEqual(uat.api.call_args.args[1]["limit_num"], 50)

    def test_stdio_initialization_and_tools_are_serializable(self):
        initialized = mcp_server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                         "params": {"protocolVersion": "2025-06-18"}})
        listed = mcp_server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(initialized["result"]["protocolVersion"], "2025-06-18")
        self.assertTrue({"archery_instances", "archery_schema", "archery_query"} <=
                        {x["name"] for x in listed["result"]["tools"]})
        json.dumps([initialized, listed])


if __name__ == "__main__":
    unittest.main()
