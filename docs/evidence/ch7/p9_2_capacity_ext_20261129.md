# P9-2 容量扩展与引擎并发（2026-11-29）

## 结果
| 并发 | wall | 成功 | 最长单任务 | mission_plan |
|---|---|---|---|---|
| 20 | 109.8 s | 20/20 | 109.5 s | 20/20 |
| 30 | **118.5 s** | 30/30 | 117.8 s | 30/30 |
| 50 | **200.2 s** | 50/50 | 198.8 s | 50/50 |

- 30/50 并发均无超时/丢弃；Kafka `algorithm-engine-group-tasks`、`planning-api-result-group` 全分区 **LAG=0**。
- 50 并发时延约 200s，客户端超时需 >210s；engine 仍为串行主瓶颈，20→30 时延增长平缓、30→50 明显。
- 建议：生产承诺 20 并发（<2min）；30 并发可试运行；50 并发仅作为容量边界，需扩展 algorithm-engine worker/分区消费或限流。

## 环境事件（已处理）
- 压测期间 **C 盘仅剩 0.21GB**，Docker Desktop 无法启动，V2 服务全部停止。
- 处理：清理 `%TEMP%` 下 **39.86GB trivy 缓存**与崩溃转储/临时 jar（约 1.1GB）；C 盘恢复至 **44.57GB**；`wsl -t docker-desktop` + 重启 Docker Desktop；重建 Kafka 容器并拉起 V2，全部服务恢复 healthy。
- 教训：C 盘/临时目录需要监控与定期清理；trivy 缓存需设上限。磁盘告警已存在，但真实通知渠道未配置（P7-2/P9-4）。

## 证据
- `perf/p9_capacity_30x10x200.json`
- `perf/p9_capacity_50x10x200.json`
