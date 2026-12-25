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
                self.assertIn("CoupleHubMemory", page.text)
                self.assertIn("Teddy", page.text)
                self.assertIn('src="/keep-awake.js"', page.text)
                for service in ("hub", "ted"):
                    for field in ("details", "summary", "reason", "report", "copy", "feedback"):
                        self.assertIn(f'id="{service}-{field}"', page.text)
                self.assertIn("connect-src 'self' https://ted-mcp-43yo.onrender.com/health;",
                              page.headers["Content-Security-Policy"])
                self.assertEqual(page.headers["Cache-Control"], "no-store")
                self.assertEqual(page.headers["Referrer-Policy"], "no-referrer")
                script = client.get("/keep-awake.js")
                self.assertEqual(script.status_code, 200)
                self.assertIn("https://ted-mcp-43yo.onrender.com/health", script.text)
                self.assertIn("url: '/health'", script.text)
                self.assertNotIn('/mcp', script.text)
                self.assertNotIn('/sse', script.text)
                self.assertEqual(client.get("/keep-awake.css").status_code, 200)
                self.assertEqual(client.get("/health").text, "OK")
                connect_sse.assert_not_called()
                api.assert_not_called()
