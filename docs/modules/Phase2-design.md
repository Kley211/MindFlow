# MindFlow Phase2 项目作用域资料上传 API 设计

- **文档版本**：v1.0
- **生成日期**：2026-08-29
- **对应阶段**：RoadMap Phase 2：项目与资料上传 API
- **实现状态**：已完成
- **阶段门禁**：需求、接口、测试、实现、编码、测试执行和 Review 均已完成

## 1. 背景与目标

Phase2 在 Phase1 PostgreSQL 事实层和安全文件存储之上提供项目作用域的资料上传、查询和读取能力。

本阶段目标：

1. 支持 PDF、Markdown 和 TXT 文件的项目作用域上传。
2. 在读取过程中执行单文件硬字节限制，不先将完整请求加载到内存。
3. 校验扩展名、声明 MIME、内容结构、文本编码和 PDF 页数。
4. 执行单项目文件数、总字节数和 PDF 总页数额度。
5. 原子创建 Document 和 Pending `document_job`，返回异步处理语义。
6. 按 checksum 实现明确、稳定的重复上传状态矩阵。
7. 提供文档列表、文档状态和安全文件流读取接口。
8. 保持物理路径和 `file_key` 对 API 客户端不可见。
9. 使用真实 PostgreSQL 和 Linux 文件系统验证并发、事务和安全边界。

## 2. 范围

### 2.1 Phase2 包含

- `POST` 项目文档上传接口。
- `GET` 项目文档列表接口。
- `GET` 项目文档详情和任务状态接口。
- `GET` 文档内容流接口。
- PDF、Markdown、TXT 类型和内容校验。
- 100 MiB 单文件上限。
- 单项目 20 个未删除文档上限。
- 单项目 1 GiB 未删除文档总字节上限。
- 单项目 2000 PDF 页上限。
- checksum 去重和任务复用、完成复用、重新排队行为。
- PostgreSQL 项目级事务 advisory lock。
- 暂存文件、原子发布、数据库失败补偿和未知提交结果保护。
- 完整响应和单段 HTTP Range 响应。
- Phase2 独立 Docker/PostgreSQL/Linux 测试入口。

### 2.2 Phase2 不包含

- `projects` 表和项目 CRUD。
- RoadMap 中“最多 5 个项目”的强制执行。
- 用户、租户、登录、权限和分享系统。
- 文档删除、恢复和重新构建 API。
- PDF 文本提取、扫描件识别和 OCR Worker。
- Chunk、Embedding、Chroma 写入和 RAG。
- Redis、Celery、外部消息队列和多 Worker 协调。
- `document_job` 领取、重试和状态推进循环。

`project_id` 继续作为调用方提供的 UUID 作用域，不建立 `projects` 外键。

## 3. 核心设计决策

| 决策 | 结论 |
|---|---|
| HTTP 前缀 | `/api/v1/projects/{project_id}/documents` |
| 上传解析 | 使用 `Request.stream()` 和 `python-multipart` 低层解析器 |
| FastAPI `UploadFile` | 不使用，避免框架先完整接收文件后才执行限制 |
| 文件校验 | 扩展名、声明 MIME 和真实内容联合判断 |
| 文本编码 | 仅接受 UTF-8 或 UTF-8 BOM |
| PDF 实现 | `pypdf` 严格结构解析 |
| 文件持久化 | 先暂存并计算 SHA-256，再在事务内原子发布 |
| 幂等键 | 同项目、同 checksum、未删除 Document |
| 并发额度 | PostgreSQL transaction advisory lock |
| 任务语义 | 新上传或重新排队创建 Pending `document_job` |
| 文件读取标识 | 仅接受 `project_id + document_id` |
| Range | 支持一个 `bytes` Range，不支持多段响应 |
| API 隐私 | 不返回 checksum、`file_key`、存储根目录或物理路径 |
| Worker | Phase2 只创建任务，不消费任务 |

## 4. 额度与配置

### 4.1 默认额度

| 额度 | 默认值 | 统计范围 |
|---|---:|---|
| 单文件字节数 | 104857600，100 MiB | 当前上传文件内容 |
| 单项目文件数 | 20 | 状态不是 `deleted` 的 Document |
| 单项目总字节数 | 1073741824，1 GiB | 状态不是 `deleted` 的 Document |
| 单项目 PDF 页数 | 2000 | 状态不是 `deleted` 的 Document 的非空 `page_count` |

边界采用“等于允许，大于拒绝”的规则。

### 4.2 环境变量

| 环境变量 | 默认值 | 用途 |
|---|---:|---|
| `UPLOAD_MAX_FILE_BYTES` | `104857600` | 单文件硬字节限制 |
| `UPLOAD_CHUNK_BYTES` | `1048576` | 校验和下载流的读取块大小 |
| `UPLOAD_MAX_FILENAME_BYTES` | `255` | NFC 规范化后的 UTF-8 文件名字节上限 |
| `PROJECT_MAX_FILES` | `20` | 单项目未删除文档上限 |
| `PROJECT_MAX_BYTES` | `1073741824` | 单项目未删除文档总字节上限 |
| `PROJECT_MAX_PAGES` | `2000` | 单项目 PDF 总页数上限 |

multipart 请求允许固定 64 KiB 协议开销。请求总量超过“文件上限 + 64 KiB”时立即中断，防止结束边界后的无限附加数据继续占用连接。

## 5. 支持的文件类型

### 5.1 PDF

接受条件：

- 扩展名为 `.pdf`。
- 声明 MIME 为 `application/pdf` 或 `application/octet-stream`。
- 文件前 5 字节为 `%PDF-`。
- `pypdf` 可以按严格模式解析结构。
- PDF 未加密。
- 至少包含一页。

规范化后的服务端 MIME 为 `application/pdf`，Document 类型为 `pdf`。

### 5.2 Markdown

接受扩展名：

- `.md`
- `.markdown`

接受声明 MIME：

- `text/markdown`
- `text/plain`
- `application/octet-stream`

内容必须是 UTF-8 或 UTF-8 BOM，不能为空，不得包含 NUL，并拒绝明显的二进制控制字符分布。

规范化后的服务端 MIME 为 `text/markdown`，Document 类型为 `markdown`。

### 5.3 TXT

接受条件：

- 扩展名为 `.txt`。
- 声明 MIME 为 `text/plain` 或 `application/octet-stream`。
- 内容是 UTF-8 或 UTF-8 BOM。
- 去除空白语义后仍有可见字符。
- 不包含 NUL 或明显的二进制控制字符分布。

规范化后的服务端 MIME 为 `text/plain`，Document 类型为 `text`。

### 5.4 MIME 信任边界

客户端 MIME 只用于一致性校验，不能单独决定文件类型。`application/octet-stream` 仅在扩展名和内容均通过相应校验时接受。

## 6. 文件名安全

上传文件名执行以下处理：

1. 使用 Unicode NFC 规范化。
2. 去除首尾空白。
3. 拒绝空字符串、`.` 和 `..`。
4. 拒绝 `/` 和 `\`。
5. 拒绝 Unicode 控制字符。
6. 拒绝超过配置字节数的 UTF-8 文件名。
7. 只将规范化文件名保存为显示元数据，不用于文件系统路径。

内容下载使用安全 ASCII 回退文件名，并通过 RFC 5987 `filename*` 百分号编码返回原始 Unicode 文件名。

## 7. HTTP 接口

### 7.1 上传文档

```text
POST /api/v1/projects/{project_id}/documents
Content-Type: multipart/form-data
field: file
```

规则：

- 每个请求必须且只能包含一个名为 `file` 的文件 part。
- 不接受额外表单字段。
- 上传读取、哈希和大小统计均采用流式处理。
- 新 Document 与 Pending Job 在同一数据库事务中创建。

响应字段：

| 字段 | 说明 |
|---|---|
| `disposition` | 本次上传的处理结果 |
| `document` | 对外可见的 Document 元数据 |
| `job` | 新建或复用的活动 Job；完成复用时为空 |

状态码：

- `202 Accepted`：`created`、`active_reused` 或 `requeued`。
- `200 OK`：`completed_reused`。

### 7.2 文档列表

```text
GET /api/v1/projects/{project_id}/documents
```

返回：

- `items`：当前项目所有未删除 Document，按创建时间倒序。
- `total`：当前返回的 Document 数量。
- 每项包含可选 `active_job`。

Phase2 项目上限为 20 个未删除文档，因此本阶段不增加分页协议。

### 7.3 文档详情与状态

```text
GET /api/v1/projects/{project_id}/documents/{document_id}
```

返回：

- `document`
- `active_job`
- `latest_job`

不存在、已删除或属于其他项目的文档统一返回 `404 DOCUMENT_NOT_FOUND`，避免跨项目信息泄漏。

### 7.4 文档内容

```text
GET /api/v1/projects/{project_id}/documents/{document_id}/content
```

完整读取：

- 状态码 `200 OK`。
- `Content-Length` 为真实文件大小。
- `Accept-Ranges: bytes`。
- `Content-Disposition: inline`。
- `X-Content-Type-Options: nosniff`。

单段 Range：

- 支持 `bytes=start-end`。
- 支持 `bytes=start-`。
- 支持 `bytes=-suffix_length`。
- 返回 `206 Partial Content` 和 `Content-Range`。
- 超出文件结尾的 end 会收敛到最后一个字节。

以下请求返回 `416 RANGE_NOT_SATISFIABLE`：

- 非 `bytes` 单位。
- 缺失或非法数字。
- 起点超出文件大小。
- 终点小于起点。
- 零长度 suffix。
- 多段 Range。

数据库记录存在但文件缺失、不可读、被替换为符号链接或大小与数据库不一致时返回 `503 DOCUMENT_FILE_UNAVAILABLE`。

## 8. 对外 DTO

### 8.1 Document

对外字段：

- `id`
- `project_id`
- `original_filename`
- `mime_type`
- `document_type`
- `file_size_bytes`
- `page_count`
- `processing_status`
- `created_at`
- `updated_at`

明确不返回：

- `checksum`
- `file_key`
- 存储根目录
- 临时文件名
- 物理路径

### 8.2 Job

对外字段：

- `id`
- `document_id`
- `status`
- `attempt_count`
- `started_at`
- `finished_at`
- `created_at`
- `updated_at`

错误信息不通过 Phase2 Job DTO 返回，避免未经分类的内部处理错误泄漏。

## 9. 重复上传状态矩阵

重复判断条件为同一 `project_id`、同一 SHA-256 checksum 且 Document 状态不是 `deleted`。

| Document 状态 | 活动 Job | HTTP | `disposition` | 行为 |
|---|---|---:|---|---|
| 任意未删除状态 | Pending/Processing | 202 | `active_reused` | 复用现有 Document 和活动 Job |
| `completed` | 无 | 200 | `completed_reused` | 复用已完成 Document，不创建 Job |
| `uploaded` | 无 | 202 | `requeued` | 创建新 Pending Job |
| `partial` | 无 | 202 | `requeued` | 状态重置为 `uploaded`，创建 Pending Job |
| `failed` | 无 | 202 | `requeued` | 状态重置为 `uploaded`，创建 Pending Job |
| `processing` | 无 | 409 | 不适用 | 判定为状态冲突 |
| `deleted` | 忽略 | 202 | `created` | 允许创建新的 Document 和 Job |

数据库部分唯一索引继续保证同项目同 checksum 的未删除 Document 唯一。

## 10. 上传处理流程

```text
HTTP request stream
  -> validate multipart boundary and single file part
  -> write exclusive staging file
  -> calculate SHA-256 and exact byte count
  -> validate filename, extension, MIME and content
  -> begin PostgreSQL transaction
  -> acquire project advisory lock
  -> apply duplicate state matrix
  -> aggregate project quota
  -> atomically publish staged file
  -> insert Document
  -> insert Pending document_job
  -> commit
  -> return 202 or 200
```

同步上传请求只做接收、校验和排队，不执行解析、OCR、Chunk 或 Embedding。

## 11. 并发与事务

### 11.1 项目 advisory lock

上传事务在去重和额度计算前执行：

```text
pg_advisory_xact_lock(hashtextextended(project_id::text, 0))
```

同一项目的并发上传会串行执行额度检查和 Document 创建，不同项目仍可并发。

该锁解决以下竞态：

- 两个上传同时认为文件数仍低于 20。
- 两个上传同时认为总字节数仍低于 1 GiB。
- 两个上传同时认为 PDF 总页数仍低于 2000。
- 两个相同 checksum 上传同时尝试创建 Document 或活动 Job。

### 11.2 原子数据库写入

新上传的 Document 和 Pending Job 使用同一个 Unit of Work：

1. 添加 Document。
2. `flush` 获取并验证 Document ID。
3. 添加 Pending Job。
4. `flush` 验证约束。
5. `commit` 一次提交。

任一步失败都回滚数据库事务，不允许只存在 Document 而没有初始 Job。

### 11.3 IntegrityError

唯一约束或活动 Job 约束发生并发冲突时，API 返回：

- HTTP `409`
- `DOCUMENT_STATE_CONFLICT`

已经发布但未被数据库拥有的文件会进入补偿删除流程。

## 12. 暂存与文件发布

### 12.1 暂存写入

暂存文件位于：

```text
STORAGE_ROOT/tmp/upload.<uuid>.tmp
```

写入属性：

- 使用 `O_CREAT | O_EXCL` 独占创建。
- Linux 上使用 `O_NOFOLLOW`。
- 权限为 `0600`。
- 每个块写入前检查累计字节数。
- 同步计算 SHA-256。
- 完成时执行 flush 和 fsync。

上传中断、格式失败、额度失败或 multipart 失败时删除暂存文件。

### 12.2 原子发布

目标路径继续采用 Phase1 布局：

```text
STORAGE_ROOT/files/<file_key 前两位>/<file_key>
```

发布使用排他硬链接：

- 不覆盖已有目标。
- 目标冲突时抛出 `FileKeyCollision`。
- 发布后同步目标目录。
- 发布成功后删除临时目录项。

### 12.3 数据库失败补偿

文件发布后数据库失败时：

1. 通过新的 Unit of Work 查询 `file_key` 是否已被 Document 拥有。
2. 明确确认没有数据库所有者时删除文件。
3. 数据库查询本身失败时保留文件。

最后一条用于处理“提交结果未知”：宁可保留可由孤儿清理发现的文件，也不能删除可能已被成功提交的业务文件。

## 13. 错误响应

统一结构：

```text
error.code
error.message
error.details
request_id
```

主要稳定错误：

| HTTP | 错误码 | 说明 |
|---:|---|---|
| 400 | `INVALID_MULTIPART` | multipart 格式、边界或 part 非法 |
| 400 | `UPLOAD_EMPTY` | 没有文件、零字节或文本只有空白 |
| 400 | `INVALID_FILENAME` | 文件名不安全或超过限制 |
| 400 | `MULTIPLE_FILES_NOT_ALLOWED` | 一个请求包含多个文件 |
| 400 | `UPLOAD_INTERRUPTED` | 客户端在上传过程中断开 |
| 413 | `FILE_TOO_LARGE` | 文件或 multipart 总量超过上限 |
| 415 | `UNSUPPORTED_FILE_TYPE` | 请求类型或扩展名不支持 |
| 415 | `MIME_TYPE_MISMATCH` | 声明 MIME 与文件类型不一致 |
| 422 | `INVALID_PDF` | PDF magic、结构或页数非法 |
| 422 | `PDF_ENCRYPTED` | PDF 已加密 |
| 422 | `INVALID_TEXT_ENCODING` | 文本不是 UTF-8 |
| 422 | `BINARY_TEXT_FILE` | 文本包含 NUL 或明显二进制控制字符 |
| 409 | `PROJECT_FILE_LIMIT_EXCEEDED` | 项目文件数额度超限 |
| 409 | `PROJECT_BYTE_LIMIT_EXCEEDED` | 项目总字节额度超限 |
| 409 | `PROJECT_PAGE_LIMIT_EXCEEDED` | 项目 PDF 总页数额度超限 |
| 409 | `DOCUMENT_STATE_CONFLICT` | Document/Job 状态不一致或发生并发冲突 |
| 404 | `DOCUMENT_NOT_FOUND` | 文档不存在、已删除或不属于项目 |
| 416 | `RANGE_NOT_SATISFIABLE` | Range 非法或不可满足 |
| 503 | `DOCUMENT_FILE_UNAVAILABLE` | 文件缺失、不安全、不可读或大小不一致 |
| 422 | `INVALID_REQUEST` | 路径参数等请求参数校验失败 |

未处理异常继续使用 Phase0 的 `INTERNAL_ERROR` 契约，不向客户端暴露内部异常文本。

## 14. Repository 与查询扩展

Phase2 扩展 `DocumentRepository`：

- 查询同项目未删除 checksum。
- 获取和列出同项目未删除 Document。
- 获取项目级 advisory lock。
- 聚合未删除文件数、总字节数和总页数。
- 按 `file_key` 查询所有者，用于失败补偿。

扩展 `DocumentJobRepository`：

- 查询 Document 的活动 Job。
- 查询 Document 的最新 Job。
- 批量查询列表中 Document 的活动 Job。

列表查询上限由项目 20 文档额度约束，批量活动 Job 查询不会形成无界 `IN` 条件。

## 15. 数据库迁移

新增迁移：

```text
0003_job_lookup_index
```

迁移内容：

- 为 `document_jobs(document_id, created_at)` 创建 `ix_document_jobs_document_created`。
- 支持文档详情中的最新 Job 查询。
- downgrade 删除该索引。

迁移链：

```text
0001_initial_schema
  -> 0002_normalize_checks
  -> 0003_job_lookup_index
```

迁移在真实 PostgreSQL 中完成 upgrade、downgrade、再次 upgrade 和 ORM metadata drift 检查。

## 16. FastAPI 应用集成

文档服务采用惰性初始化：

- `/health` 不需要先连接 PostgreSQL 或初始化文件存储。
- 第一次访问文档接口时创建 Engine、Session Factory、Storage 和业务服务。
- 使用应用级锁防止并发请求重复初始化。
- FastAPI lifespan 结束时释放 SQLAlchemy Engine。

应用增加：

- 文档 Router。
- `DocumentApiError` 处理器。
- `RequestValidationError` 稳定错误转换。
- OpenAPI 中上传接口的 202 和完成复用 200 响应声明。

## 17. 测试设计

### 17.1 multipart 与暂存

- 单文件小块流式写入。
- 缺失文件和多个文件。
- 文件字节上限即时中断。
- 100 MiB 精确边界和多 1 字节拒绝。
- 客户端中断后的临时文件清理。
- 缺失 multipart boundary。
- 超量 multipart epilogue 中断和清理。
- 暂存哈希、大小和原子发布。

### 17.2 文件格式

- 安全和不安全文件名。
- TXT、`.md`、`.markdown` 类型矩阵。
- UTF-8 BOM 跨块解码。
- 非 UTF-8、NUL、二进制控制字符和空白文本。
- PDF magic、严格结构和页数。
- 加密 PDF 和零页 PDF。
- 扩展名与 MIME 不一致。

### 17.3 额度与并发

- 文件数精确边界和超限。
- 总字节精确边界和超限。
- PDF 总页数精确边界和超限。
- 真实 PostgreSQL 下两个并发上传争抢最后一个文件额度。
- advisory lock 后只允许一个请求成功。

### 17.4 状态矩阵与事务

- 新 Document 与 Pending Job 成功创建。
- 活动 Job 复用。
- Completed Document 复用。
- Uploaded、Partial、Failed 重新排队。
- Processing 无活动 Job 冲突。
- Deleted Document 不阻止相同 checksum 新建。
- Job 插入失败时 Document 回滚并删除已发布文件。
- 数据库结果未知时保留已发布文件。

### 17.5 API 与安全

- 列表和详情的项目隔离。
- 完整文件读取。
- 起止、开放终点和 suffix Range。
- 非法和多段 Range。
- Unicode `Content-Disposition`。
- 缺失文件返回 503。
- Linux 符号链接文件返回 503。
- 跨项目 Document ID 返回 404。
- 响应中不出现 `file_key`、checksum 或物理路径。
- 非法 UUID 使用稳定错误契约。

### 17.6 回归

- Phase0 健康检查、就绪检查和 OCR adapter 测试。
- Phase1 Repository、迁移、持久化和 Linux 文件安全测试。
- 前端 lint、TypeScript 构建和 Vitest。
- 完整 Compose 服务健康检查。
- 真实 Umi-OCR 识别。

## 18. 测试结果

### 18.1 统一 CI

命令：

```powershell
.\scripts\ci.ps1
```

结果：

- Ruff：通过。
- Ruff format check：通过，49 个 Python 文件符合格式。
- Mypy：通过，29 个源文件无类型问题。
- 前端 ESLint：通过。
- TypeScript 和 Vite build：通过。
- 本地 Pytest：`64 passed, 29 skipped`。
- Vitest：通过，当前前端无测试文件。

本地跳过项为必须在真实 PostgreSQL 或 Linux 文件系统中执行的集成测试。

### 18.2 Phase2 Docker/PostgreSQL/Linux

命令：

```powershell
.\scripts\phase2-test.ps1
```

结果：

```text
79 passed
```

该结果包含 Phase1 和 Phase2 测试，覆盖：

- PostgreSQL 16。
- Alembic 三版迁移。
- 数据库约束和 metadata drift。
- advisory lock 并发额度。
- Document 与 Job 原子性。
- Linux 硬链接发布。
- Linux 符号链接拒绝。
- 100 MiB 真实边界。
- API 和 Range 行为。

测试完成后临时容器、网络和数据卷均已清理。

### 18.3 Compose 与 OCR 回归

命令：

```powershell
.\scripts\compose-check.ps1
.\scripts\compose-smoke.ps1
```

结果：

- Compose 配置有效。
- PostgreSQL、Chroma、Umi-OCR、migrate、API、Worker 和 Frontend 正常启动。
- migrate 一次性服务执行到 `0003_job_lookup_index`。
- API 和 Worker 健康检查通过。
- 真实 Umi-OCR 识别结果：`MindFlow OCR 408`。
- 冒烟测试完成后服务栈正常清理。

### 18.4 已知测试警告

存在一条第三方 Starlette `TestClient` 弃用警告，提示未来迁移到 `httpx2`。该警告不影响当前接口行为和测试结论，后续依赖升级时处理。

## 19. 自动化命令

本地质量门：

```powershell
.\scripts\lint.ps1
.\scripts\typecheck.ps1
.\scripts\test.ps1
.\scripts\ci.ps1
```

Phase2 PostgreSQL/Linux：

```powershell
.\scripts\phase2-test.ps1
```

完整运行栈：

```powershell
.\scripts\compose-check.ps1
.\scripts\compose-smoke.ps1
```

## 20. Review 结果

Review 按以下维度执行：

- RoadMap 范围一致性。
- API 契约和状态码。
- multipart 资源边界。
- 文件类型和文件名安全。
- 项目作用域隔离。
- PostgreSQL 并发和额度原子性。
- 文件发布和数据库失败补偿。
- Range 和流关闭行为。
- 响应隐私。
- 测试覆盖和 Phase0/Phase1 回归。

Review 中发现并修复：

1. 增加 multipart 总请求开销上限，防止结束边界后的无限附加数据被持续读取。
2. 在 OpenAPI 中声明 Completed Document 复用的 `200` 响应。
3. 增加已登记文件被替换为符号链接时的 Linux 下载拒绝测试。
4. 增加超量 multipart epilogue 的中断和清理测试。

最终未发现剩余的高、中优先级问题。

## 21. 风险与限制

### 21.1 本地单用户边界

Phase2 仍面向本地单用户应用。`project_id` 是业务隔离键，不是认证或授权凭证。进入多用户部署前必须增加身份、授权和租户边界。

### 21.2 PDF 解析成本

文件大小限制控制磁盘和请求规模，但复杂 PDF 仍可能产生较高 CPU 或内存消耗。Phase3 执行实际提取和 OCR 时应继续增加超时、页级隔离和 Worker 资源限制。

### 21.3 单段 Range

Phase2 不实现 `multipart/byteranges`。多个 Range 明确返回 416，满足当前本地预览和下载需求。

### 21.4 文件系统信任

文件键、目录链、普通文件和符号链接均有检查，但存储卷仍应只挂载给 MindFlow API/Worker，不应允许不受信任的宿主进程修改。

### 21.5 无业务 Job 消费

上传成功只创建 Pending Job。文档不会在 Phase2 自动变为 Completed；解析和状态推进属于 Phase3。

## 22. 验收结论

### 22.1 已满足

- 项目作用域 PDF、Markdown、TXT 上传。
- 扩展名、MIME、PDF magic、结构、加密和页数校验。
- UTF-8、BOM、空文本和二进制文本校验。
- 100 MiB 单文件硬限制。
- 20 文件、1 GiB 和 2000 页项目额度。
- Document 与 Pending Job 原子创建。
- 完整的 checksum 重复上传状态矩阵。
- 列表、详情、状态和安全文件流接口。
- 单段 HTTP Range。
- 跨项目、路径、文件键和符号链接防护。
- PostgreSQL 并发额度保护。
- 文件发布失败补偿和未知提交结果保护。
- 本地 CI、Docker/PostgreSQL/Linux 和真实 OCR 回归。

### 22.2 明确未完成

以下不是 Phase2 遗留缺陷，而是后续 RoadMap 范围：

- 文档解析和 OCR。
- Pending Job 领取与状态推进。
- Chunk 和 Embedding。
- Chroma 索引。
- RAG、聊天、引用和笔记 API。
- 删除与重新构建 API。
- 用户认证和项目 CRUD。

### 22.3 阶段状态

Phase2 已通过开发、测试和 Review 门禁，可以进入 Phase3。

## 23. Phase3 入口条件

Phase3 应在以下边界内继续：

1. 使用 Phase2 创建的 Pending `document_job` 作为唯一业务任务入口。
2. Worker 领取任务前必须使用数据库原子状态转换，禁止仅依赖内存队列。
3. 文件读取必须继续通过 Document 和项目作用域校验，不得直接接受路径或 `file_key`。
4. PDF 文本提取和 OCR 结果必须按页保留来源信息。
5. 处理失败必须更新 Job 和 Document 状态，不得覆盖原始上传文件。
6. Phase3 不得提前引入多 Worker lease、Redis 或 Celery，除非 RoadMap 重新确认范围。
7. Phase3 必须继续执行 Phase0、Phase1 和 Phase2 全量回归。
