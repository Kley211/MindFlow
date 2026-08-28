# MindFlow V1 系统架构设计

- **版本**：v1.0
- **适用范围**：MVP、本地单用户、Docker Compose
- **依据**：[PRD v1](../prd/prd-v1.md) 与 [ADR](../adr/README.md)
- **架构风格**：模块化单体（Modular Monolith）+ 本地后台 Worker

## 1. 设计目标与约束

### 1.1 目标

V1 只验证一个核心闭环：

```text
创建项目 → 上传资料 → 异步构建知识库 → 基于项目提问
→ 返回可验证引用 → 点击打开 PDF 页 → 保存问答笔记
```

### 1.2 约束

- 单用户、本地运行，不做账号、JWT、权限和多用户隔离。
- 支持 PDF、Markdown、TXT，重点支持扫描版 PDF。
- 扫描 PDF 使用 Umi-OCR，但业务层不能直接依赖 Umi-OCR。
- 使用 PostgreSQL 保存业务事实数据。
- 使用 Chroma 保存向量和检索元数据。
- MVP 不使用 Redis、Celery、消息队列或独立缓存。
- RAG 核心流程由 MindFlow 自己编排，不使用高级 LangChain Chain/Agent。
- 外部 LLM 和 Embedding API 通过 Provider 接口访问。

## 2. 系统架构图

```mermaid
flowchart TB
    Browser[React + Vite Web UI]

    subgraph Compose[Docker Compose 本地环境]
        API[FastAPI API / Application]
        Worker[Knowledge Build Worker]
        DB[(PostgreSQL)]
        Vector[(Chroma Persistent Store)]
        Files[(Local File Storage)]
    end

    OCR[Umi-OCR Provider]
    LLM[External LLM API]
    Embed[External Embedding API]

    Browser -->|HTTP JSON / upload / polling| API
    API --> DB
    API --> Files
    API -->|enqueue local task| Worker
    Worker --> DB
    Worker --> Files
    Worker --> OCR
    Worker --> Embed
    Worker --> Vector
    API --> Vector
    API --> Embed
    API --> LLM
    Worker -. task state .-> API
```

### 2.1 运行单元

| 单元 | 责任 | 是否独立服务 |
|---|---|---|
| React Web UI | 项目、上传、进度、问答、引用和笔记交互 | 是，前端容器/开发服务器 |
| FastAPI API | HTTP 接口、应用编排、RAG 请求、文件访问 | 是 |
| Knowledge Build Worker | 文档解析、OCR、切分、Embedding、Chroma 写入 | 与后端代码共享包，可作为独立进程 |
| PostgreSQL | 业务事实数据和任务状态 | 是 |
| Chroma | 向量持久化和相似度检索 | 本地持久化组件/服务 |
| Umi-OCR | 扫描页文字识别 | 外部本地进程或服务 |

Worker 不引入 Redis 队列。API 将构建任务写入 PostgreSQL，Worker 通过数据库领取待处理任务并更新状态；单用户 MVP 只运行一个 Worker，避免复杂并发协调。

## 3. 模块划分

代码按业务模块和依赖方向组织，推荐后端结构如下：

```text
backend/app/
├── api/                 # FastAPI 路由、请求/响应 DTO
├── application/         # 用例编排：上传、构建、问答、保存笔记
├── domain/              # 领域模型、状态、策略和接口（Ports）
│   ├── projects/
│   ├── documents/
│   ├── knowledge_builds/
│   ├── conversations/
│   ├── notes/
│   └── rag/
├── services/            # MindFlow 核心服务
│   ├── document_service.py
│   ├── knowledge_build_service.py
│   ├── rag_service.py
│   └── note_service.py
├── infrastructure/      # 外部系统适配器
│   ├── persistence/      # PostgreSQL ORM/Repository
│   ├── vectorstore/      # ChromaRetriever/ChromaIndex
│   ├── ocr/              # OCRProvider/UmiOCRProvider
│   ├── llm/              # LLMProvider/具体 API
│   ├── embeddings/       # EmbeddingProvider/具体 API
│   └── files/            # 本地文件存储
└── workers/              # 本地 Worker 启动和任务领取
```

### 3.1 项目模块

职责：创建、查询、删除项目，并限制单用户最多 5 个项目。

不负责：文档解析、向量检索或 LLM 调用。

### 3.2 文档模块

职责：文件类型校验、文件大小校验、文件保存、文档元数据、页面数量识别。

支持 PDF、Markdown、TXT。PDF 页面必须保留 PDF 页码；Markdown/TXT 使用逻辑页或文档段落来源表示，不能伪装成 PDF 页码。

### 3.3 知识库构建模块

职责：将 Document 转换为可检索知识：

```text
文件
→ 页面/逻辑文档单元
→ 文本提取或 OCR
→ 清洗
→ Chunk
→ Embedding
→ Chroma 写入
```

记录 `total_units`、`processed_units`、`success_units`、`failed_units`、失败页码和任务状态。构建失败不得删除已有的任务报告。

### 3.4 RAG 模块

RAGService 是 MVP 的核心业务入口，内部步骤必须可见：

```text
QueryProcessor
  → EmbeddingProvider
  → Retriever（Chroma Adapter）
  → Metadata Filter（project_id）
  → Optional Reranker
  → ContextBuilder
  → AnswerGenerator（LLMProvider）
  → CitationBuilder
```

RAGService 负责证据阈值和模式控制：

- `knowledge_base` 模式：证据不足则拒答。
- `general_knowledge` 模式：仅由用户主动触发，回答必须带通用知识标记，不生成知识库引用。

### 3.5 对话与笔记模块

对话模块保存问题、回答、回答模式和引用快照。笔记模块保存问题、答案、引用来源和创建时间，支持之后检索。MVP 不实现富文本编辑器、标签体系或自动分类。

## 4. 服务边界

### 4.1 API / Application 层

API 只负责协议转换和鉴权前的单用户上下文，不直接调用 Chroma、Umi-OCR 或 LLM SDK。应用服务负责用例编排和事务边界。

### 4.2 Domain / Service 层

领域层只依赖接口，不依赖 LangChain、Chroma SDK、Umi-OCR 或具体 LLM SDK。

核心接口示例：

```python
class OCRProvider(Protocol):
    def recognize_page(self, image_path: str) -> OCRPageResult: ...

class Retriever(Protocol):
    def search(self, query: str, project_id: UUID, top_k: int) -> list[RetrievedChunk]: ...

class EmbeddingProvider(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...

class LLMProvider(Protocol):
    def generate(self, prompt: str) -> str: ...
```

### 4.3 Infrastructure 层

Infrastructure 负责将接口适配到：

- PostgreSQL ORM 和迁移工具
- Chroma 客户端
- Umi-OCR 进程/接口
- 外部 LLM API
- 外部 Embedding API
- 本地文件系统

LangChain 若使用，只能停留在该层的 Loader、Text Splitter、Embedding 接口或 Document 结构适配，不得污染 Domain 类型。

## 5. 核心数据模型

PostgreSQL 是业务事实来源，建议至少包含以下表：

| 表 | 关键字段 | 说明 |
|---|---|---|
| `projects` | `id`, `name`, `created_at` | 知识库项目 |
| `documents` | `id`, `project_id`, `filename`, `mime_type`, `size`, `page_count`, `status` | 上传文件元数据 |
| `document_pages` | `id`, `document_id`, `pdf_page_number`, `text`, `status` | 页面级文本和处理状态 |
| `knowledge_builds` | `id`, `project_id`, `status`, `total_units`, `processed_units`, `success_units`, `failed_units`, `failed_pages` | 异步构建报告 |
| `conversations` | `id`, `project_id`, `created_at` | 会话 |
| `messages` | `id`, `conversation_id`, `role`, `content`, `answer_mode` | 问题和回答 |
| `message_citations` | `id`, `message_id`, `document_id`, `page_number`, `snippet` | 引用快照 |
| `notes` | `id`, `project_id`, `question`, `answer`, `created_at` | 问答笔记 |
| `note_citations` | `id`, `note_id`, `document_id`, `page_number`, `snippet` | 笔记引用 |

Chroma 每条向量至少携带：`project_id`、`document_id`、`page_number`、`chunk_id` 和原始文件名。Chroma 不是引用事实来源；引用展示所需的权威元数据由 PostgreSQL 校验和补充。

## 6. 数据流

### 6.1 文件上传与构建

```mermaid
sequenceDiagram
    participant U as Browser
    participant A as FastAPI
    participant DB as PostgreSQL
    participant W as Worker
    participant O as Umi-OCR
    participant E as Embedding API
    participant C as Chroma

    U->>A: 上传文件
    A->>A: 校验类型、大小、项目限制
    A->>DB: 保存 Document + Build Task
    A-->>U: 返回 document_id/build_id
    W->>DB: 领取待处理任务
    W->>A: 识别 PDF 文本或调用 OCR Provider
    A->>O: 扫描页识别
    O-->>A: 页面文本/失败
    W->>DB: 保存页面文本和进度
    W->>E: 批量生成 Chunk Embedding
    E-->>W: 向量
    W->>C: 写入向量和来源元数据
    W->>DB: 更新成功/失败/完成状态
    U->>A: 轮询构建状态
    A->>DB: 查询状态
    A-->>U: 进度与失败页码
```

### 6.2 资料型问答

```mermaid
sequenceDiagram
    participant U as Browser
    participant A as FastAPI
    participant E as Embedding API
    participant C as Chroma
    participant DB as PostgreSQL
    participant L as LLM API

    U->>A: question + project_id + knowledge_base mode
    A->>E: Query Embedding
    E-->>A: query vector
    A->>C: 相似度检索 + project_id filter
    C-->>A: RetrievedChunk[]
    A->>A: 证据阈值判断
    alt 证据不足
        A-->>U: 拒答 + 使用通用知识入口
    else 证据充分
        A->>A: ContextBuilder
        A->>L: 带来源标识的 Context + Prompt
        L-->>A: Answer
        A->>DB: 保存消息和引用快照
        A-->>U: Answer + Citation[]
    end
```

### 6.3 通用知识回答

用户主动选择后，前端重新提交 `answer_mode=general_knowledge`。该模式可以调用 LLM，但响应必须携带模式标识和免责声明，且 `citations` 为空，不得复用或伪造知识库来源。

## 7. 请求链路

### 7.1 上传请求

```text
POST /api/projects/{project_id}/documents
  → API 校验扩展名、MIME、大小和数量
  → FileStorage 保存原始文件
  → PostgreSQL 创建 document/build 记录
  → 返回 202 Accepted + build_id
```

上传接口不执行完整 OCR、Embedding 或向量写入。

### 7.2 构建状态请求

```text
GET /api/builds/{build_id}
  → PostgreSQL 查询
  → 返回 status、计数、failed_pages
```

### 7.3 问答请求

```text
POST /api/projects/{project_id}/questions
  → QueryProcessor
  → EmbeddingProvider
  → ChromaRetriever(project_id filter)
  → EvidenceThresholdPolicy
  → ContextBuilder
  → LLMProvider
  → CitationBuilder
  → PostgreSQL 保存消息/引用
  → 返回答案
```

### 7.4 PDF 引用请求

前端根据引用中的 `document_id` 和 `page_number` 请求本地文件访问地址或文件流，并使用 PDF 查看器打开指定页。页码由后端生成并校验，前端不能自行推断。

## 8. API 边界（MVP）

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/api/projects` | 创建项目 |
| `GET` | `/api/projects` | 项目列表 |
| `GET` | `/api/projects/{id}` | 项目详情 |
| `DELETE` | `/api/projects/{id}` | 删除项目及其索引 |
| `POST` | `/api/projects/{id}/documents` | 上传文件并创建构建任务 |
| `GET` | `/api/projects/{id}/documents` | 文件列表 |
| `GET` | `/api/builds/{build_id}` | 构建进度 |
| `POST` | `/api/projects/{id}/questions` | 提问 |
| `GET` | `/api/conversations/{id}` | 查看会话 |
| `POST` | `/api/messages/{id}/notes` | 保存问答为笔记 |
| `GET` | `/api/projects/{id}/notes` | 检索笔记 |
| `GET` | `/api/documents/{id}/file` | 打开原始文件/指定 PDF 页 |

不在 MVP API 中加入用户、登录、模型选择、API Key、限流管理或 Agent 接口。

## 9. 失败与一致性策略

- 单页 OCR 失败：记录失败页，继续处理其他页；不能为失败页生成文本 Chunk。
- Embedding API 失败：任务进入可见失败状态，保留已处理统计；不得标记为全部成功。
- Chroma 写入失败：不更新对应 Chunk 为完成，避免 PostgreSQL 显示已索引但向量缺失。
- LLM 超时或不可用：返回用户可理解的服务错误，不暴露底层密钥或完整供应商异常。
- 删除项目：事务删除 PostgreSQL 记录，并清理对应本地文件和 Chroma collection；清理失败必须记录并可重试。
- 任务重复领取：MVP 单 Worker 运行；数据库状态转换仍需使用明确的 `pending → running → completed/failed`。

## 10. 风险分析

| 风险 | 影响 | 概率 | 缓解措施 |
|---|---|---:|---|
| OCR 公式、表格和模糊页识别错误 | 检索和答案质量下降 | 高 | 页面级失败记录；使用真实 408 样本测试；保留原 PDF 验证 |
| Chroma 与 PostgreSQL 元数据不一致 | 引用错误或脏索引 | 中 | 统一 `chunk_id`；索引状态记录；构建可重跑 |
| 外部 LLM/Embedding API 不稳定 | 问答或构建中断 | 中 | Provider 超时；明确错误；保留任务进度；限制重试次数 |
| RAG 证据阈值过松 | 产生无依据答案 | 高 | 先实现保守拒答；建立正例/负例测试集 |
| RAG 证据阈值过严 | 用户频繁得到拒答 | 中 | 记录检索分数和命中文本；用真实问题迭代阈值 |
| 大文件占用本地磁盘 | 服务不可用 | 中 | 文件/项目/页数限制；上传前检查空间；提供删除能力 |
| Worker 崩溃导致任务卡住 | 用户无法继续构建 | 中 | PostgreSQL 状态和更新时间；启动时扫描超时 running 任务 |
| Docker 与 Umi-OCR 集成困难 | 本地部署失败 | 中 | 开发阶段允许原生 OCR；明确挂载路径和健康检查 |
| 业务层被第三方类型污染 | 替换组件困难 | 中 | Provider/Repository 接口；LangChain 限制在 Adapter 层 |
| 单体模块边界失控 | 后续维护困难 | 中 | 按模块目录和依赖方向组织；每个模块配设计文档和测试 |

## 11. 为什么这样设计

### 11.1 选择模块化单体，而不是微服务

当前只有一个用户，核心风险是 OCR、检索和引用正确性，不是服务治理。模块化单体能保留清晰边界，同时避免网络调用、服务发现、分布式日志和独立部署的成本。未来拆分时，OCR、构建 Worker 或 RAG 服务都有明确的接口边界。

### 11.2 API 与 Worker 分离

上传请求必须快速返回，OCR 和 Embedding 不能阻塞 HTTP。独立 Worker 保持任务状态可观测，又不需要 Redis/Celery。单 Worker 足以满足 MVP，后续可在不修改任务模型的前提下替换任务调度器。

### 11.3 PostgreSQL 与 Chroma 分工

PostgreSQL 负责业务事实、事务和引用快照；Chroma 负责相似度检索。这样不会把项目、任务和笔记生命周期绑定到向量数据库的实现细节。

### 11.4 自定义 RAG Pipeline

“何时拒答、如何组织 Context、如何生成 Citation”是 MindFlow 的核心差异化能力，必须可读、可测、可调。第三方库只用于减少基础代码，不接管业务流程。

### 11.5 先不引入 Agent、Redis 和复杂缓存

这些组件不能直接解决 MVP 的三个验收标准，反而会增加调试和运维面。等真实使用证明存在多步工具调用、并发任务或跨进程协调需求后，再单独通过 ADR 引入。

## 12. 实施顺序

1. 建立 FastAPI、React、PostgreSQL、Chroma 和 Docker Compose 骨架。
2. 完成项目、文件、页面、构建任务和笔记数据模型及迁移。
3. 实现本地文件存储与 PDF/Markdown/TXT 解析。
4. 实现 `OCRProvider` 和 Umi-OCR Adapter。
5. 实现单 Worker、任务状态和页面级进度。
6. 实现 Chunk、Embedding 和 Chroma 索引。
7. 实现自定义 RAG Pipeline、拒答策略和 CitationBuilder。
8. 实现 PDF 页码打开和问答笔记。
9. 使用真实 408 扫描资料做端到端测试，完成 MVP Postmortem。

## 13. MVP 不包含

- 用户系统、JWT、云端同步和多用户权限
- Redis、Celery、消息队列和分布式缓存
- LangChain 高级 RAG Chain、RetrievalQA 或 Agent
- 自动掌握度、复习计划、知识图谱和错题系统
- 多模型路由、用户 API Key 和模型市场
