# P7-3 凭据轮换辅助脚本
# validate：校验 admin 登录与 JWT_SECRET 长度，不改动
# admin：真实轮换 admin 密码（需 -Confirm），新密码写 DPAPI
# jwt-plan：打印 JWT 轮换步骤，不修改 .env
param(
    [ValidateSet("validate", "admin", "jwt-plan")]
    [string]$Mode = "validate",
    [switch]$Confirm,
    [string]$EnvFile = "D:\Developer\workplace\py\iteam\trae\.env",
    [string]$SecretDir = "G:\FILES\weather\.secrets",
    [string]$AdminSecretFile = "G:\FILES\weather\.secrets\admin_20261129.dpapi.txt",
    [string]$PlatformUrl = "http://127.0.0.1:8251"
)

$ErrorActionPreference = "Stop"

function Get-EnvValue([string]$key) {
    if (-not (Test-Path $EnvFile)) { throw ".env 不存在: $EnvFile" }
    $m = Select-String -Path $EnvFile -Pattern "^$key=(.*)$"
    if (-not $m) { throw ".env 缺少 $key" }
    return $m.Matches[0].Groups[1].Value.Trim()
}

function Get-AdminPassword {
    if (-not (Test-Path $AdminSecretFile)) { throw "admin DPAPI 文件不存在: $AdminSecretFile" }
    $sec = Get-Content $AdminSecretFile | ConvertTo-SecureString
    return [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}

function Invoke-Login([string]$password) {
    $body = @{ username = "admin"; password = $password } | ConvertTo-Json -Compress
    try {
        $r = Invoke-WebRequest "$PlatformUrl/api/v1/auth/login" -Method Post -Body $body `
            -ContentType "application/json" -TimeoutSec 15 -UseBasicParsing -SkipHttpErrorCheck
        $j = [string]$r.Content | ConvertFrom-Json
        if ($j.success -and $j.data.token) { return $j.data.token }
        return $null
    } catch { return $null }
}

$jwt = Get-EnvValue "JWT_SECRET"
try {
    $bytes = [Convert]::FromBase64String($jwt)
    $jwtOk = $bytes.Length -ge 32
} catch { $jwtOk = $false; $bytes = @() }

$adminPw = Get-AdminPassword
$token = Invoke-Login $adminPw
Write-Host ("JWT_SECRET base64_bytes=" + $bytes.Length + " ok=" + $jwtOk)
Write-Host ("admin_login=" + [bool]$token)

if ($Mode -eq "validate") {
    if (-not $jwtOk -or -not $token) { throw "凭据校验失败" }
    Write-Host "validate OK；轮换步骤见 docs/runbooks/credential-rotation.md"
    exit 0
}

if ($Mode -eq "jwt-plan") {
    Write-Host @"

JWT 轮换计划（不自动执行）：
1) 备份 $EnvFile（含 secret，勿提交 git）
2) openssl rand -base64 48 生成新 secret（解码需 >=32 字节）
3) 更新 .env 的 JWT_SECRET
4) docker compose -p uav-platform-v2 -f docker-compose.yml up -d --force-recreate
5) docker compose ... up -d --no-deps --force-recreate console
6) 验证旧 token 失效、admin 新登录、Prometheus 10/10、console 业务页
回滚：恢复 .env 备份 -> 重复 4/5；旧 token 会重新有效，需评估。
"@
    exit 0
}

if ($Mode -eq "admin") {
    if (-not $Confirm) { throw "admin 轮换会立即改密码；请加 -Confirm" }
    if (-not $token) { throw "当前 admin 无法登录，停止轮换" }
    $chars = (48..57) + (65..90) + (97..122)
    $newPw = -join (1..32 | ForEach-Object { [char]($chars | Get-Random) })
    $body = @{ password = $newPw } | ConvertTo-Json -Compress
    $r = Invoke-WebRequest "$PlatformUrl/api/v1/users/1/reset-password" -Method Post -Body $body `
        -ContentType "application/json" -Headers @{ Authorization = "Bearer $token" } `
        -TimeoutSec 20 -UseBasicParsing -SkipHttpErrorCheck
    if ($r.StatusCode -ne 200) { throw "重置密码失败: HTTP $($r.StatusCode)" }
    $oldLogin = Invoke-Login $adminPw
    $newLogin = Invoke-Login $newPw
    if ($oldLogin -or -not $newLogin) { throw "轮换校验失败（旧密码仍可用或新密码不可用）" }
    New-Item -ItemType Directory -Force -Path $SecretDir | Out-Null
    $out = Join-Path $SecretDir ("admin_rotated_" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".dpapi.txt")
    ConvertFrom-SecureString (ConvertTo-SecureString $newPw -AsPlainText -Force) | Set-Content -LiteralPath $out -Encoding ascii
    Write-Host "admin 轮换成功（旧密码已失效）；新密码 DPAPI: $out"
    Write-Host "回滚约束：不得恢复默认密码；失败时用新 DPAPI 登录，遗失需另一 SUPER_ADMIN 重置。"
    exit 0
}
