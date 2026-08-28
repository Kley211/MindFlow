# ADR-008：未来 Agent 核心逻辑自行实现

- **ADR编号**：ADR-008
- **标题**：MVP 不实现 Agent，未来由 MindFlow 控制 Agent Loop
- **状态**：已接受

## 背景

MVP 是确定性的资料问答流程，不需要自主规划、多工具调用或复杂任务分解。未来可能加入学习分析、练习生成和知识库工具协作。

## 候选方案

1. MVP 不实现 Agent；未来自定义 Agent State/Loop
2. LangChain Agent
3. LangGraph

## 最终决策

MVP 不实现 Agent。未来如有明确场景，MindFlow 自己控制 State、Tool、Tool Calling、Planning、Observation、Stop Condition、Error Handling 和 Memory。

## 决策原因

- 当前没有 Agent 的真实需求。
- 自定义状态机更容易测试停止条件和失败行为。
- 保持核心业务控制权，避免框架抽象污染领域层。

## 放弃其他方案原因

- LangChain Agent 和 LangGraph 会提前引入复杂抽象，且可能掩盖决策过程。
- 未来模式（ReAct、Plan-and-Execute 等）尚未由真实需求决定。

## 风险

- 自定义 Agent 在未来可能需要处理复杂循环、并发和持久化。
- 需要自行建立工具协议和可观测性。

## 未来迁移方案

先定义领域无关的 Agent State、Tool 接口和执行边界；后续根据真实场景选择 ReAct 或 Plan-and-Execute，并可将第三方库限制在底层调用适配层。
