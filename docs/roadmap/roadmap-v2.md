# MindFlow V2 开发 Roadmap

- **版本**：v2.0
- **依据**：[PRD v2](../prd/prd-v2.md)、[ADR-017 至 ADR-024](../adr/README.md)
- **迭代类型**：基于 V1.1 的私有多端增量迭代
- **目标规模**：5-20 名邀请用户、低并发、单实例优先
- **发布前提**：V1.1 Release Checklist 全部外部门禁通过

## 1. 总体原则

V2 不重写 RAG、OCR 或前端信息架构，不引入公开 SaaS 基础设施。每个 Phase 都遵循：

1. 先写失败场景和安全测试，再改数据模型或代码。
2. 一个 Phase 保持一个主要风险主题，提交可独立 Review 和回滚。
3. `main` 始终可启动；认证和数据迁移未完成前，不把服务暴露到公网。
4. 所有用户归属由服务端 Session 推导，客户端不能提交或覆盖 user ID。
5. 只有容量证据触发时，才新增 Redis、队列、多 Worker 或对象存储 ADR。

## 2. Phase 0：V1.1 发布门禁与 V2 基线

### 1. 开发目标

- 完成 V1.1 真实语料、真实 Provider、故障演练、备份恢复和长期使用门禁。
- 记录 V1.1 最终数据库、Chroma index、Prompt、模型和迁移版本。
- 创建 V2 基线分支/标签，冻结可迁移的 Project、Document、Session、Message 和 Note 数据。
- 明确私有服务器、域名、DNS、TLS 证书、数据保留和备份位置。

### 2. 学习目标

- 学习版本发布前置条件、迁移基线和真实数据验收。
- 学习根据证据决定是否扩大系统边界。
- 学习私有部署的威胁建模和恢复目标。

### 3. 验收标准

- V1.1 Release Checklist 所有外部门禁通过，状态不再是 blocked。
- 备份可在隔离环境恢复，真实 RAG 指标和长期使用问题有记录。
- V2 数据库迁移起点、索引版本和配置版本可复现。
- 未通过门禁时只做 V2 设计/Spike，不邀请朋友或开放远程访问。

### 4. Git 提交建议

- `docs: close v1.1 release evidence`
- `test: record v1.1 real corpus and recovery baseline`
- `chore: tag v1.1 baseline before multi-user changes`

### 5. 推荐测试范围

- V1.1 全量单元、集成、E2E 和发布脚本。
- 真实 408 评测、故障恢复、备份恢复。
- 数据库和 Chroma 快照完整性检查。

**阶段门禁**：V1.1 未通过，不得进入朋友内测。

## Phase 1：用户、邀请与认证模型

### 1. 开发目标

- 新增 User、Invitation、Session 和安全事件基础模型。
- 实现一次性、可过期邀请的创建、撤销和兑换。
- 实现注册、登录、退出、修改密码和停用用户。
- 使用成熟 Argon2id 或 bcrypt 哈希，不保存明文密码。
- 使用随机服务端 Session ID 和 PostgreSQL 持久化，浏览器只接收 HttpOnly Secure Cookie。
- 将 V1.1 历史数据归属到初始管理员账号。

### 2. 学习目标

- 学习密码存储、Session 生命周期、Cookie 安全和 CSRF 防护。
- 学习带历史数据的用户迁移和邀请状态机。
- 学习认证失败、停用和会话撤销的产品语义。

### 3. 验收标准

- 无邀请不能注册；邀请只能兑换一次且过期后无效。
- 登录成功创建 Session，退出和停用后 Session 立即失效。
- 修改密码后旧密码不能登录；密码和 Session 不出现在日志。
- 历史 Project、Document、Session、Message 和 Note 全部归属初始管理员。
- 登录/邀请/停用安全事件有脱敏审计记录。

### 4. Git 提交建议

- `feat: add users invitations and sessions schema`
- `feat: implement password authentication flow`
- `feat: add invitation redemption and account lifecycle`
- `test: cover auth session and migration security`

### 5. 推荐测试范围

- 密码哈希、弱密码、登录失败和 Session 过期测试。
- 邀请重复兑换、过期、撤销和并发兑换测试。
- Cookie 属性、退出撤销、停用用户和 CSRF 测试。
- V1.1 数据归属迁移和回滚测试。

**阶段门禁**：认证模块通过安全 Review 和 API 契约测试后，才允许给资源 API 增加 user scope。

## Phase 2：全链路用户数据隔离

### 1. 开发目标

- 为 Project、Document、DocumentJob、ChatSession、ChatMessage、Note 增加 `owner_id/user_id` 外键。
- 所有 Repository/API/Application Service 从当前 Session 获取 user scope。
- Chroma metadata 增加 user ID，Retriever 强制过滤 user + project。
- 文件 Storage 目录增加用户/项目命名空间，但客户端继续只使用 Document ID。
- Worker 处理任务时校验用户归属和项目状态。
- 对不存在资源统一返回安全的 404/403 语义，不泄露其他用户资源。

### 2. 学习目标

- 学习纵深防御和服务端授权，而不是依赖前端隐藏。
- 学习数据库外键、Query Scope、向量 metadata 和文件流共同隔离。
- 学习多用户迁移后 RAG 不串库的验证方法。

### 3. 验收标准

- 两个测试用户互相不能读取、修改或删除 Project、Document、Session、Message、Note。
- 跨用户 Chroma 查询不返回向量；跨用户 Document ID 文件流不可打开。
- 直接构造客户端 user ID、project ID、document ID 不能绕过授权。
- 用户停用后不能写入或检索，但管理员可按策略保留数据。
- V1.1 RAG 评测在加入用户过滤后不发生核心质量回归。

### 4. Git 提交建议

- `feat: add owner foreign keys and scoped repositories`
- `feat: enforce user scope across api and worker`
- `feat: isolate chroma metadata and file namespaces`
- `test: add cross-user authorization regression suite`

### 5. 推荐测试范围

- 所有资源 API 的跨用户矩阵测试。
- PostgreSQL 外键、Repository scope 和删除级联测试。
- Chroma user/project filter 和脏 metadata 测试。
- 文件路径、符号链接、Document ID 越权和 Worker scope 测试。

**阶段门禁**：跨用户 API、向量和文件安全测试全部通过后，才部署测试服务器。

## Phase 3：前端认证与多端服务端状态

### 1. 开发目标

- 增加邀请兑换、注册、登录、退出和 Session 过期页面。
- 将 TanStack Query Query Key 增加用户维度，并在登录/退出时清空缓存。
- 删除前端依赖 localStorage 决定项目权限的逻辑。
- 账号登录后从服务端加载用户 Project、Document、Session 和 Note。
- 统一处理 401、403、404、网络中断和 Session 过期。
- 保留现有响应式 Web，不开发原生移动 App。

### 2. 学习目标

- 学习认证状态与服务端缓存生命周期。
- 学习多端刷新、网络抖动和错误恢复 UX。
- 学习防止前一用户数据在切换账号后短暂显示。

### 3. 验收标准

- 未登录用户只能看到登录/邀请入口，不能访问项目和文件。
- 同一账号在 PC、手机、平板登录后 Project、Job、Session 和 Note 一致。
- 退出或 Session 过期后，旧用户缓存被清空，受保护 API 不再调用成功。
- 另一个用户登录不会短暂展示前一用户的项目、消息或笔记。
- 网络短暂中断时显示安全重试提示，不重复提交上传或 Note。

### 4. Git 提交建议

- `feat: add auth and invitation web flows`
- `refactor: scope tanstack queries by user`
- `fix: clear protected cache on logout and expiry`
- `test: add multi-device auth browser flows`

### 5. 推荐测试范围

- React auth guard、Session expiry 和缓存清理测试。
- Playwright 登录、退出、过期、跨用户和移动 viewport 流程。
- 重复点击、网络失败和幂等 Mutation 测试。

## Phase 4：私有远程部署与 HTTPS

### 1. 开发目标

- 增加 Caddy 或 Nginx 反向代理容器。
- 只暴露 HTTPS 入口；关闭 PostgreSQL、Chroma、OCR、文件卷和内部 API 的公网端口。
- 配置域名、证书自动续期/更新、安全 Header、HSTS 和明确 CORS。
- 配置服务健康检查、自动重启、日志轮转和基础容量告警。
- 在实际私有服务器完成一次从零部署和回滚。

### 2. 学习目标

- 学习 DNS、TLS、反向代理、容器网络和公网暴露面控制。
- 学习从 localhost 部署迁移到受控私有环境。
- 学习部署失败时的回滚和健康检查。

### 3. 验收标准

- PC、手机和平板可通过 HTTPS 访问 Web。
- HTTP 自动跳转 HTTPS，Cookie 具备 Secure/HttpOnly 属性。
- 外网扫描无法直接访问 PostgreSQL、Chroma、OCR 或文件服务。
- CORS 仅允许配置的 Web Origin；安全 Header 可验证。
- 反向代理、API、Worker、数据库和 Chroma 故障状态可观察。

### 4. Git 提交建议

- `feat: add private reverse proxy deployment`
- `chore: harden compose network and production config`
- `test: verify tls headers cors and internal port exposure`
- `docs: add private deployment and rollback runbook`

### 5. 推荐测试范围

- Compose 网络和端口暴露检查。
- TLS 证书、重定向、安全 Header、CORS 和 Cookie 测试。
- 从零部署、重启、回滚和 DNS/证书失效演练。
- 手机/平板真实网络访问测试。

**阶段门禁**：安全配置通过 Review 后，才邀请第二个真实用户。

## Phase 5：配额、限流、管理员和审计

### 1. 开发目标

- 实现用户项目数、文件数、页数、字节数、总存储和模型调用配额。
- 配额统计以 PostgreSQL 和文件 manifest 为准，超限前拒绝操作。
- 实现登录失败、上传、问答和文件流的基础限流；单实例优先使用应用层计数，关键锁定状态持久化。
- 实现最小管理员 API/UI：邀请、用户启停、健康、失败任务、存储和备份结果。
- 记录登录、邀请、停用、删除和管理员操作审计事件。

### 2. 学习目标

- 学习配额与限流的区别、并发计数和幂等拒绝。
- 学习最小权限管理员边界和安全审计。
- 学习用容量数据而不是想象决定是否引入 Redis。

### 3. 验收标准

- 达到任一配额时操作被拒绝，不产生孤儿文件、半条 Job 或脏向量。
- 登录失败和高频请求触发限制，正常低频使用不受影响。
- 管理员能完成邀请、撤销、启停用户和查看系统状态。
- 普通用户不能调用管理员接口或读取其他用户审计数据。
- 配额、限流和管理员操作有测试与脱敏审计记录。

### 4. Git 提交建议

- `feat: add user quota accounting`
- `feat: add application rate limiting and account lockout`
- `feat: add minimal admin operations`
- `feat: add security audit events`
- `test: cover quota limit and admin authorization`

### 5. 推荐测试范围

- 并发上传/问答配额边界测试。
- 登录暴力尝试、IP/账号窗口和恢复测试。
- 管理员/普通用户 API 矩阵测试。
- 审计事件完整性、脱敏和查询 scope 测试。

## Phase 6：联合备份、恢复与数据治理

### 1. 开发目标

- 定时备份 PostgreSQL、Chroma、文件卷和必要配置 manifest。
- 生成应用版本、迁移版本、索引版本和校验信息。
- 在隔离环境执行恢复并验证多个用户的 Project、Citation、Session、Note 和原文页码。
- 定义用户停用、数据保留、管理员删除和备份保留周期。
- 将备份结果接入最小管理员查看入口。

### 2. 学习目标

- 学习 RPO/RTO、联合备份、恢复顺序和校验 manifest。
- 学习多用户数据删除和保留策略。
- 学习用恢复演练验证“备份存在”不等于“数据可恢复”。

### 3. 验收标准

- 隔离环境可恢复至少两个用户及其完整资料链路。
- 恢复后 Chroma 检索和 PDF Citation 与 PostgreSQL、文件卷一致。
- 任一备份组件缺失或 checksum 不匹配时恢复明确失败。
- 停用用户数据不会被普通用户访问，管理员删除策略可审计。
- 按预先确认的 RPO/RTO 完成一次真实演练。

### 4. Git 提交建议

- `feat: add v2 joint backup manifest`
- `test: add isolated multi-user restore drill`
- `feat: add retention and disabled-user data policy`
- `docs: record v2 recovery runbook`

### 5. 推荐测试范围

- PostgreSQL、Chroma、文件卷单独和联合恢复。
- 备份中断、损坏、缺失和版本不匹配测试。
- 用户停用、删除、Citation 历史和审计测试。

**阶段门禁**：没有通过隔离恢复，不能进入朋友正式内测。

## Phase 7：5-20 人邀请内测与 V2 发布

### 1. 开发目标

- 邀请 5-20 名朋友，默认每人使用私人 Project。
- 收集登录成功率、活跃设备、提问次数、Citation 点击率、Note 保存率、拒答反馈和错误率。
- 记录低并发下 API p95、构建耗时、存储占用、Provider 成本和 Worker 队列等待。
- 处理只影响核心流程的缺陷；不在内测期间临时加入公开注册或共享项目。
- 更新 V2 Postmortem 和下一版本候选列表。

### 2. 学习目标

- 学习小规模内测、反馈分类、发布回滚和指标解释。
- 学习从真实负载判断单 Worker、PostgreSQL 和应用层限流是否足够。
- 学习区分高频问题、低频高风险问题和新增愿望。

### 3. 验收标准

- 5-20 个受邀账号可以完成注册、登录、上传、构建、问答、Citation、Note 和退出。
- 任意用户无法访问其他用户的数据、文件或向量。
- 同一账号在 PC、手机和平板数据一致。
- 备份恢复、故障演练、配额和审计结果有证据。
- V1.1 RAG 质量基线没有因多用户过滤产生不可接受回归。
- V2 Release Checklist 全部通过后，人工批准 `v2.0.0` tag。

### 4. Git 提交建议

- `test: add invited-user acceptance suite`
- `fix: address private beta core workflow defects`
- `docs: record v2 beta findings and postmortem`
- `release: v2.0.0-private-beta`

### 5. 推荐测试范围

- 全量后端、前端、浏览器和 Docker 回归。
- 低并发多用户上传、构建、问答和文件流测试。
- 安全越权、Session、配额、备份和恢复回归。
- 三端真实设备/浏览器验收。

**发布门禁**：任一认证、数据隔离、备份恢复或核心 Citation 验收失败，V2 保持 blocked。

## 3. V2 明确不做

- 公开注册、增长、支付和运营后台。
- 共享项目、团队协作、复杂 RBAC 和公开分享链接。
- Kubernetes、微服务、多地域高可用和大规模压测。
- Redis 集群、Celery、消息总线和多 Worker，除非容量数据触发新 ADR。
- 对象存储、原生移动 App、离线编辑和实时协同。
- Hybrid Search、Rerank、Query Rewrite、Agent、知识图谱和自动学习分析。

## 4. Phase 结束要求

每个 Phase 结束必须更新对应模块设计文档，并记录：

- 实际完成范围和未完成项。
- 测试命令、环境、通过/跳过/失败数量。
- 安全 Review 和数据迁移结果。
- 新增技术债和下一阶段门禁。
- 是否允许部署到下一个环境。

## 5. V2 完成定义

V2 只有同时满足以下条件才算完成：

1. V1.1 发布门禁已关闭。
2. 邀请制认证、Session 撤销和停用用户可用。
3. PostgreSQL、Chroma、文件流、Worker 和 RAG 全链路用户隔离通过。
4. PC、手机和平板通过 HTTPS 使用同一账号数据。
5. 配额、基础限流、管理员最小能力和审计可用。
6. 联合备份和隔离恢复通过。
7. 5-20 人邀请内测核心流程通过。
8. 没有为了未来规模引入未经证据支持的复杂基础设施。
