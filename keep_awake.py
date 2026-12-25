"""Standalone liveness page. No MCP sessions, authentication, or downstream calls."""
from pathlib import Path
from starlette.responses import HTMLResponse, Response

KEEP_AWAKE_PATHS = frozenset({"/keep-awake", "/keep-awake.js", "/keep-awake.css"})
ASSETS = Path(__file__).resolve().parent / "keep_awake_assets"
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
           "Referrer-Policy": "no-referrer"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src data:; "
       "connect-src 'self' https://ted-mcp-43yo.onrender.com/health; "
       "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")

def register_keep_awake(server):
    @server.custom_route("/keep-awake", methods=["GET"])
    async def page(request):
        return HTMLResponse((ASSETS / "index.html").read_text(encoding="utf-8"),
                            headers={**HEADERS, "Content-Security-Policy": CSP})

    @server.custom_route("/keep-awake.js", methods=["GET"])
    async def script(request):
        return Response((ASSETS / "keep-awake.js").read_text(encoding="utf-8"),
                        media_type="text/javascript", headers=HEADERS)

    @server.custom_route("/keep-awake.css", methods=["GET"])
    async def css(request):
        return Response((ASSETS / "keep-awake.css").read_text(encoding="utf-8"),
                        media_type="text/css", headers=HEADERS)
