# P6-4 告警通知闭环验证（2026-11-29）

## 目标
只推 critical + 恢复通知；验证触发、送达、恢复、接收器不可达可发现。

## 实现
- Alertmanager 路由：`severity="critical"` → `team-webhook`；warning/info → `null`（丢弃）；`send_resolved: true`。
- 接收器：`alert-receiver` 容器（python:3.11-slim，uav-net 网络，端口 19095），日志落 `docs/evidence/ch7/alert_receiver_log.jsonl`。
- 配置：`monitoring/alertmanager.yml`（webhook `http://alert-receiver:19095/alert`）。
- 生产替换：把 URL 换成团队真实渠道（企业微信/钉钉/Slack webhook），本接收器仅测试用。

## 实测结果
| 场景 | 结果 |
|---|---|
| 发送 critical（P6TestCritical2） | 接收器收到 `status=firing` |
| 恢复（endsAt 置过去） | 接收器收到 `status=resolved` |
| 发送 warning | **未送达**（路由丢弃） |
| 停止接收器后发送 critical | `alertmanager_notification_requests_failed_total{integration="webhook"}` = **7**（可发现投递失败） |
| 接收器重启 | 后续 critical 正常送达 |

## 已知问题
- Prometheus 现有规则触发多条 `JVMGCPauseCritical`（GC 暂停阈值疑似误报），会进入 critical 通道；需后续调参/降噪（不影响通知链路）。
- 告警通知渠道目前是本地测试接收器，团队真实渠道 URL 待提供。

## taskId 串联（日志）
一次 mission 可在三处用同一 taskId 关联，不依赖原始请求体：
- planning-api：`任务规划已提交到数据库和Kafka, taskId=...`
- algorithm-engine：`Task submitted: <taskId>`
- planning-api consumer：`收到规划算法结果, taskId=...` / `任务规划完成: taskId=...`
证据可用 `docker logs uav-planning-api | grep taskId` 与 `docker logs uav-algorithm-engine` 交叉核对。
