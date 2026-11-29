# P10-1 磁盘/临时目录治理与 Docker 自愈（2026-11-29）

## 1. 磁盘清理
- 新脚本 `scripts/disk-cleanup.ps1`：仅清理 `%TEMP%\trivy-*`、`*.dmp`、`uavp_*.jar`；低水位以下立即清理，否则只清 >24h；全程日志、路径安全检查。
- 实测：伪造 2 天前 `trivy-test-*` 目录被正确删除；当前 C 盘 44.24GB，dry-run 无误删。
- 计划任务 `UAV-Disk-Cleanup`：每日 **04:00**，Status=Ready（Next Run 11-30 04:00）。

## 2. 磁盘告警
- 新增 `HostCDiskUsageHigh`（>85%，10m）与 `HostCDiskUsageCritical`（>95%，5m），监控 node-exporter 的 `/mnt/host/c`。
- `promtool` 校验 23 条规则通过；Prometheus 已 reload，API `/api/v1/rules` 可见两条规则。

## 3. Docker 自愈
- 新脚本 `scripts/docker-health.ps1`：检查 docker info；异常时 `wsl -t docker-desktop` + 启动 Docker Desktop，等待 180s；`-StartStack` 拉起 V2；`-Watch` 常驻；Kafka 启动失败时自动 `docker rm -f uav-kafka` 并重试。
- 启动项 `%APPDATA%\...\Startup\uav-docker-health.cmd`：登录后隐藏运行 `-Watch -StartStack`。
- 实测：`-CheckOnly` 返回 healthy；`wsl -t docker-desktop` 后 `-StartStack` 恢复 V2，Kafka 重试后 running；**22 个 V2 容器全部 Up/healthy**（含 gateway/console/7 API/engine/kafka）。

## 4. 日志
- 清理/自愈日志：`G:\FILES\weather\logs\ops\disk-cleanup-*.log`、`docker-health-*.log`。

## 结论
P10-1 验收通过：清理可重复、告警已生效、Docker/Kafka 自愈与登录守护已配置；真实冷重启全栈演练留给 P10-3。
