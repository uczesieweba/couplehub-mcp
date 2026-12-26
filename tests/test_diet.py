import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from diet_tools import register_diet_tools, diet_api


class DietTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.server = FastMCP("Diet tests")
        register_diet_tools(self.server)

    async def test_shape_and_guard(self):
        with patch("diet_tools.diet_api", return_value={"ok":True}) as api:
            async with Client(self.server) as client:
                part = {"name":"Milk","amount":200,"basis":100,"unit":"ml",
                        "nutrients":[60,3.5,5,None],"reference":"label","estimated":False}
                meal = {"date":"2026-01-01","meal":"breakfast",
                        "portions":[{"eater":"self","quantity":120},{"eater":"partner","quantity":80}],
                        "batch":{"food":{"name":"Milk","source":"label","parts":[part]},"yield_amount":200,"unit":"ml"}}
                await client.call_tool("preview_diet_meal", meal)
                req = api.call_args.kwargs["data"]
                self.assertEqual(req["action"], "log_meal")
                self.assertEqual(req["data"]["batch"]["yield"], 200)
                self.assertEqual(req["data"]["batch"]["food"]["parts"][0]["nutrients"][-1], None)
                self.assertEqual(req["data"]["portions"], meal["portions"])
                api.reset_mock()
                with self.assertRaises(ToolError):
                    await client.call_tool("confirm_diet_change",{"operation_id":"a"*32,"confirmed":False})
                api.assert_not_called()
                await client.call_tool("confirm_diet_change",{"operation_id":"a"*32,"confirmed":True})
                api.assert_called_once_with("commit",data={"operation_id":"a"*32,"confirmed":True})

    async def test_template_and_correction(self):
        with patch("diet_tools.diet_api", return_value={"ok":True}) as api:
            async with Client(self.server) as client:
                changes = [{"index":2,"op":"add","amount":50}]
                portion={"food_id":"f"*32,"eater":"partner","version":1,"serving_version":0,"changes":changes}
                await client.call_tool("preview_diet_meal",{"date":"2026-01-02","meal":"breakfast","portions":[portion]})
                self.assertEqual(api.call_args.kwargs["data"]["data"]["portions"],[portion])
                await client.call_tool("preview_diet_correction",{"entry_id":"a"*32,"revision":1,"remove":True})
                self.assertEqual(api.call_args.kwargs["data"],{"action":"void_entry","data":{"entry_id":"a"*32,"revision":1}})

    @patch.dict(os.environ, {"CH_MEMORY_API_KEY":"K"*40})
    async def test_auth_and_errors(self):
        token=SimpleNamespace(claims={"sub":"auth0|one"},scopes=["openid","memory:access"])
        with patch("oauth_storage.get_access_token",return_value=None), patch("httpx.get") as get:
            with self.assertRaises(PermissionError):
                diet_api("bootstrap")
            get.assert_not_called()
        with patch("oauth_storage.get_access_token",return_value=token), patch("httpx.get") as get:
            get.return_value=httpx.Response(403,text="sensitive")
            with self.assertRaises(PermissionError) as denied:
                diet_api("bootstrap")
            self.assertNotIn("sensitive",str(denied.exception))
            self.assertTrue(get.call_args.kwargs["headers"]["X-CH-Training-Subject"].startswith("ch_"))
            with patch("httpx.post",side_effect=httpx.ReadTimeout("timeout")):
                with self.assertRaisesRegex(RuntimeError,"Save unconfirmed"):
                    diet_api("commit",data={})
            invalid = httpx.Response(200, text="<html>upstream error</html>", request=httpx.Request("POST","https://example.test"))
            with patch("httpx.post",return_value=invalid):
                with self.assertRaisesRegex(RuntimeError,"Save unconfirmed"):
                    diet_api("commit",data={})
