"""Encrypted persistent OAuth storage backed by CoupleHub's protected API."""
import base64
import hashlib
import hmac
import json
import math
import os
import re
import time
from fastmcp.server.dependencies import get_access_token
from cryptography.fernet import Fernet
import httpx

API_BASE = "https://host740041.xce.pl/CoupleHub_DEV/api"

def derive_key(secret: str, label: bytes) -> bytes:
    return base64.urlsafe_b64encode(hmac.new(secret.encode(), label, hashlib.sha256).digest())


def household_headers() -> dict[str, str]:
    """Bind API calls to the verified user. The pairing ID alone grants no access."""
    token = get_access_token()
    subject = (getattr(token, "claims", None) or {}).get("sub")
    secret = os.environ.get("CH_MEMORY_API_KEY", "")
    if (not isinstance(subject, str) or not re.fullmatch(r"[\x21-\x7e]{1,191}", subject)
            or not {"openid", "memory:access"}.issubset(token.scopes or []) or len(secret) < 32):
        raise PermissionError("Sign in with a household account.")
    key = derive_key(secret, b"couplehub-pairing-id-v1")
    pairing_id = "ch_" + hmac.new(key, subject.encode(), hashlib.sha256).hexdigest()[:32]
    return {"X-CH-Memory-Key": secret, "X-CH-Training-Subject": pairing_id}


class HostidoOAuthStore:
    def __init__(self, backend_key: str, client_secret: str, transport=None):
        if len(backend_key) < 32 or len(client_secret) < 16:
            raise RuntimeError("OAuth storage credentials are missing")
        self.backend_key = backend_key
        self.fernet = Fernet(derive_key(client_secret, b"couplehub-oauth-storage-v1"))
        self.transport = transport

    @staticmethod
    def key_hash(key, collection):
        return hashlib.sha256(json.dumps([collection, key], separators=(",", ":")).encode()).hexdigest()

    async def _request(self, op, key_hash, **data):
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, transport=self.transport) as client:
            response = await client.post(API_BASE + "/memory-auth-storage",
                headers={"X-CH-Memory-Key": self.backend_key},
                json={"op": op, "key": key_hash, **data})
            response.raise_for_status()
            return response.json()

    async def ttl(self, key, *, collection=None):
        digest = self.key_hash(key, collection)
        result = await self._request("get", digest)
        if result["value"] is None:
            return None, None
        decoded = json.loads(self.fernet.decrypt(result["value"].encode("ascii")))
        if decoded["key"] != digest or not isinstance(decoded["value"], dict):
            raise RuntimeError("Invalid encrypted OAuth storage record")
        expiry = result.get("expires_at")
        if expiry is not None and expiry <= time.time():
            return None, None
        return decoded["value"], None if expiry is None else max(0., expiry-time.time())

    async def get(self, key, *, collection=None):
        value, _ = await self.ttl(key, collection=collection)
        return value

    async def put(self, key, value, *, collection=None, ttl=None):
        digest = self.key_hash(key, collection)
        expires = None if ttl is None else math.ceil(time.time() + max(0.0, float(ttl)))
        encrypted = self.fernet.encrypt(json.dumps({"key":digest,"value":dict(value)},separators=(",",":")).encode()).decode("ascii")
        result = await self._request("put", digest, value=encrypted, expires_at=expires)
        if not result.get("ok"):
            raise RuntimeError("OAuth state could not be saved")

    async def delete(self, key, *, collection=None):
        result = await self._request("delete", self.key_hash(key, collection))
        return bool(result["deleted"])

    async def get_many(self, keys, *, collection=None):
        return [await self.get(key, collection=collection) for key in keys]

    async def ttl_many(self, keys, *, collection=None):
        return [await self.ttl(key, collection=collection) for key in keys]

    async def put_many(self, keys, values, *, collection=None, ttl=None):
        if len(keys) != len(values):
            raise ValueError("Mismatched keys and values")
        for key, value in zip(keys, values):
            await self.put(key, value, collection=collection, ttl=ttl)

    async def delete_many(self, keys, *, collection=None):
        return sum([await self.delete(key, collection=collection) for key in keys])
