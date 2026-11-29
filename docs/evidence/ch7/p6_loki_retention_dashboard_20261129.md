# Loki Retention 物理删除测试 + taskId 报错日志 + kind 端口（2026-11-29）

## 1. Retention 配置（已写入 loki-config.yaml）

```yaml
ingester:
  max_chunk_age: 2h

compactor:
  working_directory: /loki/compactor
  retention_enabled: true
  delete_request_store: filesystem
  compaction_interval: 10m
  retention_delete_delay: 2h
  retention_delete_worker_count: 150

limits_config:
  retention_period: 168h
  reject_old_samples: true
  reject_old_samples_max_age: 168h
  max_query_length: 721h
```

`/config` 验证：`retention_enabled: true`、`retention_period: 1w`、`compaction_interval: 10m`、`retention_delete_delay: 2h`、`max_chunk_age: 2h`；`/ready`=ready。

## 2. 8 天前旧日志与物理删除

- 为写入 8 天前日志，临时放大 `ingester.max_chunk_age`（默认 2h 会拒绝 1h 外旧样本），推送：
  `{"streams":[{"stream":{"service":"retention-test","container":"retention-test"},"values":[["<8d_ns>","P6 retention old log 8d test"]]}]}`
- 推送后查询确认可见（2 条）。
- **Retention 行为说明（重要）**：Loki 的 retention 以 **index table 年龄**为准；8 天前的样本写入时落在**当前 table**，不会立刻被 7 天 retention 删除。compactor 日志出现 `applying retention with compaction`、`mark file created`，指标 `retention_marker_table_processed_total{action="deleted",table="index_20778"} = 1`，证明 retention 扫描/标记已执行。
- 为验证**物理删除链路**，对测试流发起 Loki delete request：
  `POST /loki/api/v1/delete?query={service="retention-test"}&start=<sec>&end=<sec>` → 204
- compactor 日志确认：`delete request for user added`；
- 等待约 2 分钟后查询：`streams = 0`，旧日志物理删除；重启后仍为 0（delete request 持久化生效）。
- 测试后已恢复生产参数（10m/2h，`reject_old_samples: true`）。

**结论**：retention 配置与 compactor 扫描已生效；对“回填到当前 table 的旧时间戳日志”，7 天 retention 不会立即物理删除（符合 table-age 语义），本次通过 delete request 验证了 compactor 物理删除链路并清理了测试数据。

## 3. taskId 变量查报错日志

- 通过 Kafka 注入一条 FAILED 结果（task_id=`p6errlog20261129`），planning-api consumer 产生：
  `规划任务状态已更新, taskId=p6errlog20261129, status=FAILED`
- Grafana「UAV Platform - 日志检索」使用 `var-taskId=p6errlog20261129` 打开，Planning API 面板与错误面板均命中 FAILED 日志。
- 截图：`frontend_probe/p6_loki_error_taskid.png`；测试 DB 行已清理。

## 4. kind 容器端口

- 容器：`kind-cloud-provider`（EXPOSE 2375/2376；当前实际无 TCP listener）、`kind-registry-mirror`（内部监听 1273）。
- 建立本机 loopback 代理（附加 `kind` 网络）：
  - `127.0.0.1:5000 -> kind-registry-mirror:1273`（registry `/v2/` 返回 200）
  - `127.0.0.1:2376 -> kind-cloud-provider:2376`
  - `127.0.0.1:12375 -> kind-cloud-provider:2375`（2375 已被 Docker Desktop 占用，改用 12375）
- 说明：代理端口已监听（TCP open）；cloud-provider 当前没有后端 TCP listener，HTTP 访问上游会失败，需其对应 kind 集群运行时才有服务。
- 脚本：`scripts/kind-open-ports.ps1`（可重复执行）。
