# ADR-018：采用服务端会话与 HttpOnly Cookie

- **ADR编号**：ADR-018
- **标题**：V2 使用数据库会话和 HttpOnly Secure Cookie，不把长期 Token 放入 localStorage
- **状态**：已接受

## 背景

MindFlow 需要跨 PC、手机和平板登录，并支持退出、停用用户和会话过期。V2 不需要开放 API 给第三方，也不需要复杂 OAuth 资源服务器。

## 候选方案

1. PostgreSQL 服务端 Session + HttpOnly Cookie
2. JWT Access Token + Refresh Token
3. 浏览器 localStorage 保存长期 JWT

## 最终决策

采用随机不可预测的服务端 Session ID，Session 记录存储在 PostgreSQL；浏览器使用 `HttpOnly`、`Secure`、适当 `SameSite` 的 Cookie。服务端每次请求根据 Session 查询用户状态和过期时间；退出或停用用户可以立即撤销 Session。

## 决策原因

- 私有小规模服务的会话数量有限，数据库查询成本可接受。
- 立即撤销、停用用户和多端会话管理更直接。
- 避免 XSS 直接读取长期 Token，符合浏览器 Web 应用安全实践。

## 放弃其他方案原因

- JWT 撤销和 Refresh Token 轮换需要额外状态、黑名单或短时效设计。
- 将长期 JWT 放进 localStorage 会扩大 XSS 后果，不符合 V2 安全要求。

## 风险

- 需要处理 CSRF、Cookie 配置、Session 过期和数据库清理。
- 多实例部署时需要共享 Session 存储。

## 未来迁移方案

若 V2 以后出现多实例或 API 客户端需求，可将 Session Adapter 迁移到 Redis 或成熟身份服务；认证领域接口和用户资源授权保持不变。
