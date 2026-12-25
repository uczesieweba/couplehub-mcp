"""Static private MCP photo viewer. The resource never includes household data."""
from pathlib import Path
from mcp.types import ReadResourceRequest, ReadResourceResult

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

def register_photo_viewer(server):
    # FastMCP 2.14.7 drops resource-content metadata when serializing its
    # read handler. Decorate that existing handler for this exact static URI.
    # The original handler still resolves requests and enforces normal access.
    handlers = server._mcp_server.request_handlers
    original_read = handlers[ReadResourceRequest]

    async def read_with_photo_metadata(request):
        response = await original_read(request)
        if str(request.params.uri) == PHOTO_UI_URI and isinstance(response.root, ReadResourceResult):
            for item in response.root.contents:
                item.meta = PHOTO_UI_META
        return response

    handlers[ReadResourceRequest] = read_with_photo_metadata

    @server.resource(PHOTO_UI_URI, name="couplehub-memory-photo", mime_type=PHOTO_UI_MIME, meta=PHOTO_UI_META)
    def memory_photo_viewer() -> str:
        return (Path(__file__).resolve().parent / "widgets" / "memory_photo.html").read_text(encoding="utf-8")
