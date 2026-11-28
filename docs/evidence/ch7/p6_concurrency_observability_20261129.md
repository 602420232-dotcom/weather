# P6-3 / P6-4 验证记录（2026-11-29）

## P6-3 并发回归（3 × 10 架 / 200 单）

| 并发 | 任务ID | 状态 | 耗时 | 路线数 | 车辆数 |
|---|---|---|---|---|---|
| 1 | 18 | SUCCESS | 15.2 s | 10 | 10 |
| 0 | 19 | SUCCESS | 17.3 s | 10 | 10 |
| 2 | 20 | SUCCESS | 17.2 s | 10 | 10 |

- 全部成功；最慢 17.3 s；`mission_plan` 由 11 增至 14（3 条新增一致）。
- 证据：`perf/p6_concurrency_3x10x200.json`

## P6-4 可观测性

- **Prometheus**：10/10 targets up；规则 14 组 / 39 条（service_availability、jvm_runtime、kafka_consumer_lag、mysql/redis 连接池、SLA 等）已加载；`/api/v1/alerts` 当前无触发。
- **Alertmanager**：`/api/v2/status` 200，ready。
- **Grafana**：5 个 dashboard 已 provision（Kafka 监控、服务健康总览、算法引擎监控、系统资源监控、UAV Platform Overview）；数据源 URL 由错误的 `prometheus:19091` 修正为 `prometheus:9090`，`/api/datasources/1/health` 返回 OK。
- **管理员密码**：已重置并用 DPAPI 存入 `G:\\FILES\\weather\\.secrets\\grafana_admin_20261129.dpapi.txt`。
- **未完成**：日志聚合方案（Loki/ELK/暂不做）待拍板；告警通知渠道未接。
