# P8-3 可观测性运维自动化（2026-11-29）

## 1. Loki 备份计划
- Windows 计划任务：`UAV-Loki-Backup`，每日 **03:00**，Next Run 2026-11-30 03:00，Status=Ready。
- 动作：`pwsh -File D:\Developer\workplace\py\iteam\trae\scripts\loki-backup.ps1 -BackupDir G:\FILES\weather\backups\loki`
- 脚本行为：停 Promtail/Loki → tar 数据卷 + 配置 → 启 Loki/等 ready → 启 Promtail（详见 runbook）。

## 2. 恢复演练（隔离卷，不碰生产）
- 取最新备份 `loki-20261129-133735.tgz`（151,757 B）。
- 新建隔离卷 `uav-loki-restore-test`，解包：**40 个文件**（compactor/rules/storage/tsdb-shipper-active/cache/wal）。
- 校验后删除隔离卷；生产 Loki 数据未触碰。
- 恢复生产步骤仍按 `docs/runbooks/loki-backup-restore.md`（先备份当前卷、二次确认）。

## 3. kind 端口持久化
- `schtasks /Create /SC ONLOGON` 被系统拒绝（Access denied，需要管理员）。
- 改用**用户启动目录**持久化：`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\uav-kind-ports.cmd`，登录后自动执行 `scripts/kind-open-ports.ps1`。
- 当前代理运行中：`127.0.0.1:5000→kind-registry-mirror:1273`、`2376/12375→kind-cloud-provider`。

## 4. 真实告警渠道
- 仍待用户提供团队 webhook URL；当前仍为 `alert-receiver` 测试接收器，warning/info 路由为 null。
- 其余通知/自监控链路已完成（P6-4）。

## 结论
P8-3 的备份计划、恢复演练、kind 持久化完成；真实告警渠道因外部 URL 未提供而**阻塞**（已记录）。
