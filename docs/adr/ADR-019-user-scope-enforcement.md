# ADR-019：在所有边界强制执行用户归属

- **ADR编号**：ADR-019
- **标题**：采用服务端 user scope + project scope 的双重隔离
- **状态**：已接受

## 背景

V2 的主要新增风险是朋友之间的越权访问。仅在前端隐藏项目或仅依赖 `project_id` 不足以保护 PostgreSQL、Chroma、文件流和 Worker。

## 候选方案

1. Repository/API/文件/向量全链路强制 user_id + project_id
2. 只在 API Router 层做用户校验
3. 每个用户独立数据库、Chroma 和文件容器

## 最终决策

采用应用层全链路 scope enforcement：

- Session 得到的 user_id 是唯一可信用户上下文。
- Repository 查询必须包含 user_id/owner 约束。
- Project 是 Document、Session、Note 的父作用域。
- Chroma metadata 检索强制包含 user_id 和 project_id。
- 文件流、Worker Job 和管理员 API 同样执行归属检查。

V2 初期不为每个用户拆独立数据库或容器。

## 决策原因

- 能在单实例中实现清晰、可测试的数据隔离。
- 与现有 Project 过滤和 RAG Citation 回查兼容。
- 组件数量和备份复杂度保持可控。

## 放弃其他方案原因

- 只在 Router 校验容易被后台任务、Repository 或 Chroma 直接调用绕过。
- 每用户独立基础设施对 5-20 人明显过度设计，运维和成本不可接受。

## 风险

- 任一漏加 scope 的新查询都可能造成越权。
- Chroma metadata 与 PostgreSQL 归属不一致时会形成脏数据。

## 未来迁移方案

增加数据库 Row-Level Security、独立 collection 或租户级存储前，先通过安全测试和审计确认必要性。业务层保留统一 `UserContext` 和 Repository 接口。
