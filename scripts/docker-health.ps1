#requires -Version 5.1
<#
.SYNOPSIS
  Docker Desktop / V2 栈健康检查与自愈（P10-1）。
.DESCRIPTION
  - 检查 docker info；异常时尝试重启 docker-desktop WSL + Docker Desktop；
  - 可选 -StartStack 在 Docker 恢复后拉起 V2 compose；
  - 可选 -Watch 常驻，每 IntervalSeconds 检查一次（用于 Startup 自愈）；
  - -CheckOnly 只检查，异常返回 1，不修改系统。
#>
[CmdletBinding()]
param(
    [switch]$CheckOnly,
    [switch]$Watch,
    [switch]$StartStack,
    [int]$IntervalSeconds = 600,
    [string]$LogDir = 'G:\FILES\weather\logs\ops'
)

$ErrorActionPreference = 'Continue'
if (-not (Test-Path -LiteralPath $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }
$logFile = Join-Path $LogDir ('docker-health-{0}.log' -f (Get-Date -Format 'yyyyMMdd'))
function Write-Log([string]$msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Write-Host $line
    Add-Content -LiteralPath $logFile -Value $line -Encoding UTF8
}

function Test-Docker {
    docker info *> $null
    return ($LASTEXITCODE -eq 0)
}

function Start-V2Stack {
    $root = Split-Path $PSScriptRoot -Parent
    $compose = Join-Path $root 'uav-platform-v2\docker-compose.yml'
    $envFile = Join-Path $root '.env'
    if (-not (Test-Path -LiteralPath $compose) -or -not (Test-Path -LiteralPath $envFile)) {
        Write-Log 'start-stack skipped: compose/.env not found'
        return
    }
    Get-Content -LiteralPath $envFile | ForEach-Object {
        if ($_ -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            Set-Item -Path ('Env:' + $Matches[1]) -Value $Matches[2]
        }
    }
    if (-not $env:REDIS_PASSWORD) { $env:REDIS_PASSWORD = 'UavRedis2024!' }
    Write-Log 'starting V2 stack'
    & docker compose -p uav-platform-v2 -f $compose up -d 2>&1 | ForEach-Object { Write-Log $_ }
    Start-Sleep -Seconds 10
    $kafkaStatus = (docker inspect -f '{{.State.Status}}' uav-kafka 2>$null)
    if ($kafkaStatus -ne 'running') {
        Write-Log ("kafka not running({0}); kafka retry" -f $kafkaStatus)
        docker rm -f uav-kafka 2>&1 | ForEach-Object { Write-Log $_ }
        Start-Sleep -Seconds 5
        & docker compose -p uav-platform-v2 -f $compose up -d 2>&1 | ForEach-Object { Write-Log $_ }
        Start-Sleep -Seconds 10
        Write-Log ("kafka after retry: " + (docker inspect -f '{{.State.Status}}' uav-kafka 2>$null))
    }
}

function Repair-Docker {
    Write-Log 'docker unhealthy; attempting recovery'
    wsl -t docker-desktop 2>&1 | ForEach-Object { Write-Log $_ }
    Start-Sleep -Seconds 3
    $exe = 'C:\Program Files\Docker\Docker\Docker Desktop.exe'
    if (Test-Path -LiteralPath $exe) {
        Start-Process -FilePath $exe | Out-Null
    } else {
        Write-Log 'Docker Desktop.exe not found'
        return $false
    }
    for ($i = 1; $i -le 18; $i++) {
        Start-Sleep -Seconds 10
        if (Test-Docker) {
            Write-Log ("docker recovered after {0}s" -f ($i * 10))
            return $true
        }
    }
    Write-Log 'docker recovery timeout (180s)'
    return $false
}

if (Test-Docker) {
    Write-Log 'docker healthy'
    if ($CheckOnly) { exit 0 }
} else {
    Write-Log 'docker unhealthy'
    if ($CheckOnly) { exit 1 }
    if (-not (Repair-Docker)) { exit 1 }
}

if ($StartStack) { Start-V2Stack }

if ($Watch) {
    Write-Log ("watch mode interval={0}s" -f $IntervalSeconds)
    while ($true) {
        Start-Sleep -Seconds $IntervalSeconds
        if (-not (Test-Docker)) {
            if (Repair-Docker) {
                if ($StartStack) { Start-V2Stack }
            }
        }
    }
}
