# 接口 x 角色覆盖率表（由 tools/gen_coverage_table.py 生成，请勿手改）

图例：PASS=允许（2xx）；401=无凭据/未登录；403=无权限；404=跨 org/site（不暴露存在）

## 一、资源 x 角色 汇总（8 行）

| 资源 | 未登录 | 普通员工 | 内容编辑 | 主管 | 其他组织的主管 |
| --- | --- | --- | --- | --- | --- |
| 项目 | 401 | PASS/403 | PASS | PASS | PASS/404 |
| 音频 | 401 | PASS/403 | PASS | PASS | PASS/404 |
| 授权 | 401 | 403 | PASS | PASS | 404 |
| 转写稿 | 401 | PASS | PASS | PASS | 404 |
| 产出物 | 401 | PASS/403 | PASS | PASS | PASS/404 |
| 敏感标记 | 401 | 403 | PASS | PASS | 404 |
| 导出 | 401 | 403 | 403 | PASS | 404 |
| 确认包 | 401 | 403 | 403 | PASS | 404 |

一键多值的单元格表示该资源下多个接口期望不同（如 PASS/403 表示读放行、写拒绝）；
凭 token / HMAC 的机器接口不计入本汇总表，但全部计入下方明细表与 75 格矩阵。

## 二、接口 x 角色 明细（15 个接口，共 75 格）

| 接口 | 方法 | 路径 | 凭据 | 未登录 | 普通员工 | 内容编辑 | 主管 | 其他组织的主管 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| projects.list | GET | /api/ip/projects | 会话 | 401 | PASS | PASS | PASS | PASS |
| projects.create | POST | /api/ip/projects | 会话 | 401 | 403 | PASS | PASS | PASS |
| projects.update | PATCH | /api/ip/projects/{project_id} | 会话 | 401 | 403 | PASS | PASS | 404 |
| audio.list | GET | /api/ip/audio | 会话 | 401 | PASS | PASS | PASS | PASS |
| audio.create | POST | /api/ip/audio | 会话 | 401 | 403 | PASS | PASS | 404 |
| consents.create | POST | /api/ip/consents | 会话 | 401 | 403 | PASS | PASS | 404 |
| transcripts.get | GET | /api/ip/transcripts/{transcript_id} | 会话 | 401 | PASS | PASS | PASS | 404 |
| artifacts.list | GET | /api/ip/artifacts | 会话 | 401 | PASS | PASS | PASS | PASS |
| artifacts.create | POST | /api/ip/artifacts | 会话 | 401 | 403 | PASS | PASS | 404 |
| artifacts.sign | POST | /api/ip/artifacts/{artifact_id}/sign | 会话 | 401 | 403 | PASS | PASS | 404 |
| downloads.get | GET | /api/ip/downloads | 签名 token | 401 | PASS | PASS | PASS | PASS |
| artifacts.mark_sensitive | PATCH | /api/ip/artifacts/{artifact_id}/sensitive | 会话 | 401 | 403 | PASS | PASS | 404 |
| exports.create | POST | /api/ip/exports | 会话 | 401 | 403 | 403 | PASS | 404 |
| confirmations.create | POST | /api/ip/confirmations | 会话 | 401 | 403 | 403 | PASS | 404 |
| callbacks.review | POST | /api/ip/callbacks/review | HMAC 签名 | 401 | PASS | PASS | PASS | PASS |

覆盖率：75/75 个（接口 x 角色）单元格有用例；缺口 0 个。

[done] 覆盖率表写入 docs/coverage-matrix.md
