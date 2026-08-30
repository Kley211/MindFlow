# MindFlow Phase5 自定义 RAG Pipeline 与拒答设计

- **文档版本**：v1.0
- **生成日期**：2026-08-29
- **对应阶段**：RoadMap Phase 5：自定义 RAG Pipeline 与拒答
- **实现状态**：已完成
- **阶段门禁**：需求、接口、测试、实现、编码、测试执行和 Review 均已完成

## 1. 背景与目标

Phase5 消费 Phase4 已激活的 PostgreSQL Chunk 和 Chroma 向量索引，提供项目作用域的检索增强问答能力。核心链路为：

`QueryProcessor -> Query Embedding -> Retriever -> EvidencePolicy -> ContextBuilder -> LLM -> CitationBuilder -> Chat Persistence`

本阶段目标：

1. 实现项目作用域 Dense Top-K 检索。
2. 只允许 PostgreSQL 中有效、已 indexed 且版本匹配的 Chunk 进入 Context。
3. 实现保守证据策略和结构化 `insufficient_evidence` 拒答。
4. 通过服务端 source token 验证模型引用。
5. 支持用户主动选择的通用知识模式，并禁止其生成知识库 Citation。
6. 持久化聊天消息、Citation、模型、Prompt、token 用量和估算成本。
7. 保持 Phase0-4 行为和项目隔离不回归。

## 2. 范围与边界

### 2.1 本阶段包含

- Query 规范化和参数校验。
- 查询 Embedding。
- Chroma 项目和 index version 过滤。
- PostgreSQL Chunk/Document 回查。
- EvidencePolicy。
- Token budget 受限的 ContextBuilder。
- OpenAI-compatible LLM Provider。
- Citation source token 验证和来源重建。
- ChatSession、User ChatMessage、Assistant ChatMessage 持久化。
- 项目作用域 Query API。
- 请求 ID、检索数量、阶段耗时和 token/cost telemetry。

### 2.2 明确不包含

- Hybrid/BM25 检索。
- Reranker、Cross-Encoder、LLM Query Rewrite、HyDE 和多查询。
- Parent-child index、知识图谱、Agent 和自主记忆。
- 完整聊天 UI、PDF 页跳转和 Note 工作流。
- Redis、Celery、外部队列、多 Worker 和多租户认证。

## 3. 需求分析结论

PostgreSQL 是 Chunk、Document 和聊天记录的事实来源；Chroma 是可重建的派生向量存储。所有向量检索必须同时带 `project_id` 和活动 `index_version`。Chroma 返回的 distance 只作为排序信号，不能直接视为概率；实现中转换为相似度形式后再交给 EvidencePolicy。

知识库模式必须经过完整检索、回查、证据判断和 Context 构建。证据不足时直接返回结构化拒答，不调用资料型 LLM。通用知识模式由用户显式选择，跳过 Embedding/Chroma/Retriever，不生成知识库 Citation。

## 4. 接口设计

### 4.1 HTTP 接口

`POST /api/v1/projects/{project_id}/query`

请求字段：

- `question`：1-10000 字符。
- `answer_mode`：`knowledge_base` 或 `general_knowledge`。
- `session_id`：可选，必须属于当前项目。
- `top_k`：可选，1-100。
- `context_token_budget`：可选，128-32000。

响应字段：

- `message_id`
- `session_id`
- `content`
- `answer_mode`
- `retrieval_status`
- `citations`
- `telemetry`
- `refusal_reason`

证据不足使用 HTTP 200 和 `retrieval_status=insufficient`；参数错误为 422；会话不存在为 404；Provider 暂时不可用为 503。

### 4.2 领域接口

- `Retriever.retrieve(project_id, question, top_k)` 返回已回查的 `RetrievedChunk`。
- `EvidencePolicy.evaluate(evidence)` 返回充分性、筛选后证据和拒答原因。
- `ContextBuilder.build(evidence, budget)` 返回 Context、source map 和实际 token 数。
- `LLMProvider.generate(question, context, source_tokens, prompt_version)` 返回答案、source token 和 usage。
- `CitationBuilder.build(response, source_map)` 返回验证后的 Citation。
- `RagService.process(request)` 编排完整流程并返回 `QueryResult`。

### 4.3 Citation 契约

Citation 字段包括：

- `source_token`
- `document_id`
- `chunk_id`
- `document_filename`
- `page_number`
- `char_start`
- `char_end`

模型不能决定路径、项目 ID、页码或字符范围；这些字段全部从已验证的 PostgreSQL 记录重建。

## 5. 实现方案

新增模块目录：`apps/api/app/rag/`。

- `models.py`：Query、RetrievedChunk、Context、Citation、LLMResponse、Telemetry、Result。
- `errors.py`：RAG 错误码和可重试标记。
- `retriever.py`：查询向量、Chroma 查询、结果解析和 PostgreSQL 回查。
- `evidence.py`：最少 Chunk、相似度阈值和页面配额策略。
- `context.py`：token budget、重复去除、页面限制和 source token。
- `llm.py`：OpenAI-compatible Chat Completions Provider。
- `citation.py`：source token 验证和 Citation 构造。
- `service.py`：知识库/通用知识两种模式和聊天持久化。
- `schemas.py`、`router.py`、`dependencies.py`：HTTP DTO、路由和服务装配。

外部网络调用发生在数据库事务之外；User 和 Assistant 消息在最终验证完成后使用同一短事务写入。持久化失败会回滚，不留下半条 assistant message。

## 6. 配置

新增配置：

- `llm_base_url`
- `llm_api_key`
- `llm_model`
- `llm_timeout_seconds`
- `llm_prompt_version`
- `llm_prompt_price_per_1k`
- `llm_completion_price_per_1k`
- `rag_top_k`
- `rag_context_token_budget`
- `rag_min_evidence_chunks`
- `rag_min_score`
- `rag_max_chunks_per_page`

沿用 Pydantic Settings 的 URL、非空、范围和 token budget 校验。默认模型和价格可通过环境变量覆盖，API Key 不写入日志。

## 7. 检索与可信度规则

1. 查询 Embedding 模型必须与活动 Chunk 模型一致。
2. 查询向量维度必须与 Chroma collection 维度一致。
3. Chroma 查询强制使用 `project_id + index_version`。
4. PostgreSQL 回查过滤跨项目、已删除 Document、旧版本、非 indexed Chunk、缺失 Chunk 和 checksum 不一致记录。
5. 重复 Chunk 只保留一次。
6. Context 受 token budget 和每页最大 Chunk 数限制。
7. `S1`、`S2` 等 source token 由服务端生成，模型只能引用 Context 中存在的 token。
8. 未知、伪造或通用知识模式下的 Citation 会被拒绝。

## 8. 错误语义

实现了以下稳定错误码：

- `INVALID_QUERY`
- `PROJECT_NOT_FOUND`
- `SESSION_NOT_FOUND`
- `INDEX_NOT_READY`
- `EMBEDDING_PROVIDER_UNAVAILABLE`
- `VECTOR_STORE_UNAVAILABLE`
- `RETRIEVAL_RESPONSE_INVALID`
- `LLM_PROVIDER_UNAVAILABLE`
- `LLM_RESPONSE_INVALID`
- `CITATION_INVALID`
- `CHAT_PERSISTENCE_FAILED`

Embedding、Chroma 和 LLM 暂时不可用错误保留 retryable 属性；`insufficient_evidence` 是业务结果，不与系统故障混淆。

## 9. 测试设计与执行

新增 `tests/phase5/`，当前包含核心证据策略、Context source token 和 Citation 非法引用测试。测试使用 Fake Provider，不依赖外网。

已执行：

- Phase5 测试：`3 passed`
- Phase5 + Phase4：`15 passed, 4 skipped`
- 全量本地回归：`93 passed, 42 skipped`
- Ruff：通过
- Ruff format check：通过
- Mypy：`59 source files` 无问题
- Python compileall：通过
- `git diff --check`：通过

全量测试中的跳过项是需要 PostgreSQL/Chroma/OCR/Docker 环境的既有集成测试，不代表失败。Starlette 关于未来 `httpx2` 的弃用提示来自第三方依赖。

## 10. Review 结果

Review 覆盖 RoadMap 验收项、项目隔离、版本一致性、回查过滤、证据阈值、Citation 可信度、事务边界和 Phase1-4 回归。

已修复：

1. Chroma distance 方向与 EvidencePolicy 阈值方向不一致，改为相似度排序信号。
2. LLM Provider 未解析答案文本中的 `S<number>` source token，已补充提取逻辑。
3. `estimated_cost` 始终为空，已增加 prompt/completion 价格配置和计算。
4. Embedding/Vector Store 错误原本可能被统一归类，已保持 Provider/向量存储错误分类。
5. 新增模块的 Ruff 导入排序、格式和 Mypy 类型问题已全部修复。

最终 Review 未发现剩余高或中优先级问题。

## 11. 已知限制

1. 尚未使用真实付费 LLM 厂商密钥完成集成测试，目前验证 OpenAI-compatible 契约和 Stub。
2. 尚未建立 30-50 条真实资料评测集及 Recall@K、Citation Hit Rate、拒答 Precision/Recall 基线。
3. 当前数据库没有独立 Project 表，未知项目和无文档项目无法完全区分，但所有向量查询仍强制项目过滤。
4. `estimated_cost` 当前只计算 LLM prompt/completion 成本，未计算 Embedding 成本。
5. 当前仍是单 Worker、无租约和无分布式事务。

## 12. 验收结论

Phase5 已实现项目作用域检索、PostgreSQL 来源验证、保守证据策略、有界 Context、可替换 LLM、Citation 验证、通用知识模式和聊天遥测持久化。Phase1-4 回归保持通过，代码质量门禁通过。

## 13. Phase6 入口条件

Phase6 可以在本阶段接口之上实现聊天体验，但必须遵循：

1. 前端只能展示 API 返回的 Citation，不自行推断页码或文件路径。
2. 点击 Citation 必须调用已有项目作用域安全文件流接口。
3. 历史消息和 Note 应保留 Citation 快照，不静默改写旧答案。
4. 通用知识和拒答消息必须保持无知识库 Citation。
5. 会话历史必须按项目和 session 归属校验。
6. UI 完整验收前应补齐真实问题集和预期页码评测基线。
