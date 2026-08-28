# ADR-004：采用 PostgreSQL 作为关系数据库

- **ADR编号**：ADR-004
- **标题**：关系数据存储选择 PostgreSQL
- **状态**：已接受

## 背景

系统需要持久化项目、文件、页面文本、Chunk 元数据、构建任务、对话、引用和问答笔记。技术约束已明确选择 PostgreSQL，且部署使用 Docker Compose。

## 候选方案

1. PostgreSQL
2. SQLite
3. MySQL

## 最终决策

采用 PostgreSQL，使用 ORM、迁移、外键和事务管理领域数据。

## 决策原因

- 事务、JSON、索引和约束能力完整。
- 生态成熟，适合后续 V2 云端迁移和多用户扩展。
- 面试价值高，能实践真实关系模型和数据一致性。
- 与 Docker Compose 的本地部署方式匹配。

## 放弃其他方案原因

- SQLite 运维简单，但与已确认的 PostgreSQL 原则不一致，且多进程和未来迁移能力较弱。
- MySQL 可行，但 PostgreSQL 在扩展、复杂查询和 AI 数据场景方面更适合本项目。

## 风险

- 本地需要运行独立数据库服务。
- Docker 数据卷、备份和迁移必须明确管理。
- PostgreSQL 不负责替代向量数据库。

## 未来迁移方案

V2 可迁移到托管 PostgreSQL；通过迁移脚本和 Repository 保持应用层不变。若未来采用 pgvector，需另行建立 ADR 评估是否替代 Chroma。
