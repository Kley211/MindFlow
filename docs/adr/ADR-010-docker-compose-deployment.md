# ADR-010：采用 Docker Compose 部署 MVP

- **ADR编号**：ADR-010
- **标题**：使用 Docker Compose 固化本地运行环境
- **状态**：已接受

## 背景

MindFlow 需要 React 前端、FastAPI 后端、PostgreSQL、Chroma 和本地异步 Worker 协同运行。Umi-OCR 还带来额外运行时依赖。

## 候选方案

1. Docker Compose
2. 本机原生进程和手工安装
3. Tauri/Electron 桌面封装

## 最终决策

采用 Docker Compose 作为 MVP 的标准部署方式；开发调试阶段允许原生启动单个服务，但必须提供统一配置和启动说明。

## 决策原因

- 固化 PostgreSQL、后端和前端运行环境。
- 便于复现、重建和后续迁移云端容器平台。
- 具有较高的工程实践和面试价值。

## 放弃其他方案原因

- 手工安装容易出现 Python、Node、数据库和 OCR 版本漂移。
- 桌面封装增加打包和运行时整合复杂度，当前不属于 MVP 目标。

## 风险

- Windows 文件挂载、权限、网络和 Umi-OCR 进程整合可能出现环境问题。
- 容器化不能自动解决 GPU、OCR 进程和数据备份问题。

## 未来迁移方案

保持容器镜像和环境变量约定；V2 可将 Compose 服务迁移到云 VM、托管容器或 Kubernetes，但仅在真实并发和运维需求出现后进行。
