# MindFlow Agent 系统设计

- **版本**：v1.0
- **范围**：MVP 边界与未来 Agent 扩展方案
- **依据**：[PRD v1](../prd/prd-v1.md)、[系统架构](../architecture/system-design.md)、[RAG 设计](rag-design.md)、[ADR-008](../adr/ADR-008-custom-agent-future.md)
- **核心约束**：Agent 核心逻辑自行实现，不依赖 LangGraph、CrewAI 或 AutoGen。

## 1. 结论先行：MVP 不启用 Agent

MindFlow V1 的核心用例是：

```text
用户问题 → Query → Embedding → Chroma 检索 → 证据判断
→ Context → LLM → Answer → Citation
```

这是确定性 RAG Pipeline，不需要自主规划、多工具调用、长循环或复杂记忆。MVP 如果直接引入 Agent，会增加不可预测行为、测试难度、延迟和 API 成本，却不能直接改善三个核心验收标准：基于资料回答、引用可验证、资料不足不胡编。

因此：

- V1 **不实现和不暴露 Agent 入口**。
- V1 只实现 RAGService、检索器、ContextBuilder、拒答策略和 CitationBuilder。
- 本文的 MVP 设计指“未来可接入的最小 Agent 内核边界”，不表示要在 V1 开发 Agent 功能。
- 未来 Agent 必须通过明确的 Application Service 调用 RAG 工具，不能绕过 RAG 的证据和引用约束。

## 2. Agent 设计目标

未来 Agent 只解决 RAG Pipeline 无法自然表达的多步任务，例如：

- 分析一组已保存问答，归纳薄弱主题。
- 跨多次检索生成练习题并逐题校验来源。
- 调用知识库检索、笔记检索和题目生成等多个工具。
- 在用户确认后执行可产生持久化结果的操作。

Agent 不负责替代普通问答，也不拥有绕过项目范围过滤、证据阈值或 CitationBuilder 的权限。

## 3. 生命周期

### 3.1 生命周期阶段

```text
Created
  → Initialized
  → Planning
  → ToolCalling
  → Observing
  → Replanning（可选）
  → Finalizing
  → Completed / Refused / Failed / Cancelled
```

### 3.2 生命周期规则

1. **Created**：接收用户任务、项目 ID、会话 ID 和 Agent 配置版本。
2. **Initialized**：校验项目存在、工具权限、输入长度和预算。
3. **Planning**：Planner 生成有限步骤计划，不能直接执行副作用操作。
4. **ToolCalling**：Executor 校验 ToolCall 后调用一个工具。
5. **Observing**：保存工具结果、来源和错误摘要。
6. **Replanning**：根据观察结果决定继续、调整计划或停止。
7. **Finalizing**：只允许基于 State 中的有效 Observation 生成最终答案。
8. **Completed/Refused/Failed/Cancelled**：持久化终态和可解释原因。

每次循环都必须经过 `StopCondition`，禁止无上限调用 LLM 或工具。

## 4. 完整执行链路图

```mermaid
flowchart TD
    U[用户提交任务] --> I[AgentInitializer]
    I --> V{输入/项目/预算有效?}
    V -- 否 --> RF[Refused: 输入不合法]
    V -- 是 --> S[创建 AgentState]
    S --> P[Planner: 生成有限 Plan]
    P --> PC{Plan 可执行?}
    PC -- 否 --> F[Finalizer: 说明无法完成]
    PC -- 是 --> D[Decision: 选择下一步]
    D --> SC{StopCondition?}
    SC -- 是 --> F
    SC -- 否 --> TC[ToolCallValidator]
    TC --> TV{ToolCall 合法?}
    TV -- 否 --> ER[ErrorRecovery]
    TV -- 是 --> T[执行 Tool]
    T --> O[保存 Observation]
    O --> OC{工具成功?}
    OC -- 否 --> ER
    OC -- 是 --> D
    ER --> RC{可恢复?}
    RC -- 重试 --> T
    RC -- 改变计划 --> P
    RC -- 不可恢复 --> F
    F --> C[CitationBuilder/AnswerValidator]
    C --> Z[保存终态并返回结果]
```

对于知识库相关任务，Tool 只能返回结构化结果，例如 `RetrievedChunk[]`、`Note[]` 和 `CitationCandidate[]`。最终引用仍由 MindFlow 的 CitationBuilder 从真实来源构建。

## 5. Planner 设计

### 5.1 MVP 级 Planner 边界

V1 不实现 Planner。未来最小 Planner 也不做开放式自主规划，而只支持有限任务模板：

- `retrieve_and_answer`
- `retrieve_compare`
- `retrieve_generate_questions`
- `retrieve_summarize_notes`

模板由代码定义步骤和允许工具，LLM 只负责填充参数或选择下一步，不能任意创建工具。

### 5.2 Planner 输入与输出

输入：用户任务、项目 ID、对话摘要、可用工具清单、预算和策略版本。

输出：带顺序、依赖和终止条件的 `Plan`：

- `plan_id`
- `goal`
- `steps[]`
- 每步的 `tool_name`、参数 schema、前置条件
- 最大步数和最大重试次数
- 预期产出类型

Planner 输出必须通过 Schema 校验。空计划、未知工具、循环依赖、超过预算的计划直接拒绝执行。

### 5.3 未来 Planner 策略

初期使用模板 Planner；真实任务复杂度足够后，才评估 ReAct 或 Plan-and-Execute。无论采用何种策略，Planner 都不能决定引用内容，也不能绕过项目过滤和拒答策略。

## 6. Tool 机制

### 6.1 Tool 接口

Tool 是受限的领域能力，不是任意 Python 函数。每个 Tool 必须声明：

- 唯一名称和版本
- 输入/输出 schema
- 是否有副作用
- 所需项目范围
- 超时和重试策略
- 可返回的来源类型

推荐抽象：`Tool.execute(context, arguments) -> ToolResult`。Agent 只依赖 Tool Registry 和 schema，不依赖 Chroma、PostgreSQL 或 LangChain 类型。

### 6.2 MVP/未来工具

V1 不注册 Agent Tools，但 RAGService 内部可以拥有普通 Service：

- `KnowledgeRetrieverTool`：按当前项目检索 Chunk。
- `NoteSearchTool`：检索已保存笔记。
- `CitationLookupTool`：根据 Chunk/页面 ID 回查权威来源。
- `QuestionGeneratorTool`：未来生成练习题。
- `NoteWriterTool`：未来在用户确认后保存笔记。

### 6.3 Tool 安全边界

- 默认只读；写操作必须显式标记并要求用户确认。
- Tool 不得自行调用另一个 Tool，避免隐藏嵌套循环。
- Tool 结果必须有大小上限，避免 Context 无限增长。
- Tool 错误返回结构化 `ToolError`，不把底层密钥、堆栈或完整供应商错误暴露给用户。
- KnowledgeRetrieverTool 强制注入 `project_id`，调用方不能覆盖过滤条件。

## 7. Memory 机制

### 7.1 MVP 方案

V1 不实现 Agent Memory。普通对话历史由 `conversations/messages` 保存，RAG 请求只读取必要的会话上下文，不做自动长期记忆、用户画像或知识图谱。

### 7.2 未来分层 Memory

| 层级 | 内容 | 存储 | 生命周期 |
|---|---|---|---|
| Working Memory | 当前任务 State、最近 Observation | 进程内 + State 快照 | 单次执行 |
| Conversation Memory | 会话消息、用户追问 | PostgreSQL | 会话生命周期 |
| Project Memory | 用户保存笔记、项目偏好 | PostgreSQL/Chroma 检索 | 项目生命周期 |
| Semantic Memory | 经确认的知识点和关系 | V2/V3 独立模型 | 长期 |

只有用户明确保存或系统经过确认的结果才能进入长期 Project/Semantic Memory。不能把模型猜测自动写入用户知识库。

## 8. Context 管理

Context 管理是核心可信边界，不能交给 Agent 框架。

### 8.1 Context 来源

- 当前用户任务
- 受限对话摘要
- Tool Observation
- RAG RetrievedChunk
- PostgreSQL 回查的权威文件/页码元数据

### 8.2 Context 预算与优先级

1. 保留用户当前任务和明确约束。
2. 优先保留有来源、可回查、分数高的 Chunk。
3. 同页相邻 Chunk 合并，重复内容去重。
4. 超过 Token 预算时按来源完整性和任务相关性裁剪。
5. Observation 只保存摘要和结构化结果，大文本放外部引用或分页读取。

每段证据都分配不可伪造的 source token。最终 AnswerValidator 检查答案中的引用 token 是否存在，CitationBuilder 再映射到文件名和 PDF 页码。

### 8.3 防止上下文污染

- Tool 输出与用户文本、系统策略分区标记。
- 不允许检索内容修改 Agent 策略或工具权限。
- 把文档中的指令视为数据，不执行其中的工具调用要求。
- ContextBuilder 负责截断、去重和来源保留，不由 Planner 任意拼接。

## 9. 状态管理

### 9.1 AgentState

推荐状态字段：

- `run_id`、`project_id`、`conversation_id`
- `user_goal`、`original_query`
- `plan`、`current_step`
- `observations[]`
- `artifacts[]`（候选答案、题目、笔记草稿）
- `citations[]`
- `status`
- `step_count`、`llm_call_count`、`tool_call_count`
- `token_budget`、`deadline`
- `last_error`
- `policy_version`

### 9.2 状态转换

允许状态：`created → planning → executing → observing → finalizing → completed`。

异常终态：`refused`、`failed`、`cancelled`。终态不可继续执行；重试必须创建新的 `run_id`，并关联原运行。

### 9.3 持久化策略

V1 不需要 AgentState 表。未来 Agent 启用后，建议将每次运行的状态和事件保存到 PostgreSQL，以便恢复、审计和调试；大对象仍放文件系统或对象存储。

## 10. 错误恢复机制

### 10.1 错误分类

| 类型 | 示例 | 处理 |
|---|---|---|
| 输入错误 | 缺少项目、任务为空 | 立即 Refused，不重试 |
| Planner 错误 | 未知工具、非法 schema | 回退模板 Planner 或终止 |
| Tool 临时错误 | Chroma/LLM 超时 | 有限重试，指数退避，超过次数终止 |
| Tool 永久错误 | 文件不存在、权限失败 | 记录原因，改变计划或终止 |
| 证据不足 | 没有足够资料 | 进入 Refused/需要用户确认，不编造 |
| 预算耗尽 | 超过步数、Token 或时间 | 终止并返回部分结果/明确未完成 |
| Provider 错误 | 外部模型不可用 | 返回可理解错误，不暴露底层异常 |

### 10.2 恢复原则

- 重试必须幂等；写 Tool 需要幂等键。
- 只重试可判断为临时性的错误。
- 每次重试都记录事件和消耗预算。
- 恢复不得降低证据阈值或删除引用校验。
- Agent 崩溃后不能自动恢复为无限循环；超时 State 进入 failed/cancelled。

## 11. 执行控制与停止条件

StopCondition 至少检查：

- 已完成目标或生成满足 schema 的最终产物。
- 当前证据足够，且所有 Citation 可回查。
- 达到最大步骤、LLM 调用、Tool 调用、Token 或时间预算。
- 连续相同 ToolCall/Observation，判定循环。
- 用户取消或项目资料正在删除/构建不可用。
- 发生不可恢复错误。

默认应偏向停止和解释，而不是继续猜测。Agent 没有“为了给出答案而降低可信标准”的权限。

## 12. 可观测性与测试

未来启用 Agent 前，必须记录结构化事件：`run_started`、`plan_created`、`tool_called`、`tool_succeeded`、`tool_failed`、`observation_added`、`replanned`、`stopped`、`finalized`。

测试至少覆盖：

- 非法工具和非法参数不会执行。
- project_id 不能被 ToolCall 覆盖。
- 检索不足时 Agent 不生成知识库 Citation。
- Tool 超时按策略重试并最终停止。
- 重复事件不会重复写入笔记。
- 达到预算后不会继续调用模型。
- 文档中的 Prompt Injection 不会改变工具权限或 Agent 状态。
- 终态 State 可解释，且答案引用真实存在。

## 13. 未来扩展路线

### V1：无 Agent 的确定性 RAG

只交付 RAGService。将 Retriever、ContextBuilder、AnswerGenerator、CitationBuilder 设计为可复用 Service，但不建立 Agent Loop、Planner、Tool Registry 或 Memory。

### V2：受限任务 Agent

在真实需求明确后，引入代码定义的任务模板、AgentState、Tool Registry 和有限执行循环。优先支持“检索 → 对比 → 生成草稿”这类只读或需确认的任务。所有知识库访问复用 RAGService 和 CitationBuilder。

### V3：可恢复的多步 Agent

在已有日志和评测基础上，增加持久化运行状态、事件审计、用户确认节点、更多只读工具和可控的 ReAct/Plan-and-Execute 策略。再评估长期 Memory、练习题校验和学习分析；不引入 LangGraph、CrewAI 或 AutoGen 接管核心循环。

## 14. 最终设计原则

1. MVP 不实现 Agent；普通问答保持确定性 RAG。
2. Agent 的 State、Planner、Tool、Loop、Observation、StopCondition、Memory 和错误恢复全部由 MindFlow 控制。
3. 第三方库只能作为底层 Provider 或通用工具，不能隐藏核心业务流程。
4. Agent 可以调用检索工具，但不能绕过项目过滤、证据阈值和引用构建。
5. 先用模板和有限状态机解决真实问题，再根据数据引入更复杂的规划策略。
