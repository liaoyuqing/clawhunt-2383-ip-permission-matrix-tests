"""Single source of truth for the /api/ip/* permission matrix.

Every interface (primary data-plane interface and supplementary interface) is declared here so
that (a) the parametrized test matrix, (b) the coverage-table generator and (c) the route-drift
meta test all read from one place.  Adding a route without registering it here fails
test_no_untested_ip_route; registering an interface without a matrix case fails
test_matrix_complete.
"""
from __future__ import annotations

from dataclasses import dataclass

# Role keys (stable, used in test ids) -> human label
ROLES: list[tuple[str, str]] = [
    ("anonymous", "未登录"),
    ("employee", "普通员工"),
    ("editor", "内容编辑"),
    ("supervisor", "主管"),
    ("other_supervisor", "其他组织的主管"),
]
ROLE_KEYS: list[str] = [k for k, _ in ROLES]

# Roles allowed to perform a read operation, and capability groups for writes.
READ_ROLES = {"employee", "editor", "supervisor"}
CONTENT_ROLES = {"editor", "supervisor"}      # content-creation capability
MANAGE_ROLES = {"supervisor"}                 # back-office / management capability


@dataclass(frozen=True)
class Endpoint:
    key: str           # stable interface id, e.g. "projects.list"
    method: str        # HTTP method
    path: str          # FastAPI path template
    resource: str      # 资源中文名
    kind: str          # read_list | read_item | write_top | write_child | write_item | manage_child
    capability: str    # auth | content | manage
    in_matrix: bool = True
    note: str = ""


# 8 resources -> their interfaces (primary data-plane, part of the role matrix).
PRIMARY_ENDPOINTS: list[Endpoint] = [
    Endpoint("projects.list", "GET", "/api/ip/projects", "项目", "read_list", "auth"),
    Endpoint("projects.create", "POST", "/api/ip/projects", "项目", "write_top", "content"),
    Endpoint("projects.update", "PATCH", "/api/ip/projects/{project_id}", "项目", "write_item", "content"),
    Endpoint("audio.list", "GET", "/api/ip/audio", "音频", "read_list", "auth"),
    Endpoint("audio.create", "POST", "/api/ip/audio", "音频", "write_child", "content"),
    Endpoint("consents.create", "POST", "/api/ip/consents", "授权", "write_child", "content"),
    Endpoint("transcripts.get", "GET", "/api/ip/transcripts/{transcript_id}", "转写稿", "read_item", "auth"),
    Endpoint("artifacts.list", "GET", "/api/ip/artifacts", "产出物", "read_list", "auth"),
    Endpoint("artifacts.create", "POST", "/api/ip/artifacts", "产出物", "write_child", "content"),
    Endpoint("artifacts.mark_sensitive", "PATCH", "/api/ip/artifacts/{artifact_id}/sensitive", "敏感标记", "write_item", "content"),
    Endpoint("exports.create", "POST", "/api/ip/exports", "导出", "manage_child", "manage"),
    Endpoint("confirmations.create", "POST", "/api/ip/confirmations", "确认包", "manage_child", "manage"),
]

# Supplementary interfaces (另测 requirements): covered by tests/ip/test_isolation.py, not by the role matrix.
SPECIAL_ENDPOINTS: list[Endpoint] = [
    Endpoint("artifacts.sign", "POST", "/api/ip/artifacts/{artifact_id}/sign", "签名下载", "write_item", "content", in_matrix=False,
             note="生成签名下载链接"),
    Endpoint("downloads.get", "GET", "/api/ip/downloads", "签名下载", "read_item", "auth", in_matrix=False,
             note="凭 token 下载，不依赖会话角色"),
    Endpoint("callbacks.review", "POST", "/api/ip/callbacks/review", "复核回调", "write_item", "auth", in_matrix=False,
             note="机器对机器，凭 HMAC 签名"),
]

ALL_ENDPOINTS: list[Endpoint] = PRIMARY_ENDPOINTS + SPECIAL_ENDPOINTS

# Resources in the order they appear in the 8-row rollup table.
RESOURCES: list[str] = ["项目", "音频", "授权", "转写稿", "产出物", "敏感标记", "导出", "确认包"]


def expected_status(kind: str, role: str) -> int:
    """The single authoritative expectation for one (kind, role) cell.

    2xx means "allowed" and is rendered as a check mark in the coverage table; a 4xx value is the
    exact status the endpoint must return for that role.
    """
    if role == "anonymous":
        return 401
    if role == "employee":                       # 只读角色
        return 200 if kind in ("read_list", "read_item") else 403
    if role == "editor":                         # 内容编辑：读 + 内容写入，无管理权限
        return {
            "read_list": 200, "read_item": 200,
            "write_top": 201, "write_child": 201, "write_item": 200,
            "manage_child": 403,
        }[kind]
    if role == "supervisor":                     # 主管：本组织全权限
        return {
            "read_list": 200, "read_item": 200,
            "write_top": 201, "write_child": 201, "write_item": 200,
            "manage_child": 201,
        }[kind]
    if role == "other_supervisor":               # 其他组织的主管：跨 org/site -> 404
        if kind == "read_list":
            return 200                            # 列表无归属语义，按 org 过滤后返回空
        if kind == "write_top":
            return 201                            # 顶层新建落在调用者自己的组织
        return 404
    raise ValueError("unknown role " + repr(role))
