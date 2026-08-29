# MindFlow Phase0 工程基线设计

- **文档版本**：v1.1
- **生成日期**：2026-08-28
- **对应阶段**：RoadMap Phase 0：工程基线与范围冻结
- **实现状态**：已完成
- **环境验收**：Docker Compose、Umi-OCR 真实识别和持久化重启测试均通过

## 1. 背景与目标

MindFlow V1 是本地运行的单用户知识库助手。Phase0 不实现项目、文件上传、文档解析、向量索引、RAG 问答和笔记等业务功能，只建立后续阶段可重复使用的工程基线。

Phase0 的目标是：

1. 建立 React + Vite、FastAPI、Worker、PostgreSQL、Chroma 的空骨架。
2. 固化环境变量、目录、日志、请求 ID、健康检查和本地启动方式。
3. 建立单元测试、契约测试、格式化、静态检查、类型检查和本地 CI 入口。
4. 建立可替换的 OCR Provider 契约。
5. 按 Umi-OCR 官方 HTTP 协议实现主 Provider，并验证 PaddleOCR fallback 的接口兼容性。
6. 明确 Phase0 的验收结果、剩余风险和进入下一阶段的门禁。

## 2. 范围

### 2.1 Phase0 包含

- FastAPI 应用工厂和基础 API。
- React + Vite + TypeScript 前端骨架。
- 单 Worker 生命周期和健康状态。
- PostgreSQL、Chroma、API、Worker、Frontend 的 Docker Compose 编排。
- Pydantic Settings 配置加载与校验。
- 结构化 JSON 日志和请求 ID。
- PostgreSQL、Chroma、OCR 就绪探针。
- Umi-OCR、PaddleOCR 和 fallback Provider。
- Python、TypeScript 和 Compose 检查脚本。
- Umi-OCR 真实识别冒烟脚本。

### 2.2 Phase0 不包含

- 项目、文档、任务、聊天和笔记的数据表。
- ORM、数据库迁移和 Repository。
- 文件上传、文件存储和路径安全服务。
- PDF 页面解析和扫描页判断。
- Chunk、Embedding、Chroma 写入和检索。
- 业务任务调度、重试和任务状态转换。
- 项目管理、上传、聊天和 PDF 阅读器页面。
- Redis、Celery、消息队列、多 Worker 和 Agent。

## 3. 架构与依赖方向

运行单元如下：

| 组件 | 职责 | 依赖 |
|---|---|---|
| Frontend | 最小 Web 应用和 API 地址配置 | API |
| API | HTTP、配置、日志、存活和就绪检查 | PostgreSQL、Chroma、OCR |
| Worker | 后台进程生命周期和依赖健康状态 | PostgreSQL、Chroma、OCR |
| PostgreSQL | 后续业务状态事实来源 | 无 |
| Chroma | 后续可重建向量索引 | 无 |
| OCR Provider | 页面图像文字识别 | Umi-OCR 或 PaddleOCR |

固定依赖方向：

```text
Frontend -> API
API -> PostgreSQL / Chroma / OCR Provider
Worker -> PostgreSQL / Chroma / OCR Provider
OCR Provider -> Umi-OCR or PaddleOCR
```

Frontend 不直接访问数据库、Chroma 或 OCR。Worker 不依赖 API 才能运行。

## 4. 工程目录

```text
MindFlow/
├─ apps/
│  ├─ api/
│  │  ├─ app/
│  │  │  ├─ config.py
│  │  │  ├─ health.py
│  │  │  ├─ logging_config.py
│  │  │  ├─ main.py
│  │  │  ├─ ocr.py
│  │  │  └─ readiness.py
│  │  └─ requirements.txt
│  ├─ worker/
│  │  └─ app/main.py
│  └─ web/
├─ deploy/
│  ├─ compose.yml
│  └─ docker/
├─ scripts/
├─ tests/
├─ requirements-dev.txt
├─ .env.example
└─ README.md
```

## 5. 配置设计

所有运行配置通过 `Settings` 集中加载。业务代码不得直接读取环境变量。

主要配置如下：

| 配置 | 用途 |
|---|---|
| `APP_ENV` | 运行环境 |
| `APP_VERSION` | 应用版本 |
| `LOG_LEVEL` | 日志级别 |
| `API_HOST`、`API_PORT` | API 监听配置 |
| `CORS_ORIGINS` | 本地前端允许来源 |
| `DATABASE_URL` | PostgreSQL 连接串 |
| `CHROMA_URL` | Chroma 服务地址 |
| `STORAGE_ROOT` | 后续文件存储根目录 |
| `OCR_PROVIDER` | `umi` 或 `paddle` |
| `OCR_FALLBACK_ENABLED` | 是否启用备用 Provider |
| `UMI_OCR_URL` | Umi-OCR HTTP 地址 |
| `OCR_TIMEOUT_SECONDS` | 识别超时 |
| `OCR_REQUIRED` | OCR 是否属于就绪必需依赖 |
| `WORKER_POLL_INTERVAL_SECONDS` | Worker 探针轮询间隔 |
| `WORKER_HEALTH_FILE` | Worker 容器健康文件 |

配置约束：

- 端口范围为 `1-65535`。
- URL 必须包含合法 scheme 和网络位置。
- OCR Provider 只能是 `umi` 或 `paddle`。
- 超时和轮询间隔必须为正数并具有上限。
- `.env` 不进入版本控制，`.env.example` 提供基线值。

## 6. API 接口

### 6.1 `GET /health`

职责：API 进程存活检查，不执行外部依赖探测。

成功状态：`200 OK`。

响应包含：

- `status`
- `service`
- `version`
- `request_id`

### 6.2 `GET /ready`

职责：检查 PostgreSQL、Chroma 和 OCR 是否可用。

状态规则：

- 所有必需依赖为 `ok`：返回 `200` 和 `ready`。
- 任一必需依赖缺失或不可用：返回 `503` 和 `not_ready`。
- `OCR_REQUIRED=false` 时，OCR 不阻止 API ready。

依赖探测：

- PostgreSQL：建立连接并执行 `SELECT 1`。
- Chroma：调用 `/api/v2/heartbeat`。
- OCR：调用当前 Provider 的轻量探针。

### 6.3 错误响应

未处理异常统一转换为：

```json
{
  "error": {
    "code": "INTERNAL_ERROR",
    "message": "An unexpected error occurred.",
    "details": {}
  },
  "request_id": "..."
}
```

错误响应和响应头均携带请求 ID，不返回内部堆栈、连接串或 Provider 原始错误。

## 7. 请求 ID 与日志

API 接收或生成 `X-Request-ID`，并将同一值写入响应头、响应体和请求日志。

结构化日志包含：

- `timestamp`
- `level`
- `service`
- `logger`
- `message`
- `request_id`
- `operation`
- `duration_ms`
- `error_code`

不得记录数据库密码、API Key、完整文档正文和面向客户端的物理文件路径。

## 8. OCR Provider 设计

### 8.1 统一输出

页面结果 `OCRPageResult` 包含：

- `page_number`
- `text`
- `extraction_method`
- `success`
- `error`

文档结果 `OCRDocumentResult` 包含：

- 页面结果列表
- 实际 Provider
- 整体成功状态
- 根据页面结果计算的失败页码

Provider 不写数据库，不生成 Chunk，不调用 Embedding。

### 8.2 Umi-OCR

实现依据 Umi-OCR 官方 HTTP 文档：

- 探针：`GET /api/ocr/get_options`
- 识别：`POST /api/ocr`
- 输入：不带 data URI 前缀的 Base64 图片
- 输出格式：`data.format=text`
- `code=100`：识别成功
- `code=101`：合法无文本结果
- 其他状态码：页面识别失败

HTTP、解析和文件读取异常统一转换为 `OCRProviderError`，不向外暴露 Provider 内部数据。

### 8.3 PaddleOCR

PaddleOCR Provider 输出与 Umi-OCR 相同的数据结构。基础 API 镜像不默认安装体积较大的 PaddleOCR 运行时；启用真实 fallback 前必须在目标运行环境安装并验证 PaddleOCR。

### 8.4 Fallback

启用 fallback 时：

1. 调用主 Provider。
2. 主 Provider 抛出标准错误或返回失败结果时调用备用 Provider。
3. 返回结果标记实际执行的 Provider。

## 9. Umi-OCR 部署方式

Umi-OCR v2.1.5 以无界面 Linux 容器加入 Compose。容器镜像固定为不可变 digest：

```text
a15355447898a/umi-ocr@sha256:7710a50e0be6cdbe496f61148da7af8961383e85136ccbeed1e356967210f630
```

该镜像不是 Umi-OCR 官方发布的镜像，因此 Phase0 执行了以下供应链检查：

- 构建仓库公开可读。
- Dockerfile 下载官方 Umi-OCR v2.1.5 Linux Paddle 发布包。
- 镜像层历史与公开 Dockerfile 一致。
- 镜像标签、入口脚本、嵌入式 Python 环境和 `.settings` 已检查。
- 镜像按 digest 固定，不使用浮动 `latest`。

运行约定：

- Compose 内部地址：`http://umi-ocr:1224`
- 宿主机冒烟地址：`http://127.0.0.1:1224`
- `HEADLESS=true`，通过 Xvfb 运行。
- 端口只绑定宿主机回环地址，不暴露到局域网。
- 健康检查调用 `GET /api/ocr/get_options`。

真实识别测试生成包含 `MindFlow OCR 408` 的图片并调用 `POST /api/ocr`，实际返回文本 `MindFlow OCR 408`。

## 10. Worker 设计

Phase0 Worker 不领取业务任务，仅实现生命周期和依赖状态：

1. 加载统一配置和日志。
2. 建立 PostgreSQL、Chroma 和 OCR 探针。
3. 周期性检查必需依赖。
4. 依赖全部可用时写入健康文件。
5. 依赖失败时删除健康文件并记录稳定错误码。
6. 接收 SIGINT 或 SIGTERM 后停止循环、删除健康文件并退出。

业务任务状态、重试、幂等和数据库领取逻辑留到后续 Phase。

## 11. Docker Compose

Compose 服务包括：

- `frontend`
- `api`
- `worker`
- `postgres`
- `chroma`
- `umi-ocr`

数据卷：

- `postgres_data`
- `chroma_data`

网络与暴露规则：

- API 和 Frontend 只绑定 `127.0.0.1`。
- PostgreSQL 和 Chroma 不映射宿主机端口。
- Umi-OCR 只映射到宿主机 `127.0.0.1:1224`。
- API 和 Worker 通过 Compose 内部网络访问 PostgreSQL、Chroma 和 Umi-OCR。

健康检查：

- PostgreSQL：`pg_isready`。
- Chroma：Python 标准库请求 heartbeat。
- Umi-OCR：请求 `/api/ocr/get_options`。
- API：Python 标准库请求 `/health`。
- Worker：检查依赖探针生成的健康文件。
- Frontend：Node.js 请求 Vite 首页。

前端镜像复制 `package-lock.json` 并使用 `npm ci`，保证依赖安装可复现。
Python、Node、PostgreSQL、Chroma 和 Umi-OCR 基础镜像均固定到本次验收使用的不可变 digest。

## 12. 测试设计与结果

### 12.1 已实现测试

- 默认配置加载。
- 非法端口和非法 URL。
- `/health` 请求 ID 生成和透传。
- `/ready` 成功、依赖失败和缺少检查器。
- 统一异常响应。
- Umi-OCR 成功响应映射。
- Umi-OCR Provider 失败和传输异常归一化。
- PaddleOCR 同构输出。
- fallback 切换。

### 12.2 自动化结果

2026-08-28 执行结果：

| 检查 | 结果 |
|---|---|
| Pytest | 14 passed |
| Ruff lint | 通过 |
| Ruff format check | 通过 |
| MyPy | 通过 |
| TypeScript build | 通过 |
| ESLint | 通过 |
| Vitest | 通过，当前无前端测试文件 |
| Compose config | 通过 |
| 本地 CI 脚本 | 通过 |

Pytest 当前存在一条来自 FastAPI/Starlette TestClient 的第三方弃用警告，不影响测试结果，后续依赖升级时处理。

### 12.3 环境验收结果

| 测试 | 状态 | 原因 |
|---|---|---|
| Umi-OCR 真实识别 | 通过 | 返回 `MindFlow OCR 408` |
| Compose 完整启动 | 通过 | 六个服务成功启动 |
| Compose 健康检查 | 通过 | 六个服务均 healthy |
| API readiness | 通过 | PostgreSQL、Chroma、OCR 均为 `ok` |
| Worker readiness | 通过 | Worker 容器为 healthy |
| PostgreSQL 重启持久化 | 通过 | 重启后探针数据仍可读取 |
| Compose 可重复冒烟 | 通过 | `scripts/compose-smoke.ps1` 完成启动、识别、检查和清理 |

## 13. 本地命令

初始化：

```powershell
.\scripts\bootstrap.ps1
Copy-Item .env.example .env
```

质量检查：

```powershell
.\scripts\test.ps1
.\scripts\lint.ps1
.\scripts\typecheck.ps1
.\scripts\compose-check.ps1
.\scripts\ci.ps1
```

真实 OCR 验收：

```powershell
.\scripts\ocr-smoke.ps1
```

完整 Compose 验收：

```powershell
.\scripts\compose-smoke.ps1
```

## 14. Review 结果

Review 中发现并修复：

1. 默认 `/ready` 未注册依赖检查器。
2. API 容器使用未安装的 `wget` 作为健康检查。
3. OCR stub 对空结果虚假报成功。
4. Umi-OCR 没有可执行的宿主机接入方案。
5. Worker 没有依赖检查和健康状态。
6. API 缺少统一异常响应。
7. 前端镜像未使用 lockfile。
8. 缺少统一本地 CI 和冒烟脚本。

修复后的静态检查、单元测试、契约测试和 Compose 配置检查均通过。

## 15. 验收结论

### 15.1 已满足

- 前端、API、Worker、PostgreSQL 和 Chroma 工程骨架已建立。
- 配置、日志、请求 ID、健康检查和目录约定已固化。
- 测试、格式化、静态检查、类型检查和本地 CI 命令可重复执行。
- Umi-OCR 和 PaddleOCR 具有统一 Provider 契约。
- 六服务 Compose 环境可以从已拉取的固定镜像重复启动。
- Umi-OCR 容器能够完成真实文字图片识别。
- `/ready` 能正确报告 PostgreSQL、Chroma 和 Umi-OCR 状态。
- PostgreSQL 数据在容器重启后保持可读。
- PRD、ADR、架构、数据库设计和 RoadMap 未发现新的范围冲突。

### 15.2 尚未满足

- 无 Phase0 阻塞项。
- PaddleOCR 独立 Python fallback 仅完成契约验证，未安装重量级运行包；当前 Umi-OCR 容器内部使用 Paddle OCR 引擎。
- Umi-OCR 镜像来自可追溯的第三方构建仓库，后续升级必须重新检查并固定新 digest。

### 15.3 阶段状态

Phase0 状态为 **Completed**。Docker Compose 和 Umi-OCR 阶段门禁已解除。

## 16. 下一步

可以按照 RoadMap 进入 Phase1。Phase1 仍需遵循独立的需求、接口、测试、实现、执行、Review 和文档流程，不得提前引入 Phase2 之后的业务能力。
