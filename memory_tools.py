"""Memory tools registered only on the OAuth-protected server."""
from typing import Any
import base64
import json
from fastmcp.tools.tool import ToolResult
from mcp.types import ImageContent, TextContent
from memory_files import OpenAIFile, download_photo, IMAGE_TYPES, MAX_PHOTO_BYTES
from memory_photo_ui import register_photo_viewer, PHOTO_TOOL_META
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
    register_photo_viewer(server)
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
        """Save a generic household memory such as a fact, preference, storage contents, inventory snapshot, measurement or warranty. Search first. created_by: 1 Jakub, 2 Erica, 3 agent/unknown. Dates YYYY-MM-DD or YYYY-MM-DD HH:MM:SS. Extract photo descriptions as text; use upload_memory_attachment separately to store the original photo, and only claim it is saved after successful upload. Do not store credentials."""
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

    @server.tool(annotations=WRITE, meta={"openai/fileParams":["file"]})
    def upload_memory_attachment(memory_id: int, file: OpenAIFile, description: str | None = None) -> dict:
        """Attach the actual uploaded/selected photo to an existing household memory. Requires a ChatGPT file reference (not invented base64 or a public link). JPEG, PNG and WebP up to 5 MiB. Retrieve the memory ID first; repeated identical files on the same memory are deduplicated. Only claim the original is saved after a successful response."""
        if memory_id < 1:
            raise ValueError("Invalid memory ID")
        if description is not None and len(description.encode("utf-8")) > 10000:
            raise ValueError("Description too long")
        # Check household connection and memory before fetching a signed file URL.
        memory_api("GET",f"/memory/{memory_id}")
        data=download_photo(file)
        payload={"image_base64":base64.b64encode(data).decode("ascii"),"description":description}
        filename=file.file_name.replace("\\","/").rsplit("/",1)[-1]
        if filename:
            payload["filename"]=filename
        if file.mime_type in IMAGE_TYPES:
            payload["media_type"]=file.mime_type
        return memory_api("POST",f"/memory/{memory_id}/attachments",json=payload)

    @server.tool(annotations=READ, meta=PHOTO_TOOL_META)
    def get_memory_attachment(memory_id: int, attachment_id: int) -> ToolResult:
        """Retrieve and display the original photo attached to this household memory. Get the memory first to choose its attachment ID. The private viewer is populated separately from model-readable metadata; do not assume the photo is missing just because only metadata is visible to the model. No public URL."""
        if memory_id < 1 or attachment_id < 1:
            raise ValueError("Invalid memory or attachment ID")
        result=memory_api("GET",f"/memory/{memory_id}/attachments/{attachment_id}")
        data=result.pop("image_base64",None)
        if result.get("media_type") not in IMAGE_TYPES or not isinstance(data,str) or len(data)>4*((MAX_PHOTO_BYTES+2)//3):
            raise RuntimeError("Unexpected attachment response")
        # Preserve the original bytes and make the display filename match the true MIME type.
        ext={"image/jpeg":"jpg","image/png":"png","image/webp":"webp"}[result["media_type"]]
        if result.get("filename"):
            result["filename"]=result["filename"].rsplit(".",1)[0]+"."+ext
        result["image_returned"]=True
        result["display"]="The original photo was retrieved; the private photo viewer receives it even if this chat only exposes metadata to the model."
        return ToolResult(
            content=[
                TextContent(type="text",text=json.dumps(result,ensure_ascii=False)),
                ImageContent(type="image",data=data,mimeType=result["media_type"])
            ],
            structured_content=result,
            meta={"couplehubPhoto":{"data":data,"mimeType":result["media_type"]}}
        )

    @server.tool(annotations=UPDATE)
    def delete_memory_attachment(memory_id: int, attachment_id: int) -> dict:
        """Permanently remove an incorrect attachment and its stored image bytes; the memory itself is unchanged. Confirm the exact attachment with the user before calling."""
        if memory_id < 1 or attachment_id < 1:
            raise ValueError("Invalid memory or attachment ID")
        return memory_api("DELETE",f"/memory/{memory_id}/attachments/{attachment_id}")
