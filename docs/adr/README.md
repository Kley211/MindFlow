# MindFlow Architecture Decision Records

本目录记录 MindFlow 的重要架构与技术决策。ADR 适用于会影响模块边界、运行方式、数据存储、第三方依赖或未来迁移成本的决策。

当前设计正文的唯一入口是 `docs/architecture.md`、`docs/database-design.md`、`docs/rag-design.md` 和 `docs/security.md`。ADR 记录决策历史，不替代这些正文。

## 决策索引

| 编号 | 决策 | 状态 |
|---|---|---|
| [ADR-001](ADR-001-local-single-user-architecture.md) | 本地单用户 Web 架构 | 已接受 |
| [ADR-002](ADR-002-react-vite-frontend.md) | React + Vite 前端 | 已接受 |
| [ADR-003](ADR-003-fastapi-backend.md) | FastAPI 后端 | 已接受 |
| [ADR-004](ADR-004-postgresql-database.md) | PostgreSQL 关系数据库 | 已接受 |
| [ADR-005](ADR-005-no-redis-mvp.md) | MVP 不引入 Redis | 已接受 |
| [ADR-006](ADR-006-chroma-vector-store.md) | Chroma 向量存储 | 已接受 |
| [ADR-007](ADR-007-custom-rag-pipeline.md) | 自定义 RAG Pipeline | 已接受 |
| [ADR-008](ADR-008-custom-agent-future.md) | V2 Agent 能力（MVP 明确不实现） | 已接受 |
| [ADR-009](ADR-009-ocr-provider-abstraction.md) | Umi-OCR Provider 抽象 | 已接受 |
| [ADR-010](ADR-010-docker-compose-deployment.md) | Docker Compose 部署 | 已接受 |
| [ADR-011](ADR-011-server-side-project-entity.md) | 服务端 Project 实体与旧数据迁移 | 已接受 |
| [ADR-012](ADR-012-tanstack-query-server-state.md) | TanStack Query 管理前端服务端状态 | 已接受 |
| [ADR-013](ADR-013-idempotent-project-deletion.md) | 同步幂等 Project 删除编排 | 已接受 |
| [ADR-014](ADR-014-postgresql-basic-note-search.md) | PostgreSQL Note 基础搜索 | 已接受 |
| [ADR-015](ADR-015-versioned-rag-evaluation-set.md) | 版本化本地 RAG 评测集 | 已接受 |
| [ADR-016](ADR-016-separated-test-runners.md) | 分离测试 Runner 与发布门禁 | 已接受 |
| [ADR-017](ADR-017-invitation-authentication.md) | 邀请制账号认证 | 已接受 |
| [ADR-018](ADR-018-server-side-session-cookie.md) | PostgreSQL 会话与 HttpOnly Cookie | 已接受 |
| [ADR-019](ADR-019-user-scope-enforcement.md) | 全链路用户/项目归属隔离 | 已接受 |
| [ADR-020](ADR-020-private-reverse-proxy-tls.md) | 私有反向代理 HTTPS 入口 | 已接受 |
| [ADR-021](ADR-021-postgresql-quota-rate-limit.md) | PostgreSQL 配额与应用层限流 | 已接受 |
| [ADR-022](ADR-022-persistent-volume-storage.md) | 持久化卷与 Storage Port | 已接受 |
| [ADR-023](ADR-023-minimal-admin-boundary.md) | 最小管理员能力 | 已接受 |
| [ADR-024](ADR-024-private-deployment-backup.md) | 联合备份与隔离恢复 | 已接受 |

## 约束优先级

ADR 必须与当前 PRD 和用户明确确认的技术原则一致。若后续需求需要改变已接受决策，应新增 ADR 或修订原 ADR，说明新的背景、替代方案、迁移影响和回滚条件，不应静默覆盖既有决策。
