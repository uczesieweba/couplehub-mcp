"""Static private MCP photo viewer. The resource never includes household data."""
from pathlib import Path
from dataclasses import replace
from fastmcp.server.middleware import Middleware

PHOTO_UI_URI = "ui://couplehub/memory-photo-v1.html"
PHOTO_UI_MIME = "text/html;profile=mcp-app"
PHOTO_UI_META = {
    "ui": {"prefersBorder": True, "domain": "https://couplehub-mcp.onrender.com",
           "csp": {"connectDomains": [], "resourceDomains": []}},
    "openai/widgetDescription": "Displays the original photo returned by the authenticated memory attachment tool.",
    "openai/widgetCSP": {"connect_domains": [], "resource_domains": []},
}
PHOTO_TOOL_META = {
    "ui": {"resourceUri": PHOTO_UI_URI},
    "openai/outputTemplate": PHOTO_UI_URI,
    "openai/toolInvocation/invoking": "Retrieving saved photo",
    "openai/toolInvocation/invoked": "Saved photo retrieved",
}

class PhotoResourceMetadata(Middleware):
    # FastMCP 2.14.7 advertises resource metadata on list_resources but doesn't
    # copy it onto read_resource contents. Carry it through for this static UI.
    async def on_read_resource(self, context, call_next):
        contents = await call_next(context)
        if str(context.message.uri) == PHOTO_UI_URI:
            return [replace(item, meta=PHOTO_UI_META) for item in contents]
        return contents

def register_photo_viewer(server):
    server.add_middleware(PhotoResourceMetadata())

    @server.resource(PHOTO_UI_URI, name="couplehub-memory-photo", mime_type=PHOTO_UI_MIME, meta=PHOTO_UI_META)
    def memory_photo_viewer() -> str:
        return (Path(__file__).resolve().parent / "widgets" / "memory_photo.html").read_text(encoding="utf-8")
