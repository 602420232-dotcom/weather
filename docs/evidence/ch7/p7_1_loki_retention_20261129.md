# P7-1 Loki retention 物理删除验证（2026-11-29）

## 目标
验证 **真实 retention**（非 delete request）会物理删除过期 chunk，并确认 compactor 执行记录。

## 测试环境（隔离，不碰 V2 数据）
- 临时容器：`loki-retention-test`（grafana/loki:2.9.8，127.0.0.1:3101）
- 配置：`uav-platform-v2/monitoring/loki-retention-test.yaml`
  - `schema_config.index.period: 24h`（TSDB 强制要求）
  - `limits_config.retention_period: 1m`
  - `compactor.compaction_interval: 1m`、`retention_delete_delay: 10s`、`retention_delete_worker_count: 10`
- 数据：推送一条当前时间日志 `service="retention-real-test"`，`POST /flush` 强制落盘，等待 table 上传。

## 结果
| 检查项 | 结果 |
|---|---|
| retention marker | `loki_boltdb_shipper_retention_marker_count_total{table="index_20786"} = 1` |
| 处理动作 | `loki_boltdb_shipper_retention_marker_table_processed_total{action="deleted",table="index_20786"} = 1` |
| 物理 chunk 文件 | `find /loki/storage -path "*fake*" -type f` = **0** |
| 查询 | `GET /loki/api/v1/query_range?query={service="retention-real-test"}` → HTTP 200，`result: []` |
| compactor 日志 | `applying retention with compaction` → `mark file created` → marker processed |

## 结论
- retention=1m + compactor 正常时，过期 chunk **被物理删除**，查询返回空；marker 指标可证明删除任务执行。
- 测试实例已删除（容器/卷），V2 Loki 未受影响。

## 注意事项
- 曾在 V2 Loki 用 8 天回填日志验证：retention 7d 对**当前 table** 中回填数据不会立即删除（table-age 语义），并出现过 chunk 已删但索引仍引用导致 500 的窗口；生产应避免回填超过 retention 的旧数据，或使用 delete request 清理。
- retention 参数：生产为 168h / compaction 10m / delete delay 2h；测试实例为 1m/1m/10s，仅用于验证。
