# MindFlow V1 开发 Roadmap

- **版本**：v1.0
- **依据**：[PRD v1](../prd/prd-v1.md)、[最终系统架构](../architecture.md)、[最终数据库设计](../database-design.md)、[最终 RAG 设计](../rag-design.md)
- **目标**：以单人开发节奏，在本地 Docker Compose 环境交付可长期使用的 MVP
- **范围**：不包含账号、多用户、云端同步、Redis、Celery、Hybrid Search、Rerank、Agent 和知识图谱

## 总体交付策略

采用模块化单体 + 单 Worker 的增量交付方式。每个 Phase 都必须满足：

1. 先写测试场景和验收条件，再实现功能。
2. 一个 Phase 对应一组可回滚的 Git 提交。
3. Phase 结束进行一次短评审：功能验收、测试结果、未解决风险和下一阶段入口条件。
4. 不在同一个提交中同时引入基础设施、业务逻辑和大范围 UI 改造。

推荐分支策略：`main` 保持可运行；每个 Phase 使用短期 `phase/<name>` 分支，完成验收后合并并打轻量 tag。

## Phase 0：工程基线与范围冻结

### 1. 开发目标

- 建立 React + Vite、FastAPI、PostgreSQL、Chroma、Docker Compose 的空骨架。
- 固化环境变量、目录约定、日志格式、健康检查和本地启动方式。
- 建立测试框架、代码格式化、静态检查和 CI 本地脚本。
- 确认 Umi-OCR 在文档化 Docker/本机环境中的调用方式；验证 PaddleOCR fallback 的接口兼容性。

### 2. 学习目标

- 理解模块化单体与 Worker 的依赖方向。
- 学习 Docker Compose 网络、数据卷、环境变量和服务健康检查。
- 建立测试先行、配置与代码分离、可重复启动的工程习惯。

### 3. 验收标准

- 新环境可按 README 启动前端、API、Worker、PostgreSQL 和 Chroma。
- `/health` 能反映关键依赖状态。
- 测试、格式化、类型检查命令可重复执行。
- Umi-OCR 最小样例可以被 Provider 调用；若容器集成尚未通过，必须记录为发布阻塞项。
- PRD、ADR、架构和 Roadmap 之间没有已知范围冲突。

### 4. Git 提交建议

- `chore: scaffold frontend backend and compose`
- `chore: add configuration logging and health checks`
- `test: establish unit integration test harness`
- `docs: freeze v1 engineering baseline`

### 5. 推荐测试范围

- Compose 配置解析和服务启动冒烟测试。
- API 健康检查和依赖不可用时的错误响应。
- 配置缺失、非法 URL、非法端口等启动失败测试。
- OCR Provider contract test（真实 Provider 可在本机标记为集成测试）。

**阶段门禁**：如果 Docker 中无法稳定调用 Umi-OCR，不进入真实资料构建阶段。

## Phase 1：数据库与文件安全基础

### 1. 开发目标

- 按最终 MVP 模型建立 `documents`、`chunks`、`document_jobs`、`chat_sessions`、`chat_messages`、`notes`。
- 建立迁移、Repository、事务边界和状态枚举。
- 实现本地文件存储服务，使用服务端生成的 opaque `file_key`。
- 实现路径穿越、绝对路径、符号链接逃逸和文件归属校验。

### 2. 学习目标

- 学习 PostgreSQL 外键、唯一约束、迁移和事务。
- 理解原始文件、业务元数据和派生向量的职责分离。
- 学习 Repository/Service 边界和幂等数据写入。

### 3. 验收标准

- 数据库迁移可从空库重复执行。
- 文件只能写入配置的存储根目录，API 不返回物理路径。
- 同一项目同 checksum 的重复提交不会创建失控的第二次构建。
- 文档、任务和聊天记录具备明确状态值和时间字段。
- 数据库重启后数据仍可读取。

### 4. Git 提交建议

- `feat: add postgres schema and migrations`
- `feat: add repository and transaction boundaries`
- `feat: add secure local file storage`
- `test: cover persistence idempotency and path safety`

### 5. 推荐测试范围

- Repository CRUD、外键和唯一约束测试。
- 文件大小、checksum、文件 key 和路径安全测试。
- 重复上传、不同版本上传和数据库重启测试。
- 事务回滚、孤儿文件记录和异常清理测试。

## Phase 2：项目与资料上传 API

### 1. 开发目标

- 实现项目作用域的文件上传 API。
- 支持 PDF、Markdown、TXT 的扩展名、MIME、magic number 和大小校验。
- 校验单项目 20 文件、100MB 单文件、1GB 项目和 2000 页上限。
- 上传成功后创建 Document 和 `document_job`，返回 `202 Accepted`。
- 实现文件列表、文档状态和安全文件流读取接口。

### 2. 学习目标

- 学习 multipart 流式上传和硬字节限制。
- 学习 API DTO、错误码、幂等和 HTTP 202 异步语义。
- 学习文件类型不能只信任客户端声明的安全原则。

### 3. 验收标准

- 合法文件上传后可查询 Document 和 Pending Job。
- 非法格式、超大文件、项目超限均返回明确错误且不留下脏记录。
- 重复 checksum 提交复用已完成索引或已有活动任务。
- 访问文件必须验证 document/project 关系，不能通过路径读取任意文件。

### 4. Git 提交建议

- `feat: add project scoped document upload api`
- `feat: validate file type size checksum and limits`
- `feat: add secure document streaming endpoint`
- `test: cover upload validation and duplicate submission`

### 5. 推荐测试范围

- API contract 和异常响应测试。
- PDF magic number、伪造扩展名、编码异常和边界大小测试。
- 文件数量、总字节数、页数限制测试。
- 路径穿越、符号链接和跨项目 document ID 测试。

## Phase 3：文档解析、OCR 与单 Worker

### 1. 开发目标

- 实现 PDF 可提取文本判断。
- 普通 PDF 直接解析；扫描 PDF 调用 `OCRProvider`，主实现 Umi-OCR，fallback 使用 PaddleOCR 配置。
- 生成页面级/逻辑单元文本，清洗并写入 Chunk 前的中间结果。
- 实现单 Worker 领取一个 `document_job`、更新 Processing/Completed/Failed 状态。
- 支持 transient provider/IO 错误有限重试，永久错误明确失败。

### 2. 学习目标

- 学习 PDF 页面模型、OCR 外部进程/服务适配和 Provider 抽象。
- 学习长任务状态机、幂等重建和批处理提交。
- 学习如何处理 OCR 公式、表格、乱码和空页风险。

### 3. 验收标准

- 普通 PDF 不调用 OCR；扫描 PDF 进入 OCR Provider。
- Umi-OCR 失败不会生成空文本或伪造 Chunk。
- 一个失败 Job 可手动 rebuild，不破坏先前成功索引。
- Worker 崩溃或重启后不会无限重复处理；活动 Job 可被识别和恢复为可重建状态。
- 真实扫描样例能够在文档化环境完成处理。

### 4. Git 提交建议

- `feat: add document extraction service`
- `feat: add ocr provider interface and umi adapter`
- `feat: add single document build worker`
- `feat: add rebuild and bounded retry handling`
- `test: cover pdf extraction ocr and job state transitions`

### 5. 推荐测试范围

- 普通 PDF、扫描 PDF、混合 PDF 和空页面测试。
- OCR Provider contract、超时、进程退出码和 fallback 测试。
- Worker 状态转换、重试上限、幂等重建和部分失败测试。
- 真实 408 扫描页抽样集成测试。

**阶段门禁**：真实扫描 PDF 可完成部署、处理和重建，才进入向量索引阶段。

## Phase 4：Chunk、Embedding 与 Chroma 索引

### 1. 开发目标

- 实现页面边界优先的递归 Chunk，目标 400-700 tokens、10%-15% overlap 作为初始参数。
- 批量调用外部 Embedding Provider。
- 将 Chunk 文本和状态写入 PostgreSQL，将向量及最小 metadata 写入 Chroma。
- 使用确定性 Chunk/vector ID，记录 embedding model、index version。
- 失败时清理或覆盖部分向量，保证任务可重建。

### 2. 学习目标

- 学习 Chunk 边界、overlap、Token 预算和检索质量的关系。
- 理解向量空间版本化和外部 Provider 失败处理。
- 学习 PostgreSQL 事实数据与 Chroma 可重建副本的一致性策略。

### 3. 验收标准

- Chunk 能回溯到 document、page 和页码。
- Chroma metadata 包含 `project_id`、document/page/chunk ID 和 index version。
- 只有 Chroma 写入成功的 Chunk 才标记 indexed。
- 同一项目查询不会混入其他项目的向量。
- 模型或切分版本变化可通过 rebuild 重建，不混用向量空间。

### 4. Git 提交建议

- `feat: add page aware recursive chunker`
- `feat: add embedding provider and batch indexing`
- `feat: add chroma vector adapter`
- `feat: add deterministic index rebuild`
- `test: cover chunk metadata and vector consistency`

### 5. 推荐测试范围

- Chunk 边界、overlap、长段落回退和页码保留测试。
- Embedding 批处理、维度不匹配和 Provider 故障测试。
- Chroma metadata filter、确定性 ID、重复写入和删除测试。
- PostgreSQL/Chroma 不一致后的重建测试。

## Phase 5：自定义 RAG Pipeline 与拒答

### 1. 开发目标

- 实现 `QueryProcessor → Embedding → Retriever → EvidencePolicy → ContextBuilder → LLM → CitationBuilder`。
- Dense Top-K Chroma 检索必须按 `project_id` 过滤。
- 只允许 indexed 且能回查 PostgreSQL 的 Chunk 进入 Context。
- 实现保守证据阈值和结构化 `insufficient_evidence` 拒答。
- 实现 source token、Citation 验证、模型/prompt/token/cost telemetry。
- 支持用户主动选择的 general-knowledge 模式，并禁止其生成知识库引用。

### 2. 学习目标

- 学习 RAG 每一步的输入、输出和可测试边界。
- 学习 Groundedness、Citation Hit Rate、拒答精度和召回率评测。
- 学习 Prompt 版本化、Token 成本估算和外部 LLM 错误处理。

### 3. 验收标准

- 基于真实资料的问题能返回与当前项目相关的答案。
- 证据不足时不调用资料型回答生成，返回明确拒答。
- 答案只能引用 Context 中存在的 source token。
- Citation 可回查真实 document/page，通用知识和拒答消息没有知识库引用。
- 每个助手消息记录模型、Prompt 版本、Token 用量和估算成本。

### 4. Git 提交建议

- `feat: add query processing and project scoped retriever`
- `feat: add evidence policy and bounded context builder`
- `feat: add grounded answer generation and citation validation`
- `feat: add general knowledge opt in mode`
- `test: add rag evaluation fixtures and refusal cases`

### 5. 推荐测试范围

- Retriever 项目过滤、空索引、无效 Chunk 和去重测试。
- EvidencePolicy 正负例和阈值边界测试。
- Context token 预算、单页垄断和 source token 测试。
- LLM 超时、非法引用、Prompt 注入和通用知识标记测试。
- 30-50 个真实 408 问题的 Recall@K、Citation Hit Rate、拒答 Precision/Recall 回归集。

**阶段门禁**：没有稳定的正例、负例和预期页码评测集，不进入 UI 完整验收。

## Phase 6：聊天、引用验证与问答笔记

### 1. 开发目标

- 实现会话、消息历史和流式/非流式问答界面。
- 展示文件名、PDF 页码和可选引用片段。
- 点击引用打开安全文件流，并跳转到正确 PDF 页。
- 保存问答为 Note，复制引用快照。
- 处理文件删除后历史引用不可用的提示。

### 2. 学习目标

- 学习前后端契约、异步 UI 状态和 PDF viewer 集成。
- 学习引用快照与历史可解释性。
- 学习从 API 响应设计反推用户验证路径。

### 3. 验收标准

- 用户可以完成“提问 → 看答案 → 点引用 → 打开正确页面”。
- 引用显示顺序和来源信息稳定，不能由前端自行推断页码。
- 保存后的笔记可在项目内重新查询，且保留原问题、答案、引用和创建时间。
- 文件删除或失效后，历史笔记不被静默改写。

### 4. Git 提交建议

- `feat: add chat session and message api`
- `feat: add citation display and pdf page navigation`
- `feat: add qa note persistence`
- `feat: integrate project chat and notes ui`
- `test: add end to end citation and note flows`

### 5. 推荐测试范围

- API 与 React 组件契约测试。
- 会话顺序、拒答消息和通用知识标识测试。
- PDF 页码跳转、文件流权限和删除后引用状态测试。
- 保存笔记、重复保存和笔记检索测试。
- Playwright 核心用户路径测试。

## Phase 7：端到端验收、稳定性与发布

### 1. 开发目标

- 使用真实 408 扫描教材、王道资料和 Markdown/TXT 笔记完成完整构建。
- 补齐进度界面：总数、已处理、成功、失败、失败页码和状态。
- 完成日志、请求 ID、阶段耗时、估算成本和错误信息脱敏。
- 验证删除、重建、重复提交、数据库/Chroma 恢复和备份流程。
- 形成 MVP Release Checklist、已知问题清单和 Postmortem 输入。

### 2. 学习目标

- 学习发布门禁、真实数据验收、故障演练和 Postmortem。
- 学习如何根据指标而不是主观感受调 Chunk、阈值和 Prompt。
- 学习在不扩大范围的前提下管理技术债。

### 3. 验收标准

- 一份真实扫描教材可以在文档化 Docker 环境完成索引。
- 失败 Job 可人工 rebuild；重复提交不会失控；删除不会留下可检索脏向量。
- 文件读取不能逃逸存储根目录。
- 三项核心标准全部通过：基于资料回答、引用正确页码、资料不足不胡编。
- p95 延迟、OCR 失败率、Citation Hit Rate、拒答指标和估算成本均有基线记录。
- 生成 V1 release tag 和 Postmortem 文档草稿。

### 4. Git 提交建议

- `test: add full scanned-pdf acceptance suite`
- `fix: harden rebuild delete and recovery flows`
- `chore: add release checklist and observability`
- `docs: record v1 postmortem and known limitations`
- `release: v1.0.0-mvp`

### 5. 推荐测试范围

- 完整 Docker Compose 冒烟和回归测试。
- 真实资料端到端测试，覆盖 OCR、Embedding、Chroma、LLM 和 PDF 跳转。
- 故障注入：OCR 失败、Embedding 超时、Chroma 不可用、LLM 超时、Worker 重启。
- 安全测试：路径穿越、错误 project/document ID、异常文件和资源限制。
- 性能基线：上传、构建吞吐、问答延迟、磁盘占用和 API 成本。

**发布门禁**：任一核心验收标准不通过，版本只能标记为实验版，不能宣布 V1 MVP 完成。

## Phase 结束评审模板

每个 Phase 完成后，至少记录：

- 目标是否完成，未完成项及原因。
- 测试数量、通过率和未覆盖风险。
- 新增技术债、临时方案和删除条件。
- 实际耗时与预估偏差。
- 是否满足下一 Phase 的进入门禁。

Phase 7 结束后，必须基于真实使用写 Postmortem，再决定是否进入 V2。V2 才能评估账号、云端、多用户、Hybrid Search、Rerank、受控 Query Rewrite、Redis 或 Agent，不得在 V1 Roadmap 中提前实现。

## 推荐开发节奏

单人开发建议按“每个 Phase 1-3 个可 review 提交、每周一个可验收增量”推进。优先保证 Phase 3 的 OCR 可用性和 Phase 5 的引用/拒答正确性；如果时间不足，砍掉 UI 装饰和 P1 增强，不砍数据可追溯、文件安全、任务状态和测试。
