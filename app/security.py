"""HMAC helpers for signed download links and review-callback verification."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def make_token(payload: dict, key: str) -> str:
    """Serialise payload to compact JSON, base64url-encode it, append an HMAC-SHA256 hex tag."""
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    body = _b64e(raw)
    sig = hmac.new(key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
    return body + "." + sig


def verify_token(token: str, key: str) -> tuple[dict | None, str | None]:
    """Return (payload, None) on success or (None, error_code) on failure."""
    if not isinstance(token, str) or "." not in token:
        return None, "bad_signature"
    body, sig = token.rsplit(".", 1)
    expected = hmac.new(key.encode("utf-8"), body.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        return None, "bad_signature"
    try:
        payload = json.loads(_b64d(body))
    except Exception:
        return None, "bad_signature"
    if not isinstance(payload, dict):
        return None, "bad_signature"
    return payload, None


def sign_body(raw_body: bytes, key: str) -> str:
    """HMAC-SHA256 hex digest of a raw request body (used by review callbacks)."""
    return hmac.new(key.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
