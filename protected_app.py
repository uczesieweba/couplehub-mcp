"""Authenticated CoupleHub tools, with health checks independent of OAuth."""
import json
import os
import re
from contextlib import AsyncExitStack, asynccontextmanager
from urllib.parse import urlsplit
from fastmcp import FastMCP
from fastmcp.server.auth.providers.auth0 import Auth0Provider
from starlette.applications import Starlette
from oauth_storage import HostidoOAuthStore, derive_key
from memory_tools import register_memory_tools
from training_tools import register_training_tools
from diet_tools import register_diet_tools
from starlette.responses import PlainTextResponse
from keep_awake import KEEP_AWAKE_PATHS

class CoupleHubAuth0Provider(Auth0Provider):
    async def load_access_token(self, token):
        verified = await super().load_access_token(token)
        if verified and "CH_HOUSEHOLD_SUBJECTS" in os.environ:
            subjects = json.loads(os.getenv("CH_HOUSEHOLD_SUBJECTS", "[]"))
            subject = (verified.claims or {}).get("sub")
            if not subject or not isinstance(subjects, list) or subject not in subjects:
                return None
        return verified

    def _build_upstream_authorize_url(self, txn_id: str, transaction: dict) -> str:
        scopes = transaction.get("scopes") or self.required_scopes
        if set(self.required_scopes).issubset(scopes) and "offline_access" not in scopes:
            transaction = {**transaction, "scopes":[*scopes,"offline_access"]}
        return super()._build_upstream_authorize_url(txn_id, transaction)

def auth_provider():
    names = ["CH_AUTH0_DOMAIN","CH_AUTH0_CLIENT_ID","CH_AUTH0_CLIENT_SECRET",
             "CH_AUTH0_AUDIENCE","CH_MCP_PUBLIC_URL","CH_MEMORY_API_KEY"]
    config = {name:os.environ.get(name,"").strip() for name in names}
    if not all(config.values()):
        return None
    domain = config["CH_AUTH0_DOMAIN"]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]+\.[a-zA-Z0-9.-]+", domain):
        raise RuntimeError("Invalid Auth0 domain")
    public = config["CH_MCP_PUBLIC_URL"].rstrip("/")
    if public != "https://couplehub-mcp.onrender.com":
        raise RuntimeError("Unexpected CoupleHub public origin")
    if config["CH_AUTH0_AUDIENCE"] != public + "/memory":
        raise RuntimeError("Unexpected CoupleHub audience")
    redirects = json.loads(os.environ.get("CH_MCP_REDIRECT_URIS",'["https://chatgpt.com/connector_platform_oauth_redirect"]'))
    if not isinstance(redirects,list) or not redirects:
        raise RuntimeError("Exact ChatGPT callback URLs are required")
    for value in redirects:
        if not isinstance(value,str):
            raise RuntimeError("Invalid callback URL")
        uri = urlsplit(value)
        if uri.scheme!="https" or uri.hostname!="chatgpt.com" or uri.netloc!="chatgpt.com" or uri.query or uri.fragment or "*" in value or not (uri.path=="/connector_platform_oauth_redirect" or re.fullmatch(r"/connector/oauth/[A-Za-z0-9_-]+", uri.path)):
            raise RuntimeError("Invalid callback URL")
    store = HostidoOAuthStore(config["CH_MEMORY_API_KEY"], config["CH_AUTH0_CLIENT_SECRET"])
    return CoupleHubAuth0Provider(
        config_url=f"https://{domain}/.well-known/openid-configuration",
        client_id=config["CH_AUTH0_CLIENT_ID"], client_secret=config["CH_AUTH0_CLIENT_SECRET"],
        audience=config["CH_AUTH0_AUDIENCE"], base_url=public,
        required_scopes=["openid","memory:access"], allowed_client_redirect_uris=redirects,
        require_authorization_consent=True, client_storage=store,
        jwt_signing_key=derive_key(config["CH_AUTH0_CLIENT_SECRET"],b"couplehub-oauth-signing-v1").decode("ascii"),
    )

def create_protected_server(legacy_tools, provider):
    if provider is None:
        raise RuntimeError("Memory must have authentication")
    secure = FastMCP("CoupleHub", auth=provider)
    for fn, kwargs in legacy_tools:
        secure.tool(**kwargs)(fn)
    register_memory_tools(secure)
    register_training_tools(secure)
    register_diet_tools(secure)
    return secure

def create_app(legacy, legacy_tools, provider_factory=auth_provider):
    old_app = legacy.http_app(transport="sse", path="/sse")
    if os.getenv("RENDER") or os.getenv("CH_MEMORY_API_KEY") or os.getenv("CH_PRIVATE_HOUSEHOLD") == "1":
        # Block anonymous transport even during a provider outage. Local
        # discovery without credentials can list schemas but cannot call APIs.
        public = old_app
        async def private_legacy(scope, receive, send):
            if scope["type"] == "http" and scope.get("path") not in KEEP_AWAKE_PATHS | {"/health"}:
                return await PlainTextResponse("Authentication required", status_code=403)(scope, receive, send)
            return await public(scope, receive, send)
        private_legacy.lifespan = public.lifespan
        old_app = private_legacy
    try:
        provider = provider_factory()
    except Exception as exc:
        # A configuration outage must not grant access via legacy routes.
        print("Memory authentication configuration failed:", type(exc).__name__, flush=True)
        provider = None
    if provider is None:
        return old_app
    secure = create_protected_server(legacy_tools, provider)
    new_app = secure.http_app(transport="http", path="/mcp", stateless_http=True, json_response=True)
    @asynccontextmanager
    async def lifespan(_):
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(old_app.lifespan(old_app))
            await stack.enter_async_context(new_app.lifespan(new_app))
            yield
    lifecycle = Starlette(lifespan=lifespan)
    async def combined(scope, receive, send):
        if scope["type"] == "lifespan":
            return await lifecycle(scope, receive, send)
        path = scope.get("path","")
        if path in KEEP_AWAKE_PATHS or path in {"/health","/sse","/sse/","/messages"} or path.startswith("/messages/"):
            return await old_app(scope,receive,send)
        return await new_app(scope,receive,send)
    return combined
