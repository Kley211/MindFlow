# ADR-020：使用私有反向代理提供 HTTPS

- **ADR编号**：ADR-020
- **标题**：公网入口仅通过反向代理 HTTPS 暴露 Web/API
- **状态**：已接受

## 背景

V2 要支持手机、平板和朋友远程访问，需要固定地址和加密传输。数据库、Chroma、OCR 和文件存储不能暴露到公网。规模低，不需要 Kubernetes 或多地域高可用。

## 候选方案

1. Caddy/Nginx 反向代理 + 自动/托管 TLS
2. FastAPI 直接终止 TLS 并暴露端口
3. Kubernetes Ingress/云负载均衡

## 最终决策

采用单独反向代理容器（优先 Caddy，或等价 Nginx）终止 HTTPS，并将请求转发到内部 Web/API。Compose 内部服务不发布公网端口；仅反向代理绑定服务器入口。

## 决策原因

- TLS 证书、重定向、安全 Header 和代理配置集中管理。
- 与现有 Docker Compose 兼容，个人维护成本低。
- 明确隔离公网边界，减少数据库和文件服务暴露风险。

## 放弃其他方案原因

- FastAPI 直接终止 TLS 会把证书、Header、静态文件和代理职责混在应用内。
- Kubernetes/云负载均衡超出 5-20 用户和单实例目标。

## 风险

- DNS、端口转发、证书续期和家庭网络可能导致可达性问题。
- 反向代理错误配置可能绕过安全 Header 或暴露内部服务。

## 未来迁移方案

保留标准 HTTP 内部端口和健康检查；未来迁移云 VM、托管 Load Balancer 或 Kubernetes 时只替换入口层，不修改业务 API。
