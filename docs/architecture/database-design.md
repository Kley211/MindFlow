# MindFlow V1 数据库设计

- **版本**：v1.0
- **范围**：MVP、本地单用户、PostgreSQL + Chroma
- **依据**：[PRD v1](../prd/prd-v1.md) 与 [系统架构设计](system-design.md)
- **说明**：本文只定义实体、关系、字段语义和索引，不包含 SQL。

## 1. 设计思路

数据库服务于“项目 → 文件 → 页面 → Chunk/向量 → RAG 回答 → 引用/笔记”闭环。

PostgreSQL 是业务事实来源，保存项目、文件、页面、构建任务、对话、引用和笔记。Chroma 只保存可重建的向量与检索 metadata，不能作为项目生命周期、引用展示或任务完成状态的唯一依据。

页面是 PDF 引用的最小单位。每个 PDF 页面保存 PDF 物理页码、页面文本和处理状态；Markdown/TXT 使用逻辑单元编号，不能伪装为 PDF 页码。Chunk 是页面文本的派生数据，保存文本、来源关系和向量状态。

一次批量构建使用 `knowledge_builds` 记录汇总进度，使用 `build_items` 记录文件级进度，使用 `build_failures` 记录失败页，避免把失败信息放进不可查询的数组。回答和笔记使用引用快照，原文件删除后历史内容仍可解释，并标记引用是否仍可打开。

V1 不建立 users、JWT 或权限表。未来多用户通过迁移增加 user_id/owner_id，不为 MVP 提前引入租户复杂度。

## 2. 业务实体

| 实体 | 含义 | 依赖 |
|---|---|---|
| Project | 独立知识库范围 | 无 |
| Document | 项目中的原始文件 | Project |
| DocumentPage | 文件页面或逻辑内容单元 | Document |
| KnowledgeBuild | 一次构建批次 | Project |
| BuildItem | 批次中的单文件处理项 | KnowledgeBuild、Document |
| BuildFailure | 文件某页/单元失败记录 | BuildItem、DocumentPage |
| Chunk | 可检索文本片段 | Document、DocumentPage |
| Conversation | 项目内会话 | Project |
| Message | 用户问题或助手回答 | Conversation |
| MessageCitation | 回答引用快照 | Message、DocumentPage |
| Note | 保存的问答卡片 | Project |
| NoteCitation | 笔记引用快照 | Note、DocumentPage |

外部对象：本地文件系统保存原始二进制；Chroma 保存 Chunk 向量和最小来源 metadata。

## 3. ER 图

```mermaid
erDiagram
    PROJECT ||--o{ DOCUMENT : contains
    PROJECT ||--o{ KNOWLEDGE_BUILD : has
    DOCUMENT ||--o{ DOCUMENT_PAGE : contains
    KNOWLEDGE_BUILD ||--o{ BUILD_ITEM : includes
    DOCUMENT ||--o{ BUILD_ITEM : processed_by
    BUILD_ITEM ||--o{ BUILD_FAILURE : records
    DOCUMENT_PAGE ||--o{ CHUNK : split_into
    PROJECT ||--o{ CONVERSATION : owns
    CONVERSATION ||--o{ MESSAGE : contains
    MESSAGE ||--o{ MESSAGE_CITATION : cites
    DOCUMENT ||--o{ MESSAGE_CITATION : source
    PROJECT ||--o{ NOTE : owns
    NOTE ||--o{ NOTE_CITATION : cites
    DOCUMENT ||--o{ NOTE_CITATION : source
```

关系要点：一个项目包含多个文件、构建、会话和笔记；一个文件包含多个页面；页面切分为多个 Chunk；消息和笔记通过引用表关联到文档页面。

## 4. 表结构设计

所有表建议统一使用 UUID 主键、`created_at`；可变实体增加 `updated_at`。以下为逻辑字段，不是 SQL 定义。

### 4.1 projects

字段：`id`、`name`、`description`（可选）、`status`（active/deleting/deleted）、`created_at`、`updated_at`。

约束：单用户最多 5 个有效项目。删除时清理业务记录、本地文件和 Chroma collection，并保留失败可重试状态。

### 4.2 documents

字段：`id`、`project_id`、`original_filename`、`stored_path`、`mime_type`、`file_extension`、`file_size_bytes`、`checksum`、`document_type`（pdf/markdown/txt）、`page_count`、`processing_status`（uploaded/processing/completed/partial/failed/deleted）、`created_at`、`updated_at`。

单文件最大 100MB，项目总大小最大 1GB，项目最多 20 个文件。文件名不强制唯一，修订版作为新 Document；去重使用 checksum，不覆盖旧文件。

### 4.3 document_pages

字段：`id`、`document_id`、`unit_number`、`pdf_page_number`（PDF 必填，文本文件为空）、`source_label`、`text`、`extraction_method`（text_extract/umi_ocr）、`processing_status`（pending/processing/succeeded/failed）、`error_message`、`created_at`、`updated_at`。

同一文档的 `unit_number` 唯一，PDF 的 `pdf_page_number` 唯一。失败页不生成伪造文本或 Chunk。

### 4.4 knowledge_builds

字段：`id`、`project_id`、`status`（pending/running/completed/partial/failed/cancelled）、`total_units`、`processed_units`、`success_units`、`failed_units`、`started_at`、`finished_at`、`last_heartbeat_at`、`created_at`。

任务完成时必须满足 `processed_units = success_units + failed_units`。精确预计完成时间不属于 MVP。

### 4.5 build_items

字段：`id`、`build_id`、`document_id`、`status`、`total_units`、`processed_units`、`success_units`、`failed_units`、`started_at`、`finished_at`、`error_message`。

约束：`build_id + document_id` 唯一，避免同一批次重复处理文件。

### 4.6 build_failures

字段：`id`、`build_item_id`、`document_page_id`（文件级失败时可空）、`unit_number`、`reason`、`retry_count`、`created_at`。

通过文件和单元序号查询失败页码。MVP 可不实现重试，但保留重试计数。

### 4.7 chunks

字段：`id`、`document_id`、`document_page_id`、`chunk_index`、`text`、`char_start`、`char_end`、`embedding_status`（pending/indexed/failed/deleted）、`vector_id`、`created_at`。

约束：`document_page_id + chunk_index` 唯一。字符范围为未来引用原文定位预留。

### 4.8 conversations 与 messages

`conversations` 字段：`id`、`project_id`、`title`、`created_at`、`updated_at`。

`messages` 字段：`id`、`conversation_id`、`role`（user/assistant）、`content`、`answer_mode`（knowledge_base/general_knowledge）、`retrieval_status`（sufficient/insufficient/not_applicable）、`created_at`。

资料不足的拒答可以保存为 assistant message，但不能创建伪造 Citation。

### 4.9 message_citations

字段：`id`、`message_id`、`document_id`、`document_page_id`、`document_filename_snapshot`、`pdf_page_number_snapshot`、`snippet`、`citation_order`、`is_valid`。

引用必须来自实际 RetrievedChunk 对应页面。通用知识回答的引用集合必须为空。

### 4.10 notes 与 note_citations

`notes` 字段：`id`、`project_id`、`question`、`answer`、`answer_mode`、`user_addition`（可选）、`created_at`、`updated_at`。

`note_citations` 保存文件名、页码、片段、顺序等引用快照并关联 `note_id`。保存笔记时复制快照，避免消息变化造成来源漂移。

## 5. Chroma 映射

Chroma record 使用稳定的 Chunk ID 作为向量 ID 或反向映射 ID。metadata 至少包含 `chunk_id`、`project_id`、`document_id`、`document_page_id`、`page_number`、`original_filename`。

检索必须使用 `project_id` metadata filter。应用层收到结果后用 Chunk ID 或页面 ID 回查 PostgreSQL，校验来源并构建 Citation，不能完全信任客户端或 Chroma 返回的文件名。

## 6. 索引设计

主键和唯一约束自带索引；额外索引只服务真实查询。

| 表 | 建议索引 | 用途 |
|---|---|---|
| projects | `status, updated_at` | 项目列表过滤和排序 |
| documents | `project_id, processing_status` | 文件列表和状态汇总 |
| documents | `project_id, created_at` | 按上传时间查看 |
| documents | `checksum`（可选） | 去重和完整性检查 |
| document_pages | `document_id, unit_number`（唯一） | 顺序读取和页码打开 |
| document_pages | `document_id, processing_status` | 查找失败/处理中页面 |
| chunks | `document_page_id, chunk_index`（唯一） | 页面 Chunk 重建/删除 |
| chunks | `document_id, embedding_status` | 文档索引状态 |
| knowledge_builds | `project_id, created_at` | 构建历史 |
| knowledge_builds | `status, last_heartbeat_at` | Worker 领取/恢复任务 |
| build_items | `build_id, status` | 批次进度 |
| build_failures | `build_item_id, unit_number` | 失败页展示和未来重试 |
| conversations | `project_id, updated_at` | 会话列表 |
| messages | `conversation_id, created_at` | 顺序加载消息 |
| message_citations | `message_id, citation_order` | 加载回答引用 |
| notes | `project_id, created_at` | 笔记列表 |
| note_citations | `note_id, citation_order` | 加载笔记引用 |

P1 基础搜索若采用 PostgreSQL 全文索引，应在真实查询确定后单独评估，不提前引入外部搜索组件。

## 7. 一致性与事务

- 上传：先保存文件，再创建 Document、Build 和 BuildItem；失败时清理孤儿文件或标记待清理。
- 构建：页面、计数和 Chunk 索引按小批次提交；Chroma 写入成功后才将 Chunk 标记为 indexed。
- 删除：先标记 deleting，再清理 Chroma、文件系统和 PostgreSQL；外部清理失败必须可重试。
- 引用：回答与引用快照同一事务保存；拒答和通用知识模式不得创建知识库 Citation。
- 任务：状态按 `pending → running → completed/partial/failed` 转换；心跳用于识别 Worker 卡住任务。

## 8. 扩展性分析

### 8.1 多用户与云端

V2 增加 users 后，为 projects、conversations、notes 增加 user_id，把本地唯一用户约束迁移为租户隔离。现有 project_id 检索过滤仍可复用。

### 8.2 文件版本与增量构建

当前每次上传作为独立 Document，避免覆盖历史引用。未来可增加 document_versions 或 parent_document_id，支持增量索引和回滚。

### 8.3 更换向量库

保留稳定 Chunk ID、vector_id 和完整来源 metadata，即可重建 Qdrant 或 pgvector 索引；迁移不应改变 PostgreSQL 引用模型。

### 8.4 更多格式与 OCR

document_type、extraction_method 和逻辑单元模型允许接入 PPT、Word、图片及其他 OCR Provider。新增格式必须定义自己的来源定位协议。

### 8.5 学习能力

知识点、练习、掌握度和复习记录属于 V2/P2，应在真实需求出现后新增实体，不在 MVP 预留无业务含义字段。

## 9. 风险分析

| 风险 | 影响 | 缓解措施 |
|---|---|---|
| Chroma 与 PostgreSQL 不一致 | 引用错误或脏索引 | Chunk ID 映射、索引状态、可重建任务 |
| OCR 失败页被当成空页 | 产生无依据回答 | 独立失败状态；失败页不生成 Chunk |
| 引用跳错页 | 破坏核心价值 | 页面 ID + PDF 页码双存；端到端测试 |
| 历史引用失效 | 无法打开原文 | 保存快照并标记 is_valid |
| Worker 崩溃 | 构建卡住 | 心跳、超时扫描、可重建状态 |
| 数据库膨胀 | 本地磁盘不足 | 文件/项目/页数限制；原始二进制放文件系统 |
| 过早多用户建模 | 增加维护成本 | V1 单用户，V2 迁移增加 owner 维度 |

## 10. 最终方案与实施顺序

最终采用：PostgreSQL 保存业务事实和引用快照；本地文件系统保存原始文件；Chroma 保存 Chunk 向量和 metadata；页面级文本与失败记录支持可观察构建和保守拒答。

实施顺序：

1. 定义枚举、UUID、外键和时间字段规范。
2. 实现 projects、documents 和文件元数据。
3. 实现 document_pages、解析/OCR 状态和来源页码。
4. 实现 knowledge_builds、build_items、build_failures 和 Worker 状态。
5. 实现 chunks 与 Chroma ID 映射。
6. 实现 conversations、messages、引用快照、notes。
7. 根据真实 API 查询运行 EXPLAIN，确认索引必要性，避免过度索引。

该设计满足 MVP 三项验收标准：基于当前项目回答、引用真实文件和 PDF 页码、资料不足时拒答且不伪造来源。
