# ADR-006：采用 Chroma 作为向量数据库

- **ADR编号**：ADR-006
- **标题**：向量存储选择 Chroma
- **状态**：已接受

## 背景

MVP 需要按项目检索 Chunk，并保留文件名、PDF 页码和文档标识等元数据以生成可验证引用。当前规模是单用户、最多 5 个项目。

## 候选方案

1. Chroma
2. Qdrant
3. PostgreSQL + pgvector

## 最终决策

采用 Chroma 作为 MVP 向量存储。Chroma 仅由 Infrastructure Adapter 使用，业务层通过 Retriever 接口访问。

## 决策原因

- Python 集成和本地持久化简单。
- 足以支撑当前项目规模和 RAG 验证。
- 支持元数据过滤，可实现 `project_id` 隔离。
- 与已确认的 MVP 技术原则一致。

## 放弃其他方案原因

- Qdrant 能力更接近生产，但需要额外服务，当前收益不足以抵消复杂度。
- pgvector 会将关系数据库与向量检索耦合，且当前已明确 Chroma。

## 风险

- 大规模数据、复杂过滤和高并发能力有限。
- Chroma 版本、持久化和删除语义需要通过测试锁定。
- 向量数据与 PostgreSQL 元数据可能出现一致性问题。

## 未来迁移方案

定义 `Retriever`、`VectorStore` 和索引生命周期接口；V2 可将 Adapter 替换为 Qdrant 或 pgvector，并通过重建索引迁移向量数据。
