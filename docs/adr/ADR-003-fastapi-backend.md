# ADR-003：采用 FastAPI 作为后端框架

- **ADR编号**：ADR-003
- **标题**：后端框架选择 FastAPI
- **状态**：已接受

## 背景

MindFlow 的主要后端复杂度来自 PDF 解析、Umi-OCR、Embedding、向量检索和 LLM 调用，而非账号和传统后台管理。

## 候选方案

1. FastAPI
2. Django + Django REST Framework
3. NestJS

## 最终决策

采用 FastAPI + Python。异步构建由本地后台任务或 Worker 执行，任务状态写入 PostgreSQL。

## 决策原因

- 可直接使用 Python AI、OCR、PDF 和向量数据库生态。
- 类型声明、OpenAPI 和依赖注入适合建立可测试的服务边界。
- 对本地 Web MVP 的启动和运行成本较低。

## 放弃其他方案原因

- Django 的认证、后台和权限能力当前属于非 MVP，框架偏重。
- NestJS 会使 AI 管线跨语言，增加服务数量或 Python 子进程整合成本。

## 风险

- 任务队列、ORM 规范和项目分层需要团队自行建立。
- 不当使用异步可能造成阻塞事件循环。

## 未来迁移方案

通过 Service、Repository 和 Provider 接口隔离 FastAPI。V2 可继续使用 FastAPI 扩展多用户 API，必要时再引入专用任务系统。
