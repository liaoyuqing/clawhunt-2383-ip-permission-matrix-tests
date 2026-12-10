"""Single source of truth for the /api/ip/* permission matrix.

Every /api/ip/* interface is declared here so that (a) the parametrized test matrix, (b) the
coverage-table generator and (c) the route-drift meta test all read from one place.  Adding a route
without registering it here fails test_no_untested_ip_route; registering an interface without a
matrix case fails test_matrix_complete.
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
    resource: str      # 资源中文名（需求列出的 8 类资源之一）
    kind: str          # read_list | read_item | write_top | write_child | write_item | manage_child
                       # | token_read | machine_write
    capability: str    # auth | content | manage
    credential: str = "session"   # session | token | hmac  -- 该接口以何为凭据
    in_rollup: bool = True        # 是否计入「8 类资源」汇总表（机器/凭 token 接口不计入，避免汇总行失去语义）
    note: str = ""


# 8 resources -> 15 interfaces. Every /api/ip/* route is in the role matrix (15 x 5 = 75 cells).
PRIMARY_ENDPOINTS: list[Endpoint] = [
    # 项目
    Endpoint("projects.list", "GET", "/api/ip/projects", "项目", "read_list", "auth"),
    Endpoint("projects.create", "POST", "/api/ip/projects", "项目", "write_top", "content"),
    Endpoint("projects.update", "PATCH", "/api/ip/projects/{project_id}", "项目", "write_item", "content"),
    # 音频
    Endpoint("audio.list", "GET", "/api/ip/audio", "音频", "read_list", "auth"),
    Endpoint("audio.create", "POST", "/api/ip/audio", "音频", "write_child", "content"),
    # 授权
    Endpoint("consents.create", "POST", "/api/ip/consents", "授权", "write_child", "content"),
    # 转写稿
    Endpoint("transcripts.get", "GET", "/api/ip/transcripts/{transcript_id}", "转写稿", "read_item", "auth"),
    # 产出物
    Endpoint("artifacts.list", "GET", "/api/ip/artifacts", "产出物", "read_list", "auth"),
    Endpoint("artifacts.create", "POST", "/api/ip/artifacts", "产出物", "write_child", "content"),
    Endpoint("artifacts.sign", "POST", "/api/ip/artifacts/{artifact_id}/sign", "产出物", "write_item", "content",
             note="生成签名下载链接"),
    Endpoint("downloads.get", "GET", "/api/ip/downloads", "产出物", "token_read", "auth", credential="token",
             in_rollup=False, note="凭 token 下载；无 token 401，token 篡改 401，过期 403"),
    # 敏感标记
    Endpoint("artifacts.mark_sensitive", "PATCH", "/api/ip/artifacts/{artifact_id}/sensitive", "敏感标记", "write_item", "content"),
    # 导出
    Endpoint("exports.create", "POST", "/api/ip/exports", "导出", "manage_child", "manage"),
    # 确认包
    Endpoint("confirmations.create", "POST", "/api/ip/confirmations", "确认包", "manage_child", "manage"),
    Endpoint("callbacks.review", "POST", "/api/ip/callbacks/review", "确认包", "machine_write", "auth",
             credential="hmac", in_rollup=False, note="机器对机器复核回调，凭 HMAC 签名"),
]

# Kept for future supplementary interfaces that intentionally stay outside the role matrix.
SPECIAL_ENDPOINTS: list[Endpoint] = []

ALL_ENDPOINTS: list[Endpoint] = PRIMARY_ENDPOINTS + SPECIAL_ENDPOINTS

# Resources in the order they appear in the 8-row rollup table.
RESOURCES: list[str] = ["项目", "音频", "授权", "转写稿", "产出物", "敏感标记", "导出", "确认包"]


def expected_status(kind: str, role: str) -> int:
    """The single authoritative expectation for one (kind, role) cell.

    2xx means "allowed" and is rendered as PASS in the coverage table; a 4xx value is the exact
    status the endpoint must return for that role.

    token_read / machine_write: the credential is the signed token (or the HMAC signature), not the
    session.  With no credential at all the answer is 401 for every role, including anonymous; with a
    valid credential the call succeeds for every role, which is exactly what a pre-signed download
    link is for.  Bad credentials (tampered / expired) are covered in test_isolation.py.
    """
    if kind in ("token_read", "machine_write"):
        return 401 if role == "anonymous" else 200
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
