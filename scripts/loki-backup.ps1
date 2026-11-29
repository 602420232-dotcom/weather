# Loki 全量备份脚本（P7-1）
# 用法：pwsh -File .\scripts\loki-backup.ps1 -BackupDir G:\FILES\weather\backups\loki
param(
    [string]$BackupDir = "G:\FILES\weather\backups\loki",
    [string]$Project = "uav-platform-v2",
    [string]$LokiContainer = "uav-loki",
    [string]$PromtailContainer = "uav-promtail"
)

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$repo = Join-Path $root "uav-platform-v2"
$volume = "${Project}_loki_data"
$ts = Get-Date -Format "yyyyMMdd-HHmmss"
$archive = "loki-$ts.tgz"

New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null

Write-Host "[1/5] 停止 Promtail/Loki（短暂停写）..."
docker stop $PromtailContainer $LokiContainer | Out-Null

try {
    Write-Host "[2/5] 打包数据卷 $volume ..."
    docker run --rm -v "${volume}:/data:ro" -v "${BackupDir}:/backup" alpine `
        sh -c "tar czf /backup/$archive -C /data ."
    if ($LASTEXITCODE -ne 0) { throw "tar 打包失败" }

    Write-Host "[3/5] 复制配置..."
    Copy-Item (Join-Path $repo "monitoring\loki-config.yaml") $BackupDir -Force
    Copy-Item (Join-Path $repo "monitoring\promtail-config.yaml") $BackupDir -Force
    Copy-Item (Join-Path $repo "monitoring\grafana\provisioning") (Join-Path $BackupDir "grafana-provisioning-$ts") -Recurse -Force
}
finally {
    Write-Host "[4/5] 启动 Loki，等待 ready..."
    docker start $LokiContainer | Out-Null
    $ready = $false
    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 2
        try {
            $r = Invoke-WebRequest "http://127.0.0.1:3100/ready" -UseBasicParsing -TimeoutSec 5 -SkipHttpErrorCheck
            if ($r.StatusCode -eq 200) { $ready = $true; break }
        } catch { }
    }
    if (-not $ready) { Write-Warning "Loki 未在 60s 内 ready，请检查" }
    Write-Host "[5/5] 启动 Promtail..."
    docker start $PromtailContainer | Out-Null
}

$file = Join-Path $BackupDir $archive
if (Test-Path $file) {
    $sizeMb = [Math]::Round((Get-Item $file).Length / 1MB, 2)
    Write-Host "[OK] 备份完成: $file ($sizeMb MB)"
} else {
    throw "备份文件不存在: $file"
}
