# ADR-005：MVP 不引入 Redis

- **ADR编号**：ADR-005
- **标题**：MVP 阶段不使用 Redis 和 Celery
- **状态**：已接受

## 背景

MVP 是本地单用户应用，不需要缓存、Session、分布式限流或消息队列。知识库构建需要异步执行，但规模有限。

## 候选方案

1. 不引入 Redis，使用本地后台任务/Worker 与 PostgreSQL 状态
2. Redis + Celery
3. Redis 仅作为缓存或任务状态存储

## 最终决策

不引入 Redis、Celery、Redis Session、Redis Cache 或 Redis 限流。异步任务的关键状态持久化在 PostgreSQL。

## 决策原因

- 减少本地服务数量和运维成本。
- PostgreSQL 状态足以支持单用户任务进度和失败页记录。
- 避免把可靠业务状态放在易失性缓存中。

## 放弃其他方案原因

- Redis + Celery 对当前并发和任务规模过度设计。
- Redis 仅做缓存不能解决核心引用、任务状态和数据一致性问题。

## 风险

- 进程崩溃后的任务恢复能力有限。
- 多进程并发和跨节点扩展能力不足。

## 未来迁移方案

进入多人线上版本后，根据任务吞吐、并发和限流需求评估 Redis；必要时引入 Celery/RQ 等任务系统，并保留 PostgreSQL 作为任务最终状态来源。
