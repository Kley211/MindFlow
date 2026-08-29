# MindFlow Phase1 数据库与文件安全基础设计

- **文档版本**：v1.0
- **生成日期**：2026-08-28
- **对应阶段**：RoadMap Phase 1：数据库与文件安全基础
- **实现状态**：已完成
- **阶段门禁**：数据库迁移、事务、并发幂等、Linux 文件安全、持久化重启和 Phase0 回归均通过

## 1. 背景与目标

Phase1 在 Phase0 工程基线上建立 MindFlow 的持久化事实层和受控本地文件层，为 Phase2 的项目作用域上传 API 提供稳定基础。

本阶段目标：

1. 使用 PostgreSQL 建立最终 MVP 所需的六张业务表。
2. 建立 Alembic 迁移、SQLAlchemy ORM、Repository 和 Unit of Work。
3. 固化文档、任务、聊天和笔记的状态枚举与数据库约束。
4. 实现同项目、同 checksum 文档注册的幂等与并发控制。
5. 实现仅接受 opaque `file_key` 的本地文件存储。
6. 防止路径穿越、绝对路径、控制字符和符号链接逃逸。
7. 建立文件发布、数据库失败补偿和孤儿文件清理策略。
8. 通过真实 PostgreSQL 和 Linux 容器验证迁移、约束、安全和持久性。

## 2. 范围

### 2.1 Phase1 包含

- PostgreSQL 原生 UUID、Enum、JSONB 和 `TIMESTAMPTZ` 模型。
- `documents`、`chunks`、`document_jobs`、`chat_sessions`、`chat_messages`、`notes`。
- Alembic 可逆迁移和 Compose 一次性迁移服务。
- SQLAlchemy 2.x 同步模式和 Psycopg 3。
- Repository、Unit of Work 和基于期望状态的任务转换。
- 文档 checksum 幂等注册和数据库并发冲突恢复。
- 安全文件写入、读取、删除、枚举和孤儿清理。
- API/Worker 共享持久文件卷。
- PostgreSQL、Linux 文件安全和重启持久性测试环境。

### 2.2 Phase1 不包含

- `projects` 表或用户、租户、权限系统。
- 文件上传、下载、列表或删除 HTTP API。
- 文件格式、MIME、magic number、大小和项目额度校验。
- PDF 解析、OCR 任务、Chunk 生成和业务 Worker Job。
- Redis、Celery、消息队列或多 Worker 协调。
- Embedding、Chroma 写入、RAG、聊天和笔记 API。

Phase1 不新增业务 HTTP 路由。Phase0 的 `/health` 和 `/ready` 保持不变。

## 3. 核心设计决策

| 决策 | 结论 |
|---|---|
| 事实数据源 | PostgreSQL，禁止使用 SQLite 作为业务事实层 |
| ORM | SQLAlchemy 2.x 同步模式 |
| PostgreSQL Driver | Psycopg 3，连接串使用 `postgresql+psycopg` |
| 迁移 | Alembic，由 Compose `migrate` 一次性服务执行 |
| 主键 | 应用生成 UUID v4 |
| 时间 | PostgreSQL `TIMESTAMPTZ`，按 UTC 语义处理 |
| 项目作用域 | `project_id` 为 UUID，不建立 `projects` 外键 |
| 枚举 | PostgreSQL 原生 Enum |
| 结构化字段 | PostgreSQL JSONB |
| 文件标识 | 服务端生成 32 位小写 UUID hex，不使用文件名或物理路径 |
| 文件布局 | `STORAGE_ROOT/files/<前两位>/<file_key>` |
| 临时文件 | `STORAGE_ROOT/tmp` |
| 向量数据 | 仍由后续 Chroma 管理，不进入 Phase1 |

## 4. 数据模型

### 4.1 关系

```text
documents 1 -> N chunks
documents 1 -> N document_jobs
chat_sessions 1 -> N chat_messages
chat_messages 1 -> N notes (optional source, ON DELETE SET NULL)
```

### 4.2 `documents`

记录原始文档的业务元数据和安全文件引用。

主要字段：

- `id`
- `project_id`
- `original_filename`
- `mime_type`
- `document_type`
- `file_size_bytes`
- `page_count`
- `checksum`
- `file_key`
- `processing_status`
- `created_at`
- `updated_at`

约束：

- `file_size_bytes >= 0`
- `page_count` 为空或大于等于 1
- `checksum` 必须是 64 位小写 SHA-256 hex
- `file_key` 必须是 32 位小写 UUID hex
- `file_key` 全局唯一
- 未删除文档的 `(project_id, checksum)` 通过部分唯一索引保持唯一
- 状态为 `deleted` 后允许相同项目重新注册相同 checksum

### 4.3 `chunks`

记录后续解析和向量索引所需的可追溯文本单元。

主要字段包括文档 ID、页码、Chunk 序号、正文、字符范围、Embedding 状态、vector ID、模型和索引版本。

约束：

- 页码为空或大于等于 1
- Chunk 序号和字符起点非负
- `char_end >= char_start`
- `(document_id, index_version, chunk_index)` 唯一
- `vector_id` 唯一
- 删除 Document 时级联删除 Chunk

### 4.4 `document_jobs`

记录单文档构建任务状态，不实现 Phase3 的任务领取和重试循环。

约束：

- `attempt_count >= 0`
- `Processing` 必须有 `started_at` 且没有 `finished_at`
- `Pending` 不得有 `finished_at`
- `Completed` 必须有 `finished_at` 且没有错误信息
- `Failed` 必须有 `finished_at` 和错误信息
- 同一 Document 只允许一个 `Pending` 或 `Processing` 活动任务

### 4.5 `chat_sessions` 和 `chat_messages`

会话属于一个 `project_id`。消息属于会话，并保存后续 RAG 所需的回答模式、检索状态、引用快照、模型、Prompt 版本、Token 和估算成本。

约束：

- 会话标题去除首尾空白后不能为空
- 消息正文不能为空
- `citations_json` 必须是 JSON 数组
- Token 和成本非负
- 用户消息不得携带回答模式和检索状态
- 助手消息必须携带回答模式和检索状态

### 4.6 `notes`

Note 保存问题、答案和不可变引用快照，并可选关联来源助手消息。

约束：

- 问题和答案不能为空
- `citations_json` 必须是 JSON 数组
- 删除来源消息时 `source_message_id` 设置为 NULL，不删除 Note
- Note 始终保留独立的 `project_id`

## 5. 状态枚举

| 枚举 | 值 |
|---|---|
| `DocumentType` | `pdf`、`markdown`、`text` |
| `DocumentProcessingStatus` | `uploaded`、`processing`、`completed`、`partial`、`failed`、`deleted` |
| `EmbeddingStatus` | `pending`、`indexed`、`failed` |
| `DocumentJobStatus` | `Pending`、`Processing`、`Completed`、`Failed` |
| `ChatRole` | `user`、`assistant` |
| `AnswerMode` | `knowledge_base`、`general_knowledge` |
| `RetrievalStatus` | `not_applicable`、`sufficient`、`insufficient`、`failed` |

## 6. 迁移设计

迁移文件：

1. `0001_initial_schema`：创建枚举、六张表、外键、CHECK 约束、索引、部分唯一索引和更新时间触发器。
2. `0002_normalize_checks`：修正已经执行的初始迁移中 CHECK 约束的重复命名前缀。

`0002` 采用新增迁移而不是修改已执行的 `0001`，保证已存在的本地 PostgreSQL 卷可以无损升级。

`documents`、`document_jobs`、`chat_sessions` 和 `notes` 使用 PostgreSQL `set_updated_at()` 触发器维护 `updated_at`。

测试要求：

- 空库升级到 head。
- head 重复升级不产生变化。
- downgrade 到 base 后重新升级。
- ORM metadata 与数据库 head 不存在自动迁移漂移。

## 7. Repository 与事务边界

### 7.1 Repository

已实现：

- `DocumentRepository`
- `ChunkRepository`
- `DocumentJobRepository`
- `ChatSessionRepository`
- `ChatMessageRepository`
- `NoteRepository`

项目作用域实体提供显式的 `get_for_project` 或 `list_for_project` 方法。业务层不能用物理文件路径作为查询条件。

`DocumentJobRepository.transition` 使用：

```text
job_id + expected_status -> target_status
```

只有数据库当前状态与期望状态一致时更新成功，通过受影响行数返回并发结果。

### 7.2 Unit of Work

`SqlAlchemyUnitOfWork` 在进入上下文时创建 Session 和全部 Repository。

规则：

- 业务服务显式调用 `commit()`。
- 异常退出时回滚。
- 未提交上下文关闭时不持久化修改。
- `expire_on_commit=False`，提交后可继续读取已生成的对象主键和字段。

## 8. 文档注册服务

### 8.1 `DocumentRegistrationService`

输入：

- `project_id`
- 原始文件名
- MIME
- DocumentType
- `StoredFile(file_key, checksum, size_bytes)`
- 可选页数

输出：

- Document
- `created` 标志

流程：

1. 查询同项目、同 checksum 的未删除 Document。
2. 已存在时返回原 Document，`created=false`。
3. 不存在时尝试创建新 Document。
4. 并发插入触发部分唯一索引冲突时回滚当前事务。
5. 重新读取获胜事务创建的 Document 并返回。
6. 如果冲突不是 checksum 幂等冲突，则保留原始异常。

数据库唯一索引是并发正确性的最终裁决者，应用层预查询仅用于减少正常冲突。

### 8.2 `StoredDocumentRegistrationService`

组合文件发布和数据库注册：

1. 文件先完整写入受控存储并原子发布。
2. 使用 checksum 和 file_key 注册数据库元数据。
3. 重复 checksum 返回既有 Document，并删除本次新发布的冗余文件。
4. 数据库明确失败且确认 file_key 未被持有时删除文件。
5. 数据库提交结果未知或数据库不可查询时保留文件，交由后续孤儿扫描判断。

最后一条用于避免“数据库实际已提交，但客户端因连接中断误删文件”的数据丢失。

## 9. 安全文件存储

### 9.1 文件键与布局

`file_key` 只允许：

```text
^[0-9a-f]{32}$
```

因此拒绝：

- `..` 路径穿越
- 绝对路径
- 路径分隔符
- 大写 hex
- 长度错误
- 换行和其他控制字符

物理布局：

```text
STORAGE_ROOT/
├─ files/
│  └─ ab/
│     └─ ab0123456789abcdef0123456789ab
└─ tmp/
```

API 和业务对象只使用 `file_key`，不得返回或持久化物理路径。

### 9.2 原子写入

写入流程：

1. 在 `tmp` 中用独占创建打开临时文件。
2. 按 1 MiB 分块流式写入。
3. 同步计算 SHA-256 和字节数。
4. flush 并执行文件 `fsync`。
5. 使用同一文件系统内的硬链接独占发布到最终路径。
6. 目标已存在时返回 `FileKeyCollision`，绝不覆盖。
7. Linux 下同步目标目录。
8. 无论成功失败都清理临时文件。

### 9.3 符号链接防护

- 初始化时拒绝 symlink 形式的 root、files 和 tmp。
- 每次路径操作重新检查存储目录链。
- Linux 支持时使用 `O_NOFOLLOW` 打开文件。
- 只允许读取和删除普通文件。
- 枚举时跳过 symlink、非法前缀目录和非法文件键。
- Linux 容器测试验证分片目录指向根目录外时写入被拒绝。

### 9.4 文件归属

`DocumentFileService` 提供两种受控读取：

- `project_id + document_id`
- `project_id + file_key`

读取前必须验证：

- Document 存在。
- Document 属于请求项目。
- Document 未标记为 deleted。
- `file_key` 对应受控存储中的普通文件。

跨项目访问返回归属错误，不允许由调用方拼接路径读取。

## 10. 孤儿文件处理

孤儿定义：文件存储中存在，但 PostgreSQL 中没有未删除 Document 持有该 `file_key`。

Worker 首次满足依赖就绪条件时执行启动扫描：

1. 从 PostgreSQL 读取所有未删除 Document 的 file_key。
2. 枚举受控文件目录。
3. 只选择修改时间早于 `ORPHAN_MIN_AGE_SECONDS` 的无主文件。
4. 删除仍满足条件的普通文件。

默认年龄门槛为 3600 秒，用于避免删除仍处于上传或数据库提交窗口内的新文件。

Phase1 不新增孤儿审计表、事件总线或 Saga 框架。

## 11. Docker Compose

Phase1 在原六个运行服务外新增一次性 `migrate` 服务。

启动顺序：

```text
postgres healthy
    -> migrate: alembic upgrade head
        -> api / worker
```

API 和 Worker 依赖 `migrate` 成功退出。迁移失败时业务进程不会启动。

新增数据卷：

- `file_storage:/data/files`，由 API 和 Worker 共享。

持久卷包括：

- `postgres_data`
- `chroma_data`
- `file_storage`

API 和 Worker 镜像均包含 `alembic.ini` 和 migration 文件，保证迁移与运行代码来自同一构建上下文。

## 12. 测试设计

### 12.1 数据库与迁移

- 空库升级。
- 重复升级。
- downgrade/re-upgrade。
- ORM 与迁移漂移检查。
- CHECK、外键、唯一约束和部分唯一索引。
- 删除 Document 的级联行为。
- 删除来源消息后的 Note `SET NULL`。

### 12.2 Repository 与事务

- Document、Chunk、Session、Message、Note CRUD。
- 项目作用域隔离。
- Unit of Work commit 和 rollback。
- 任务期望状态转换。
- 同 Document 活动任务唯一性。

### 12.3 幂等与并发

- 同项目相同 checksum 重复注册。
- 两线程并发注册只产生一个 Document。
- 删除后允许相同 checksum 重新注册。
- 重复文件发布后的冗余文件补偿。
- 明确数据库失败时的文件补偿。
- 数据库提交结果未知时保留文件。

### 12.4 文件安全

- 路径穿越、绝对路径、非法长度、大小写和控制字符。
- 流式 SHA-256 和字节数。
- 原子发布和碰撞不覆盖。
- 失败后临时文件清理。
- 普通文件验证。
- Linux symlink 目录逃逸。
- 跨项目文件归属。
- 孤儿文件年龄门槛和清理。

### 12.5 持久性与回归

- 写入数据库标记和文件。
- 重启 PostgreSQL。
- 验证数据库记录和共享文件卷仍可读取。
- Phase0 健康检查、readiness 和真实 Umi-OCR 回归。

## 13. 测试结果

2026-08-28 最终执行结果：

| 检查 | 结果 |
|---|---|
| Ruff lint | 通过 |
| Ruff format check | 通过 |
| MyPy | 通过，21 个 Python 源文件无问题 |
| ESLint | 通过 |
| TypeScript | 通过 |
| Vite build | 通过 |
| 本地 Pytest | 25 passed，13 skipped |
| Phase1 Docker/PostgreSQL/Linux | 24 passed |
| Alembic metadata drift | 无漂移 |
| PostgreSQL 重启持久性 | 通过 |
| 文件卷重启持久性 | 通过 |
| Compose config | 通过 |
| Phase0 Compose 回归 | 通过 |
| Umi-OCR 真实识别 | `MindFlow OCR 408` |
| API `/ready` | 通过 |

本地跳过的 13 个测试是必须依赖真实 PostgreSQL 或 Linux 文件系统语义的用例，它们已在 Phase1 Docker 套件中执行。

当前存在一条 FastAPI/Starlette TestClient 与 httpx 的第三方弃用警告，不影响功能和测试结果。

## 14. 自动化命令

本地质量检查：

```powershell
.\scripts\ci.ps1
```

Phase1 隔离测试：

```powershell
.\scripts\phase1-test.ps1
```

该脚本使用独立 Compose project、PostgreSQL 卷和文件卷，执行迁移、持久性探针、数据库重启和 Linux 测试，并在结束时清理测试资源。

完整 Compose 与真实 OCR 回归：

```powershell
.\scripts\compose-smoke.ps1
```

PowerShell 检查脚本启用原生命令失败传播，Python、npm 或 Docker 返回非零退出码时脚本会失败。

## 15. Review 结果

Review 中发现并修复：

1. 数据库提交结果未知时直接删除文件，可能造成已提交 Document 指向缺失文件。修正为确认未持有后才补偿；数据库不可查询时保留文件。
2. 初始迁移的 CHECK 约束被命名约定重复加前缀。保留已执行的 `0001`，新增可逆 `0002` 修正现有数据库并消除 ORM 漂移。
3. Phase1 数据库清理 fixture 只在测试后运行。修正为测试前后均清理。
4. Compose 冒烟测试在截止时间边界成功后仍可能误报超时。新增显式通过状态。
5. PowerShell 原生命令失败最初未可靠传播。所有质量和 Compose 脚本已启用失败传播。
6. 宿主机代理环境会干扰 localhost OCR 请求。内部依赖 HTTP 调用明确禁用系统代理继承。

修复后本地 CI、Phase1 Docker、Alembic 漂移检查和真实 Compose/OCR 回归全部通过。

## 16. 风险与限制

- Phase1 文件安全基于受控本地目录和单机 Linux/Windows 文件系统语义，不是云对象存储实现。
- 文件系统与 PostgreSQL 无法形成单一 ACID 事务，采用“先原子发布文件、再提交数据库、未知结果保留文件、启动扫描清理孤儿”的保守策略。
- 启动孤儿清理只处理超过年龄门槛的文件，因此异常文件不会立即删除。
- Repository 提供底层数据访问能力；Phase2 业务服务仍必须显式执行项目作用域、文件额度和类型校验。
- Phase1 未实现业务任务领取，多 Worker 协调仍不在 MVP 当前范围。
- 第三方 TestClient 弃用警告需在上游依赖升级时处理。

## 17. 验收结论

### 17.1 已满足

- 六张 MVP 表和状态枚举已建立。
- 数据库迁移可从空库执行、重复执行、降级并重新升级。
- ORM metadata 与 migration head 无漂移。
- Repository 和事务边界已实现并验证。
- 同项目相同 checksum 的重复和并发注册保持幂等。
- 文件只能通过严格 opaque file_key 访问。
- 路径穿越、绝对路径、控制字符和 Linux symlink 逃逸被拒绝。
- 文件写入不覆盖既有目标，临时文件可清理。
- 跨项目文件访问被拒绝。
- 数据库和文件卷重启后数据仍可读取。
- Phase0 Compose、readiness 和真实 OCR 没有回归。

### 17.2 未完成项

- 无 Phase1 阻塞项。
- 上传 API、格式和额度校验属于 Phase2。
- 文档解析和业务 Job Worker 属于 Phase3。

### 17.3 阶段状态

Phase1 状态为 **Completed**。

## 18. Phase2 入口条件

Phase2 可以在以下边界内继续：

1. 使用 `StoredDocumentRegistrationService` 组合流式上传与 Document 注册。
2. API 必须只返回 `file_key` 或业务 ID，不返回物理路径。
3. 上传前增加扩展名、MIME、magic number、字节数、文件数、项目总容量和 PDF 页数限制。
4. 上传成功后创建 Pending `document_job` 并返回 `202 Accepted`。
5. 文件流读取必须通过 `DocumentFileService` 执行 project/document 归属校验。
6. 不得在 Phase2 提前引入 Redis、Celery、Embedding、RAG 或多 Worker 协调。
