# Loki 备份与恢复 Runbook（P7-1）

> 范围：V2 栈 `uav-loki` 的日志数据卷 + Loki/Promtail/Grafana 配置。
> 不含 Grafana 自身的 `grafana_data` 卷（如需保留仪表盘历史，另做备份）。
> 结论：**每周一次全量备份 + 升级/改配置前备份**；恢复为破坏性操作，必须二次确认。

## 1. 备份

### 1.1 一键脚本（推荐）

```powershell
pwsh -File D:\Developer\workplace\py\iteam\trae\scripts\loki-backup.ps1 `
  -BackupDir G:\FILES\weather\backups\loki
```

脚本行为：
1. 停止 `uav-promtail`、`uav-loki`（短暂停写，避免 tar 期间文件变化）；
2. 用临时 alpine 容器打包卷 `uav-platform-v2_loki_data`；
3. 复制 `loki-config.yaml` / `promtail-config.yaml` / Grafana provisioning；
4. 启动 Loki，等待 `/ready`，再启动 Promtail；
5. 输出备份文件路径与大小。

### 1.2 手工等价命令

```powershell
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
$dir = "G:\FILES\weather\backups\loki"
New-Item -ItemType Directory -Force $dir | Out-Null
docker stop uav-promtail uav-loki
docker run --rm -v uav-platform-v2_loki_data:/data:ro -v "${dir}:/backup" alpine `
  sh -c "tar czf /backup/loki-$ts.tgz -C /data ."
docker start uav-loki uav-promtail
```

### 1.3 校验

```powershell
docker run --rm -v "${dir}:/backup" alpine tar tzf "/backup/loki-$ts.tgz" | Select-Object -First 20
(Get-Item "$dir\loki-$ts.tgz").Length / 1MB
Invoke-WebRequest http://127.0.0.1:3100/ready -UseBasicParsing
```

## 2. 恢复（破坏性，需确认）

> 恢复会**覆盖当前 Loki 数据卷**。执行前：先停写、先备份当前卷、确认备份可解包。
> 不要在保留期验证/故障排查中直接恢复生产卷；先在隔离实例验证。

```powershell
# 0) 二次确认；记录当前版本/时间
docker stop uav-promtail uav-loki

# 1) 先把当前卷备份一份（回滚点）
$rollback = "G:\FILES\weather\backups\loki\rollback-$(Get-Date -Format yyyyMMdd-HHmmss).tgz"
docker run --rm -v uav-platform-v2_loki_data:/data:ro -v "G:\FILES\weather\backups\loki:/backup" alpine `
  sh -c "tar czf /backup/$(Split-Path $rollback -Leaf) -C /data ."

# 2) 清空并解包指定备份（确认文件名！）
docker run --rm -v uav-platform-v2_loki_data:/data -v "G:\FILES\weather\backups\loki:/backup" alpine `
  sh -c "rm -rf /data/* /data/.* 2>/dev/null; tar xzf /backup/loki-YYYYMMDD-HHMMSS.tgz -C /data"

# 3) 启动并验证
docker start uav-loki uav-promtail
Invoke-WebRequest http://127.0.0.1:3100/ready -UseBasicParsing
```

### 恢复后验证

- `/ready` = `ready`；`up{job="loki"}`=1、`up{job="promtail"}`=1；
- 查询恢复前已知 taskId / 时间段日志，确认可检索；
- `retention_period` 仍为 168h（`/config`）；
- Grafana Loki 数据源 health=OK。

## 3. 回滚

- 用第 1 步生成的 `rollback-*.tgz` 重复"恢复"步骤；
- 回滚后同样验证 `/ready` 与日志检索；
- 若卷损坏无法恢复，可重建空卷（会丢历史日志，需用户确认）。

## 4. 注意事项

- 备份期间 Loki/Promtail 短停，业务日志会短暂中断；建议低峰执行。
- 不要 `docker volume rm` 当前卷；恢复用 tar 覆盖即可。
- 备份文件含日志内容，可能含业务数据/敏感信息，存放目录需访问控制。
- retention 与备份相互独立：备份保留策略自行定义（建议 ≥ 30 天），不要只依赖 Loki 7 天 retention。
- 测试环境验证记录：2026-11-29 首次备份演练（见 `trae/docs/evidence/ch7/p7_1_loki_retention_20261129.md`）。
