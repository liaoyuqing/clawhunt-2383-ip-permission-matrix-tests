# 发现问题清单（接口权限与组织数据隔离）

本单用一个**真实的、可运行的 FastAPI 桩服务**（`app/`）承载 `/api/ip/*`，因此每条"另测"既给出
"桩实现已符合"的断言，也说明"什么样的实现会被测试抓红"。全部结论由 `tests/ip` 现跑得出。

## 已符合（有断言证明）

矩阵覆盖：全部 **15 条 `/api/ip/*` 接口 × 5 个角色 = 75 格**，由 `tools/gen_coverage_table.py` 从 pytest 收集结果生成，缺口 0。


| # | 检查点 | 期望 | 见证用例 |
| --- | --- | --- | --- |
| 1 | 未登录/无凭据（含无 token 的下载、无签名的回调） | 401（不是 403） | `test_isolation.py::test_unauth_401_not_403`（覆盖全部 15 接口） |
| 1b | 非测试模式下的 `X-User-Id` 身份头 | 一律忽略，按未登录 401 | `test_x_user_id_header_rejected_outside_test_mode` |
| 2 | 无权限角色调写接口 | 403 | `test_permission_matrix.py::test_readonly_role_cannot_write` |
| 2b | 「项目」资源的写权限（PATCH /api/ip/projects/{id}） | 员工 403、编辑/主管 200、他 org 主管 404 且与不存在 id 的 404 同字节 | `test_permission_matrix.py::test_project_update_write_permission` |
| 3 | 跨 org_id 访问 | 404，响应体与"不存在"逐字节相同 | `test_cross_org_404`、`test_404_bodies_identical` |
| 4 | 跨 site_id 访问 | 404 | `test_cross_site_404` |
| 4b | 其他组织的主管调列表接口 | 200 且 `items == []`（不是 404），响应不含 org A 任何 id；按 id 定位 org A 资源仍 404 | `test_cross_org_list_returns_empty[projects.list]`、`[audio.list]`、`[artifacts.list]` |
| 5 | 签名下载链接 1 小时后失效 | 到期后访问 403 `link_expired`（时间模拟，不真等） | `test_link_expired_403`、`test_link_valid_before_expiry` |
| 6 | 篡改签名/过期时间 | 401 `bad_signature` | `test_tampered_expiry_401`、`test_tampered_artifact_id_401` |
| 7 | 对象存储 key 含随机 UUID，不可由项目 ID 推出 | key 内不含 project_id，段为 uuid4 | `test_storage_key_not_derived_from_project` |
| 8 | 导出 / 处置 / 确认登记写审计日志 | 三条 action 均落库 | `test_audit_written_for_three_ops` |
| 9 | 复核回调签名错误 | 401 且不写库 | `test_review_callback_bad_signature_401` |
| 10 | 分页 limit 参数在每个 list 接口都被截断为上限 | 三个 list 接口（projects/audio/artifacts）传 500 均返回 limit=100 且条目 ≤100；传 1 返回 limit=1 且条目 ≤1 | `test_pagination_limit_clamped[projects.list]`、`test_pagination_limit_clamped[audio.list]`、`test_pagination_limit_clamped[artifacts.list]` |

## 反向对照（证明"测试真能抓红"，`test_reverse_control.py`）

| # | 坏实现 | 会失败的断言 |
| --- | --- | --- |
| R1 | 跨 org 返回 403（泄露存在性） | "跨 org 必须 404" |
| R2 | 签名链接不校验过期 | "过期必须 403 link_expired" |
| R3 | 分页 limit 原样返回不截断 | "limit 必须等于上限 100" |

> 说明：上述三组反向对照用人工构造的"坏桩"演示同一检测逻辑在坏实现下确实失败，因此本套件不是"只能变绿"。

## 风险 / 建议（面向真实业务实现）

1. **实现须区分 401/403/404 三态**：常见错误是未登录也返回 403、或跨 org 返回 403。任一偏差都会被矩阵与 `test_404_bodies_identical` 抓到。
2. **404 响应体不得带权限字段**：即使状态码对了，若响应体含 `permission` / `forbidden` 提示也会泄露，`test_404_bodies_identical` 已对同字节与无 `permission` 断言。
3. **分页上限必须服务端强制**：仅靠前端限制不可信，`test_pagination_limit_clamped` 对全部 list 接口要求服务端把超限 limit 夹到上限，并校验返回条目数不与 limit 矛盾。
4. **签名链接的 exp 必须参与 HMAC**：只改 exp 不改签名要能拒绝（`test_tampered_expiry_401`），且链接只能下载、不能写（`test_signed_link_cannot_be_used_to_write`）。
