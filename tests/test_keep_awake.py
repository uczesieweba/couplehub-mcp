"""The public keep-awake page must never initiate MCP or call the API."""
import unittest
from unittest.mock import patch
from starlette.testclient import TestClient
from mcp.server.sse import SseServerTransport
from server import mcp, LEGACY_TOOLS
from protected_app import create_app
from test_memory import test_auth

class KeepAwakeTests(unittest.TestCase):
    def test_both_app_modes(self):
        for factory in (lambda: None, test_auth):
            with self.subTest(factory=factory), patch.object(
                SseServerTransport, "connect_sse"
            ) as connect_sse, patch("server.api") as api, TestClient(
                create_app(mcp, LEGACY_TOOLS, provider_factory=factory)
            ) as client:
                page = client.get("/keep-awake")
                self.assertEqual(page.status_code, 200)
                self.assertIn("CoupleHub keep-awake", page.text)
                self.assertIn('src="/keep-awake.js"', page.text)
                self.assertIn("connect-src 'self'", page.headers["Content-Security-Policy"])
                self.assertEqual(page.headers["Cache-Control"], "no-store")
                script = client.get("/keep-awake.js")
                self.assertEqual(script.status_code, 200)
                self.assertIn("fetch('/health'", script.text)
                self.assertIn("15 * 60 * 1000", script.text)
                self.assertEqual(client.get("/keep-awake.css").status_code, 200)
                self.assertEqual(client.get("/health").text, "OK")
                connect_sse.assert_not_called()
                api.assert_not_called()
