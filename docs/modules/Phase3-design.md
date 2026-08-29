# MindFlow Phase3 文档解析、OCR 与单 Worker 设计

- **文档版本**：v1.0
- **生成日期**：2026-08-29
- **对应阶段**：RoadMap Phase 3：文档解析、OCR 与单 Worker
- **实现状态**：已完成
- **阶段门禁**：需求、接口、测试、实现、编码、测试执行和 Review 均已完成

## 1. 背景与目标

Phase3 消费 Phase2 上传接口原子创建的 Pending `document_job`，将 PDF、Markdown 和 TXT 转换为可供 Phase4 使用的版本化中间提取产物。

本阶段目标：

1. 使用 PostgreSQL 原子领取 Pending Job，不依赖内存队列。
2. 对 PDF 逐页判断原生文本是否可用。
3. 普通 PDF 页面直接提取文本，扫描或低质量页面调用 OCR。
4. 混合 PDF 仅对需要识别的页面调用 OCR。
5. Markdown 和 TXT 生成有序逻辑单元，且绝不调用 OCR。
6. 保留页码、提取方法、字符范围和失败页信息。
7. 将提取结果写为版本化 JSON 产物，不提前创建 Phase4 Chunk。
8. 实现有界重试、进度更新、中断恢复和明确的终态。
9. 提供手动 rebuild API，并保证失败重建不破坏旧成功产物。
10. 使用真实 Umi-OCR 扫描 PDF 验证部署、处理和重建全流程。

## 2. RoadMap 对照

| RoadMap 要求 | Phase3 实现 |
|---|---|
| PDF 可提取文本判断 | 使用 `pypdfium2` 逐页提取并按字符质量阈值分类 |
| 普通 PDF 直接解析 | 可用原生文本页不调用 OCR |
| 扫描 PDF 调用 OCRProvider | 页面渲染为 PNG 后调用 Umi-OCR，保留 Paddle fallback 配置 |
| 页面级/逻辑单元中间结果 | 写入 `phase3-extraction-v1` JSON 产物 |
| 单 Worker Job 处理 | PostgreSQL `FOR UPDATE SKIP LOCKED` 原子领取 |
| Processing/Completed/Failed | Job 和 Document 使用约束化状态推进 |
| transient 有限重试 | 默认最多 3 次总尝试，指数退避 |
| 永久错误明确失败 | schema、不可读 PDF、无文本等不重试 |
| 手动 rebuild | 新增项目作用域 rebuild API |
| 重建不破坏旧结果 | 新产物成功提交后才切换 Document 指针 |
| 崩溃恢复 | Worker 启动时将遗留 Processing Job 标记为可重建失败 |
| 真实扫描样例 | Umi-OCR 成功提取 `MindFlow OCR 408` |

## 3. 范围

### 3.1 Phase3 包含

- PDF 原生文本质量分类。
- PDF 页面渲染和 OCR 调用。
- 混合 PDF 页级分流。
- Markdown、TXT UTF-8 文本提取和逻辑单元切分。
- 文本换行、Unicode 和空白清洗。
- 页级或逻辑单元级来源信息。
- 版本化提取产物。
- Job 阶段、进度、错误和尝试次数持久化。
- 单 Worker 原子领取和处理循环。
- transient 错误有界重试。
- Worker 启动中断恢复。
- Document rebuild API。
- 成功、部分成功、完全失败和失败重建语义。
- PostgreSQL、Linux 文件系统和真实 Umi-OCR 测试入口。

### 3.2 Phase3 不包含

- Chunk 数据生成或写入。
- Token 计数和递归 Chunk 切分。
- Embedding Provider 调用。
- Chroma 读取或写入。
- 向量 ID、索引版本或向量清理。
- RAG、检索、引用、聊天和笔记接口。
- Redis、Celery 或外部消息队列。
- 多 Worker lease、心跳续租或分布式协调。
- Job 取消、暂停和优先级队列。
- 用户认证、项目 CRUD 或多租户权限。

Phase3 Worker 不依赖 Chroma 健康状态，也不导入 Chunk 模型作为处理输出。

## 4. 核心设计决策

| 决策 | 结论 |
|---|---|
| PDF 上传校验 | Phase2 继续使用 `pypdf` |
| PDF Worker 解析和渲染 | 使用 `pypdfium2` |
| PDF 库许可选择 | 不使用 AGPL/商业双许可的 PyMuPDF |
| 页面图像运行时 | Pillow |
| 默认 OCR | Umi-OCR HTTP Provider |
| OCR fallback | 保留 PaddleOCR Provider，但不默认安装 PaddleOCR |
| PDF 分类粒度 | 每页独立分类 |
| 文本中间结果 | `phase3-extraction-v1` JSON 文件 |
| 文件存储 | 复用 `SecureFileStorage` 和 32 位不透明文件键 |
| Job 领取 | PostgreSQL 行锁和 `SKIP LOCKED` |
| Worker 数量 | 单 Worker；领取逻辑仍具备并发安全性 |
| 重试 | 同一 Processing Job 内最多 3 次总尝试 |
| 重建发布 | 新文件先写入，数据库事务成功后切换指针 |
| 部分失败 | 发布真实成功内容，Job Failed，Document partial |
| 空白页 | 允许保留空页单元，但全空文档失败 |
| 失败页 | 不生成伪造文本，不生成空占位替代失败 OCR 文本 |

## 5. 配置

### 5.1 环境变量

| 环境变量 | 默认值 | 约束与用途 |
|---|---:|---|
| `WORKER_POLL_INTERVAL_SECONDS` | `5` | Worker 空闲和依赖失败轮询间隔 |
| `WORKER_MAX_ATTEMPTS` | `3` | 每个 Job 总尝试次数，范围 1-20 |
| `WORKER_RETRY_BASE_SECONDS` | `1` | transient 错误指数退避基数 |
| `WORKER_HEALTH_FILE` | `/tmp/mindflow-worker-ready` | 容器健康检查文件 |
| `PDF_NATIVE_MIN_VISIBLE_CHARS` | `20` | 原生文本最少非空白字符数 |
| `PDF_NATIVE_MAX_REPLACEMENT_RATIO` | `0.10` | Unicode replacement character 最大比例 |
| `PDF_NATIVE_MAX_CONTROL_RATIO` | `0.01` | 可疑控制字符最大比例 |
| `PDF_RENDER_SCALE` | `2.0` | OCR 页面渲染比例，范围大于 0 且不超过 8 |
| `OCR_PROVIDER` | `umi` | 主 OCR Provider |
| `OCR_FALLBACK_ENABLED` | `true` | 是否启用备用 Provider |
| `UMI_OCR_URL` | `http://umi-ocr:1224` | Umi-OCR 服务地址 |
| `OCR_TIMEOUT_SECONDS` | `30` | 单次 OCR HTTP 超时 |
| `OCR_REQUIRED` | `true` | Worker ready 是否要求 OCR 可用 |

### 5.2 重试时间

默认重试等待时间：

| 已失败尝试 | 下一次等待 |
|---:|---:|
| 第 1 次 | 1 秒 |
| 第 2 次 | 2 秒 |
| 第 3 次 | 不再重试 |

测试环境将基数设置为 0，以验证准确尝试次数而不增加测试耗时。

## 6. 组件结构

### 6.1 API 与共享领域模块

| 模块 | 职责 |
|---|---|
| `documents/extraction_models.py` | 提取单元、摘要、产物和版本定义 |
| `documents/text_cleaning.py` | Unicode、换行、空白和字符范围处理 |
| `documents/pdf_extraction.py` | PDF 原生文本分类和页面渲染 |
| `documents/extraction_artifacts.py` | 产物序列化、校验、读取和安全写入 |
| `documents/extraction_service.py` | 文件类型分流、OCR 选择和结果汇总 |
| `documents/job_service.py` | Job 领取、进度、重试、发布、失败和恢复 |
| `documents/rebuild_service.py` | 项目作用域重建排队和活动 Job 复用 |
| `documents/processing_errors.py` | 稳定内部错误码和 retryable 分类 |
| `documents/schemas.py` | 扩展 Job DTO 和 rebuild 响应 |
| `documents/router.py` | rebuild HTTP 路由 |

### 6.2 Worker 模块

| 模块 | 职责 |
|---|---|
| `worker/app/runtime.py` | 组装数据库、存储、PDF、OCR 和 Job 服务 |
| `worker/app/processor.py` | 启动恢复、领取并处理一个 Job |
| `worker/app/main.py` | 信号处理、依赖状态、健康文件和轮询循环 |

## 7. 数据库迁移

Phase3 新增迁移：

```text
0004_document_extraction_state
```

迁移支持：

- 从 `0003_job_lookup_index` 升级。
- 降级回 `0003_job_lookup_index`。
- 从空数据库重复升级到 head。
- 从已有 Phase2 数据升级。
- Alembic schema drift 检查。

### 7.1 `documents` 新字段

| 字段 | 类型 | 用途 |
|---|---|---|
| `extraction_file_key` | `varchar(32)`，nullable，unique | 当前发布的提取产物键 |
| `extraction_version` | `text`，nullable | 当前产物 schema 版本 |
| `extraction_summary_json` | `jsonb`，nullable | 页面、失败和字符数摘要 |
| `extracted_at` | timezone datetime，nullable | 当前产物发布时间 |

约束：

1. 四个提取字段必须全部为空或全部存在。
2. `extraction_file_key` 必须是 32 位小写十六进制不透明键。
3. `extraction_summary_json` 必须是 JSON object。
4. `extraction_file_key` 全局唯一。

### 7.2 `document_jobs` 新字段

| 字段 | 类型 | 默认值 | 用途 |
|---|---|---:|---|
| `current_stage` | enum | `queued` | 当前处理阶段 |
| `max_attempts` | integer | `3` | 总尝试上限 |
| `total_units` | integer | `0` | 页面或逻辑单元总数 |
| `processed_units` | integer | `0` | 已处理单元数 |
| `succeeded_units` | integer | `0` | 成功单元数 |
| `failed_units` | integer | `0` | 失败单元数 |
| `failed_pages_json` | JSONB array | `[]` | 失败 PDF 页码 |
| `error_code` | text | null | 稳定内部错误码 |
| `error_retryable` | boolean | null | 错误是否属于 transient |

约束：

- `max_attempts >= 1`。
- `0 <= attempt_count <= max_attempts`。
- 所有进度计数非负。
- `processed_units = succeeded_units + failed_units`。
- `processed_units <= total_units`。
- `failed_pages_json` 必须是 JSON array。
- Job status 与 stage 必须一致。

### 7.3 迁移旧数据

升级时根据原 Job status 回填 stage：

| Job status | 回填 stage |
|---|---|
| Pending | `queued` |
| Processing | `extracting` |
| Completed | `completed` |
| Failed | `failed` |

若旧数据的 `attempt_count` 大于默认 3，迁移使用两者最大值回填 `max_attempts`，避免新增约束阻断升级。

## 8. Job 状态与阶段

### 8.1 Status

沿用 Phase1 Job status：

- `Pending`
- `Processing`
- `Completed`
- `Failed`

### 8.2 Stage

Phase3 新增：

- `queued`
- `extracting`
- `ocr`
- `finalizing`
- `completed`
- `failed`

合法组合：

| Status | 合法 Stage |
|---|---|
| Pending | `queued` |
| Processing | `extracting`、`ocr`、`finalizing` |
| Completed | `completed` |
| Failed | `failed` |

ORM status 赋值和 Repository transition 均同步 stage，保持旧 Phase1/2 调用兼容。

## 9. Job 原子领取

领取流程在一个 PostgreSQL 事务中完成：

1. 查询最早的 Pending Job，排序键为 `created_at, id`。
2. 使用 `FOR UPDATE SKIP LOCKED` 锁定候选 Job。
3. 将 Job 更新为 Processing。
4. stage 更新为 `extracting`。
5. 设置 `started_at` 并清理旧错误字段。
6. 将 `attempt_count` 增加到 1。
7. 锁定关联 Document。
8. 初次构建将 Document 更新为 processing。
9. 已有提取产物的 rebuild 保持原 Document 稳定状态。
10. 提交事务后才执行文件解析或 OCR。

OCR HTTP 调用和 PDF 渲染期间不持有数据库事务。

## 10. 文本清洗与字符范围

清洗规则：

1. 使用 Unicode NFC 规范化。
2. 将 CRLF 和 CR 统一为 LF。
3. 去除每行尾部空白。
4. 连续三个及以上换行压缩为两个换行。
5. 去除整个单元首尾空白。
6. 不修改正文内部字符内容。

单元字符范围使用半开区间：

```text
[char_start, char_end)
```

单元之间逻辑上使用两个换行符连接，因此后续单元的 `char_start` 等于前一单元 `char_end + 2`。空白 PDF 页面可形成 `char_start == char_end` 的合法单元。

## 11. PDF 页面分类

### 11.1 原生文本可用条件

每页必须同时满足：

- 非空白可见字符数不少于 20。
- Unicode replacement character 比例不超过 0.10。
- 非换行、回车和制表符的控制字符比例不超过 0.01。

满足条件时使用 `native` 方法，不调用 OCR。

### 11.2 OCR 条件

任一条件不满足时：

1. 使用 PDFium 按配置比例渲染当前页。
2. 写入独立临时目录中的 PNG。
3. 调用 OCRProvider，并传入真实页码。
4. 校验 Provider 返回且仅返回对应页。
5. 成功结果记录方法 `ocr`。
6. 临时目录、Pillow image、bitmap、page 和 PDF document 均在 `finally` 中释放。

### 11.3 混合 PDF

页面独立分类。例如：

| 页码 | 分类 | 行为 |
|---:|---|---|
| 1 | 原生文本可用 | 直接提取 |
| 2 | 扫描页 | 渲染并 OCR |
| 3 | 原生文本可用 | 直接提取 |

该文档仅产生一次第 2 页 OCR 调用。

## 12. Markdown 与 TXT

Markdown 和 TXT：

- 从安全存储读取源文件。
- 使用 UTF-8 BOM 兼容解码。
- 按空白段落切分逻辑单元。
- 方法统一记录为 `text`。
- `page_number` 为 null。
- 永不调用 OCR。
- 清洗后没有任何单元时返回 `NO_EXTRACTABLE_TEXT`。

## 13. OCR Provider

### 13.1 Umi-OCR

Umi-OCR 请求：

- 将单页 PNG 编码为 base64。
- 调用 `/api/ocr`。
- 请求文本格式结果。
- 将 HTTP timeout 分类为 `OCR_TIMEOUT`。
- 将连接和 HTTP 服务错误分类为 `OCR_PROVIDER_UNAVAILABLE`。
- 将 JSON 或结构错误分类为 `OCR_INVALID_RESPONSE`。
- `code=100` 表示文本成功。
- `code=101` 表示合法空白页。
- 其他业务结果表示该页识别失败。

### 13.2 Paddle fallback

PaddleOCR Provider 保留延迟导入：

- 只有实际选择或 fallback 时才尝试导入 PaddleOCR。
- 默认运行镜像不安装 PaddleOCR 大型依赖。
- 主 Provider 成功时不调用 fallback。
- 主 Provider 抛错或返回失败结果时可调用 fallback。

## 14. 空页、失败页与无文本

### 14.1 空白页

OCR 明确返回空白成功时保留一个空文本页单元。这样：

- 页码顺序完整。
- 进度计数保持一致。
- 不伪造页面内容。

### 14.2 OCR 失败页

失败页：

- 写入 `failed_pages`。
- 不写入伪造文本。
- 不写入代表错误信息的正文单元。
- 不将 Provider 原始响应写入公开错误。

### 14.3 无可用文本

若所有页面和单元均无可用文本，整个处理失败并返回 `NO_EXTRACTABLE_TEXT`。不会发布只有空页的提取产物。

## 15. 提取产物

### 15.1 版本

当前版本：

```text
phase3-extraction-v1
```

### 15.2 逻辑结构

```json
{
  "header": {
    "version": "phase3-extraction-v1",
    "document_id": "uuid",
    "source_checksum": "sha256"
  },
  "units": [
    {
      "unit_index": 0,
      "page_number": 1,
      "text": "...",
      "char_start": 0,
      "char_end": 120,
      "extraction_method": "native"
    }
  ],
  "summary": {
    "total_units": 1,
    "succeeded_units": 1,
    "failed_units": 0,
    "failed_pages": [],
    "character_count": 120
  }
}
```

### 15.3 产物校验

写入和读取时验证：

- schema 版本。
- Document ID。
- 源文件 checksum。
- 单元索引连续且从 0 开始。
- 字符范围与文本长度一致。
- 单元之间恰好保留两个逻辑换行位置。
- PDF 页码严格递增且不重复。
- 文本单元只能使用 `text + page_number=null`。
- PDF 单元只能使用 `native/ocr + 正页码`。
- 失败页为排序、去重的正整数。
- 失败页与成功页不重叠。
- summary 计数和字符数与单元一致。

无效 schema 属于永久错误，不进入重试循环。

## 16. 产物发布与原子切换

发布流程：

1. 将 Job stage 更新为 `finalizing`。
2. 在内存中校验并序列化产物。
3. 使用 `SecureFileStorage` 写入新的不透明文件键。
4. 开启短数据库事务并锁定 Job 和 Document。
5. 再次确认 Job 仍为 Processing。
6. 更新 Document 的提取文件键、版本、摘要和时间。
7. 更新 Job 终态和最终进度。
8. 提交数据库事务。
9. 提交成功后删除被替换的旧提取文件。

如果数据库提交结果未知，新候选文件会保留，交由后续孤儿文件扫描根据数据库归属决定是否删除，避免误删已经提交成功的产物。

## 17. 处理结果矩阵

| 场景 | Job | Document | 提取产物 |
|---|---|---|---|
| 初次构建全部成功 | Completed | completed | 发布新产物 |
| 初次构建部分页面失败但有真实文本 | Failed | partial | 发布部分真实产物 |
| 初次构建无可用文本 | Failed | failed | 不发布 |
| 初次构建永久错误 | Failed | failed | 不发布 |
| rebuild 全部成功 | Completed | completed | 成功后替换旧产物 |
| rebuild 部分成功 | Failed | partial | 成功提交后替换为部分产物 |
| rebuild 完全失败且有旧产物 | Failed | 保持原状态 | 保留旧产物 |
| Worker 中断且无旧产物 | Failed | failed | 无产物 |
| Worker 中断且有旧产物 | Failed | 保持原状态 | 保留旧产物 |

部分成功的 Job 使用 Failed，是为了让调用方明确知道存在失败页；Document 使用 partial 表示仍有可消费的真实产物。

## 18. 重试与错误分类

### 18.1 Transient

- OCR timeout。
- OCR Provider 或网络暂时不可用。
- 源文件暂时不可读取。
- 提取产物存储写入失败。

Transient 错误在 `attempt_count < max_attempts` 时重试。

### 18.2 Permanent

- PDF 结构不可读取。
- 确定性页面渲染失败。
- OCR 返回无效结构。
- OCR 页面识别永久失败。
- 提取产物 schema 无效。
- 文档没有任何可提取文本。

Permanent 错误直接结束 Job。

### 18.3 稳定错误码

- `SOURCE_FILE_UNAVAILABLE`
- `PDF_EXTRACTION_FAILED`
- `PDF_RENDER_FAILED`
- `OCR_TIMEOUT`
- `OCR_PROVIDER_UNAVAILABLE`
- `OCR_INVALID_RESPONSE`
- `OCR_RECOGNITION_FAILED`
- `NO_EXTRACTABLE_TEXT`
- `EXTRACTION_ARTIFACT_WRITE_FAILED`
- `WORKER_INTERRUPTED`

错误消息限制为 500 字符，不包含栈信息、物理路径、Provider URL、原始响应或文档正文。

## 19. Worker 启动与恢复

Worker 循环：

1. 探测 PostgreSQL。
2. PostgreSQL 首次可用后立即构建 runtime 并执行中断恢复。
3. 中断恢复不等待 OCR ready。
4. 根据 `OCR_REQUIRED` 决定 ready 是否要求 OCR 成功。
5. ready 时写入健康文件。
6. 原子领取并处理一个 Job。
7. 无任务时按配置间隔等待。
8. 收到 SIGINT 或 SIGTERM 后删除健康文件并释放数据库引擎。

中断恢复将遗留 Processing Job 更新为：

- status：Failed。
- stage：`failed`。
- error：`WORKER_INTERRUPTED`。
- retryable：true。
- finished_at：当前时间。

有旧产物的 Document 保持原稳定状态；没有旧产物的 Document 更新为 failed。

## 20. Rebuild API

### 20.1 路由

```text
POST /api/v1/projects/{project_id}/documents/{document_id}/rebuild
```

无请求体。

### 20.2 成功响应

| HTTP | disposition | 含义 |
|---:|---|---|
| 202 | `queued` | 创建新的 Pending Job |
| 202 | `active_reused` | 文档已有 Pending 或 Processing Job |

### 20.3 错误响应

| HTTP | code | 条件 |
|---:|---|---|
| 404 | `DOCUMENT_NOT_FOUND` | 文档不存在、已删除或不属于项目 |
| 409 | `DOCUMENT_STATE_CONFLICT` | 文档状态变化且不能安全排队 |

### 20.4 并发重建

重建事务锁定项目作用域内的 Document 行：

1. 第一个请求创建 Pending Job 并返回 `queued`。
2. 并发请求等待同一 Document 行锁。
3. 锁释放后并发请求发现活动 Job。
4. 并发请求返回 `active_reused`，而不是错误 409。

数据库的单文档活动 Job 唯一索引继续作为最终一致性保护。

## 21. 对外 Job DTO

Job 响应增加：

```text
current_stage
max_attempts
progress
error
```

### 21.1 Progress

```text
total_units
processed_units
succeeded_units
failed_units
failed_pages
```

### 21.2 Error

```text
code
message
retryable
```

Pending 和成功 Job 的 `error` 为 null。DTO 不返回：

- 源文件 `file_key`。
- 提取产物 `extraction_file_key`。
- checksum。
- 存储根目录。
- 临时目录或物理路径。

## 22. 文件存储与孤儿清理

Phase3 继续使用 Phase1 `SecureFileStorage`：

- 文件键为 32 位小写十六进制。
- 目录按文件键前两位分片。
- 写入使用同文件系统临时文件和硬链接发布。
- 打开时拒绝符号链接和非普通文件。
- 临时文件在成功和异常路径均清理。

文件归属集合扩展为：

- Document 原始 `file_key`。
- Document 当前 `extraction_file_key`。

已被新版本替换但未能立即删除的旧产物，以及数据库提交失败留下的候选文件，可在达到最小年龄后由孤儿扫描清理。

## 23. 安全与隐私

### 23.1 路径边界

- Worker 不接受客户端路径。
- Worker 只使用数据库中的不透明文件键。
- 源文件通过安全 open 复制到独立临时目录。
- Linux 符号链接源文件被拒绝。
- PDF 页面临时目录使用随机系统临时路径并自动销毁。

### 23.2 内容边界

- 失败 OCR 页面不写伪造正文。
- Provider 原始响应不进入 API。
- 文档正文不进入 Job error。
- API 不返回提取产物文件键或物理地址。

### 23.3 项目作用域

Rebuild 使用 `project_id + document_id` 查询和行锁。跨项目请求返回 404，不暴露文档是否在其他项目存在。

## 24. 测试设计

### 24.1 文本和产物

- Unicode、CRLF 和空白行清洗。
- 逻辑单元字符范围。
- 空白 PDF 页单元。
- 版本、Document ID 和 checksum。
- 单元索引和字符范围。
- PDF 页码排序和去重。
- extraction method 与 page_number 组合。
- failed pages 和 summary 一致性。
- 无效 schema 不重试。

### 24.2 PDF 与 OCR

- 原生文本阈值。
- 普通 PDF 零 OCR 调用。
- 扫描 PDF OCR。
- 混合 PDF 只 OCR 指定页。
- OCR 空白成功。
- OCR 页面失败。
- OCR timeout。
- OCR 无效 JSON。
- Provider 返回错误页码。
- fallback 行为。
- 页面渲染异常后的临时文件清理。
- Linux 源文件符号链接拒绝。

### 24.3 Job 与事务

- 并发 Job 原子领取且不重复。
- 尝试次数准确限制为 3。
- 永久错误只执行 1 次。
- 进度计数约束。
- 成功、部分成功和完全失败终态。
- 首次构建失败状态。
- rebuild 失败旧产物保留。
- Worker 中断恢复。
- 数据库未知提交结果保护。

### 24.4 Rebuild API

- 新 Job 排队。
- 活动 Job 复用。
- 项目作用域 404。
- 状态冲突 409。
- 两个并发 rebuild 返回一个 `queued` 和一个 `active_reused`。
- 响应不泄露文件键和路径。

### 24.5 迁移与回归

- `0004` upgrade。
- upgrade 幂等。
- downgrade 和 re-upgrade。
- Alembic drift check。
- Phase0、Phase1 和 Phase2 全量回归。

### 24.6 真实 OCR 门禁

真实门禁步骤：

1. 生成仅包含位图的扫描 PDF。
2. 文本内容为 `MindFlow OCR 408`。
3. 通过 Phase2 API 上传并创建 Pending Job。
4. 使用真实 Worker 和 Umi-OCR 处理。
5. 验证 Job Completed 和 Document completed。
6. 读取提取产物并验证识别文本。
7. 调用 rebuild API。
8. 验证处理前旧产物键不变。
9. Worker 完成 rebuild。
10. 验证成功后切换为新产物。

## 25. 测试结果

### 25.1 本地 Python

命令：

```powershell
.\.venv-win\Scripts\python.exe -m pytest -q
```

最终结果：

```text
77 passed, 38 skipped
```

跳过项是需要 PostgreSQL 或 Linux 文件系统语义的测试，由容器门禁实际执行。

### 25.2 前端与静态质量

结果：

- Ruff check：通过。
- Ruff format check：通过。
- Mypy：39 个源文件无问题。
- 前端 ESLint：通过。
- TypeScript `tsc --noEmit`：通过。
- Vite production build：通过。
- 前端测试：通过，当前没有测试文件。
- Compose 主配置和测试配置：通过。
- `git diff --check`：通过。

### 25.3 Linux/PostgreSQL

命令：

```powershell
.\scripts\phase3-test.ps1
```

最终结果：

```text
101 passed
```

覆盖 Phase1、Phase2、Phase3、迁移升级/降级、约束、并发和 Linux 文件系统安全测试。

### 25.4 真实 Umi-OCR

结果：

```text
Phase3 real OCR smoke passed: MindFlow OCR 408
```

真实流程同时验证 rebuild 前旧产物保持和成功后的原子切换。

### 25.5 已知测试警告

存在第三方 Starlette `TestClient` 弃用警告，建议未来依赖升级时迁移到 `httpx2`。该警告不影响当前行为和验收结论。

### 25.6 测试环境处理记录

Docker Desktop 曾出现 BuildKit 父快照丢失。处理范围仅限本阶段生成的两个测试镜像：

- `mindflow-phase3-test-phase3-test`
- `mindflow-phase3-test-phase3-real`

删除后使用无缓存重建恢复。未删除业务镜像或项目数据，测试容器、网络和卷均由脚本在结束时清理。

## 26. 自动化命令

本地测试：

```powershell
.\scripts\test.ps1
```

质量门：

```powershell
.\scripts\lint.ps1
.\scripts\typecheck.ps1
.\.venv-win\Scripts\python.exe -m ruff format --check apps tests scripts migrations
```

Phase3 PostgreSQL/Linux/真实 OCR：

```powershell
.\scripts\phase3-test.ps1
```

Compose 配置：

```powershell
docker compose -f deploy\compose.yml config --quiet
docker compose -f deploy\compose.test.yml config --quiet
```

## 27. Review 结果

Review 维度：

- RoadMap 范围一致性。
- PDF/OCR 页级分流。
- 失败页真实性。
- Job 状态和数据库约束。
- 原子领取和事务长度。
- transient/permanent 分类。
- 重试上限。
- 崩溃恢复。
- rebuild 并发和旧产物保护。
- 提取产物 Phase4 契约。
- 文件资源释放和符号链接安全。
- API 隐私。
- Phase0-2 回归。

Review 中发现并修复：

1. 并发 rebuild 原本可能返回 409；增加 Document 行锁后稳定返回 `queued + active_reused`。
2. Worker 中断恢复原本等待 OCR ready；调整为 PostgreSQL 可用后立即恢复。
3. 提取产物原本只验证索引和字符长度；增加页码、方法、失败页和摘要一致性校验。
4. 无效产物 schema 原本被包装为 retryable 写入错误；调整为永久错误。
5. PDFium document、page、text page、bitmap 和 Pillow image 原本可能在中途异常时延迟释放；增加显式 `finally` 关闭。

Review 修复后重新执行完整 Linux/PostgreSQL 和真实 OCR 门禁，结果为 101 passed 且真实 OCR/rebuild 通过。

最终未发现剩余高、中优先级问题。

## 28. 风险与限制

### 28.1 单 Worker

当前部署只运行一个 Worker。数据库领取已经使用 `SKIP LOCKED`，但没有 lease、续租或多 Worker 运维协议。扩大并发前必须重新设计可见性超时和幂等边界。

### 28.2 OCR 排版质量

Phase3 保存 Provider 返回的纯文本，不重建表格、公式或复杂页面布局。Phase4 Chunk 和后续检索质量可能受 OCR 排版误差影响。

### 28.3 原生文本阈值

20 字符和质量比例是初始经验值。短标题页可能进入 OCR；具有足够字符但语义乱码的页面也可能被判为原生文本。后续应基于真实资料集调整。

### 28.4 PDF 资源成本

页面以 2.0 比例渲染。高分辨率或大量扫描页仍可能产生显著 CPU 和内存消耗。当前限制依赖 Phase2 文件和页数额度，没有每 Job CPU/内存配额。

### 28.5 OCR ready 策略

默认 `OCR_REQUIRED=true` 时，Worker 恢复中断 Job 后仍会等待 OCR ready 才消费新 Job。将其设置为 false 可允许非 OCR 文档继续处理，但扫描 PDF 仍可能因 Provider 不可用失败。

### 28.6 无取消接口

Phase3 不提供 Job 取消或优先级。正在执行的单次 OCR 请求只能由 Provider timeout 或 Worker 终止结束。

### 28.7 本地单用户边界

`project_id` 仍是业务作用域，不是认证凭证。进入多用户环境前必须增加身份和授权。

## 29. 验收结论

### 29.1 已满足

- 普通 PDF 原生提取且不调用 OCR。
- 扫描 PDF 使用真实 OCR Provider。
- 混合 PDF 只 OCR 所需页面。
- Markdown/TXT 不调用 OCR。
- 空白页和全空文档语义明确。
- OCR 失败页不生成伪造文本。
- 页码、方法、字符范围和失败页可追溯。
- 版本化 Phase4 中间产物。
- PostgreSQL 原子 Job 领取。
- 默认 3 次总尝试上限。
- transient 和 permanent 错误分类。
- Worker 启动恢复。
- 手动 rebuild API。
- 并发 rebuild 活动 Job 复用。
- 失败 rebuild 保留旧成功产物和稳定 Document 状态。
- 新产物成功后原子切换。
- API 不泄露文件键或路径。
- 无 Chunk、Embedding 或 Chroma 提前实现。
- Phase0-2 全量回归。
- 真实扫描 PDF 成功提取 `MindFlow OCR 408` 并完成 rebuild。

### 29.2 明确未完成

以下属于后续 RoadMap，而非 Phase3 缺陷：

- 页面优先递归 Chunk。
- Token 预算和 overlap。
- Embedding 批处理。
- Chroma 向量写入和 metadata。
- 确定性 vector ID 和索引版本。
- 向量部分失败清理。
- RAG 检索、证据策略、拒答和引用。
- 多 Worker lease 和外部队列。

### 29.3 阶段状态

Phase3 已通过需求、接口、测试、实现、编码、测试执行、Review 和文档门禁。

## 30. Phase4 入口条件

Phase4 应遵循以下边界：

1. 只消费 Document 当前 `extraction_file_key` 指向的已发布产物。
2. 读取前验证 `phase3-extraction-v1`、Document ID 和源 checksum。
3. 验证单元顺序、页码、方法和字符范围，不信任未校验 JSON。
4. Chunk 必须保留 Document ID、页码和原始字符范围。
5. Chunk 目标 400-700 tokens，初始 overlap 10%-15%，但不得跨越无法解释的页级来源。
6. PostgreSQL 继续作为事实源，Chroma 作为可重建索引副本。
7. 只有向量写入成功的 Chunk 才能标记 indexed。
8. Phase4 rebuild 不得覆盖 Phase3 原始上传文件或未成功切换的提取产物。
9. Phase4 必须继续运行 Phase0-3 全量回归和真实提取产物集成测试。
