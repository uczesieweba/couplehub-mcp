"""Memory tools registered only on the OAuth-protected server."""
from typing import Any
import httpx
from mcp.types import ToolAnnotations
from oauth_storage import API_BASE, household_headers

READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)
UPDATE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=True)

def memory_api(method, path, **kwargs):
    headers = household_headers()
    try:
        with httpx.Client(timeout=20, follow_redirects=False) as client:
            response = client.request(method, API_BASE+path, headers=headers, **kwargs)
            if response.status_code == 403:
                raise PermissionError("Link this connector in your CoupleHub Training account: "
                                      + headers["X-CH-Training-Subject"])
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        # Never expose backend credentials or response bodies.
        raise RuntimeError(f"Memory API returned HTTP {exc.response.status_code}") from None

def register_memory_tools(server):
    @server.tool(annotations=READ)
    def search_memory(search: str = "", category: str = "", limit: int = 30, offset: int = 0, include_archived: bool = False) -> dict:
        """Search the shared household memory by words, category, content, tags or attributes. Search before creating duplicates. Use short alternative terms if needed. next_offset supports pagination. Expiration is informational; check dates before relying on an old entry."""
        params = {"limit": max(1,min(limit,100)), "offset":max(0,offset), "include_archived":int(include_archived)}
        if search: params["search"]=search
        if category: params["category"]=category
        result = memory_api("GET","/memory",params=params)
        result["connector_id"] = household_headers()["X-CH-Training-Subject"]
        return result

    @server.tool(annotations=READ)
    def get_memory(id: int) -> dict:
        """Read an exact memory record, including its relationships and attachment metadata."""
        return memory_api("GET",f"/memory/{id}")

    @server.tool(annotations=WRITE)
    def save_memory(title: str, content: str, category: str = "general", created_by: int = 3, attributes: dict[str, Any] | None = None, tags: list[str] | None = None, verified_at: str | None = None, expires_at: str | None = None) -> dict:
        """Save a generic household memory such as a fact, preference, storage contents, inventory snapshot, measurement or warranty. Search first. created_by: 1 Jakub, 2 Erica, 3 agent/unknown. Dates YYYY-MM-DD or YYYY-MM-DD HH:MM:SS. Extract photo descriptions as text; do not claim original image was saved. Do not store credentials."""
        data={"title":title,"content":content,"category":category,"created_by":created_by,"attributes":attributes or {},"tags":tags or []}
        if verified_at is not None: data["verified_at"]=verified_at
        if expires_at is not None: data["expires_at"]=expires_at
        return memory_api("POST","/memory",json=data)

    @server.tool(annotations=UPDATE)
    def update_memory(id: int, changes: dict[str, Any]) -> dict:
        """Update only supplied fields: title, content, category, attributes, tags, verified_at, expires_at. Get the memory first; attributes and tags replace the full corresponding field. Null dates clear them. Preserve confirmed information and distinguish guesses."""
        allowed={"title","content","category","attributes","tags","verified_at","expires_at"}
        if not changes or set(changes)-allowed:
            raise ValueError("Invalid or empty memory update")
        return memory_api("PATCH",f"/memory/{id}",json=changes)

    @server.tool(annotations=WRITE)
    def link_memories(from_memory_id: int, to_memory_id: int, relation_type: str, notes: str | None = None) -> dict:
        """Create a generic directed relationship between two existing memory IDs, e.g. 'stored_in', 'belongs_to', 'has_warranty'. Verify IDs first."""
        return memory_api("POST","/memory-links",json={"from_memory_id":from_memory_id,"to_memory_id":to_memory_id,"relation_type":relation_type,"notes":notes})

    @server.tool(annotations=UPDATE)
    def archive_memory(id: int, archived: bool = True) -> dict:
        """Archive a memory without deleting it, or restore it with archived=false. Confirm before archiving."""
        return memory_api("POST",f"/memory/{id}/archive",json={"archived":archived})
