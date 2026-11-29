# P7-1 Loki 运维收口（2026-11-29）

## 1. Retention 物理删除验证 ✅
- 隔离 Loki（retention=1m，compactor 1m/10s）验证通过：
  - `retention_marker_count_total{table="index_20786"}=1`
  - `retention_marker_table_processed_total{action="deleted",table="index_20786"}=1`
  - chunk 文件 0；查询返回空
- 测试实例已删除；V2 生产参数保持 168h / 10m / 2h。

## 2. Loki/Promtail/磁盘自监控 ✅
Prometheus 新增 targets：
| job | target | 状态 |
|---|---|---|
| loki | http://loki:3100/metrics | up |
| promtail | http://promtail:9080/metrics | up |
| node | http://node-exporter:9100/metrics | up |

新增规则（`observability_self_monitoring`，均 inactive 待触发）：
- `LokiDown`（critical，2m）
- `PromtailDown`（warning，5m）
- `PromtailDroppingEntries`（`increase(promtail_dropped_entries_total[5m])>0`）
- `LokiPushErrors`（Push 非 2xx）
- `ObservabilityDiskUsageHigh`（node 根分区 >85%，Loki 卷位于 Docker 数据根目录）

新增 `uav-node-exporter`（127.0.0.1:19100，挂载 `/:/host:ro`）。

## 3. Promtail level 解析 ✅
- `promtail-config.yaml` 增加 `match` 选择含级别行 + `regex` 提取 `level`；
- 不含级别行不走该分支，**不会丢行**；
- 验证：Loki labels 含 `level`；`{service="planning-api",level="INFO"}` 命中 1 条；Promtail 无解析错误。

## 4. 备份/恢复 runbook ✅
- Runbook：`trae/docs/runbooks/loki-backup-restore.md`
- 脚本：`trae/scripts/loki-backup.ps1`
- 首次备份演练：
  - 归档 `G:\FILES\weather\backups\loki\loki-20261129-133735.tgz`（151,757 B）
  - 含 `tsdb-shipper-cache` / 索引卷内容；配置 `loki-config.yaml`、`promtail-config.yaml` 已复制
  - 备份后 Loki `/ready=ready`，Promtail/Loki/node targets 均为 up
- 恢复为破坏性操作，runbook 要求先备份当前卷、二次确认、恢复后验证。

## 结论
P7-1 四项验收全部完成：retention 物理删除、组件/磁盘自监控、level 解析、备份恢复 runbook + 演练。
