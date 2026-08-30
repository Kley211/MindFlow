# MindFlow V1.1 开发 Roadmap

- **版本**：v1.1
- **依据**：[PRD v1.1](../prd/prd-v1.1.md)、[ADR-011 至 ADR-016](../adr/README.md)
- **迭代类型**：基于 V1 的增量修复，不重新设计系统
- **目标**：将当前候选 MVP 修正为真实、稳定、可测试、可长期自用的本地单用户版本

## 1. 开发原则

1. 严格保持 React、FastAPI、PostgreSQL、Chroma、单 Worker 和 Docker Compose 架构。
2. 每个 Phase 开发前先补测试设计，完成后执行专项测试和已有回归。
3. 不把 V1.1 变成多用户、云端或 Agent 项目。
4. `main` 应保持可运行；一个 Phase 只包含同一业务目标的增量变更。
5. Phase 文档写“实现完成”前，必须附当前工作树的测试证据。
6. Release 只有在真实数据门禁全部通过后才能标记完成。

## 2. Phase 依赖关系

```text
Phase 0 测试与代码基线
  → Phase 1 Project 后端与迁移
  → Phase 2 前端 Project 与真实数据界面
  → Phase 3 问答范围与通用知识闭环
  → Phase 4 构建报告、会话和笔记
  → Phase 5 响应式与前端技术债
  → Phase 6 RAG 真实评测
  → Phase 7 稳定性、长期试用与发布
```

Phase 1-5 可以在明确接口后局部并行设计，但单人开发按以上顺序实施，避免数据库、前端状态和产品行为同时大范围变化。

## Phase 0：整理 V1 基线并恢复测试可复现性

### 1. 开发目标

- 盘点当前未提交的 Phase 5-7 代码、迁移、测试和发布文档。
- 将 V1 候选实现整理为一个可审阅的基线，避免与 V1.1 混合提交。
- 修复 Python Bootstrap/测试依赖，使 Pytest 可从干净环境执行。
- 配置 Vitest 排除 Playwright E2E 文件。
- 保留独立 Playwright 命令，并建立统一的本地/CI 编排入口。
- 记录当前测试、构建和 blocked release 状态。

### 2. 学习目标

- 学习建立可追溯开发基线，而不是在脏工作树上持续叠加功能。
- 理解 Pytest、Vitest、Playwright 和 Docker 测试的职责边界。
- 学习锁定依赖、Bootstrap 和环境复现。

### 3. 验收标准

- V1 候选代码拥有清晰的 Git 基线提交。
- 新环境执行 Bootstrap 后可以运行 Pytest，不依赖全局 SQLAlchemy、pytest 等包。
- `npm test` 不再收集 `tests/e2e/**`。
- Playwright 能通过独立命令发现并运行 E2E。
- 前端 Build、Lint、TypeScript，后端 Ruff、Mypy、Pytest 均能独立执行。
- Release 状态仍如实保持 blocked，不因测试脚本修复被误改为 passed。

### 4. Git 提交建议

- `chore: establish v1 candidate baseline`
- `test: separate vitest and playwright suites`
- `chore: make python test bootstrap reproducible`
- `docs: record v1.1 baseline verification`

### 5. 推荐测试范围

- 全量现有 Python 单元测试。
- PostgreSQL/Chroma Docker 集成回归。
- Vitest、Playwright list/run、前端 Build 和 Lint。
- Bootstrap 在无现有虚拟环境条件下的冒烟测试。

**阶段门禁**：当前工作树无法完整复现快速测试时，不开始 Project 数据迁移。

## Phase 1：服务端 Project 实体、迁移和 API

### 1. 开发目标

- 新增 `projects` 表、Project ORM、Repository 和 Application Service。
- 从现有业务表的 distinct `project_id` 回填占位 Project，保留原 UUID。
- 为 Document、ChatSession、Note 建立 Project 外键。
- 实现创建、列表、详情、重命名、删除 Project API。
- 不存在或 deleting 的项目拒绝上传、聊天和 Note 写入。
- 实现同步幂等 Project 删除编排，复用现有 Document 删除能力。

### 2. 学习目标

- 学习带历史数据的数据库演进，而不是只为新空库写迁移。
- 学习外键、迁移顺序、幂等删除和跨 PostgreSQL/Chroma/文件系统一致性。
- 学习 Application Service 与 Repository 的职责分离。

### 3. 验收标准

- 空库升级可以创建完整 schema。
- 旧数据库升级后，原 Document、Session 和 Note 均关联到保留原 UUID 的 Project。
- 未知 Project ID 在所有项目作用域 API 中返回 404。
- 删除 Project 后，其文件不可读取、向量不可检索、会话和 Note 不可访问。
- 删除过程中失败会保留可重试状态，重复删除不会生成新的脏数据。
- 升级、重复升级、降级/重升级和 Alembic check 通过。

### 4. Git 提交建议

- `feat: add project persistence and migration`
- `feat: add project repository service and api`
- `feat: enforce project existence across use cases`
- `feat: add idempotent project deletion`
- `test: cover project migration and cleanup`

### 5. 推荐测试范围

- Project CRUD 单元和 API 契约测试。
- 旧数据回填、外键和迁移回滚测试。
- 未知/deleting Project 的上传、RAG、Chat、Note 测试。
- Chroma、文件系统和数据库删除一致性测试。
- Phase 1-7 既有项目隔离回归。

**阶段门禁**：Project 必须成为所有业务数据的真实父实体，前端才能迁移。

## Phase 2：前端服务端状态与真实数据界面

### 1. 开发目标

- 引入 TanStack Query，并定义稳定的 Project/Document/Session/Message/Note Query Keys。
- Project 列表和 CRUD 全部改用后端 API。
- localStorage 只保存最后打开的 Project ID。
- 分页面迁移现有手工数据加载和 Mutation，避免一次性重写。
- 删除默认假项目、sample cards、固定学习时长、固定用户和示例列表。
- 隐藏所有未接入的占位功能入口。
- 实现无项目、无资料、无会话和无 Note 的真实空状态。

### 2. 学习目标

- 理解服务端状态和本地 UI 状态的区别。
- 学习 TanStack Query 的 Query Key、缓存失效、Mutation 和条件轮询。
- 学习用真实空状态替代演示数据，提高产品可信度。

### 3. 验收标准

- 创建 Project 后刷新或清除 localStorage，Project 仍由后端恢复。
- localStorage 中的失效 Project ID 会被清除，不造成无限失败请求。
- Project 切换后 Document、Session 和 Note 不显示上一项目缓存。
- 空数据库启动时不显示任何虚假内容或不可用入口。
- Project 创建、重命名和删除后，相关 Query 正确失效并刷新。
- 迁移后的页面不存在旧 useEffect 与 TanStack Query 重复请求。

### 4. Git 提交建议

- `feat: add tanstack query client and query keys`
- `feat: connect project ui to server api`
- `refactor: migrate workspace server state incrementally`
- `fix: remove demo data and placeholder features`
- `test: cover project cache isolation and empty states`

### 5. 推荐测试范围

- Query hooks 和 Mutation 组件测试。
- Project 切换、缓存失效和失效 localStorage 测试。
- 空数据库 Playwright 流程。
- 创建、重命名、删除 Project 的浏览器 E2E。
- 前端 Build、Lint、TypeScript 和 Vitest 回归。

## Phase 3：问答检索范围与通用知识闭环

### 1. 开发目标

- 默认不传 `document_ids` 时检索当前 Project 全部有效索引资料。
- 保留选择文件缩小检索范围的能力，但不再强制选择。
- 明确显示“全部项目资料”和“仅限已选资料”两种状态。
- 资料不足时展示结构化拒答和“使用通用知识回答”按钮。
- 用户确认后使用相同问题调用 `general_knowledge`。
- 通用知识回答显示固定免责声明，Citation 必须为空。
- 系统错误、资料不足和通用知识使用不同 UI 状态。

### 2. 学习目标

- 学习将领域错误、系统错误和用户选择分离。
- 理解 RAG 默认范围、显式范围和后端强制过滤的契约。
- 学习让前端交互保持后端可信边界，而不是由 UI 推断 Citation。

### 3. 验收标准

- Project 有 completed 文档时，不选择文件也可以提问。
- 默认请求只检索当前 Project，不混入其他 Project。
- 显式选择文件后，只允许指定且属于当前 Project 的文档进入检索。
- `insufficient_evidence` 不产生知识库答案或 Citation。
- 只有用户点击后才发起通用知识请求。
- 通用知识消息带免责声明且 Citation 为空，刷新会话后仍保持该语义。
- Provider 503 不显示为“资料不足”或普通回答。

### 4. Git 提交建议

- `feat: default rag queries to all project documents`
- `feat: add optional document scope control`
- `feat: add general knowledge opt in flow`
- `fix: separate refusal provider and answer states`
- `test: cover rag scope and general knowledge contracts`

### 5. 推荐测试范围

- Retriever 全项目和显式 document_ids 过滤测试。
- 跨 Project document_id 注入测试。
- Evidence不足、Provider 故障和通用知识模式契约测试。
- Playwright：拒答 → 用户确认 → 通用知识回答。
- 历史会话重新加载后的模式和 Citation 测试。

## Phase 4：构建报告、会话导航和笔记管理

### 1. 开发目标

- 为 Document 展示活动或最近 Job 的完整状态摘要。
- 展示总数、已处理、成功、失败和失败页码。
- partial/failed 文档提供明确 rebuild 操作。
- 完善会话列表、新建、切换、标题和最近更新时间。
- Note 增加用户补充字段、删除和基础搜索。
- Note 搜索使用 PostgreSQL `ILIKE`，限制查询长度和返回数量。

### 2. 学习目标

- 学习轮询的启停条件和异步任务状态呈现。
- 学习历史快照、幂等 Note 保存和安全删除。
- 理解简单数据库搜索与独立搜索系统的适用边界。

### 3. 验收标准

- 处理中 Job 自动刷新，进入终态后停止轮询。
- 完成、partial、failed 均显示准确计数；失败页列表与 API 一致。
- rebuild 不会产生多个活动 Job，成功后不会留下旧版本脏向量。
- 用户可以新建、切换和刷新恢复会话。
- Note 可以保存、补充、搜索和删除；搜索不能越过当前 Project。
- 通用知识 Note 显示“通用知识”，不伪造文件来源。

### 4. Git 提交建议

- `feat: add detailed document job report`
- `feat: complete chat session navigation`
- `feat: add note addition search and delete`
- `test: cover job polling sessions and note search`

### 5. 推荐测试范围

- Job DTO、终态轮询停止和失败页组件测试。
- rebuild 幂等、partial/failed 状态和向量清理集成测试。
- Session 排序、跨 Project 访问和切换测试。
- Note `ILIKE`、查询边界、删除、快照和项目过滤测试。
- 资料库、会话和 Note 浏览器 E2E。

## Phase 5：响应式体验与前端必要拆分

### 1. 开发目标

- 将大型 `main.tsx` 按 Project、Library、Chat、Notes 页面和通用状态组件拆分。
- 保留现有信息架构和视觉语言，不进行重新设计。
- 修复 PC、平板和手机 viewport 下的导航、表格、聊天、Composer、Citation 和 Modal。
- PDF Citation 在当前浏览器无法内嵌时提供“新窗口打开原文”的 fallback。
- 保证长文件名、长问题、长回答和失败页列表不造成布局溢出。

### 2. 学习目标

- 学习以职责拆分组件，而不是为拆分而建立复杂抽象。
- 学习响应式约束、稳定尺寸和跨 viewport E2E。
- 学习可访问性、键盘操作和 Loading/Error/Empty 状态一致性。

### 3. 验收标准

- 1440×900、768×1024、390×844 三个 viewport 完成核心路径。
- 无不可读的演示/占位区域、文本遮挡、横向溢出或不可点击控件。
- 手机端可以打开/关闭导航、发送问题、查看 Citation 和保存 Note。
- 引用 iframe 不支持时仍可打开正确文件和页码链接。
- 页面拆分后 TanStack Query 缓存和 Mutation 行为不回归。

### 4. Git 提交建议

- `refactor: split frontend pages and workspace hooks`
- `fix: harden responsive project library and chat layouts`
- `feat: add citation open fallback`
- `test: add multi viewport playwright coverage`

### 5. 推荐测试范围

- 组件 Loading/Error/Empty 状态测试。
- Playwright 三 viewport 截图和核心交互。
- Citation Drawer/新窗口 fallback 测试。
- 长文本、长文件名和大量失败页视觉回归。
- 前端 Build、Lint、TypeScript、Vitest 全量回归。

## Phase 6：真实 RAG 评测集与质量基线

### 1. 开发目标

- 建立版本化 JSONL 评测格式和 schema 校验。
- 准备 30-50 条真实、脱敏的 408 问题。
- 覆盖直接查找、多页问题、OCR 噪声、项目外问题、预期拒答和多轮指代。
- 实现自定义 Python Runner，调用真实 Retriever/RAG 接口。
- 输出 Recall@K、Citation Hit Rate、拒答 Precision/Recall、p50/p95 延迟和估算成本。
- 保存模型、Prompt、Chunking、Index 和评测集版本。

### 2. 学习目标

- 学习 RAG 评测集标注、指标解释和单变量实验。
- 理解检索、Citation、拒答和生成质量不能用一个分数代替。
- 学习避免用 LLM-as-Judge 作为唯一发布依据。

### 3. 验收标准

- JSONL 评测集可被 schema 校验并纳入版本控制。
- 每条样本具有预期文档/页码或明确的预期拒答。
- Runner 可重复执行并生成机器可读与人类可读报告。
- 指标结果记录全部相关版本和失败样本。
- 修改阈值、Chunk、Prompt 或模型前后可以进行对比。
- V1.1 发布阈值由真实基线确认并写入 Release Checklist，不临时修改以获得通过。

### 4. Git 提交建议

- `test: add versioned rag evaluation dataset`
- `feat: add deterministic rag evaluation runner`
- `docs: record v1.1 rag quality baseline`
- `test: add rag regression release thresholds`

### 5. 推荐测试范围

- JSONL schema、缺失字段和错误页码测试。
- 指标计算单元测试。
- Retriever-only 与完整 RAG 两种评测模式。
- 同一配置重复运行的波动分析。
- 人工抽查 Citation 和 Groundedness。

**阶段门禁**：没有真实质量基线，不进入 V1.1 发布批准。

## Phase 7：故障恢复、长期试用与 V1.1 发布

### 1. 开发目标

- 使用真实扫描 PDF、Markdown 和 TXT 完成端到端构建与问答。
- 执行 OCR、Embedding、Chroma、LLM 故障演练。
- 完成 PostgreSQL、Chroma、文件存储联合备份和隔离恢复。
- 验证重复上传、失败 rebuild、Project 删除和历史 Citation。
- 连续自用 2-4 周，记录影响核心流程的问题。
- 更新 Release Checklist、Known Issues 和 Postmortem。
- 发布门禁全部通过后创建 `v1.1.0` tag。

### 2. 学习目标

- 学习发布审批、故障演练、备份恢复和长期 dogfooding。
- 学习用真实指标决定是否发布，而不是用功能完成度代替质量。
- 学习把新需求放入 V2，而不是在发布前持续扩大 V1.1。

### 3. 验收标准

- Project、Document、Session、Message 和 Note 可从备份恢复。
- Chroma 与 PostgreSQL 恢复后 Citation 和检索来源一致。
- OCR/Embedding/Chroma/LLM 故障均返回安全、可理解状态，恢复后可以继续使用。
- 删除 Project 后文件、向量和业务数据不可访问，重复清理安全。
- 真实 RAG 指标达到已确认门槛。
- PC、平板、手机 viewport 的 Playwright 核心流程通过。
- 统一测试入口、迁移、Compose、备份和 Release Check 全部通过。
- Release Result 为 passed 后才允许创建 tag。

### 4. Git 提交建议

- `test: complete v1.1 real data acceptance`
- `test: record provider failure and recovery drills`
- `chore: verify backup restore and release gates`
- `docs: complete v1.1 postmortem and known issues`
- `release: v1.1.0`

### 5. 推荐测试范围

- 全量 Pytest、Vitest、Playwright 和 Docker 集成回归。
- 真实 OCR、Embedding、Chroma、LLM E2E。
- 备份恢复、进程重启和故障注入。
- 文件安全、跨 Project ID、上传限制和删除一致性。
- 2-4 周真实使用问题回归测试。

**发布门禁**：任一 AC-01 至 AC-12 未通过，V1.1 保持 blocked，不以 Known Issue 规避核心验收失败。

## 3. Phase 结束要求

每个 Phase 结束必须生成或更新对应模块设计文档，至少记录：

- 实际完成范围和明确未完成项。
- 测试命令、通过数量、跳过数量和环境。
- Review 发现与修复结果。
- 新增技术债及清理条件。
- 是否满足下一 Phase 入口门禁。

建议文档命名：`docs/modules/v1.1-phase<N>-design.md`。

## 4. Git 与 Review 策略

- Phase 0 先整理 V1 候选基线，禁止把历史实现与 V1.1 Project 迁移混在同一提交。
- 每个提交保持可构建，Schema、Repository、API、UI 和测试按可审阅粒度拆分。
- 数据迁移提交必须包含升级与回滚测试。
- 前端重构不得和产品行为修改混在一个大提交中。
- Phase 合并前执行专项测试和全量快速回归；Phase 6-7 执行真实环境门禁。

## 5. V1.1 明确不做

- 用户注册、登录、邀请和权限系统
- 多用户、跨设备同步和公网部署
- Redis、Celery、消息队列和多 Worker
- Hybrid Search、Rerank 和 LLM Query Rewrite
- Agent、知识图谱、自动掌握度和学习计划
- PPT、Word、图片等新文件类型
- 共享项目、团队协作、支付和公开运营

如果开发过程中出现上述需求，只记录到 V2 Backlog，不修改 V1.1 Phase 范围。

## 6. V1.1 完成定义

V1.1 只有同时满足以下条件才算完成：

1. 服务端 Project 成为唯一项目事实来源。
2. UI 不展示演示数据或不可用功能。
3. 默认项目级检索和通用知识主动回答闭环可用。
4. 构建报告、会话和 Note 管理达到 PRD 验收标准。
5. 三个 viewport 的核心流程通过。
6. 测试环境可从干净环境复现。
7. 真实 RAG 指标、故障演练和备份恢复有执行证据。
8. Release Check 为 passed，并完成 V1.1 Postmortem。
