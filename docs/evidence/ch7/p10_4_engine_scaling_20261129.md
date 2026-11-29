# P10-4 引擎扩展与容量固化（2026-11-29）

## 变更
- `algorithm-engine` 并发从默认 10 提升到 **20**（`ALGORITHM_ENGINE_MAX_CONCURRENT_TASKS=20`）。
- 新增第二副本 `algorithm-engine-2`：同一 Kafka 消费组 `algorithm-engine-group-tasks`，6 分区由两个 consumer 各承担 3 个；两副本各 20 并发，总并发 40。
- `docker-health.ps1 -StartStack` 会同时拉起两副本，Kafka 失败自动重试。

## 结果（50 并发 × 10 UAV/200 单）
| 配置 | wall | 成功 | 最长单任务 |
|---|---|---|---|
| 单副本（并发 10） | 200.2 s | 50/50 | 198.8 s |
| 单副本（并发 20） | 194.0 s | 50/50 | 192.8 s |
| **双副本（各 20）** | **108.5 s** | **50/50** | 107.4 s |
| **双副本（复测）** | **102.7 s** | **50/50** | 101.3 s |

- 两次 50 并发均 `mission_plan` **50/50** 一致；Kafka 两消费组全分区 **LAG=0**。
- 双副本 consumer 分布：3/3 分区；两容器均 healthy。
- 结论：50 并发稳定 <110s，较单副本约 **1.9x** 提升；生产可承诺 30 并发，50 并发建议保持双副本并监控 CPU。

## 证据
- `perf/p10_capacity_50_2replica.json`
- `perf/p10_capacity_50_2replica_run2.json`
- `perf/p10_capacity_50_tuned.json`（单副本并发 20）
