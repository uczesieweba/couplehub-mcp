import asyncio
import base64
import unittest
from unittest.mock import patch
import httpx
from fastmcp import FastMCP, Client
from memory_files import OpenAIFile, download_photo, approved_file_url, MAX_PHOTO_BYTES
from memory_tools import register_memory_tools
from memory_photo_ui import PHOTO_UI_URI, PHOTO_UI_MIME

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aB3sAAAAASUVORK5CYII="
DATA = base64.b64decode(PNG)
FILE = OpenAIFile(download_url="https://files.oaiusercontent.com/fixture?signature=fixture",file_id="file_fixture",mime_type="image/png",file_name="tiny.png")
class FileTests(unittest.TestCase):
    def test_url_validation(self):
        for bad in ("http://files.oaiusercontent.com/x","https://127.0.0.1/x","https://files.oaiusercontent.com.evil.test/x",
                    "https://evil.test/x","https://user@files.oaiusercontent.com/x","https://files.oaiusercontent.com:123/x"):
            self.assertFalse(approved_file_url(bad),bad)
        self.assertTrue(approved_file_url(FILE.download_url))
    def test_download(self):
        self.assertEqual(DATA, download_photo(FILE,transport=httpx.MockTransport(lambda _:httpx.Response(200,content=DATA))))
        with self.assertRaises(ValueError):
            download_photo(FILE, transport=httpx.MockTransport(lambda _:httpx.Response(302,headers={"Location":"http://127.0.0.1/"})))
        with self.assertRaises(ValueError):
            download_photo(FILE, transport=httpx.MockTransport(lambda _:httpx.Response(200,headers={"content-length":str(MAX_PHOTO_BYTES+1)},content=DATA)))
        with self.assertRaises(ValueError):
            download_photo(FILE, transport=httpx.MockTransport(lambda _:httpx.Response(200,content=b"x"*(MAX_PHOTO_BYTES+1))))
    def test_tools(self):
        server=FastMCP("fixture")
        register_memory_tools(server)
        async def run():
            async with Client(server) as client:
                listed=await client.list_tools()
                retrieve=next(t for t in listed if t.name=="get_memory_attachment")
                self.assertEqual(retrieve.meta["ui"]["resourceUri"],PHOTO_UI_URI)
                self.assertEqual(retrieve.meta["openai/outputTemplate"],PHOTO_UI_URI)
                resources=await client.list_resources()
                self.assertTrue(any(str(r.uri)==PHOTO_UI_URI for r in resources))
                contents=await client.read_resource(PHOTO_UI_URI)
                self.assertEqual(contents[0].mimeType,PHOTO_UI_MIME)
                self.assertEqual(contents[0].meta["ui"]["csp"]["connectDomains"],[])
                self.assertIn("ui/notifications/tool-result",contents[0].text)
                self.assertNotIn(PNG,contents[0].text)
                upload=next(t for t in listed if t.name=="upload_memory_attachment")
                self.assertEqual(upload.meta["openai/fileParams"],["file"])
                schema=upload.inputSchema
                obj=schema["properties"]["file"]
                if "$ref" in obj: obj=schema["$defs"][obj["$ref"].rsplit("/",1)[-1]]
                self.assertEqual(set(obj["required"]),{"download_url","file_id"})
                self.assertEqual(set(obj["properties"]),{"download_url","file_id","mime_type","file_name"})
                with patch("memory_tools.download_photo",return_value=DATA), patch("memory_tools.memory_api") as api:
                    api.side_effect=[{"id":5},{"attachment":{"id":7}}]
                    result=await client.call_tool("upload_memory_attachment",{"memory_id":5,"file":FILE.model_dump(),"description":"test"})
                    self.assertFalse(result.is_error)
                    call=api.call_args_list[1]
                    self.assertEqual(call.args,("POST","/memory/5/attachments"))
                    self.assertEqual(call.kwargs["json"]["image_base64"],PNG)
                    self.assertEqual(call.kwargs["json"]["filename"],"tiny.png")
                    api.side_effect=[{"id":7,"filename":"fixture.jpg","media_type":"image/png","image_base64":PNG}]
                    result=await client.call_tool("get_memory_attachment",{"memory_id":5,"attachment_id":7})
                    self.assertFalse(result.is_error)
                    image=next(x for x in result.content if x.type=="image")
                    self.assertEqual(image.data,PNG)
                    self.assertEqual(result.meta["couplehubPhoto"]["data"],PNG)
                    self.assertEqual(result.meta["couplehubPhoto"]["mimeType"],"image/png")
                    self.assertEqual(result.structured_content["filename"],"fixture.png")
                    self.assertTrue(result.structured_content["image_returned"])
                    self.assertNotIn("image_base64",result.structured_content)
                    api.side_effect=[{"deleted":True}]
                    result=await client.call_tool("delete_memory_attachment",{"memory_id":5,"attachment_id":7})
                    self.assertFalse(result.is_error)
                    self.assertEqual(api.call_args.args,("DELETE","/memory/5/attachments/7"))
        asyncio.run(run())
