# ADR-016：测试按职责使用独立 Runner

- **ADR编号**：ADR-016
- **标题**：分离 Pytest、Vitest、Playwright 与 Docker 发布测试
- **状态**：已接受

## 背景

当前 `npm test` 会误收集 Playwright E2E 文件，仓库虚拟环境也不能直接复现 Python 测试。历史模块文档中的通过记录无法替代当前工作树的重新验证。V1.1 必须恢复测试可复现性。

## 候选方案

1. 所有测试统一由一个 Runner 收集
2. 按职责分离 Pytest、Vitest、Playwright，并由统一脚本编排
3. 只依赖 Docker 端到端测试，减少单元测试 Runner

## 最终决策

- Pytest：后端单元、契约和 PostgreSQL/Chroma 集成测试。
- Vitest：前端纯函数、hooks 和组件测试，显式排除 `tests/e2e/**`。
- Playwright：浏览器核心用户路径。
- Docker/PowerShell release scripts：真实 OCR、Provider、故障注入和备份恢复。

提供一个统一 CI/本地入口按固定顺序调用这些 Runner，但各 Runner 仍可独立执行。依赖由 Bootstrap 或锁定的测试镜像安装，不依赖开发者机器上偶然存在的全局包。

## 决策原因

- 每个工具负责其擅长的测试层级，失败定位更明确。
- 修复 Playwright 被 Vitest 误收集的问题。
- 兼顾快速单元反馈和真实 Docker 发布门禁。
- 保持现有测试资产，不重写为单一框架。

## 放弃其他方案原因

- 单 Runner 无法自然覆盖 Python、React 和真实浏览器。
- 只做端到端测试反馈慢、定位困难，也无法充分覆盖异常分支。

## 风险

- 多个 Runner 增加脚本和依赖版本管理成本。
- 开发者可能只运行快速测试而遗漏发布门禁。
- Docker 集成和真实 Provider 测试耗时较长。

## 未来迁移方案

V2 可由 CI 服务自动并行执行不同层级，并将真实 Provider 测试设为受保护的发布 Job。Runner 边界和测试目录保持不变。
