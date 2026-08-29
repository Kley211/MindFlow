# MindFlow Phase4 Chunk、Embedding 与 Chroma 索引设计

- **文档版本**：v1.0
- **生成日期**：2026-08-29
- **对应阶段**：RoadMap Phase 4：Chunk、Embedding 与 Chroma 索引
- **实现状态**：已完成
- **阶段门禁**：需求、接口、测试、实现、编码、测试执行和 Review 均已完成

## 1. 背景与目标

Phase4 消费 Phase3 发布的 `phase3-extraction-v1` 提取产物，将页面级或逻辑单元文本转换为可追溯的 Chunk，并通过外部 Embedding Provider 生成向量，最终将事实状态保存到 PostgreSQL，将可重建向量副本保存到 Chroma。

处理链如下：

`Phase3 提取产物 -> 页面内递归 Chunk -> 批量 Embedding -> Chroma upsert -> PostgreSQL 激活索引`

本阶段目标：

1. 只消费 Document 当前 `extraction_file_key` 指向的已发布产物。
2. 在切分前验证提取版本、Document ID、源 checksum、页码、顺序和字符范围。
3. 以页面边界为硬边界递归切分文本。
4. 默认目标范围为 400-700 tokens，初始 overlap 为 12%。
5. 为 Chunk 和向量生成确定性 ID。
6. 通过可替换的 Provider 契约批量生成 Embedding。
7. 将 Chunk 文本、来源、模型、版本和状态写入 PostgreSQL。
8. 将向量、Chunk 文本和最小 metadata 写入 Chroma。
9. 只有 Chroma 全量写入并校验成功后，才标记 Chunk indexed 并完成 Job。
10. 重建失败时保留已有活动索引，成功后切换并清理旧版本。
11. 强制项目作用域向量过滤，避免跨项目结果混入。
12. 验证 PostgreSQL、Chroma、HTTP Embedding、Worker 和真实 OCR 的完整链路。

## 2. RoadMap 对照

| RoadMap 要求 | Phase4 实现 |
|---|---|
| 页面边界优先递归 Chunk | 每个 Phase3 SourceUnit 独立切分，不跨页面 |
| 目标 400-700 tokens | 默认 min/target/max 为 400/550/700 |
| 10%-15% overlap | 默认 12%，允许配置 0-50% |
| 长段落回退 | 段落、换行、句末、空白、字符范围逐级回退 |
| 批量 Embedding | Provider 按配置批大小调用，默认 32 |
| PostgreSQL 保存 Chunk 和状态 | 候选 Chunk 先写 pending，成功后统一 indexed |
| Chroma 保存向量和 metadata | 使用 Chroma 0.5.23 REST API 批量 upsert |
| 确定性 Chunk/vector ID | 固定 UUID namespace + 版本化输入派生 |
| 记录模型和索引版本 | Chunk、Document、Chroma metadata 均记录 |
| 失败清理或覆盖部分向量 | 非活动候选清理已知向量；相同 ID 重试幂等覆盖 |
| 项目隔离 | `query_project` 强制组合 project_id 和 index_version |
| 模型/切分版本可重建 | 版本变化生成不同 Chunk 或 vector ID，成功后切换 |
| PostgreSQL/Chroma 恢复 | PostgreSQL 为事实源，Chroma 可重新 upsert 和重建 |

## 3. 范围

### 3.1 Phase4 包含

- Phase3 提取产物加载与身份验证。
- 页面内递归 Chunk。
- Token 计数与版本化 encoding。
- overlap 和长文本回退。
- 确定性 Chunk ID 与 vector ID。
- OpenAI-compatible HTTP Embedding Provider。
- Embedding 批处理、顺序恢复和维度校验。
- PostgreSQL Chunk 候选、状态和活动索引版本。
- Chroma collection、upsert、contains、query 和 delete。
- 项目和索引版本 metadata 过滤。
- Job chunking、embedding 和 indexing 阶段。
- 初次索引、失败重试、重建切换和旧版本清理。
- PostgreSQL、Chroma 和外部 Provider 一致性策略。
- 本地确定性 HTTP Embedding 测试服务。
- Chroma 重启持久化 smoke test。
- Phase0-3 回归和真实 Umi-OCR 完整链测试。

### 3.2 Phase4 不包含

- Phase5 QueryProcessor。
- EvidencePolicy、ContextBuilder 或 CitationBuilder。
- LLM 请求、回答生成和拒答。
- 面向用户的搜索或问答 API。
- ChatSession、ChatMessage 或 Note 业务实现。
- 用户认证、授权和多租户身份系统。
- Redis、Celery 或外部消息队列。
- 多 Worker lease、续租和可见性超时。
- 自动选择云端 Embedding 厂商。
- 付费云 Embedding 密钥或大型本地模型容器。

## 4. 核心设计决策

| 决策 | 结论 |
|---|---|
| PostgreSQL 与 Chroma 关系 | PostgreSQL 是事实源，Chroma 是可重建副本 |
| 页面边界 | Chunk 不跨 Phase3 页级 SourceUnit |
| Token 计算 | 使用明确配置的 tiktoken encoding |
| 默认 encoding | `cl100k_base` |
| 默认 Chunk 参数 | 400/550/700 tokens，12% overlap |
| Embedding 接口 | OpenAI-compatible HTTP `/embeddings` |
| Provider SDK | 不绑定特定厂商 SDK |
| Chroma 客户端 | 使用 `httpx` 对接 Chroma 0.5.23 OpenAPI |
| 不使用 Chroma Python SDK 原因 | Windows/Python 3.12 会要求本地 C++ 构建 `chroma-hnswlib` |
| Chroma collection | 默认单 collection：`mindflow_chunks` |
| Chroma embedding function | 禁用概念上的内置生成，向量由 MindFlow 显式提供 |
| ID | 固定 UUID namespace 派生，重复运行稳定 |
| Candidate 发布 | 先 PostgreSQL pending，再 Embedding/Chroma，最后数据库激活 |
| 重建失败 | 有旧索引时保留旧 Document 活动版本和 completed 状态 |
| partial 提取 | 不进入索引 |
| Job 完成条件 | 提取完整且全部向量写入、校验和数据库激活成功 |

## 5. 模块结构

Phase4 新增 `apps/api/app/indexing/`：

| 文件 | 职责 |
|---|---|
| `models.py` | SourceUnit、ChunkDraft、EmbeddingBatch、VectorRecord、IndexingResult |
| `tokenization.py` | TokenCounter 契约和 TiktokenTokenCounter |
| `chunking.py` | 页面内递归 Chunk、overlap 和确定性 ID |
| `embedding.py` | EmbeddingProvider 契约和 HTTP Provider |
| `vector_store.py` | VectorStore 契约和 Chroma REST Adapter |
| `service.py` | DocumentIndexingService 总编排 |
| `errors.py` | Phase4 稳定错误码和 retryable 分类 |

其他主要修改：

- `apps/api/app/config.py`：Phase4 配置和交叉校验。
- `apps/api/app/db/models.py`：Document/Chunk 索引字段和约束。
- `apps/api/app/db/repositories.py`：候选同步、批量状态和版本删除。
- `apps/api/app/documents/job_service.py`：提取完成后继续执行索引。
- `apps/worker/app/runtime.py`：组装 TokenCounter、Provider、VectorStore 和 Indexer。
- `migrations/versions/0005_phase4_indexing.py`：Phase4 数据库迁移。
- `deploy/compose.test.yml`：Chroma 和测试 Embedding 服务。

## 6. 领域接口

### 6.1 TokenCounter

输入文本，输出非负 token 数。生产实现使用配置的 tiktoken encoding，测试可注入确定性计数器，从而构造精确边界。

Token encoding 是索引兼容性的一部分。修改 encoding 时必须同步升级 `chunking_version` 或 `index_version`。

### 6.2 DocumentChunker

输入：

- Document ID
- source checksum
- extraction version
- 有序 SourceUnit
- ChunkingConfig

输出有序 ChunkDraft，包含：

- 确定性 Chunk ID
- 确定性 vector ID
- page number
- chunk index
- 原始文本
- char start/end
- token count

### 6.3 EmbeddingProvider

输入有序文本列表，输出：

- 与输入等长的有序向量列表
- 实际模型名称
- 向量维度

Provider 必须校验响应数量、索引顺序、有限数值和维度一致性。

### 6.4 VectorStore

Phase4 定义以下操作：

- `ensure_collection`
- `upsert`
- `contains`
- `delete_by_ids`
- `delete_document_version`
- `query_project`

业务层不感知 Chroma collection ID、tenant、database 或具体 REST 路径。

### 6.5 DocumentIndexingService

索引服务负责：

1. 读取 Document 当前提取产物。
2. 验证并转换 SourceUnit。
3. 生成候选 Chunk。
4. 保存 PostgreSQL 候选记录。
5. 批量生成向量。
6. 批量写入并校验 Chroma。
7. 激活 Document 索引版本。
8. 完成 Job。
9. 清理旧版本。

## 7. Phase3 提取产物契约

Phase4 只接受：

- header version 为 `phase3-extraction-v1`
- header document_id 等于当前 Document ID
- header source_checksum 等于 Document checksum
- units 是有序列表
- unit_index 从 0 连续递增
- char range 与文本长度一致
- PDF 页码为正数并严格有序
- PDF extraction method 为 native 或 ocr
- 文本 SourceUnit 的 page number 为空且 method 为 text
- summary 与 units、failed pages 和字符数一致

身份、来源或范围不合法时使用 `EXTRACTION_ARTIFACT_INVALID` 永久失败，不调用 Embedding 或 Chroma。

## 8. Chunk 算法

### 8.1 页面硬边界

每个 SourceUnit 独立切分。PDF SourceUnit 对应单页，因此 Chunk 不跨页；Markdown/TXT 使用 page number 为空的逻辑单元。

### 8.2 默认 Token 参数

| 参数 | 默认值 |
|---|---:|
| 最小 token | 400 |
| 目标 token | 550 |
| 最大 token | 700 |
| overlap | 0.12 |

最小值是优选边界，不是伪造填充要求。短页面、尾部内容和不可继续组合的内容可以小于最小值，但不得为空。

### 8.3 边界优先级

切分按以下优先级寻找目标长度附近的边界：

1. 空行或段落边界。
2. 换行。
3. 中英文句末标点。
4. 空白。
5. 字符范围二分回退。

字符范围回退保证超长无分隔文本仍可被切分，且不会无限递归。

### 8.4 原始字符范围

Chunk 文本不执行会改变偏移的清洗。对每个 Chunk：

`chunk.text == source_unit.text[local_start:local_end]`

全局 `char_start` 和 `char_end` 由 SourceUnit 起点加局部范围得到，使用右开区间语义。

### 8.5 Overlap

下一 Chunk 起点根据上一 Chunk token 数和 overlap ratio 反向查找。

- 默认 12%。
- ratio 为 0 时严格不重叠。
- 正 ratio 对小 Chunk 至少尝试保留 1 token。
- 起点必须推进，避免重复 Chunk 或无限循环。

## 9. 确定性标识

Phase4 使用两个固定 UUID namespace。

### 9.1 Chunk ID 输入

- Document ID
- source checksum
- extraction version
- chunking version
- page number
- char start/end
- chunk index

### 9.2 Vector ID 输入

- Chunk ID
- embedding model
- index version

相同输入、模型和版本重复执行时 ID 不变。切分版本、模型或索引版本变化时生成不同空间，重复 upsert 不产生重复记录。

## 10. PostgreSQL 数据模型

### 10.1 Document 新字段

| 字段 | 用途 |
|---|---|
| `index_version` | 当前活动索引版本 |
| `chunking_version` | 当前活动切分版本 |
| `embedding_model` | 当前活动 Embedding 模型 |
| `indexed_at` | 当前版本激活时间 |

四个字段必须同时为空或同时有值。

### 10.2 Chunk 新增或启用字段

| 字段 | 用途 |
|---|---|
| `page_number` | PDF 页码；文本逻辑单元为空 |
| `chunk_index` | Document 和版本内有序索引 |
| `text` | 可回溯原始文本 |
| `char_start/end` | Phase3 产物原始字符范围 |
| `token_count` | 当前 TokenCounter 结果 |
| `chunking_version` | 切分兼容版本 |
| `source_checksum` | 来源文件 checksum |
| `embedding_status` | pending/indexed/failed |
| `vector_id` | Chroma ID |
| `embedding_model` | 向量模型 |
| `index_version` | 索引兼容版本 |

### 10.3 约束

- token count 必须大于等于 1。
- checksum 必须是 64 位小写 SHA-256。
- indexed Chunk 必须有 vector ID 和 embedding model。
- `(document_id, index_version, chunk_index)` 唯一。
- vector ID 全局唯一。
- 页面、Chunk index 和字符范围必须合法。

### 10.4 旧 Phase3 状态迁移

迁移前 `completed` 只表示提取完成。Phase4 将 completed 定义为提取和索引全部完成，因此迁移将旧的 extraction-only completed Document 调整为 uploaded，允许后续上传复用或 rebuild 重新入队。

## 11. Job 状态机

新增 Processing 阶段：

- `chunking`
- `embedding`
- `indexing`

完整流程：

`queued -> extracting/ocr -> finalizing -> chunking -> embedding -> indexing -> completed`

约束：

- Pending 只能对应 queued。
- Processing 可对应提取、OCR、finalizing 和三个索引阶段。
- Completed 只能对应 completed。
- Failed 只能对应 failed。

Job 的进度计数表示当前阶段工作单元。进入索引阶段后，工作单元为 Chunk。

## 12. Embedding Provider

### 12.1 HTTP 协议

默认 base URL：`http://host.docker.internal:11434/v1`

Provider 向相对路径 `embeddings` 发送：

- model
- 批量 input
- 可选 Bearer API key

该配置可连接 Ollama 的 OpenAI-compatible endpoint，也可连接兼容的云端服务，但 Phase4 不在 Compose 中强制部署本地模型。

### 12.2 响应校验

- model 必须与请求配置一致，或在响应省略时使用请求模型。
- data 数量必须与 input 数量一致。
- index 必须完整且无重复。
- 向量不能为空。
- 向量元素必须可转换为有限浮点数。
- 同批和跨批维度必须一致。
- 可选 `EMBEDDING_DIMENSION` 必须匹配。

### 12.3 错误分类

可重试：

- 网络错误
- 请求超时
- HTTP 429
- HTTP 5xx
- Chroma 暂时不可用

不可重试：

- 鉴权或固定请求错误
- 非法响应结构
- 数量或索引不一致
- 非有限向量
- 固定维度不匹配
- 非法提取产物

### 12.4 隐私

API key、原始 Chunk 文本和向量不写入普通运行日志。错误向用户和 Job 只暴露稳定 safe message。

## 13. Chroma Adapter

### 13.1 REST 选择

初始实现方案计划使用与 Server 同版本的 Chroma Python SDK。测试阶段发现 Chroma 0.5.23 在 Windows/Python 3.12 安装 `chroma-hnswlib` 时需要 Microsoft C++ Build Tools。

为保持本地开发和 CI 可复现，最终使用 `httpx` 调用 Chroma 0.5.23 官方 OpenAPI：

- tenant：`default_tenant`
- database：`default_database`
- collection create/get-or-create
- upsert
- get/contains
- delete
- query

### 13.2 Collection

默认 collection：`mindflow_chunks`

创建时写入 `embedding_dimension` metadata。已有 collection 的维度与 Provider 不一致时拒绝写入，避免混用向量空间。

### 13.3 Vector metadata

每条向量至少包含：

- `project_id`
- `document_id`
- `chunk_id`
- `chunk_index`
- `page_number`，无页码时省略
- `index_version`
- `chunking_version`
- `embedding_model`
- `source_checksum`

### 13.4 项目隔离

`query_project` 不接受调用方提供任意裸 where，而是在 Adapter 内部强制构造：

- project_id 等于目标项目
- index_version 等于目标索引版本

真实 Chroma 测试使用相同向量创建两个项目，确认项目 A 查询不会返回项目 B。

## 14. 索引写入与激活

处理顺序：

1. 加载并验证当前提取产物。
2. 生成全部 ChunkDraft。
3. 将候选 Chunk 幂等同步到 PostgreSQL。
4. 初始候选状态为 pending。
5. 按批调用 Embedding Provider。
6. 校验模型、数量和维度。
7. 确认 Chroma collection 和维度。
8. 按批 upsert 向量和 metadata。
9. 使用 contains 校验所有预期 vector ID。
10. PostgreSQL 事务内将 Chunk 标记 indexed。
11. 设置 Document 当前索引版本和 indexed_at。
12. 将 Document 和 Job 设置为 completed。
13. 激活后清理旧 Chroma 和 PostgreSQL 版本。

只有第 9 步成功后才能执行第 10-12 步。

## 15. PostgreSQL 与 Chroma 一致性

PostgreSQL 和 Chroma 不支持分布式事务，因此采用可重建一致性：

### 15.1 Chroma 成功、PostgreSQL 激活前失败

- PostgreSQL 候选仍为 pending 或 failed。
- Document 不切换活动版本。
- 非活动候选的已知 vector ID 尝试删除。
- 删除失败时，确定性 ID 允许下次 upsert 覆盖。

### 15.2 PostgreSQL 激活提交结果未知

- 不立即删除候选向量，避免数据库实际已提交却破坏索引。
- Worker 重试或后续 rebuild 使用相同确定性 ID 进行协调。

### 15.3 PostgreSQL indexed、Chroma 后续数据丢失

- PostgreSQL 保留 Chunk 文本、来源、模型和 vector ID。
- rebuild 可重新生成并 upsert Chroma。
- Chroma 被视为缓存式派生数据，不是事实源。

### 15.4 旧版本清理失败

- 新版本已经可用，不回滚活动版本。
- 记录 `INDEX_CLEANUP_FAILED` 日志信息。
- 查询按 index version 过滤，旧向量不会混入新版本。

## 16. 初次索引与重建

### 16.1 初次索引

- claim Job 时 Document 进入 processing。
- 完整提取后继续 Chunk 和索引。
- 索引成功后 Document completed。
- 索引最终失败且没有旧索引时 Document failed。

### 16.2 已有索引重建

- claim 时保留当前 completed 状态。
- 新提取产物发布后构建候选索引。
- 新索引失败时旧活动版本继续存在。
- 新索引成功后切换 Document 指针。
- 切换后清理旧版本。

### 16.3 相同版本重复运行

- Chunk ID 和 vector ID 稳定。
- PostgreSQL 候选同步为幂等更新。
- Chroma 使用 upsert，不增加重复记录。
- 当前有效 indexed 状态不会因一次同版本重建失败被无条件破坏。

### 16.4 partial 提取

若 Phase3 存在失败页：

- 发布真实成功提取内容。
- Job Failed。
- 初次处理 Document partial。
- 不调用 Embedding 或 Chroma。
- 已有活动索引的失败重建保留旧索引状态。

## 17. API 兼容

Phase4 不新增外部索引端点，继续使用：

- `POST /api/v1/projects/{project_id}/documents`
- `POST /api/v1/projects/{project_id}/documents/{document_id}/rebuild`
- `GET /api/v1/projects/{project_id}/documents`
- `GET /api/v1/projects/{project_id}/documents/{document_id}`

DocumentResponse 增加只读字段：

- index_version
- chunking_version
- embedding_model
- indexed_at

JobResponse 的 current_stage 增加 chunking、embedding 和 indexing。已有字段和路径保持兼容。

## 18. 错误码

| 错误码 | retryable | 含义 |
|---|---:|---|
| `EXTRACTION_ARTIFACT_INVALID` | 否 | 提取产物身份、格式或来源非法 |
| `CHUNKING_FAILED` | 否 | 无可索引文本或切分失败 |
| `EMBEDDING_PROVIDER_UNAVAILABLE` | 是 | Provider 超时、限流或服务错误 |
| `EMBEDDING_RESPONSE_INVALID` | 否 | 响应结构、模型、数量或数值非法 |
| `EMBEDDING_DIMENSION_MISMATCH` | 否 | 向量或 collection 维度不兼容 |
| `VECTOR_STORE_UNAVAILABLE` | 是 | Chroma 暂时不可访问 |
| `VECTOR_WRITE_FAILED` | 是 | 向量未完整写入或校验失败 |
| `INDEX_ACTIVATION_FAILED` | 视场景 | 数据库激活失败或 Job 不再活动 |
| `INDEX_CLEANUP_FAILED` | 是 | 部分或旧版本向量清理失败 |

## 19. 配置

| 环境变量 | 默认值 | 用途 |
|---|---:|---|
| `CHROMA_URL` | `http://chroma:8000` | Chroma Server |
| `CHROMA_COLLECTION` | `mindflow_chunks` | 向量 collection |
| `EMBEDDING_BASE_URL` | `http://host.docker.internal:11434/v1` | OpenAI-compatible Provider |
| `EMBEDDING_API_KEY` | 空 | 可选 Bearer key |
| `EMBEDDING_MODEL` | `nomic-embed-text` | 模型标识 |
| `EMBEDDING_TIMEOUT_SECONDS` | `30` | HTTP 超时 |
| `EMBEDDING_BATCH_SIZE` | `32` | 单批文本数量 |
| `EMBEDDING_DIMENSION` | 空 | 可选预期维度 |
| `TOKEN_ENCODING` | `cl100k_base` | tiktoken encoding |
| `CHUNK_MIN_TOKENS` | `400` | 优选最小长度 |
| `CHUNK_TARGET_TOKENS` | `550` | 目标长度 |
| `CHUNK_MAX_TOKENS` | `700` | 最大长度 |
| `CHUNK_OVERLAP_RATIO` | `0.12` | overlap 比例 |
| `CHUNKING_VERSION` | `phase4-chunking-v1` | 切分版本 |
| `INDEX_VERSION` | `phase4-index-v1` | 索引版本 |

启动校验：

- Provider、Chroma 和 OCR URL 必须为绝对 HTTP(S) URL。
- PostgreSQL URL 必须使用 PostgreSQL scheme。
- min <= target <= max。
- overlap 范围为 0-0.5。
- batch size、timeout 和可选维度必须为正数。
- collection、模型、encoding 和版本字符串不能为空。

## 20. 测试设计与覆盖

### 20.1 Chunk 测试

- 页面边界和页码保留。
- 原始字符切片一致性。
- 长无分隔文本回退。
- 最大 token 限制。
- overlap 起点推进。
- ratio 为 0 时不重叠。
- 确定性 ID。
- 版本变化生成不同 ID。
- 纯空白产物拒绝索引。

### 20.2 Embedding 测试

- Authorization header。
- 乱序 index 恢复。
- 数量错误。
- 模型不一致。
- 非有限数值。
- 429 和 5xx retryable。
- 维度不一致。
- 服务批处理。

### 20.3 Chroma 真实测试

- collection 创建和维度 metadata。
- 批量 upsert。
- 重复 upsert 不产生重复 ID。
- contains。
- project_id + index_version 过滤。
- Document/version 删除。
- Chroma 重启后持久化。

### 20.4 PostgreSQL 和服务测试

- Alembic downgrade/upgrade/check。
- 新字段和约束。
- 候选 pending/failed/indexed。
- Chroma 失败不激活 Document。
- Chroma 成功后原子完成 Job。
- Worker 提取后继续索引。
- retry 上限和永久错误。
- 中断恢复。
- 重建活动 Job 复用。

### 20.5 真实链路

- 本地确定性 HTTP Embedding 服务返回 8 维向量。
- PostgreSQL 和 Chroma 使用真实容器。
- smoke 执行完整索引并重启 Chroma 后验证。
- Umi-OCR 扫描 PDF 继续完成 Embedding 和 Chroma 索引。

## 21. 测试入口

本地完整门禁：

```powershell
.\scripts\ci.ps1
```

Phase4 PostgreSQL、Chroma、HTTP Embedding 和持久化：

```powershell
.\scripts\phase4-test.ps1
```

Phase3 PostgreSQL、真实 Umi-OCR 和 Phase4 索引回归：

```powershell
.\scripts\phase3-test.ps1
```

## 22. 实际测试结果

### 22.1 Windows 本地

- Python：`90 passed, 42 skipped`
- Ruff：通过
- Ruff format check：通过
- Mypy：47 个 source files 无问题
- 前端测试：通过，无测试文件时正常退出
- ESLint：通过
- TypeScript/Vite build：通过
- Compose 配置：通过

### 22.2 Linux/PostgreSQL/Chroma

- Phase1-4：`117 passed`
- Alembic upgrade、重复 upgrade、downgrade/reupgrade 和 schema check：通过
- 项目隔离：通过
- HTTP Embedding：通过
- Chroma 重启持久化：通过
- PostgreSQL 与 Chroma smoke verify：通过

### 22.3 Phase3 回归

- Phase1-3 PostgreSQL：`101 passed`
- 真实 Umi-OCR：通过
- 识别结果：`MindFlow OCR 408`
- OCR 后继续 Chunk、Embedding、Chroma 和 Job Completed：通过

### 22.4 已知警告

Starlette TestClient 提示未来迁移到 `httpx2`。该警告来自第三方依赖，不影响当前行为或门禁。

## 23. 测试阶段修正

测试执行期间发现并修复：

1. Chroma Python SDK 在 Windows/Python 3.12 需要本地 C++ Build Tools；改为 Chroma 官方 REST Adapter。
2. Alembic 删除 check constraint 时命名约定重复增加 `ck_` 前缀；改用 `op.f` 固定数据库名称。
3. Phase3 真实 OCR smoke 在 Phase4 后必须继续依赖 Chroma 和 Embedding；测试环境补齐两个服务。
4. HTTP 测试夹具不能直接序列化 NaN；改用 JSON 合法字符串验证非有限值拒绝。
5. Mypy 将两个同名 batch 循环变量错误关联；使用不同语义变量名。

## 24. Review 结果

Review 维度：

- RoadMap 验收项。
- Phase3 产物边界。
- 页面和字符范围追溯。
- Token 和 overlap 行为。
- 确定性 ID。
- Provider 合约和错误分类。
- PostgreSQL/Chroma 写入顺序。
- Job 完成条件。
- 重建旧索引保护。
- 项目 metadata 过滤。
- 迁移兼容和约束。
- Worker 生产构造。
- Windows 和 Linux 可复现性。
- Phase0-3 回归。

Review 中发现并修复：

1. `DocumentJobService` 原有可选 indexer 兼容路径可能让误配置生产环境绕过 Phase4；改为强制注入。
2. overlap ratio 为 0 时原算法仍强制 1 token overlap；调整为严格无重叠并新增测试。

Review 修正后重新执行：

- 本地 `90 passed, 42 skipped`
- Linux/PostgreSQL/Chroma `117 passed`
- Ruff、format、Mypy 通过
- Chroma 重启持久化通过

最终未发现剩余高、中优先级问题。

## 25. 风险与限制

### 25.1 Embedding Provider 未绑定厂商

Phase4 验证了 OpenAI-compatible HTTP 合约和真实网络调用，但未使用付费云密钥验证具体厂商。不同 Provider 可能在模型字段、限流头或错误 body 上存在差异，接入时应增加厂商合约测试。

### 25.2 Token encoding 与模型匹配

默认 `cl100k_base` 不一定是所有模型的原生 tokenizer。更换模型时必须确认 encoding，并升级切分或索引版本，避免长度估算和旧索引混用。

### 25.3 单 Collection 维度

Chroma collection 具有固定向量维度。切换到不同维度模型时应使用新的 collection 配置或迁移流程；Phase4 会拒绝向现有不同维度 collection 写入。

### 25.4 无分布式事务

PostgreSQL 和 Chroma 之间采用可重建一致性，无法提供单事务原子性。确定性 ID、候选状态、contains 校验和版本过滤降低风险，但运维仍应保留重建入口。

### 25.5 单 Worker

当前 Worker 仍为单实例。数据库领取具备并发安全性，但没有多 Worker lease、心跳和长任务可见性超时。

### 25.6 项目 ID 不是认证

project_id 是业务过滤条件，不是安全凭证。多用户部署前仍需增加身份、授权和审计。

### 25.7 Chunk 参数需要真实资料调优

400/550/700 和 12% 是 MVP 初始值。Phase5 检索评估应根据真实资料、召回率和上下文成本调整，而不是仅依赖固定经验参数。

## 26. 验收结论

### 26.1 已满足

- 页面边界优先递归 Chunk。
- 默认 400-700 token 范围和 12% overlap。
- 长段落和无分隔文本回退。
- PDF 页码和原始字符范围保留。
- 批量外部 Embedding Provider。
- Provider 数量、顺序、数值和维度校验。
- PostgreSQL 保存 Chunk 文本、状态和版本。
- Chroma 保存向量和最小 metadata。
- metadata 包含 project/document/chunk/index 信息。
- 确定性 Chunk 和 vector ID。
- 只有 Chroma 全量成功后才标记 indexed。
- 项目作用域查询不会混入其他项目。
- 重复 upsert 幂等。
- Document/version 向量删除。
- 重建失败保留旧索引。
- 成功重建切换并清理旧版本。
- PostgreSQL 可驱动 Chroma 重建。
- 模型、切分和索引版本被记录。
- Chroma 重启后数据持久。
- Phase0-3 回归通过。
- 真实 OCR 文档完成索引。

### 26.2 明确未完成

以下属于后续 RoadMap，而非 Phase4 缺陷：

- QueryProcessor。
- 查询向量生成和 Top-K 检索编排。
- indexed Chunk 的 PostgreSQL 回查过滤。
- EvidencePolicy。
- ContextBuilder。
- LLM 回答、拒答和引用。
- PDF 页跳转引用 UI。
- 多 Worker 和外部队列。
- 自动化评测集和检索质量指标。

### 26.3 阶段状态

Phase4 已通过需求、接口、测试、实现、编码、测试执行、Review 和文档门禁。

## 27. Phase5 入口条件

Phase5 应遵循以下边界：

1. 查询 Embedding 必须使用与活动 Chunk 相同的 embedding model 和向量维度。
2. Retriever 必须始终按 project_id 过滤。
3. Retriever 应使用活动 index version，禁止混用不同向量空间。
4. Chroma 返回结果必须回查 PostgreSQL Chunk。
5. 只有 embedding_status 为 indexed 且 Document 当前版本匹配的 Chunk 才能进入 Context。
6. 无效、已删除、failed、pending 或旧版本 Chunk 必须丢弃。
7. 引用必须使用 Document ID、page number、char range 和 Chunk ID。
8. 检索不足必须进入 EvidencePolicy，而不是直接让 LLM 猜测。
9. Phase5 必须继续运行真实项目隔离、空索引和失效 Chunk 测试。
10. 调整模型、Token encoding 或 Chunk 参数时必须显式升级版本并重建。
