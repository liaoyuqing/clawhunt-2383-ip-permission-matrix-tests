# 接口 x 角色覆盖率表（由 tools/gen_coverage_table.py 生成，请勿手改）

图例：PASS=允许（2xx）；401=未登录；403=无权限；404=跨 org/site（不暴露存在）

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

## 二、接口 x 角色 明细（12 个接口）

| 接口 | 方法 | 路径 | 未登录 | 普通员工 | 内容编辑 | 主管 | 其他组织的主管 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| projects.list | GET | /api/ip/projects | 401 | PASS | PASS | PASS | PASS |
| projects.create | POST | /api/ip/projects | 401 | 403 | PASS | PASS | PASS |
| projects.update | PATCH | /api/ip/projects/{project_id} | 401 | 403 | PASS | PASS | 404 |
| audio.list | GET | /api/ip/audio | 401 | PASS | PASS | PASS | PASS |
| audio.create | POST | /api/ip/audio | 401 | 403 | PASS | PASS | 404 |
| consents.create | POST | /api/ip/consents | 401 | 403 | PASS | PASS | 404 |
| transcripts.get | GET | /api/ip/transcripts/{transcript_id} | 401 | PASS | PASS | PASS | 404 |
| artifacts.list | GET | /api/ip/artifacts | 401 | PASS | PASS | PASS | PASS |
| artifacts.create | POST | /api/ip/artifacts | 401 | 403 | PASS | PASS | 404 |
| artifacts.mark_sensitive | PATCH | /api/ip/artifacts/{artifact_id}/sensitive | 401 | 403 | PASS | PASS | 404 |
| exports.create | POST | /api/ip/exports | 401 | 403 | 403 | PASS | 404 |
| confirmations.create | POST | /api/ip/confirmations | 401 | 403 | 403 | PASS | 404 |

覆盖率：60/60 个（接口 x 角色）单元格有用例；缺口 0 个。

[done] 覆盖率表写入 docs/coverage-matrix.md
