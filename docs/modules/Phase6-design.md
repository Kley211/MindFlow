# MindFlow Phase6 聊天、引用验证与问答笔记设计

- **文档版本**：v1.0
- **生成日期**：2026-08-29
- **对应阶段**：RoadMap Phase 6：聊天、引用验证与问答笔记
- **实现状态**：Phase6 后端、前端聊天体验、Note UI、浏览器端 SSE 和自动化验收已完成
- **阶段门禁**：需求、接口、测试、实现、编码、测试执行和 Review 已完成

## 1. 背景与目标

Phase6 将 Phase5 的 RAG Query Pipeline 包装为项目作用域聊天工作流，提供会话、消息历史、Citation 展示、安全 PDF 打开/页码跳转和问答 Note 持久化。

核心用户路径：

`创建/选择会话 -> 提问 -> 查看回答 -> 查看 Citation -> 打开安全文件流并跳转页码 -> 保存为 Note`

## 2. 需求分析

本阶段必须保持以下边界：

1. 所有会话、消息和 Note 都按 `project_id` 过滤。
2. 前端只展示后端验证后的 Citation，不自行推断页码或文件路径。
3. 历史消息和 Note 保存 Citation 快照，Document 删除后不得静默改写历史。
4. 通用知识和证据不足消息没有知识库 Citation。
5. PDF 读取复用 Phase2 的安全 Document content 接口。
6. 流式和非流式消息使用相同的 RAG 领域服务和持久化策略。

Phase6 不包含认证、多用户、复杂实时协作、Hybrid Search、Reranker、Agent、消息队列或完整 Note 分类系统。

## 3. 接口设计

### 3.1 会话

- `POST /api/v1/projects/{project_id}/chat/sessions`
- `GET /api/v1/projects/{project_id}/chat/sessions`
- `GET /api/v1/projects/{project_id}/chat/sessions/{session_id}`

会话列表按 `updated_at DESC, id DESC` 返回；跨项目 session 访问统一 404。

### 3.2 消息

- `GET /api/v1/projects/{project_id}/chat/sessions/{session_id}/messages`
- `POST /api/v1/projects/{project_id}/chat/sessions/{session_id}/messages`
- `POST /api/v1/projects/{project_id}/chat/sessions/{session_id}/messages/stream`

非流式接口返回完整 QueryResponse。流式接口返回 SSE 事件：

`message_started -> delta* -> citation* -> message_completed`

异常使用安全的 `error` 事件，不输出内部异常详情。

### 3.3 Note

- `POST /api/v1/projects/{project_id}/chat/notes`
- `GET /api/v1/projects/{project_id}/chat/notes`
- `GET /api/v1/projects/{project_id}/chat/notes/{note_id}`

创建 Note 请求包含 `source_message_id`。服务端只接受 assistant message，并复制 question、answer 和 Citation 快照。

### 3.4 文件和 Citation

复用：

`GET /api/v1/projects/{project_id}/documents/{document_id}/content`

前端使用 Citation 的 `document_id` 和 `page_number`，通过安全文件流加载 PDF，并使用 `#page=<page_number>` 跳转。不处理 file key 或物理路径。

## 4. 实现方案

### 4.1 后端模块

新增 `apps/api/app/chat/`：

- `service.py`：会话、消息历史和 Note 服务。
- `schemas.py`：请求/响应 DTO。
- `router.py`：REST 和 SSE 路由。
- `errors.py`：稳定 Chat/Note 错误码。

扩展 `ChatSessionRepository`、`ChatMessageRepository` 和 `NoteRepository`，增加项目过滤、消息回查和 Note 幂等查询。

### 4.2 数据库迁移

新增 `migrations/versions/0006_phase6_chat_notes.py`，为 `(project_id, source_message_id)` 建立 `source_message_id IS NOT NULL` 的唯一索引。

现有 `ON DELETE SET NULL` 保留，因此消息删除后 Note 的快照字段继续可读。

### 4.3 事务边界

- RAG 外部调用在数据库事务之外执行。
- User/Assistant Message 在同一短事务中提交。
- Note 单独事务保存。
- 唯一索引冲突返回已有 Note，重复保存幂等。
- 持久化失败不留下半条消息或半条 Note。

### 4.4 前端

当前前端实现包括：

- 项目 ID 输入和项目切换。
- 会话列表、新建会话和切换会话。
- 消息历史、模式选择和浏览器端 SSE 增量提问。
- Citation 文件名和页码展示。
- 安全 PDF iframe 和页码片段跳转。
- 加载、空状态、错误和证据不足提示。

前端代码位于 `apps/web/src/main.tsx` 和 `apps/web/src/styles.css`，保持无额外 UI 框架依赖。

## 5. 安全与历史可解释性

1. 项目、session、message 和 Note 的归属由后端校验。
2. Citation 的 Document ID、页码和字符范围来自服务端快照。
3. 文件删除后历史消息和 Note 不被重写；重新打开文件时显示不可用状态。
4. SSE 错误事件只发送稳定错误码和安全消息。
5. 不向客户端返回 file key、物理路径、API Key 或 Provider 原始响应。

## 6. 测试设计与执行

新增 `tests/phase6/test_chat_contracts.py`，覆盖：

- MessageResponse Citation 快照保留。
- NoteCreateRequest UUID 校验。
- ChatError 稳定错误码。
- source message 被删除后 Note 快照仍可读。

已执行：

- Phase6 专项测试：`4 passed`
- Phase1-6 Docker/PostgreSQL 全量测试：`124 passed`
- Ruff：通过
- Ruff format check：通过
- Mypy：`64 source files` 无问题
- 前端 Vitest：无测试文件，按 `--passWithNoTests` 正常退出
- 前端 ESLint：通过
- 前端 TypeScript/Vite Build：通过
- Playwright 核心 Citation/PDF 流程：`1 passed`
- Docker Compose 配置检查：通过
- Python compileall：通过
- Alembic 升级、重复升级、降级/重升级和 `alembic check`：通过

现有 Starlette/httpx 弃用警告来自第三方依赖，不影响当前行为。

## 7. Review 结果

Review 覆盖 RoadMap 验收项、项目隔离、Note 幂等、Citation 快照、PDF 文件安全、SSE 错误泄露和前端构建。

已修复：

1. 全空白会话标题现在回退为 `New conversation`，避免数据库非空约束错误。
2. SSE 兜底错误不再直接暴露异常文本。
3. Note `source_message_id` 增加唯一索引，防止重复保存。
4. 后端 Chat/Note API 和前端核心聊天工作区已通过静态检查和构建。

## 8. 已知限制

1. 尚未引入认证和多用户权限模型，项目 ID 仍由调用方提供。
2. PDF 页码跳转依赖浏览器内置 PDF 查看器对 URL 片段的支持。
3. 当前项目没有独立 Project 表，继续沿用 `project_id` 业务作用域模型。

## 9. 验收结论

Phase6 已完成会话、消息历史、SSE 增量问答、Citation 快照、安全 PDF 访问、页码跳转、Note 列表与保存反馈。后端质量门禁、前端构建、Playwright 流程和真实 PostgreSQL migration smoke 均已通过。

## 10. Phase7 入口条件

Phase6 入口条件已满足。Phase7 可继续围绕跨阶段发布门禁、认证接入、可观测性和更完整的端到端覆盖进行规划。
