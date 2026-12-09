"""Parametrized interface x role permission matrix for /api/ip/* (AC1).

Every /api/ip/* interface (15) x every role (5) = 75 cells. Each cell is generated from
app.registry so the matrix and the production route table cannot drift.
"""
from __future__ import annotations

import pytest

from app.registry import PRIMARY_ENDPOINTS, ROLE_KEYS, expected_status

from .support import build_call

CASES = [(ep, role) for ep in PRIMARY_ENDPOINTS for role in ROLE_KEYS]
IDS = [f"{ep.key}@{role}" for ep, role in CASES]


@pytest.fixture()
def signed_link(ip_fixtures, freeze_clock):
    """A valid signed-download token for the org A / site A1 artifact (fictional)."""
    from app import security
    from app.config import get_signing_key

    payload = {
        "artifact_id": ip_fixtures["artifact"],
        "org_id": ip_fixtures["org_a"],
        "site_id": ip_fixtures["site_a1"],
        "exp": int(freeze_clock.now().timestamp()) + 3600,
    }
    return security.make_token(payload, get_signing_key())


@pytest.mark.parametrize("endpoint,role", CASES, ids=IDS)
def test_matrix(client, as_role, ip_fixtures, signed_link, endpoint, role):
    # A credential is presented for authenticated roles only; anonymous goes in empty-handed,
    # which must be 401 for every one of the 15 interfaces (no token / no signature / no session).
    identified = role != "anonymous"
    token = signed_link if (identified and endpoint.credential == "token") else None
    signed = identified and endpoint.credential == "hmac"

    call = build_call(endpoint, ip_fixtures, token=token, signed=signed)
    headers = dict(as_role(role))
    headers.update(call.pop("headers", {}))
    resp = client.request(headers=headers, **call)

    expected = expected_status(endpoint.kind, role)
    assert resp.status_code == expected, (
        f"{endpoint.key} as {role}: expected {expected}, got {resp.status_code} "
        f"body={resp.text}"
    )


def test_readonly_role_cannot_write(client, as_role, ip_fixtures, signed_link):
    """只读角色（普通员工）调用任一写接口一律 403（token/HMAC 类接口不属于会话写接口，单列覆盖）。"""
    for ep in PRIMARY_ENDPOINTS:
        if ep.credential != "session" or ep.kind in ("read_list", "read_item"):
            continue
        call = build_call(ep, ip_fixtures)
        headers = dict(as_role("employee"))
        headers.update(call.pop("headers", {}))
        resp = client.request(headers=headers, **call)
        assert resp.status_code == 403, f"{ep.key} should be 403 for employee, got {resp.status_code}"
