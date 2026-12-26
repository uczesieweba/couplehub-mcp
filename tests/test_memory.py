import asyncio
import json
import os
import unittest
from unittest.mock import patch
import httpx
from starlette.testclient import TestClient
from fastmcp import Client
from fastmcp.server.auth.providers.jwt import JWTVerifier

from server import mcp, LEGACY_TOOLS
from protected_app import create_app, create_protected_server
from oauth_storage import HostidoOAuthStore

def test_auth():
    return JWTVerifier(jwks_uri="https://example.invalid/jwks", issuer="https://example.invalid", audience="ch-test", required_scopes=["memory:access"])

class StorageTests(unittest.IsolatedAsyncioTestCase):
    async def test_storage_round_trip(self):
        database={}
        def handler(request):
            b=json.loads(request.content)
            self.assertEqual(request.headers["X-CH-Memory-Key"],"K"*32)
            key=b["key"]; op=b["op"]
            if op=="put":
                database[key]=b
                return httpx.Response(200,json={"ok": True})
            if op=="get":
                item=database.get(key,{})
                return httpx.Response(200,json={"value":item.get("value"),"expires_at":item.get("expires_at")})
            return httpx.Response(200,json={"deleted":database.pop(key,None) is not None})
        transport=httpx.MockTransport(handler)
        store=HostidoOAuthStore("K"*32,"S"*32,transport=transport)
        await store.put("key",{"token":"fixture secret"},collection="first",ttl=120)
        self.assertNotIn("fixture secret",str(database))
        fresh=HostidoOAuthStore("K"*32,"S"*32,transport=transport)
        self.assertEqual(await fresh.get("key",collection="first"),{"token":"fixture secret"})
        self.assertIsNone(await fresh.get("key",collection="second"))
        self.assertTrue(await fresh.delete("key",collection="first"))
        self.assertIsNone(await fresh.get("key",collection="first"))

class AppTests(unittest.TestCase):
    def test_http_access(self):
        with TestClient(create_app(mcp,LEGACY_TOOLS,provider_factory=test_auth)) as client:
            self.assertEqual(client.get("/health").text,"OK")
            self.assertEqual(client.head("/health").status_code,200)
            self.assertEqual(client.post("/mcp",headers={"Accept":"application/json, text/event-stream"},json={"jsonrpc":"2.0","id":1,"method":"tools/list"}).status_code,401)

    def test_missing_configuration(self):
        with TestClient(create_app(mcp,LEGACY_TOOLS,provider_factory=lambda: None)) as client:
            self.assertEqual(client.get("/health").text,"OK")
            self.assertEqual(client.post("/mcp",json={}).status_code,404)

    def test_legacy_tool_isolation(self):
        async def verify():
            async with Client(mcp) as client:
                public = {t.name for t in await client.list_tools()}
            secure=create_protected_server(LEGACY_TOOLS,test_auth())
            async with Client(secure) as client:
                private={t.name for t in await client.list_tools()}
            training = {"get_training_programmes", "get_workout_sessions", "get_workout_session", "get_training_progress", "get_couplehub_connector_id",
                        "get_progression_groups", "get_progression_history", "update_workout_session",
                        "delete_workout_session", "update_training_programme", "link_exercise_progression",
                        "unlink_exercise_progression", "update_progression_rules"}
            self.assertFalse(public & training)
            diet = {"get_diet_context","get_diet_diary","get_diet_entry","search_common_foods",
                    "preview_diet_meal","preview_diet_correction","preview_common_food",
                    "confirm_diet_change","get_diet_operation"}
            self.assertFalse(public & diet)
            self.assertEqual(private-public,training | diet | {"search_memory","get_memory","save_memory","update_memory","link_memories","archive_memory","upload_memory_attachment","get_memory_attachment","delete_memory_attachment"})
            self.assertIn("get_meal_calendar",public)
        asyncio.run(verify())
