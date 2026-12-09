"""Helpers to turn a registry Endpoint into a concrete HTTP request."""
from __future__ import annotations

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


def build_request(ep: Endpoint, ids: dict):
    """Return (method, url, json_body) for one endpoint against the given id map."""
    url = ep.path
    for token, key in _PATH_PARAM.items():
        if token in url:
            url = url.replace(token, ids[key])
    body = None
    factory = _BODIES.get(ep.key)
    if factory is not None:
        body = factory(ids)
    return ep.method, url, body
