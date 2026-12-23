"""Download the actual file selected in ChatGPT, not model-generated base64."""
import logging
import re
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict

MAX_PHOTO_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

# Signed download URLs must not be emitted by HTTP request logging.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

class OpenAIFile(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    download_url: str
    file_id: str
    mime_type: str = ""
    file_name: str = ""

def approved_file_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or parts.username is not None or parts.password is not None or parts.port not in (None, 443) or not parts.path or parts.fragment:
            return False
        # Only OpenAI file delivery hosts, never arbitrary URLs, IPs, or redirects.
        return bool(
            host == "files.oaiusercontent.com" or host.endswith(".oaiusercontent.com")
            or re.fullmatch(r"(?:oaisdmntpr|oaisdsorpr)[a-z0-9]*\.blob\.core\.windows\.net", host)
            or re.fullmatch(r"oaisdmntpr[a-z0-9-]*\.s3\.[a-z0-9-]+\.amazonaws\.com", host)
        )
    except ValueError:
        return False

def download_photo(file: OpenAIFile, *, transport=None) -> bytes:
    if not file.file_id or len(file.file_id) > 255 or not approved_file_url(file.download_url):
        raise ValueError("Expected a file selected or attached in ChatGPT; do not supply an arbitrary URL")
    if file.mime_type and file.mime_type not in IMAGE_TYPES and file.mime_type != "application/octet-stream":
        raise ValueError("Choose a JPEG, PNG or WebP photo")
    try:
        with httpx.Client(timeout=20, follow_redirects=False, trust_env=False, transport=transport) as client:
            with client.stream("GET", file.download_url, headers={"Accept-Encoding":"identity"}) as response:
                if response.status_code != 200:
                    raise ValueError("ChatGPT file download failed or expired; attach the photo again")
                size = response.headers.get("content-length")
                if size and size.isdigit() and int(size) > MAX_PHOTO_BYTES:
                    raise ValueError("Photo exceeds 5 MiB; upload a smaller copy")
                data = bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    data.extend(chunk)
                    if len(data) > MAX_PHOTO_BYTES:
                        raise ValueError("Photo exceeds 5 MiB; upload a smaller copy")
                if not data:
                    raise ValueError("Downloaded photo is empty")
                return bytes(data)
    except httpx.HTTPError:
        raise RuntimeError("Could not download the selected photo; attach it again") from None
