# MindFlow RAG 系统设计

- **版本**：v1.0
- **范围**：MindFlow V1-V3 RAG 演进
- **依据**：[PRD v1](../prd/prd-v1.md)、[系统架构](../architecture/system-design.md)、[数据库设计](../architecture/database-design.md) 与 [ADR-007](../adr/ADR-007-custom-rag-pipeline.md)

## 1. 设计原则

MindFlow 的核心价值不是“总能回答”，而是“基于用户资料回答，并能回到真实页面验证”。因此 RAG 设计优先级为：引用正确性、保守拒答、检索召回率、回答质量、响应速度和调用成本。

核心链路由 MindFlow 自行实现：

```text
Question → QueryProcessor → Embedding → Retriever
→ EvidencePolicy → OptionalReranker → ContextBuilder
→ AnswerGenerator → CitationBuilder
```

LangChain 只允许用于 Text Splitter、Embedding Adapter、Chroma Adapter 等基础能力，不使用 RetrievalQA、高级 RAG Chain 或 Agent 隐藏核心逻辑。

所有策略参数必须可配置并通过评测集确定，不将 `top_k`、分数阈值、Chunk 大小等数字散落在业务代码中。

## 2. Chunk 方案

### 2.1 候选方案

| 方案 | 优点 | 缺点 | 成本 | 适用场景 |
|---|---|---|---|---|
| 固定 Token 切分 | 实现简单；大小稳定；批量 Embedding 易控制 | 容易切断标题、定义、公式和例题；引用片段不自然 | 开发和计算成本低 | 原型、结构弱的纯文本 |
| 页内递归切分 | 保留 PDF 页码；优先按标题、段落、换行、句子切分；引用可靠 | 跨页概念可能被拆开；OCR 结构差时仍需回退到字符切分 | 开发成本低到中；向量数量可控 | 教材、课件、扫描 PDF，适合 V1 |
| 语义切分 | 根据句间 Embedding 相似度寻找主题边界，Chunk 语义更完整 | 需要额外 Embedding；阈值敏感；结果不稳定；调试复杂 | 构建成本中到高 | 长篇非结构化文章、主题转换明显的资料 |
| 层次化/父子 Chunk | 小 Chunk 用于召回，大父块用于 Context；兼顾精确定位和完整语境 | 数据模型、去重、Context 合并复杂；向量数量增加 | 开发和存储成本高 | 复杂教材、跨段推理、V3 |

### 2.2 V1 设计

V1 使用“页面边界优先的递归切分”：

1. 每个 PDF 页面独立处理，Chunk 不跨 PDF 页，确保 Citation 唯一指向一页。
2. 优先按标题、空行、段落、句号等边界切分。
3. 超长段落再按 Token/字符回退切分。
4. 相邻 Chunk 保留少量 overlap，避免定义或句子在边界丢失。
5. 保存 `document_id`、`document_page_id`、`page_number`、`chunk_index`、字符范围和切分版本。

初始参数建议作为实验起点，而不是最终标准：目标约 400-700 tokens，overlap 约 10%-15%。应使用真实 408 问题评测后调整。

### 2.3 选择理由

引用页码是 P0，跨页 Chunk 会使单条引用含义不清。页内递归切分比固定长度更尊重教材结构，又比语义切分和父子索引更容易实现、测试和调优。

## 3. Embedding 方案

### 3.1 候选方案

| 方案 | 优点 | 缺点 | 成本 | 适用场景 |
|---|---|---|---|---|
| 外部通用多语言 Embedding API | 接入快；中文和英文术语覆盖通常较好；无需本地算力 | 持续调用费用；依赖网络和供应商；模型升级可能导致向量不兼容 | 开发低、调用成本按量 | V1、小规模资料、快速验证 |
| 外部中文/检索专用 Embedding API | 中文检索和术语匹配可能更好；可选 query/document 双编码模式 | 供应商选择和评测成本；仍有网络与费用依赖 | 开发低到中、调用成本按量 | 中文教材、408 专业术语，适合 V1/V2 对比 |
| 本地开源 Embedding 模型 | 无按量费用；数据不离开本机；可固定模型版本 | 下载和推理环境复杂；CPU 可能慢；需要管理显存、批处理和模型许可 | 初始运维高，长期边际成本低 | 隐私要求高、资料规模扩大、V2/V3 |
| 稀疏/多向量表示模型 | 对关键词或细粒度匹配更强，可提升复杂检索 | 索引和检索复杂；Chroma 适配有限；资源消耗高 | 高 | 大规模专业语料、V3 |

### 3.2 关键约束

- 文档和 Query 必须使用同一兼容模型与向量维度。
- 每个索引记录 `embedding_provider`、`embedding_model`、维度和版本。
- 模型变更必须创建新的索引版本或完整重建，不能混用不同向量空间。
- Provider 层输出 MindFlow 自有类型，第三方 SDK 类型不得进入 Domain。

### 3.3 V1 设计

V1 使用一个管理员配置的外部 Embedding API，优先选择对中文和中英文技术术语表现稳定的检索模型。构建时批量 Embedding，Query 使用同一模型。最终供应商应通过小型检索评测选择，而不是仅依据榜单。

选择理由：当前最多 5 个项目、每项目 2000 页，外部 API 能最快完成验证；本地模型部署不直接提高引用正确性，暂不承担其环境成本。

## 4. Retriever 方案

### 4.1 候选方案

| 方案 | 优点 | 缺点 | 成本 | 适用场景 |
|---|---|---|---|---|
| Dense Top-K 相似度检索 | 流程透明；实现和调试简单；语义召回好 | 精确术语、缩写、公式编号可能漏召回；结果可能重复 | 低 | V1 基线 |
| MMR 检索 | 在相关性和多样性间平衡，减少多个相似 Chunk 占满结果 | 多样性参数敏感；可能牺牲最相关结果 | 低到中 | 问题需要多个角度或多来源时 |
| Multi-Query Retrieval | LLM 生成多个查询，提高不同表述的召回 | 增加 LLM 调用、延迟和不可控性；可能引入错误意图 | 中到高 | 模糊问题、口语化问题、V2 |
| Parent-Child Retrieval | 小块精确召回，返回较大父上下文 | 需要层次化 Chunk 和合并去重 | 高 | 跨段解释和复杂推理、V3 |

### 4.2 V1 设计

V1 使用 Chroma Dense Top-K：

- 必须先以 `project_id` 过滤。
- 只检索 `embedding_status=indexed` 的 Chunk。
- 初始取较宽候选集，再由 EvidencePolicy 去重和筛选。
- 同一页面命中过多 Chunk 时合并或限制数量，避免 Context 被单页垄断。
- 检索结果统一为 MindFlow `RetrievedChunk`，包含分数、文本和权威来源 ID。

初始候选 `top_k` 可从 8-12 起步，最终数量由评测决定。不得把 Chroma 原始分数直接解释为统一概率。

## 5. Hybrid Search 方案

### 5.1 候选方案

| 方案 | 优点 | 缺点 | 成本 | 适用场景 |
|---|---|---|---|---|
| Dense + PostgreSQL Full-Text，加权分数融合 | 复用现有 PostgreSQL；兼顾语义和关键词；权重可调 | 两类分数尺度不同，归一化困难；中文分词能力需评估 | 中 | 专业术语、算法名、缩写，适合 V2 |
| Dense + BM25，RRF 融合 | RRF 不依赖分数同尺度；实现稳健；易解释 | 需要 BM25 索引/组件；排名常数仍需调优 | 中 | 多路召回融合的推荐 V2 方案 |
| Dense 主检索 + 关键词回退 | 实现较简单；只有 Dense 低置信时才增加成本 | 不是真正并行融合；可能错过本应由关键词补充的结果 | 低到中 | 从 V1 向混合检索过渡 |
| Learned/LLM Fusion | 可依据 Query 动态决定通道和权重 | 训练/调用成本高；行为不稳定；难以解释 | 高 | 有足够日志和标注数据后的 V3 |

### 5.2 V1 决策

V1 不实现 Hybrid Search，只建立 Dense Retrieval 基线。原因是 OCR、Chunk、Embedding、阈值任何一项都可能影响召回；同时加入关键词通道会增加定位问题的难度。

为 V2 保留扩展点：`Retriever` 返回统一结果，未来由 `HybridRetriever` 聚合 Dense 和 Sparse 通道。V2 优先使用 BM25/全文检索 + RRF，避免直接融合不可比的原始分数。

## 6. Rerank 方案

### 6.1 候选方案

| 方案 | 优点 | 缺点 | 成本 | 适用场景 |
|---|---|---|---|---|
| 不做模型 Rerank，仅规则去重/裁剪 | 延迟最低；行为透明；容易调试 | Top-K 排序完全依赖 Embedding；复杂问题精度有限 | 低 | V1、小规模基线 |
| Cross-Encoder Reranker | Query 与 Chunk 联合打分，通常能提升 Top-N 精度 | 每个候选都需推理；延迟和费用增加 | 中 | V2，候选集 10-30 条 |
| 外部 Rerank API | 接入快；无需本地模型环境 | 按量费用、网络依赖和供应商限制 | 中 | 快速验证 Rerank 收益 |
| LLM Rerank | 能理解复杂问题和多来源关系 | 最慢、最贵；排序波动；可能受 Prompt 影响 | 高 | 少量高价值复杂问题、V3 |

### 6.2 V1 设计

V1 不引入模型 Rerank，只做确定性后处理：

- 去除重复或近重复 Chunk。
- 限制单文档/单页面占比。
- 优先保留来源完整、文本非空、状态有效的结果。
- 按 Dense 分数和来源多样性选择最终 Context。

V2 通过离线评测确认 Rerank 能显著改善 Recall@K、MRR 或回答引用正确率后，再引入 Cross-Encoder/API。Reranker 必须实现独立接口，失败时可回退原排序。

## 7. Query Rewrite 方案

### 7.1 候选方案

| 方案 | 优点 | 缺点 | 成本 | 适用场景 |
|---|---|---|---|---|
| 规则化 Query Normalize | 去空白、统一标点/大小写、保留专业词；确定且免费 | 无法补全上下文或同义表达 | 低 | V1 所有查询 |
| 基于对话上下文的 LLM Rewrite | 把“它有什么区别”改写为独立问题；改善多轮检索 | 增加调用和延迟；可能改变用户意图 | 中 | V2 多轮追问 |
| Multi-Query Expansion | 生成同义查询和不同角度，提高召回 | 检索次数增加；噪声和重复结果增多 | 中到高 | V2 模糊/术语多样问题 |
| HyDE | 先生成假设答案再 Embedding，可能改善抽象问题召回 | 假设答案可能误导检索；成本高；不利于保守可信策略 | 高 | 实验性 V3，不作为默认 |

### 7.2 V1 设计

V1 只做可解释的规则化处理：Unicode/空白规范化、过长问题截断策略、保留原 Query、提取对话中明确可解析的当前问题。不得让 LLM 在检索前自由扩写知识内容。

V2 的 LLM Rewrite 必须同时保留 `original_query` 和 `rewritten_query`，限制只做指代消解和独立问题化；如果改写失败或偏离关键词，回退原 Query。

## 8. Context 与拒答策略

虽然不在六类方案中，Context 和拒答决定 MindFlow 是否可信，因此必须独立控制。

ContextBuilder 负责：按分数和来源排序、合并同页相邻 Chunk、去重、控制 Token 预算、为每段分配不可伪造的 source token。LLM 只能引用 Context 中存在的 source token；CitationBuilder 再映射到 PostgreSQL 的文件和页码。

EvidencePolicy 不只依赖单个相似度阈值，应至少检查：是否有结果、最高分/分布、有效文本量、结果是否属于当前项目、来源是否可回查。V1 采用保守阈值；资料不足返回结构化 `insufficient_evidence`，不调用资料型回答生成或不允许其生成引用。

## 9. 评测体系

技术参数必须通过固定评测集迭代。V1 建议准备 30-50 个真实 408 问题，并标注：预期文件、预期页码、是否应拒答、可接受答案要点。

核心指标：

- Retrieval Recall@K：正确页面是否进入候选集。
- Citation Hit Rate：最终引用是否命中正确页。
- Refusal Precision/Recall：该拒答时是否拒答、不该拒答时是否误拒。
- Groundedness：答案陈述是否可由 Context 支持。
- Latency：Query Embedding、检索、生成各阶段耗时。
- Cost：每次问答和每次项目构建的 API 成本。

每次修改 Chunk、Embedding、Retriever、Rerank 或 Rewrite 时，应单变量对比，避免同时改变多个组件。

## 10. MindFlow 演进路线

### 10.1 MindFlow V1：可信 Dense RAG 基线

目标：尽快交付可用、可解释、可评测的 MVP。

| 环节 | V1 方案 |
|---|---|
| Chunk | 页面边界优先的递归切分，适量 overlap |
| Embedding | 单一外部中文/多语言检索 API |
| Retriever | Chroma Dense Top-K + project_id filter |
| Hybrid | 不实现 |
| Rerank | 无模型 Rerank，仅去重和来源裁剪 |
| Query Rewrite | 规则化 Normalize，不使用 LLM 扩写 |
| Context | 同页相邻合并、Token 预算、source token |
| 拒答 | 保守 EvidencePolicy，资料不足默认拒答 |

V1 的完成标准不是回答所有问题，而是正确页面可召回、引用可验证、负例不伪造来源。

### 10.2 MindFlow V2：提高召回与多轮体验

触发条件：V1 有稳定评测集和真实使用日志，已能区分漏召回、错排序、Chunk 不佳和生成问题。

| 环节 | V2 方案 |
|---|---|
| Chunk | 标题/章节感知切分；保留页内引用边界 |
| Embedding | 对比多个外部模型或可选本地模型，索引版本化 |
| Retriever | Dense + BM25/PostgreSQL FTS |
| Hybrid | RRF 融合 |
| Rerank | Cross-Encoder 或外部 Rerank API，可失败回退 |
| Query Rewrite | 受控对话指代消解；必要时 Multi-Query |
| Context | 多来源平衡、冲突表述提示 |
| 评测 | 自动离线回归 + 真实反馈记录 |

V2 不应默认启用所有增强项。每项必须通过离线指标和端到端引用正确率证明收益。

### 10.3 MindFlow V3：层次化与自适应 RAG

触发条件：项目规模和场景扩展，且已有足够的查询、点击引用和用户反馈数据。

| 环节 | V3 方案 |
|---|---|
| Chunk | Parent-Child/层次化索引，章节摘要与页内小块并存 |
| Embedding | 按领域评测选择模型，探索稀疏/多向量表示 |
| Retriever | Query Router 选择 Dense、Hybrid、层次检索 |
| Hybrid | 动态权重或学习型融合 |
| Rerank | 本地或服务化 Cross-Encoder，复杂问题可选 LLM Rerank |
| Query Rewrite | 意图分类、Multi-Query、HyDE 仅实验启用 |
| Context | 跨页父块恢复、冲突与冗余控制 |
| 优化 | 基于反馈学习阈值和路由，但保留可解释回退链路 |

V3 即使引入自适应策略，也必须保持引用来自真实 RetrievedChunk，不能让 Query Rewrite、Rerank 或 LLM 生成不存在的来源。

## 11. 最终决策

MindFlow V1 采用最小可信组合：页面内递归 Chunk、外部 Embedding、Chroma Dense Retrieval、无 Hybrid、无模型 Rerank、无 LLM Query Rewrite。所有增强能力通过接口预留，但不提前实现。

这样设计的原因：当前最大不确定性是扫描 OCR 文本质量、页面级召回和拒答阈值，而不是高级检索算法。先建立透明基线和评测集，才能判断 V2 的 Hybrid、Rerank 与 Rewrite 是否真正改善产品，而不是只增加复杂度、费用和延迟。
