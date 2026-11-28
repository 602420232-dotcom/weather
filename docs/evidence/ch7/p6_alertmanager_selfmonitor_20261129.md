# P6-4 告警投递自监控（2026-11-29）

## 背景
此前只能在接收器不可达后手工查 `alertmanager_notification_requests_failed_total`，缺少持续自监控。

## 实现
- Prometheus 新增 `alertmanager` 抓取 job：`alertmanager:9093`（健康 up）。
- 新增规则 `AlertmanagerNotificationFailing`：
  - expr：`increase(alertmanager_notification_requests_failed_total{integration="webhook"}[5m]) > 0`
  - severity=warning / category=observability，`for: 0m`
  - 路由到 null（告警通道本身故障时避免循环投递），在 Prometheus/Alertmanager UI 与指标中可见。

## 演练
| 步骤 | 结果 |
|---|---|
| Prometheus 抓取 alertmanager | health=up |
| 接收器停止后发送 critical | webhook 失败计数 **7 → 15** |
| 规则状态 | **firing**，value≈9.63，activeAt 20:23:00Z |
| Prometheus active alerts | AlertmanagerNotificationFailing ×1 |
| 接收器恢复 | 后续通知可送达（前序测试已验） |

## 说明
- warning 级 meta 告警不推业务 webhook（通道故障时会再失败）；其价值在 Prometheus/Grafana 可见与值班巡检。
- 失败窗口 5 分钟；恢复后规则随窗口老化自动恢复 inactive。
