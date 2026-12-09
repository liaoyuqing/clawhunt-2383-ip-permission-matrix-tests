"""Parametrized interface x role permission matrix for /api/ip/* (AC1).

Each cell is generated from app.registry so the matrix and the production route table cannot drift.
"""
from __future__ import annotations

import pytest

from app.registry import PRIMARY_ENDPOINTS, ROLE_KEYS, expected_status

from .support import build_request

CASES = [(ep, role) for ep in PRIMARY_ENDPOINTS for role in ROLE_KEYS]
IDS = [f"{ep.key}@{role}" for ep, role in CASES]


@pytest.mark.parametrize("endpoint,role", CASES, ids=IDS)
def test_matrix(client, as_role, ip_fixtures, endpoint, role):
    method, url, body = build_request(endpoint, ip_fixtures)
    headers = as_role(role)
    kwargs = {"headers": headers}
    if body is not None:
        kwargs["json"] = body
    resp = client.request(method, url, **kwargs)
    expected = expected_status(endpoint.kind, role)
    assert resp.status_code == expected, (
        f"{endpoint.key} as {role}: expected {expected}, got {resp.status_code} "
        f"body={resp.text}"
    )


def test_readonly_role_cannot_write(client, as_role, ip_fixtures):
    """只读角色（普通员工）调用任一写接口一律 403."""
    for ep in PRIMARY_ENDPOINTS:
        if ep.kind in ("read_list", "read_item"):
            continue
        method, url, body = build_request(ep, ip_fixtures)
        kwargs = {"headers": as_role("employee")}
        if body is not None:
            kwargs["json"] = body
        resp = client.request(method, url, **kwargs)
        assert resp.status_code == 403, f"{ep.key} should be 403 for employee, got {resp.status_code}"
