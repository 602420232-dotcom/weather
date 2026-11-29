# Loki Retention 与日志看板 taskId 复查（2026-11-29）

## Retention
- `monitoring/loki-config.yaml`：
  - `limits_config.retention_period: 168h`（7 天）
  - `compactor.retention_enabled: true`、`delete_request_store: filesystem`、`working_directory: /loki/compactor`
- 重启 `uav-loki` 后：
  - `/config` 返回 `retention_enabled: true`、`retention_period: 1w`（168h）
  - 日志：`compactor is ACTIVE in the ring` / `starting compactor`
  - 健康：`/ready` = `ready`
- **验证边界**：配置与 compactor 已生效；因 compactor 需等待约 10 分钟 ring 稳定且需 >7 天旧数据才会实际删除，本次未观察到物理删除。

## Grafana 日志看板 taskId 复查
- 看板 `UAV Platform - 日志检索`（uid=uav-logs）新增 textbox 变量 `taskId`（默认 `.*`），三个面板查询均带 `|~ "$taskId"`。
- 浏览器（Playwright/Edge）登录 Grafana 后打开：
  `…/d/uav-logs/?var-taskId=ab55966b86d74b8aa7c7c80516df64db&from=now-12h&to=now`
- 结果：页面文本包含该 taskId 与 `Task submitted`；Planning API 面板实际显示该任务的提交/保存/状态日志。
- 截图：`docs/evidence/ch7/frontend_probe/p6_loki_dashboard_taskid.png`

## 提交
- 子模块 `uav-platform-v2`：loki-config + logs dashboard 变更
- 主仓 `trae`：本证据与截图
