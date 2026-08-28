# ADR-007：核心 RAG 采用自定义 Pipeline

- **ADR编号**：ADR-007
- **标题**：由 MindFlow 自行控制 RAG 检索与回答流程
- **状态**：已接受

## 背景

可验证引用、项目范围过滤和资料不足时拒答是 MindFlow 的核心业务能力。RAG 流程必须清晰暴露每一步输入、输出和业务规则。

## 候选方案

1. 自定义 RAG Service/Pipeline
2. LangChain RetrievalQA 或高级 RAG Chain
3. LlamaIndex 高级 Query Engine/Workflow

## 最终决策

采用自定义 RAG Pipeline：

```text
QueryProcessor → Embedding → Retriever → MetadataFilter
→ OptionalReranker → ContextBuilder → AnswerGenerator → CitationBuilder
```

LangChain 仅可作为 Loader、Splitter、Embedding 接口或基础 Document 数据结构等适配工具。

## 决策原因

- 可明确实现证据阈值、拒答、项目隔离和引用生成。
- 每一步可单独测试、观测和替换。
- 避免核心业务被黑盒 Chain 隐藏，提升工程理解和面试表达价值。

## 放弃其他方案原因

- RetrievalQA 等高级封装难以精确控制拒答和引用行为。
- LlamaIndex Workflow 对当前确定性链路偏重，且会引入额外数据模型抽象。

## 风险

- 需要自行实现编排、错误处理、重试和 Prompt 版本管理。
- 初始开发速度可能低于直接调用高级 Chain。

## 未来迁移方案

保留 Pipeline 各阶段接口；可在非核心工具层引入成熟组件，但不得让框架接管检索、Context、拒答和 Citation 决策。
