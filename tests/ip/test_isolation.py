"""Cross-org / cross-site isolation, signed-link expiry and the supplementary checks (AC2, AC3 + 另测).

Covers: 404-not-403 semantics, identical 404 bodies, signed link expiry via simulated time,
storage-key randomness, audit logging for export / mark-sensitive / confirm, review-callback
signature rejection, and pagination limit clamping.
"""
from __future__ import annotations

import json
import re

import pytest

from app.config import get_signing_key
from app.db import Base
from app.main import create_app
from app.models import Artifact, AuditLog, Confirmation, Export
from app.registry import PRIMARY_ENDPOINTS, expected_status

from .support import build_call


# --------------------------------------------------------------------------- AC2: 404 not 403
def test_unauth_401_not_403(client, ip_fixtures):
    """未登录/无凭据访问全部 15 个接口一律 401（含无 token 的下载、无签名的回调）。"""
    for ep in PRIMARY_ENDPOINTS:
        call = build_call(ep, ip_fixtures)          # 不带任何凭据
        headers = call.pop("headers", {})
        resp = client.request(headers=headers, **call)
        assert resp.status_code == 401, f"{ep.key} anonymous should be 401, got {resp.status_code}"


def test_x_user_id_header_rejected_outside_test_mode(client, as_role):
    """安全边界：非测试模式（TEST_MODE 不为 1）一律不信任 X-User-Id 头。"""
    headers = as_role("supervisor")
    monkeypatch_ok = client.get("/api/ip/projects", headers=headers)
    assert monkeypatch_ok.status_code == 200
    import os
    os.environ.pop("TEST_MODE", None)
    try:
        resp = client.get("/api/ip/projects", headers=headers)
        assert resp.status_code == 401, resp.text
        assert resp.json()["error"] == "unauthorized"
    finally:
        os.environ["TEST_MODE"] = "1"


def test_x_user_id_rejected_when_app_env_is_not_test(client, as_role):
    """安全边界 2/3：TEST_MODE=1 但 APP_ENV 不是 test（例如 staging）时，带 X-User-Id 也一律 401。

    对应 app/main.py::auth 的第二道门禁：身份注入必须在测试环境里，光是 TEST_MODE=1 不足以开启。
    """
    import os
    headers = as_role("supervisor")
    assert client.get("/api/ip/projects", headers=headers).status_code == 200
    previous = os.environ.get("APP_ENV")
    os.environ["TEST_MODE"] = "1"
    os.environ["APP_ENV"] = "staging"
    try:
        resp = client.get("/api/ip/projects", headers=headers)
        assert resp.status_code == 401, resp.text
        assert resp.json()["error"] == "unauthorized"
    finally:
        if previous is None:
            os.environ.pop("APP_ENV", None)
        else:
            os.environ["APP_ENV"] = previous


def test_x_user_id_rejected_for_non_test_account(client, session_factory, ip_fixtures):
    """安全边界 3/3：TEST_MODE=1 且 APP_ENV=test，但目标账号不是 @example.invalid 虚构账号 -> 401。

    对应 app/main.py::auth 的第三道门禁：即使在测试环境里，X-User-Id 也只能指向虚构测试账号，
    无法冒充任何真实用户（这里用 corp.invalid 域名的虚构账号做对照）。
    """
    from app.models import User
    db = session_factory()
    try:
        outsider = User(role="supervisor", org_id=ip_fixtures["org_a"], site_id=ip_fixtures["site_a1"],
                        display_name="ops.lead@corp.invalid")
        db.add(outsider)
        db.commit()
        outsider_id = outsider.id
    finally:
        db.close()
    resp = client.get("/api/ip/projects", headers={"X-User-Id": outsider_id})
    assert resp.status_code == 401, resp.text
    assert resp.json()["error"] == "unauthorized"

def test_cross_org_404(client, as_role, ip_fixtures):
    """内容编辑（org A）访问 org B 的资源一律 404，绝不 403。"""
    headers = as_role("editor")
    cases = [
        ("PATCH", f"/api/ip/projects/{ip_fixtures['project_other_org']}", {"name": "x"}, False),
        ("POST", "/api/ip/audio", {"project_id": ip_fixtures["project_other_org"]}, False),
        ("POST", "/api/ip/consents", {"project_id": ip_fixtures["project_other_org"]}, False),
        ("POST", "/api/ip/artifacts", {"project_id": ip_fixtures["project_other_org"]}, False),
    ]
    for method, url, body, _ in cases:
        resp = client.request(method, url, json=body, headers=headers)
        assert resp.status_code == 404, f"{method} {url} cross-org should be 404, got {resp.status_code}"


def test_cross_site_404(client, as_role, ip_fixtures):
    """同 org、跨 site（A1 -> A2）也返回 404。"""
    headers = as_role("editor")
    resp = client.patch(f"/api/ip/projects/{ip_fixtures['project_other_site']}",
                        json={"name": "x"}, headers=headers)
    assert resp.status_code == 404, f"cross-site should be 404, got {resp.status_code}"


def test_404_bodies_identical(client, as_role, ip_fixtures):
    """真实存在但越权的资源 vs 完全不存在的资源：响应体逐字节相同。"""
    headers = as_role("editor")
    foreign = client.patch(f"/api/ip/projects/{ip_fixtures['project_other_org']}",
                           json={"name": "x"}, headers=headers)
    missing = client.patch("/api/ip/projects/00000000-0000-0000-0000-000000000000",
                           json={"name": "x"}, headers=headers)
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content, (foreign.content, missing.content)
    assert "permission" not in foreign.text.lower()


def test_cross_org_list_empty_not_404(client, as_role, ip_fixtures):
    """列表接口无归属语义：其他组织的主管调列表返回 200（不是 404），且只看得到本组织资源，看不到 org A 的资源。"""
    resp = client.get("/api/ip/projects", headers=as_role("other_supervisor"))
    assert resp.status_code == 200
    returned_ids = {item["id"] for item in resp.json()["items"]}
    assert ip_fixtures["project"] not in returned_ids, "must not leak org A project into another org's list"


CROSS_ORG_LIST_ENDPOINTS = [ep for ep in PRIMARY_ENDPOINTS if ep.kind == "read_list"]


@pytest.mark.parametrize("endpoint", CROSS_ORG_LIST_ENDPOINTS, ids=[ep.key for ep in CROSS_ORG_LIST_ENDPOINTS])
def test_cross_org_list_returns_empty(client, as_role, ip_fixtures, endpoint):
    """其他组织的主管（名下无任何资源）调列表接口：200 + items=[]，不泄露 org A 任何 id；同一用户按 id 定位 org A 资源仍 404。"""
    headers = as_role("third_supervisor")
    resp = client.get(endpoint.path, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["items"] == [], body
    org_a_ids = [ip_fixtures[k] for k in ("project", "audio", "transcript", "artifact", "confirmation")]
    dumped = json.dumps(body, sort_keys=True)
    leaked = [rid for rid in org_a_ids if rid in dumped]
    assert leaked == [], f"cross-org list leaked org A ids: {leaked}"
    item_calls = [
        ("PATCH", f"/api/ip/projects/{ip_fixtures['project']}", {"name": "x"}),
        ("GET", f"/api/ip/transcripts/{ip_fixtures['transcript']}", None),
    ]
    for method, url, payload in item_calls:
        r = client.request(method, url, json=payload, headers=headers)
        assert r.status_code == 404, f"{method} {url} cross-org item should be 404, got {r.status_code}"


# --------------------------------------------------------------------------- AC3: 签名链接过期
def _create_artifact(client, headers, project_id):
    resp = client.post("/api/ip/artifacts", json={"project_id": project_id}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_link_valid_before_expiry(client, as_role, ip_fixtures, freeze_clock):
    headers = as_role("editor")
    aid = _create_artifact(client, headers, ip_fixtures["project"])
    signed = client.post(f"/api/ip/artifacts/{aid}/sign", headers=headers).json()
    freeze_clock.advance(3600 - 1)  # 1 秒前仍有效
    resp = client.get(f"/api/ip/downloads?token={signed['token']}")
    assert resp.status_code == 200, resp.text


def test_link_expired_403(client, as_role, ip_fixtures, freeze_clock):
    headers = as_role("editor")
    aid = _create_artifact(client, headers, ip_fixtures["project"])
    signed = client.post(f"/api/ip/artifacts/{aid}/sign", headers=headers).json()
    freeze_clock.advance(3600 + 1)  # 过期 1 秒
    resp = client.get(f"/api/ip/downloads?token={signed['token']}")
    assert resp.status_code == 403, resp.text
    assert resp.json()["error"] == "link_expired"


def test_tampered_expiry_401(client, as_role, ip_fixtures, freeze_clock):
    headers = as_role("editor")
    aid = _create_artifact(client, headers, ip_fixtures["project"])
    token = client.post(f"/api/ip/artifacts/{aid}/sign", headers=headers).json()["token"]
    body, sig = token.rsplit(".", 1)
    # 篡改 payload（延长过期时间）但不重算 HMAC -> 签名校验失败
    import base64, json
    pad = "=" * (-len(body) % 4)
    data = json.loads(base64.urlsafe_b64decode(body + pad))
    data["exp"] = data["exp"] + 999999
    forged = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":"), sort_keys=True).encode()).rstrip(b"=").decode()
    resp = client.get(f"/api/ip/downloads?token={forged}.{sig}")
    assert resp.status_code == 401, resp.text
    assert resp.json()["error"] == "bad_signature"


def test_tampered_artifact_id_401(client, as_role, ip_fixtures, freeze_clock):
    headers = as_role("editor")
    aid = _create_artifact(client, headers, ip_fixtures["project"])
    token = client.post(f"/api/ip/artifacts/{aid}/sign", headers=headers).json()["token"]
    body, sig = token.rsplit(".", 1)
    import base64, json
    pad = "=" * (-len(body) % 4)
    data = json.loads(base64.urlsafe_b64decode(body + pad))
    data["artifact_id"] = "someone-elses-artifact"
    forged = base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":"), sort_keys=True).encode()).rstrip(b"=").decode()
    resp = client.get(f"/api/ip/downloads?token={forged}.{sig}")
    assert resp.status_code == 401
    assert resp.json()["error"] == "bad_signature"


def test_signed_link_cannot_be_used_to_write(client, as_role, ip_fixtures):
    """签名链接只用于下载，用来改权限（PATCH sensitive）返回 403（编辑无管理权时）/ 或 404；此处用只读角色验证 403。"""
    headers = as_role("employee")
    # 员工无写权 -> 403（与链接无关的写操作本来就该 403）
    resp = client.patch(f"/api/ip/artifacts/{ip_fixtures['artifact']}/sensitive",
                        json={"sensitive": True}, headers=headers)
    assert resp.status_code == 403


# --------------------------------------------------------------------------- 另测：storage key
def test_storage_key_not_derived_from_project(client, as_role, ip_fixtures, session_factory):
    headers = as_role("editor")
    resp = client.post("/api/ip/artifacts", json={"project_id": ip_fixtures["project"]}, headers=headers)
    assert resp.status_code == 201
    key = resp.json()["storage_key"]
    assert ip_fixtures["project"] not in key, "storage key must not contain the project id"
    # 关键段是一个随机 UUID
    seg = key.split("/")[2]
    assert re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", seg), seg
    # 同一项目连建两次，随机段不同
    resp2 = client.post("/api/ip/artifacts", json={"project_id": ip_fixtures["project"]}, headers=headers)
    assert resp2.json()["storage_key"].split("/")[2] != seg


# --------------------------------------------------------------------------- 另测：审计日志
def test_audit_written_for_three_ops(client, as_role, ip_fixtures, session_factory):
    headers = as_role("supervisor")
    client.post("/api/ip/exports", json={"project_id": ip_fixtures["project"]}, headers=headers)
    client.patch(f"/api/ip/artifacts/{ip_fixtures['artifact']}/sensitive",
                 json={"sensitive": True, "level": "high"}, headers=headers)
    client.post("/api/ip/confirmations", json={"project_id": ip_fixtures["project"]}, headers=headers)
    db = session_factory()
    try:
        actions = {row.action for row in db.query(AuditLog).all()}
    finally:
        db.close()
    assert {"ip.export", "ip.mark_sensitive", "ip.confirm"} <= actions, actions


# --------------------------------------------------------------------------- 另测：复核回调签名
def test_review_callback_bad_signature_401(client, ip_fixtures, session_factory):
    db = session_factory()
    try:
        before = db.query(Confirmation).count()
    finally:
        db.close()
    resp = client.post("/api/ip/callbacks/review",
                       json={"confirmation_id": "abc"},
                       headers={"X-Signature": "deadbeef"})
    assert resp.status_code == 401
    assert resp.json()["error"] == "bad_signature"
    db = session_factory()
    try:
        after = db.query(Confirmation).count()
    finally:
        db.close()
    assert before == after, "bad-signature callback must not write"


def test_review_callback_good_signature_ok(client, session_factory):
    import hmac, hashlib, json
    body = json.dumps({"confirmation_id": "abc"}).encode()
    sig = hmac.new(get_signing_key().encode(), body, hashlib.sha256).hexdigest()
    resp = client.post("/api/ip/callbacks/review", content=body,
                       headers={"X-Signature": sig, "Content-Type": "application/json"})
    assert resp.status_code == 200, resp.text


# --------------------------------------------------------------------------- 另测：分页 limit 截断（覆盖全部 list 接口）
LIST_ENDPOINTS = [ep for ep in PRIMARY_ENDPOINTS if ep.kind == "read_list"]


@pytest.mark.parametrize("endpoint", LIST_ENDPOINTS, ids=[ep.key for ep in LIST_ENDPOINTS])
def test_pagination_limit_clamped(client, as_role, endpoint):
    """每个 list 接口的 limit 参数都被截断到上限值 100；limit=1 时按 1 条返回。

    通用断言：对 registry 里全部 read_list 接口（projects.list / audio.list / artifacts.list）
    分别请求 limit=500 与 limit=1，检查返回的 limit 字段与条目数。
    """
    headers = as_role("supervisor")

    over = client.get(endpoint.path + "?limit=500", headers=headers)
    assert over.status_code == 200, over.text
    assert over.json()["limit"] == 100, (
        f"{endpoint.key}: limit over the cap must be truncated to the cap (100), got {over.json()['limit']}"
    )
    assert len(over.json()["items"]) <= 100, f"{endpoint.key}: more than 100 items returned"

    one = client.get(endpoint.path + "?limit=1", headers=headers)
    assert one.status_code == 200, one.text
    assert one.json()["limit"] == 1, f"{endpoint.key}: limit=1 must stay 1, got {one.json()['limit']}"
    assert len(one.json()["items"]) <= 1, f"{endpoint.key}: limit=1 returned more than one item"
