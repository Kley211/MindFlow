# ADR-012：采用 TanStack Query 管理前端服务端状态

- **ADR编号**：ADR-012
- **标题**：前端服务端状态使用 TanStack Query，UI 状态继续使用 React 内建状态
- **状态**：已接受

## 背景

V1 前端通过一个大型 `main.tsx` 和多个 `useEffect/useState` 手动加载 Document、Session、Message 和 Note。V1.1 增加 Project CRUD、Job 详情、Note 搜索和更多 Mutation，继续手工维护请求、轮询和缓存失效容易产生过期数据和重复逻辑。

## 候选方案

1. 继续使用原生 fetch + 自定义 hooks
2. 使用 TanStack Query 管理服务端状态
3. 使用 Redux Toolkit + RTK Query 管理全部状态

## 最终决策

引入 TanStack Query，仅管理 Project、Document、Job、Session、Message 和 Note 等服务端状态。菜单开关、输入框、Citation Drawer、当前页面等 UI 状态继续使用 `useState/useReducer`。

迁移按页面逐步进行，不要求一次性重写全部前端。现有 typed API client 保留，TanStack Query 调用该客户端而不是取代 HTTP 契约层。

## 决策原因

- 原生支持缓存、Mutation 后失效、条件轮询、Loading/Error 状态和请求去重。
- 适合 V1.1 增加的 Project 和 Job 状态，而不需要全局状态框架。
- 可以增量接入，控制单人开发成本。
- 生态成熟，测试资料和面试价值较高。

## 放弃其他方案原因

- 自定义 hooks 可行，但需要重复实现缓存失效、轮询停止和请求竞态处理。
- Redux Toolkit 对当前单用户产品偏重，把本地 UI 状态和服务端状态统一放入 Store 会增加样板代码。

## 风险

- Query Key 设计不一致会导致错误缓存或跨项目数据显示。
- 迁移期间可能同时存在旧 useEffect 和新 Query，产生重复请求。
- 团队需要理解 staleTime、gcTime、invalidation 和 enabled 语义。

## 未来迁移方案

V2 继续复用 TanStack Query，在请求层增加认证 Header 和用户作用域 Query Key。若未来出现复杂离线编辑，再单独评估持久化缓存或其他状态方案。
