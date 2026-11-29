#requires -Version 5.1
<#
.SYNOPSIS
  UAV 平台主机磁盘/临时目录安全清理（P10-1）。
.DESCRIPTION
  只清理已知可再生的临时缓存，不触碰业务数据：
  - %TEMP%\trivy-* 扫描缓存目录
  - %TEMP%\*.dmp 崩溃转储
  - %TEMP%\uavp_*.jar 本地构建临时 jar
  当 C 盘低于 MinFreeGB 时立即清理；否则只清理超过 24 小时的项。
.PARAMETER MinFreeGB
  C 盘低水位（默认 15GB）。
.PARAMETER DryRun
  只打印将删除项，不实际删除。
.EXAMPLE
  pwsh -File scripts/disk-cleanup.ps1 -DryRun
#>
[CmdletBinding()]
param(
    [int]$MinFreeGB = 15,
    [switch]$DryRun,
    [string]$LogDir = 'G:\FILES\weather\logs\ops'
)

$ErrorActionPreference = 'Stop'
$temp = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd('\')
if (-not (Test-Path -LiteralPath $LogDir)) { New-Item -ItemType Directory -Path $LogDir -Force | Out-Null }
$logFile = Join-Path $LogDir ('disk-cleanup-{0}.log' -f (Get-Date -Format 'yyyyMMdd'))
function Write-Log([string]$msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $msg
    Write-Host $line
    Add-Content -LiteralPath $logFile -Value $line -Encoding UTF8
}

$drive = Get-PSDrive C
$freeBefore = [double]$drive.Free
$lowWater = $MinFreeGB * 1GB
$urgent = $freeBefore -lt $lowWater
$ageLimit = if ($urgent) { [TimeSpan]::FromHours(1) } else { [TimeSpan]::FromHours(24) }
Write-Log ("start dryRun={0} freeGB={1:N2} urgent={2} ageLimitHours={3}" -f $DryRun, ($freeBefore / 1GB), $urgent, $ageLimit.TotalHours)

$targets = New-Object System.Collections.Generic.List[object]
# 1) trivy 扫描缓存目录
Get-ChildItem -LiteralPath $temp -Directory -Filter 'trivy-*' -ErrorAction SilentlyContinue | ForEach-Object {
    if ($_.LastWriteTime -lt (Get-Date).Add(-$ageLimit)) {
        $targets.Add([pscustomobject]@{ Path = $_.FullName; Kind = 'trivy-cache'; Size = (Get-ChildItem -LiteralPath $_.FullName -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum })
    }
}
# 2) 崩溃转储 + 临时构建 jar
Get-ChildItem -LiteralPath $temp -File -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -like '*.dmp' -or $_.Name -like 'uavp_*.jar'
} | ForEach-Object {
    if ($_.LastWriteTime -lt (Get-Date).Add($ageLimit)) {
        $targets.Add([pscustomobject]@{ Path = $_.FullName; Kind = 'temp-file'; Size = $_.Length })
    }
}

$plannedBytes = ($targets | Measure-Object Size -Sum).Sum
Write-Log ("planned items={0} bytes={1:N0}" -f $targets.Count, $plannedBytes)
foreach ($t in $targets) {
    $safe = $t.Path.StartsWith($temp + '\', [StringComparison]::OrdinalIgnoreCase)
    if (-not $safe) { Write-Log ("skip unsafe path: " + $t.Path); continue }
    if ($DryRun) {
        Write-Log ("DRY-RUN would remove {0} ({1:N0} bytes)" -f $t.Path, $t.Size)
        continue
    }
    try {
        Remove-Item -LiteralPath $t.Path -Recurse -Force -ErrorAction Stop
        Write-Log ("removed {0} ({1:N0} bytes)" -f $t.Path, $t.Size)
    } catch {
        Write-Log ("remove failed {0}: {1}" -f $t.Path, $_.Exception.Message)
    }
}
$freeAfter = [double](Get-PSDrive C).Free
Write-Log ("done freeGB={0:N2} freedGB={1:N2}" -f ($freeAfter / 1GB), (($freeAfter - $freeBefore) / 1GB))
if (-not $DryRun -and $freeAfter -lt $lowWater) {
    Write-Log ("WARN still below low water: freeGB={0:N2} < {1}" -f ($freeAfter / 1GB), $MinFreeGB)
    exit 2
}
exit 0
