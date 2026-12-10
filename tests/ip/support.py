"""Helpers that turn a registry Endpoint into a concrete HTTP call."""
from __future__ import annotations

import hashlib
import hmac
import json

from app.config import get_signing_key
from app.registry import Endpoint

_PATH_PARAM = {
    "{project_id}": "project",
    "{transcript_id}": "transcript",
    "{artifact_id}": "artifact",
}

# Request bodies for the write interfaces (fictional data).
_BODIES = {
    "projects.create": lambda ids: {"name": "新项目（虚构）"},
    "projects.update": lambda ids: {"name": "改名后的项目（虚构）"},
    "audio.create": lambda ids: {"project_id": ids["project"], "filename": "clip-new.wav"},
    "consents.create": lambda ids: {"project_id": ids["project"], "scope": "internal"},
    "artifacts.create": lambda ids: {"project_id": ids["project"]},
    "artifacts.mark_sensitive": lambda ids: {"sensitive": True, "level": "high"},
    "exports.create": lambda ids: {"project_id": ids["project"]},
    "confirmations.create": lambda ids: {"project_id": ids["project"]},
}


def callback_body(ids: dict) -> bytes:
    """Raw body for the machine-to-machine review callback (the HMAC covers these exact bytes)."""
    return json.dumps({"confirmation_id": ids["confirmation"]}, separators=(",", ":")).encode()


def callback_signature(raw: bytes) -> str:
    return hmac.new(get_signing_key().encode(), raw, hashlib.sha256).hexdigest()


def build_call(ep: Endpoint, ids: dict, token: str | None = None, signed: bool = False) -> dict:
    """Return kwargs for client.request() for one endpoint against the given id map.

    token  -- a valid signed-download token, attached only for credential == "token"
    signed -- attach a valid HMAC signature, only for credential == "hmac"
    """
    url = ep.path
    for placeholder, key in _PATH_PARAM.items():
        if placeholder in url:
            url = url.replace(placeholder, ids[key])

    call: dict = {"method": ep.method, "url": url}
    headers: dict = {}

    if ep.credential == "token":
        if token:
            call["url"] = url + "?token=" + token
        return call
    if ep.credential == "hmac":
        raw = callback_body(ids)
        call["content"] = raw
        headers["Content-Type"] = "application/json"
        if signed:
            headers["X-Signature"] = callback_signature(raw)
        call["headers"] = headers
        return call

    factory = _BODIES.get(ep.key)
    if factory is not None:
        call["json"] = factory(ids)
    return call
