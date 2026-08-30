# MindFlow 模块 7：端到端验收、稳定性与发布设计

- **文档版本**：v1.0
- **生成日期**：2026-08-29
- **对应阶段**：RoadMap Phase 7
- **实现状态**：基础可观测性、门禁编排、备份入口、测试契约和发布文档已完成；真实资料与 Provider 故障验收需配置运行凭据后执行

## 1. 需求分析

模块 7 聚焦 Phase0-6 的真实环境验收、稳定性验证和 MVP 发布准备，不新增账号、多租户、Agent、Hybrid Search、Reranker、Redis 或消息队列。

目标包括：真实扫描 PDF/Markdown/TXT 索引、任务进度验收、重复提交与 rebuild 验证、删除和恢复演练、错误脱敏、请求追踪、性能/质量基线，以及 Release Checklist、Known Issues 和 Postmortem 草稿。

核心发布门禁：资料可索引、失败 Job 可 rebuild、重复提交不失控、删除不遗留可检索向量、文件读取不逃逸根目录、回答引用正确页码、资料不足时拒答。

## 2. 接口设计

复用 Phase1-6 接口：

- `POST/GET /api/v1/projects/{project_id}/documents`
- `GET /api/v1/projects/{project_id}/documents/{document_id}`
- `POST /api/v1/projects/{project_id}/documents/{document_id}/rebuild`
- `GET /api/v1/projects/{project_id}/documents/{document_id}/content`
- `POST /api/v1/projects/{project_id}/query`
- `GET /health`、`GET /ready`

新增：

- `GET /api/v1/ops/metrics?window_seconds=<60..86400>`
  - 返回请求量、错误量、错误率、p50/p95/max 延迟和按路由统计。
  - 质量指标在没有样本时返回 `null` 并标记 `no_quality_samples`，不伪造结果。

新增运维脚本：

- `scripts/phase7-e2e.ps1`
- `scripts/phase7-faults.ps1`
- `scripts/phase7-backup-restore.ps1`
- `scripts/phase7-release-check.ps1`

## 3. 测试设计

测试覆盖以下层次：

1. 指标采集器单元测试：空窗口、错误率、百分位数和路由分组。
2. Phase1-6 API/数据库回归：项目隔离、Job 进度、重复上传、rebuild、Citation、Note 和 migration。
3. Docker/PostgreSQL/Chroma 集成：升级、重复升级、降级/重升级和完整回归。
4. 真实资料 E2E：OCR、Chunk、Embedding、Chroma、问答、Citation 页码、拒答和 Note 快照。
5. 故障注入：OCR、Embedding、Chroma、LLM 不可用/超时、Worker 重启和恢复。
6. 备份恢复：PostgreSQL、Chroma、文件存储 manifest、隔离恢复和完整性校验。
7. 安全与性能：路径穿越、越权 ID、资源限制、错误脱敏、p95 延迟和质量指标。

## 4. 实现方案

- 使用进程内有界 `MetricsCollector`，不引入 Redis 或新的运行时依赖。
- 在现有 HTTP middleware 中记录请求状态码和耗时，并通过 ops router 暴露窗口查询。
- 备份脚本要求真实 `MINDFLOW_DATABASE_URL`、`MINDFLOW_STORAGE_ROOT` 和 `MINDFLOW_CHROMA_ARCHIVE`，生成 PostgreSQL dump、文件归档和 manifest。
- 真实资料 E2E 与故障演练通过 `MINDFLOW_REAL_DATA_COMMAND`、`MINDFLOW_FAULT_COMMAND` 注入具体环境，避免在未配置 Provider 时误报通过。
- 发布门禁顺序执行 Compose 检查、Phase1-6 回归、真实资料、故障和备份恢复；任一前置条件或脚本失败即阻断发布。
- 发布文档不自动创建 Git tag，保留人工审批。

## 5. 编码实现

已完成：

- `apps/api/app/ops/metrics.py`：有界指标采集和统计。
- `apps/api/app/ops/router.py`：metrics API。
- `apps/api/app/main.py`：middleware 指标接入和 ops router 注册。
- `tests/phase7/test_metrics.py`：指标契约测试。
- 四个 Phase7 PowerShell 运维脚本。
- `docs/release/mvp-release-checklist.md`。
- `docs/release/known-issues.md`。
- `docs/release/postmortem-draft.md`。

## 6. 测试执行

已通过：

- Phase7 测试：`3 passed`
- Phase1-6 回归：`124 passed`
- Ruff：通过
- Ruff format check：通过
- Mypy：60 个源文件无问题
- Python compileall：通过
- 前端 TypeScript/Vite Build：通过
- Docker Compose 构建及 migration upgrade：通过
- 重复 upgrade、downgrade/re-upgrade：通过
- `git diff --check`：通过

发布门禁在未设置真实资料、故障命令和备份凭据时会明确阻断，当前没有伪造“全部发布门禁通过”的结果。

## 7. Review

Review 发现并修复：

1. 发布脚本原本只执行 Phase6 回归，却错误写入 `release: passed`；现已加入真实 E2E、故障和备份门禁及前置条件检查。
2. 备份脚本原本只生成空 manifest；现要求真实 PostgreSQL dump、文件归档和 Chroma 归档。
3. 故障脚本原本只有提示文本；现要求实际故障演练命令并检查退出状态。
4. 指标接口原本没有质量指标语义；现对无样本状态显式返回 `no_quality_samples`。

Review 结论：基础实现没有已知高/中优先级代码缺陷；真实发布结论必须在配置实际验收输入后重新执行门禁。

## 8. 文档与发布产物

已生成：

- `docs/release/mvp-release-checklist.md`
- `docs/release/known-issues.md`
- `docs/release/postmortem-draft.md`
- `docs/release/phase7-release-result.json`

当前已知边界：

1. V1 仍是本地单用户部署，无认证和多用户权限。
2. 进程内指标在 API 重启后清空，发布基线需由脚本持久化。
3. 真实扫描资料、付费 Provider 凭据和故障控制命令尚未在当前环境配置。
4. Chroma 恢复仍依赖外部归档输入，脚本不会假设可以从 PostgreSQL 重建即时快照。

模块 7 的基础工程和质量门禁已就绪；完成真实资料和 Provider 验收后，才可人工批准 V1 release tag。
