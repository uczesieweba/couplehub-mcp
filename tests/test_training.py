import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastmcp.server.auth.providers.auth0 import Auth0Provider
from starlette.testclient import TestClient

from protected_app import CoupleHubAuth0Provider, create_app
from server import LEGACY_TOOLS, mcp, api
from memory_tools import memory_api
from oauth_storage import household_headers
from training_tools import training_read, training_write


def token(sub):
    return SimpleNamespace(claims={"sub": sub}, scopes=["openid", "memory:access"])


@patch.dict(os.environ, {"CH_MEMORY_API_KEY": "K" * 40})
class TrainingTests(unittest.TestCase):
    def test_cannot_use_without_a_verified_subject(self):
        for bad in [None, token(""), token("test\n"), SimpleNamespace(claims={"sub": "t"}, scopes=[])]:
            with patch("oauth_storage.get_access_token", return_value=bad), patch("httpx.get") as get, patch("httpx.Client") as client:
                with self.assertRaises(PermissionError):
                    training_read("plans")
                with self.assertRaises(PermissionError):
                    api("GET", "/chores")
                with self.assertRaises(PermissionError):
                    memory_api("GET", "/memory")
                get.assert_not_called()
                client.assert_not_called()

    def test_subject_taken_from_verified_token_and_api_errors_redacted(self):
        with patch("oauth_storage.get_access_token", return_value=token("auth0|abc")), patch("httpx.get") as get:
            get.return_value = httpx.Response(200, json={"plans": []}, request=httpx.Request("GET", "https://example.invalid"))
            self.assertEqual(training_read("plans"), {"plans": []})
            identity = get.call_args.kwargs["headers"]["X-CH-Training-Subject"]
            self.assertRegex(identity, r"^ch_[a-f0-9]{32}$")
            self.assertEqual(identity, household_headers()["X-CH-Training-Subject"])
            with patch("oauth_storage.get_access_token", return_value=token("auth0|xyz")):
                self.assertNotEqual(identity, household_headers()["X-CH-Training-Subject"])
            get.return_value = httpx.Response(403, text="private records", request=httpx.Request("GET", "https://example.invalid"))
            with self.assertRaisesRegex(RuntimeError, "unavailable") as err:
                training_read("sessions")
            self.assertNotIn("private records", str(err.exception))

    def test_confirmed_training_writes_use_only_bound_identity(self):
        with patch("httpx.post") as post:
            with self.assertRaises(ValueError):
                training_write("groups", False)
            with patch("oauth_storage.get_access_token", return_value=None):
                with self.assertRaises(PermissionError):
                    training_write("groups", True)
            post.assert_not_called()
            with patch("oauth_storage.get_access_token", return_value=token("auth0|one")):
                post.return_value = httpx.Response(200, json={"version": 2}, request=httpx.Request("POST","https://example.invalid"))
                self.assertEqual(training_write("groups", True, version=1), {"version": 2})
                self.assertEqual(post.call_args.kwargs["headers"]["X-CH-Training-Subject"],
                                 household_headers()["X-CH-Training-Subject"])
                self.assertEqual(post.call_args.kwargs["json"], {"version": 1, "confirmed": True})
                post.return_value = httpx.Response(403, text="sensitive body", request=httpx.Request("POST","https://example.invalid"))
                with self.assertRaises(RuntimeError) as err:
                    training_write("groups", True)
                self.assertNotIn("sensitive body", str(err.exception))

    def test_private_mode_without_auth0(self):
        with TestClient(create_app(mcp, LEGACY_TOOLS, provider_factory=lambda: None)) as client:
            self.assertEqual(client.get("/health").status_code, 200)
            self.assertEqual(client.get("/sse").status_code, 403)
            self.assertEqual(client.post("/messages/").status_code, 403)


class AccountTests(unittest.IsolatedAsyncioTestCase):
    @patch.dict(os.environ, {"CH_PRIVATE_HOUSEHOLD": "1", "CH_HOUSEHOLD_SUBJECTS": '["owner"]'})
    async def test_private_mode_refuses_training_only_subject(self):
        provider = object.__new__(CoupleHubAuth0Provider)
        for sub in ["guest", "owner"]:
            verified = token(sub)
            with patch.object(Auth0Provider, "load_access_token", new=AsyncMock(return_value=verified)):
                result = await provider.load_access_token("sample")
                self.assertIs(result, verified if sub == "owner" else None)
