# ADR-011：引入服务端 Project 实体

- **ADR编号**：ADR-011
- **标题**：使用 PostgreSQL Project 实体作为项目事实来源
- **状态**：已接受

## 背景

V1 的项目列表和名称保存在浏览器 localStorage，后端只接收无外键约束的 `project_id`。这导致换浏览器后项目丢失、不存在的项目 ID 可形成隐式数据空间，也阻碍未来多端迁移。V1.1 需要修复这一数据模型债务，但仍保持本地单用户架构。

## 候选方案

1. 保留 localStorage Project，后端继续只使用 UUID 范围
2. 新增 PostgreSQL `projects` 表并建立真实外键
3. 使用配置文件/YAML 保存项目，再由后端加载

## 最终决策

新增 PostgreSQL `projects` 表，Project API 成为项目名称、描述和生命周期的唯一事实来源。`documents`、`chat_sessions`、`notes` 的 `project_id` 建立真实外键。localStorage 只保存最后打开的项目 ID。

旧数据迁移时，从现有业务表收集 distinct `project_id`，使用原 UUID 创建占位 Project，再建立外键。由于数据库无法读取浏览器 localStorage 中的项目名称，占位名称允许用户在升级后修改，不丢弃任何现有资料。

## 决策原因

- 修复项目数据在不同浏览器之间不一致的问题。
- 防止不存在的 Project ID 隐式创建数据空间。
- 为 Project CRUD、级联清理和未来 V2 增加 owner_id 建立稳定边界。
- 只增加一个业务实体，不改变 RAG、Chroma 或 Worker 接口。

## 放弃其他方案原因

- localStorage 无法成为可靠业务事实来源，也不能满足刷新、备份和未来同步。
- 配置文件缺少事务、外键和 API 管理能力，会形成第二套持久化机制。

## 风险

- 迁移时可能存在同一 UUID 分散在多个业务表中的不完整数据。
- 占位项目名无法自动恢复浏览器中的旧名称。
- 增加外键后，原有测试 fixture 和删除流程需要同步修改。

## 未来迁移方案

V2 在 `projects` 增加 `owner_id`，通过用户外键实现隔离。现有 Project UUID 和 Chroma `project_id` metadata 保持不变，不需要重建向量。
