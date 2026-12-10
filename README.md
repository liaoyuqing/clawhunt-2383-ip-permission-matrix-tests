# clawhunt-2383-ip-permission-matrix-tests

Permission-matrix and org/site data-isolation tests for the `/api/ip/*` interfaces of the
membership-space **personal IP content assistant** module (ticket 2383). The repository ships a small,
runnable FastAPI stub of the back end so the authorization semantics under test are real and the whole
suite runs offline and in CI. Fictional data only (示例空间 A（虚构） / 示例空间 B（虚构）).

## 1. 五个角色 / 8 类资源 / 接口对应

| 角色 key | 名称 | 能力 |
| --- | --- | --- |
| `anonymous` | 未登录 | 无（一律 401） |
| `employee` | 普通员工（只读角色） | 只读；写接口一律 403 |
| `editor` | 内容编辑 | 读 + 内容写入；导出/确认包等管理接口 403 |
| `supervisor` | 主管（本组织） | 本组织全权限 |
| `other_supervisor` | 其他组织的主管 | 跨 org/site 资源一律 404 |

| 资源 | 接口 |
| --- | --- |
| 项目 | `GET/POST /api/ip/projects`，`PATCH /api/ip/projects/{project_id}` |
| 音频 | `GET/POST /api/ip/audio` |
| 授权 | `POST /api/ip/consents` |
| 转写稿 | `GET /api/ip/transcripts/{transcript_id}` |
| 产出物 | `GET/POST /api/ip/artifacts` |
| 敏感标记 | `PATCH /api/ip/artifacts/{artifact_id}/sensitive` |
| 导出 | `POST /api/ip/exports` |
| 确认包 | `POST /api/ip/confirmations`、`POST /api/ip/callbacks/review`（HMAC 签名） |
| 产出物（鉴权补充） | `POST /api/ip/artifacts/{artifact_id}/sign`（签名下载链接）、`GET /api/ip/downloads`（凭 token 下载） |

**全部 15 条 `/api/ip/*` 接口都进入角色矩阵：15 接口 × 5 角色 = 75 格，无空缺。**
其中 `downloads.get` 以签名 token 为凭据、`callbacks.review` 以 HMAC 签名为凭据——
"未登录"列对它们也断言 **401（无凭据）**；带有效凭据时对任何角色都放行（这正是签名链接的用途），
凭据被篡改/过期则 401/403，见 `test_isolation.py`。

## 2. 404 与 403 的语义边界

- **401**：无身份（未登录）——鉴权先于授权。
- **403**：有身份但角色不具备该操作能力（如普通员工调写接口、内容编辑调导出）。
- **404**：跨 `org_id` / 跨 `site_id` 访问**一律 404**，绝不 403。403 等于告诉对方"资源存在"。
  越权(存在)与不存在(不存在)的 404 响应体**逐字节相同**（`{"error":"not_found"}`），不含权限线索。
- 列表接口无归属语义：按 `org_id`+`site_id` 过滤后返回（跨组织看不到别人的数据，但仍是 200 而非 404）。

## 3. 依赖与运行

依赖：Python 3.11、FastAPI 0.115、SQLAlchemy 2.0、pytest 8.3、httpx、freezegun（见 `requirements.txt`）。
测试用 SQLite 内存库 + 工程内 fixture，不连任何外部中间件。

```
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt
```

## 4. 测试命令与预期输出

```
python -m pytest tests/ip
```
预期（本机 Python 3.11 实测，见 `docs/checks/pytest-ip.txt`）：

```
collected 106 items
105 passed, 1 skipped in ~6.5s
```

其中 75 个是接口 × 角色矩阵格，其余为隔离/审计/签名/分页/反向对照等用例。

（1 skipped 是 `test_workflow_lint`：本机与 GitHub Actions runner 都未安装 actionlint，故跳过；
工作流文件的存在与关键命令仍由该用例断言。详见第 11 节。）

生成覆盖率表（写入 `docs/coverage-matrix.md`，并打印到 stdout，见 `docs/checks/coverage-render.md`）：

```
python tools/gen_coverage_table.py
```

## 5. 逐条测试与预期输出

| 测试 | 断言内容 | 预期 |
| --- | --- | --- |
| `test_permission_matrix.py::test_matrix[<接口>@<角色>]` | 15 接口 × 5 角色 = 75 格矩阵 | 每格返回期望状态码 |
| `test_permission_matrix.py::test_readonly_role_cannot_write` | 只读角色调所有写接口 | 一律 403 |
| `test_permission_matrix.py::test_project_update_write_permission` | 「项目」写接口 PATCH /api/ip/projects/{id} 逐角色 | 员工 403、编辑/主管 200、他 org 主管 404 且与不存在 id 的 404 逐字节相同 |
| `test_isolation.py::test_unauth_401_not_403` | 未登录/无凭据访问全部 15 接口 | 一律 401 |
| `test_isolation.py::test_x_user_id_header_rejected_outside_test_mode` | 非测试模式（无 `TEST_MODE=1`）下带 X-User-Id 头 | 401（头被忽略） |
| `test_isolation.py::test_x_user_id_rejected_when_app_env_is_not_test` | `TEST_MODE=1` 但 `APP_ENV=staging` 时带 X-User-Id 头 | 401（头被忽略） |
| `test_isolation.py::test_x_user_id_rejected_for_non_test_account` | 非 `@example.invalid` 虚构账号 + 全部门禁满足 | 401（头被忽略） |
| `test_isolation.py::test_cross_org_404` | 跨 org 访问他人资源 | 一律 404 |
| `test_isolation.py::test_cross_site_404` | 同 org 跨 site | 404 |
| `test_isolation.py::test_404_bodies_identical` | 越权 vs 不存在 | 响应体逐字节相同 |
| `test_isolation.py::test_cross_org_list_empty_not_404` | 跨 org 调列表 | 200 且不泄露他人数据 |
| `test_isolation.py::test_cross_org_list_returns_empty[<list 接口>]` | 其他组织主管（名下无资源）调三个列表接口 | 200 且 `items == []`，响应不含 org A 任何 id；同一用户按 id 定位 org A 资源仍 404 |
| `test_isolation.py::test_link_valid_before_expiry` | 到期前 1 秒 | 200 |
| `test_isolation.py::test_link_expired_403` | 到期后 1 秒（时间模拟） | 403 `link_expired` |
| `test_isolation.py::test_tampered_expiry_401` | 篡改过期时间 | 401 `bad_signature` |
| `test_isolation.py::test_tampered_artifact_id_401` | 篡改 artifact id | 401 `bad_signature` |
| `test_isolation.py::test_storage_key_not_derived_from_project` | 对象存储 key | 含随机 UUID，不含项目 id |
| `test_isolation.py::test_audit_written_for_three_ops` | 导出/处置/确认 | 写入三条审计日志 |
| `test_isolation.py::test_review_callback_bad_signature_401` | 回调签名错误 | 401 且不写库 |
| `test_isolation.py::test_pagination_limit_clamped[<list 接口>]` | 三个 list 接口（projects/audio/artifacts）参数化 | limit=500 → 返回 limit=100 且条目 ≤100；limit=1 → limit=1 且条目 ≤1 |
| `test_coverage_meta.py::test_no_untested_ip_route` | `app.routes` 与注册表差集 | 为空（防漏测） |
| `test_coverage_meta.py::test_matrix_complete` | 每个资源/接口×角色 | 全覆盖 |
| `test_reverse_control.py` | 三个故意易感的反向对照 | 断言在坏实现下确实失败 |

## 6. 对接点（依赖工单的接口桩 / mock 位置）

- **S2-IAM（身份、角色、数据范围）**：本单在 `app/main.py::auth` 用 `X-User-Id` 头桩化身份，用户/角色/组织在
  `tests/ip/conftest.py::seeded` 中虚构构造。接入真实 S2-IAM 时，把 `auth` 换成解析真实 token 并注入
  `User(role, org_id, site_id)` 即可，矩阵用例无需改动。
- **对象存储**：`app/main.py::create_artifact` 生成 `storage_key`（桩），签名下载 `security.make_token` 用 HMAC 桩。
- **复核回调**：`app/main.py::review_callback` 用 HMAC 头校验签名（桩），未接真实复核系统。

## 7. 环境变量

从环境变量读取，仓库只含 `.env.example`（只列键名，不含真实值）：

| 变量 | 说明 |
| --- | --- |
| `TEST_SIGNING_KEY` | 签名下载链接与回调的 HMAC 密钥（生产必填） |
| `IP_DATABASE_URL` | 数据库连接串（生产 PostgreSQL 16；测试用 SQLite 内存） |
| `IP_LINK_TTL_SECONDS` | 签名链接有效期（默认 3600） |
| `IP_PAGE_LIMIT_MAX` / `IP_PAGE_LIMIT_DEFAULT` | 分页上限 / 默认（默认 100 / 20） |
| `IP_STORAGE_PREFIX` | 对象存储 key 前缀 |
| `TEST_MODE` | 仅测试用：为 `1` 是身份桩的第一道门禁（缺省/其他值一律不信任 `X-User-Id`） |
| `APP_ENV` | 环境名：身份桩要求为 `test`（第二道门禁）；`staging` / `production` 等任何其它值都会让 `X-User-Id` 失效 |

## 8. 与 PostgreSQL 的差异点与避开方式

测试用 SQLite 内存库，与生产 PostgreSQL 16 的差异及规避：

- **`FOR UPDATE` 行锁不生效**：本单不涉及并发抢锁逻辑，已避开（未使用 `with_for_update`）。
- **`JSONB` / `pgvector`**：本单不存储向量，字段用基础类型。
- **时区列**：`DateTime(timezone=True)` 在 SQLite 下退化为无时区字符串；链接过期判定统一用 UTC 时间戳（`exp`），不依赖列类型的时区语义，故不受影响。

## 9. 身份桩的安全边界（三重门禁）

`app/main.py::auth` 里的 `X-User-Id` 头是**仅供本单本地测试**的身份注入钩子，不是真实鉴权。
它由三道门禁串联保护，**缺一不可**，任一不满足即按未登录处理，返回 401 `{"error":"unauthorized"}`：

| # | 门禁 | 判定位置 | 不满足时 |
| --- | --- | --- | --- |
| 1 | `TEST_MODE=1` | `app/config.py::Settings.test_mode` | 忽略该头，401 |
| 2 | `APP_ENV=test` | `app/config.py::Settings.app_env` | 忽略该头，401（`TEST_MODE` 被误带到 staging/production 也不生效） |
| 3 | 目标账号是虚构测试账号（`display_name` 以 `@example.invalid` 结尾） | `app/main.py::auth` + `TEST_ACCOUNT_DOMAIN` | 忽略该头，401（无法冒充任何真实用户） |

- 第 1 道门禁的用例：`tests/ip/test_isolation.py::test_x_user_id_header_rejected_outside_test_mode`。
- 第 2 道门禁的用例：`tests/ip/test_isolation.py::test_x_user_id_rejected_when_app_env_is_not_test`（`TEST_MODE=1` + `APP_ENV=staging` → 401）。
- 第 3 道门禁的用例：`tests/ip/test_isolation.py::test_x_user_id_rejected_for_non_test_account`（虚构的 `corp.invalid` 账号 → 401）。
- 三道门禁全满足时（`TEST_MODE=1`、`APP_ENV=test`、`@example.invalid` 账号）才注入身份，矩阵 75 格用例依赖这一路径。
- 本桩只用于本地内存进程内的矩阵测试，不对外发布、不暴露公网地址、不连任何中间件；真实鉴权由 S2-IAM 提供。

## 10. 如何新增接口到矩阵

1. 在 `app/main.py` 加路由。
2. 在 `app/registry.py` 的 `PRIMARY_ENDPOINTS` 增加一条 `Endpoint`（`credential` 取 session/token/hmac；
   `in_rollup=False` 表示不进 8 类资源汇总表但仍进 75 格明细矩阵）。
3. 在 `tests/ip/support.py::_BODIES` 补请求体（写接口）。
此时 `test_no_untested_ip_route` 与矩阵参数化会自动覆盖；再跑 `python tools/gen_coverage_table.py` 刷新覆盖率表。

## 11. CI：GitHub Actions 真实运行结果（AC4 证据）

`.github/workflows/ip-tests.yml`（`push` 与 `pull_request` 触发）已在 GitHub Actions **远端 runner 上真实运行并通过**。`main` 上的运行记录：

| 项 | 值 |
| --- | --- |
| 运行页 | https://github.com/liaoyuqing/clawhunt-2383-ip-permission-matrix-tests/actions/runs/48547866838 |
| run id / run_number | 48547866838 / 10 |
| event / 分支 | push / main |
| head_sha | 0cd1eb1a2e08…（`projects.update` 显式写权限用例 + 分页三接口参数化，103 用例的提交） |
| conclusion | **success**（job `pytest` 全部 step success） |
| JUnit 汇总 | tests=103 failures=0 errors=0 skipped=1（矩阵用例 75 条） |
| 制品 | junit-ip，artifact id 16406401315，1427 bytes |

证据文件（均在 `docs/checks/`）：

- `docs/checks/ci-github-actions-run10.txt` —— run 10（本轮覆盖修复后的提交）的 run/job/step/制品元数据与 JUnit 汇总
- `docs/checks/github-actions-job-149156720567.log` —— run 10 的 job 原始日志
- `docs/checks/junit-ip-github-actions-run10.xml` —— run 10 上传的 junit-ip 制品内容（原始 XML）
- `docs/checks/ci-github-actions-run8.txt` —— run 8（三重门禁加固后的提交）的 run/job/step/制品元数据与 JUnit 汇总
- `docs/checks/github-actions-job-149134561151.log` —— run 8 的 job 原始日志
- `docs/checks/junit-ip-github-actions-run8.xml` —— run 8 上传的 junit-ip 制品内容（原始 XML）
- `docs/checks/ci-github-actions.txt` —— 五次远端运行的元数据、job/step 结论、制品信息、JUnit 汇总与运行页链接的小结
- `docs/checks/github-actions-job-149106117484.log` —— run 5 的 job 原始日志
- `docs/checks/junit-ip-github-actions-run5.xml` —— run 5 上传的 junit-ip 制品内容（原始 XML）
- `docs/checks/github-actions-job-149097867907.log` —— run 4 的 job 原始日志
- `docs/checks/junit-ip-github-actions-run4.xml` —— run 4 上传的 junit-ip 制品内容（原始 XML）
- `docs/checks/github-actions-job-149083258169.log` —— run 3 的 job 原始日志
- `docs/checks/junit-ip-github-actions-run3.xml` —— run 3 上传的 junit-ip 制品内容（原始 XML）
- `docs/checks/github-actions-job-48220731975.log` —— run 2 的 job 原始日志
- `docs/checks/junit-ip-github-actions.xml` —— run 2 上传的 junit-ip 制品内容（原始 XML）

更早的运行同样 success：run id 48541512812（run 8，head_sha 前缀 e7b7b3e81185，JUnit tests=100）、run id 48543164734（run 9，head_sha 前缀 f22848669866，证据补充提交）、run id 48220731975（run 2，head_sha 前缀 35b5b559）、run id 48214754731（run 1，head_sha 前缀 c76f2e00）；
全部运行记录见 https://github.com/liaoyuqing/clawhunt-2383-ip-permission-matrix-tests/actions/workflows/ip-tests.yml 。
上表 run 10 对应用例 100 → 103 的本轮覆盖修复提交，结论 success；run 8 是上一轮身份桩三重门禁加固提交的运行记录。
本轮针对评审指出的两处覆盖缺口（`projects.update` 缺显式写权限用例、分页截断只测了一个 list 接口）已实改：新增 `test_project_update_write_permission`，并把 `test_pagination_limit_clamped` 参数化到 `projects.list` / `audio.list` / `artifacts.list` 三个接口并补 `limit=1` 边界，用例总数 100 → 103；随后再补 3 条跨 org 列表用例（`test_cross_org_list_returns_empty[projects.list|audio.list|artifacts.list]`），总数 → 106。
该提交同样触发本工作流；其运行结论、job 日志与 JUnit 制品由交付方从 GitHub 只读 API 取回，记录在 `docs/checks/ci-github-actions-run10.txt` 与交付方 REVIEW 中，不在本仓库内伪造远端日志。

**已知限制 / 补充说明**：`docs/checks/ci-run.txt` 与 `docs/checks/junit-ip.xml` 是交付机上用同一 pytest 命令的**本地等价复跑**，
只作补充证据；AC4 的权威证据是上面的远端运行及其原始日志与制品。CI 与本地都没有安装 actionlint，
故 `test_workflow_lint` 在两侧均 skip（用例外仍断言工作流文件存在且含关键命令）。
