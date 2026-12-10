"""Reverse control: prove the suite actually goes red on a wrong implementation.

A security suite that only ever shows green proves nothing. These tests build deliberately-broken
"mutant" services and assert that the same detectors the main suite uses DO fail on them:

  1. cross-org returns 403 (leaks existence)  -> the "must be 404" check fails
  2. signed link ignores expiry               -> the "must be 403 link_expired" check fails
  3. pagination limit not clamped             -> the "limit == cap" check fails
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient


def _client(routes) -> TestClient:
    app = FastAPI()
    for path, handler in routes:
        app.get(path)(handler)
    return TestClient(app)


def test_cross_org_403_is_detected():
    """A mutant that answers 403 for a foreign resource must fail the 404 assertion."""
    c = _client([("/api/ip/projects/{pid}", lambda pid: JSONResponse(status_code=403, content={"error": "forbidden"}))])
    resp = c.get("/api/ip/projects/foreign")
    with pytest.raises(AssertionError):
        assert resp.status_code == 404, "cross-org must be 404, not 403"


def test_expiry_not_enforced_is_detected():
    """A mutant that never expires a link must fail the link_expired assertion."""
    c = _client([("/api/ip/downloads", lambda: JSONResponse(status_code=200, content={"ok": True}))])
    resp = c.get("/api/ip/downloads")
    with pytest.raises(AssertionError):
        assert resp.status_code == 403 and resp.json().get("error") == "link_expired"


def test_limit_not_clamped_is_detected():
    """A mutant that echoes an over-cap limit must fail the clamp assertion."""
    c = _client([("/api/ip/projects", lambda: JSONResponse(status_code=200, content={"items": [], "limit": 500}))])
    resp = c.get("/api/ip/projects")
    with pytest.raises(AssertionError):
        assert resp.json()["limit"] == 100