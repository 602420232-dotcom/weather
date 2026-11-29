# P7-3 安全运营回归脚本（四角色 + 全服务 403 + seed 幂等 + 轮换演练）
# 用法示例：
#   $env:MYSQL_ROOT_PASSWORD = "<从 .env 读取，勿写入命令行历史>"
#   pwsh -File .\scripts\p7-security-regression.ps1
# 说明：默认从 DPAPI 密钥库读取 admin 密码；测试用户会被自动清理。
param(
    [string]$AdminPassword = "",
    [string]$MySQLRootPassword = "",
    [string]$PlatformUrl = "http://127.0.0.1:8251",
    [string]$WeatherUrl  = "http://127.0.0.1:8252",
    [string]$AssimUrl    = "http://127.0.0.1:8253",
    [string]$RiskUrl     = "http://127.0.0.1:8254",
    [string]$ObsUrl      = "http://127.0.0.1:8255",
    [string]$PlanningUrl = "http://127.0.0.1:8256",
    [string]$UtmUrl      = "http://127.0.0.1:8259",
    [switch]$KeepTestUsers
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path $PSScriptRoot -Parent
$v2Root = Join-Path $repoRoot "uav-platform-v2"
$envFile = Join-Path $repoRoot ".env"
$secretFile = "G:\FILES\weather\.secrets\admin_20261129.dpapi.txt"
$dbContainer = "uav-mysql"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$testUsernames = @()

function Write-Step([string]$msg) { Write-Host "`n=== $msg ===" }

function Get-PlainSecret([string]$path) {
    $sec = Get-Content $path | ConvertTo-SecureString
    return [Runtime.InteropServices.Marshal]::PtrToStringAuto(
        [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
}

if (-not $AdminPassword) {
    if (-not (Test-Path $secretFile)) { throw "admin 密码未提供且 DPAPI 文件不存在: $secretFile" }
    $AdminPassword = Get-PlainSecret $secretFile
}
if (-not $MySQLRootPassword) {
    if ($env:MYSQL_ROOT_PASSWORD) { $MySQLRootPassword = $env:MYSQL_ROOT_PASSWORD }
    elseif (Test-Path $envFile) {
        $m = Select-String -Path $envFile -Pattern '^DB_ROOT_PASSWORD=(.*)$'
        if ($m) { $MySQLRootPassword = $m.Matches[0].Groups[1].Value.Trim() }
    }
    if (-not $MySQLRootPassword) { throw "缺少 MySQL root 密码（环境变量或 .env DB_ROOT_PASSWORD）" }
}

function Invoke-Api {
    param([string]$Method, [string]$Url, [string]$Token = "", $Body = $null, $ExtraHeaders = $null)
    $headers = @{}
    if ($Token) { $headers.Authorization = "Bearer $Token" }
    if ($ExtraHeaders) { foreach ($k in $ExtraHeaders.Keys) { $headers[$k] = $ExtraHeaders[$k] } }
    $params = @{ Uri = $Url; Method = $Method; Headers = $headers; TimeoutSec = 30; UseBasicParsing = $true; SkipHttpErrorCheck = $true }
    if ($null -ne $Body) {
        $params.Body = ($Body | ConvertTo-Json -Depth 8 -Compress)
        $params.ContentType = "application/json"
    }
    $r = Invoke-WebRequest @params
    $text = if ($r.Content -is [byte[]]) { [Text.Encoding]::UTF8.GetString($r.Content) } else { [string]$r.Content }
    return [pscustomobject]@{ Status = [int]$r.StatusCode; Text = $text }
}

function Get-Token([string]$username, [string]$password) {
    $r = Invoke-Api -Method POST -Url "$PlatformUrl/api/v1/auth/login" -Body @{ username = $username; password = $password }
    if ($r.Status -ne 200) { throw "登录 HTTP $($r.Status)" }
    $j = $r.Text | ConvertFrom-Json
    if (-not $j.success -or -not $j.data.token) { return $null }
    return $j.data.token
}

function Get-TokenClaims([string]$token) {
    $part = $token.Split(".")[1].Replace("-", "+").Replace("_", "/")
    while ($part.Length % 4) { $part += "=" }
    return [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($part)) | ConvertFrom-Json
}

function Invoke-Db([string]$sql) {
    $sql | docker exec -i -e "MYSQL_PWD=$MySQLRootPassword" $dbContainer mysql -uroot -N uav_platform
}

function New-TestUser {
    param([string]$roleName, [int]$roleId)
    $name = "p7t_$($roleName.ToLower())_$((Get-Random -Minimum 1000 -Maximum 9999))"
    $password = "P7#$(Get-Random -Minimum 100000 -Maximum 999999)!"
    $r = Invoke-Api -Method POST -Url "$PlatformUrl/api/v1/users" -Token $adminToken `
        -Body @{ username = $name; password = $password; nickname = $name; role = $roleName }
    if ($r.Status -ne 200) { throw "创建测试用户 $name 失败: HTTP $($r.Status) $($r.Text)" }
    $uid = (Invoke-Db "SELECT id FROM sys_user WHERE username='$name'").Trim()
    if (-not $uid) { throw "测试用户 $name 未落库" }
    Invoke-Db "UPDATE sys_user SET tenant_id=1 WHERE id=$uid; DELETE FROM sys_user_role WHERE user_id=$uid; INSERT INTO sys_user_role(user_id,role_id) VALUES($uid,$roleId);" | Out-Null
    $script:testUsernames += $name
    $token = Get-Token $name $password
    if (-not $token) { throw "测试用户 $name 登录失败" }
    return [pscustomobject]@{ Name = $name; UserId = [long]$uid; Password = $password; Token = $token; Role = $roleName }
}

function Test-Case {
    param([string]$Name, [string]$Method, [string]$Url, [string]$Token = "", $Body = $null, [int[]]$Expected, $Headers = $null)
    $r = Invoke-Api -Method $Method -Url $Url -Token $Token -Body $Body -ExtraHeaders $Headers
    $ok = $r.Status -in $Expected
    $businessOk = $true
    if ($ok -and ($r.Text -match '^\s*\{')) {
        try {
            $j = $r.Text | ConvertFrom-Json
            if ($j.PSObject.Properties.Name -contains "success" -and $j.success -eq $false -and $r.Status -eq 200) { $businessOk = $false }
        } catch { }
    }
    return [pscustomobject]@{
        name = $Name; method = $Method; status = $r.Status; expected = ($Expected -join "/");
        pass = ($ok -and $businessOk); body = $r.Text.Substring(0, [Math]::Min(140, $r.Text.Length))
    }
}

function Get-TableCount([string]$table) { return [int]((Invoke-Db "SELECT COUNT(*) FROM $table").Trim()) }

$missionBody = @{
    uavList = @(@{ id = "U1"; maxPayload = 40; maxEndurance = 3600; speed = 15; lat = 30.6; lng = 104.0 })
    taskList = @(@{ id = "T1"; lat = 30.61; lng = 104.01; demand = 1.0 })
    areaBounds = @{ minLat = 30.5; maxLat = 31.0; minLng = 103.8; maxLng = 104.5 }
    priorities = @{}
}
$weatherBody = @{ longitude = 116.4; latitude = 39.9 }
$riskBody = @{ type = "COMPOSITE"; longitude = 116.4; latitude = 39.9; altitude = 100 }

Write-Step "P7-3 regression start $stamp"
$adminToken = Get-Token "admin" $AdminPassword
if (-not $adminToken) { throw "admin 登录失败" }
$adminClaims = Get-TokenClaims $adminToken
Write-Host ("admin roles=" + ($adminClaims.roles -join ",") + " permissions=" + @($adminClaims.permissions).Count)

$roles = @(
    @{ name = "OPERATOR"; id = 3 },
    @{ name = "TENANT_ADMIN"; id = 2 },
    @{ name = "OBSERVER"; id = 4 }
)
$users = @{}
foreach ($role in $roles) {
    $u = New-TestUser -roleName $role.name -roleId $role.id
    $claims = Get-TokenClaims $u.Token
    $users[$role.name] = $u
    Write-Host ("created $($role.name): $($u.Name) permissions=" + @($claims.permissions).Count)
}

$op = $users["OPERATOR"].Token
$tn = $users["TENANT_ADMIN"].Token
$ob = $users["OBSERVER"].Token

$cases = @()
$cases += Test-Case "admin_algorithms" GET "$PlatformUrl/api/v1/algorithms" $adminToken $null @(200)
$cases += Test-Case "admin_mission" POST "$PlanningUrl/api/v1/planning/mission" $adminToken $missionBody @(200)
$cases += Test-Case "operator_mission" POST "$PlanningUrl/api/v1/planning/mission" $op $missionBody @(200)
$cases += Test-Case "operator_weather_write" POST "$WeatherUrl/api/v1/weather/point" $op $weatherBody @(200)
$cases += Test-Case "operator_risk_write" POST "$RiskUrl/api/v1/risk/assess" $op $riskBody @(200)
$cases += Test-Case "operator_algorithms" GET "$PlatformUrl/api/v1/algorithms" $op $null @(200)
$cases += Test-Case "operator_utm_switch_denied" POST "$UtmUrl/api/v1/utm/environment/switch" $op @{ mode = "REAL" } @(403)
$cases += Test-Case "operator_tracking_conflicts" POST "$UtmUrl/api/v1/tracking/conflicts/check" $op @{ uavId = "U1"; plannedPath = @(@{ lon = 104.0; lat = 30.6; alt = 100.0; eta = "2026-11-29T05:00:00" }); timeWindow = @{ start = "2026-11-29T05:00:00"; end = "2026-11-29T06:00:00" } } @(200)
$tenantHeaders = @{ "X-Tenant-Id" = "1" }
$cases += Test-Case "tenant_tenants" GET "$PlatformUrl/api/v1/tenants" $tn $null @(200) $tenantHeaders
$cases += Test-Case "tenant_experiments" GET "$PlatformUrl/api/v1/experiments" $tn $null @(200) $tenantHeaders
$cases += Test-Case "tenant_algorithms" GET "$PlatformUrl/api/v1/algorithms" $tn $null @(200) $tenantHeaders
$cases += Test-Case "tenant_utm_env" GET "$UtmUrl/api/v1/utm/environment/config" $tn $null @(200) $tenantHeaders
$cases += Test-Case "tenant_users_denied" GET "$PlatformUrl/api/v1/users" $tn $null @(403) $tenantHeaders
$cases += Test-Case "observer_weather_read" GET "$WeatherUrl/api/v1/weather/region?minLon=116&minLat=39&maxLon=117&maxLat=40" $ob $null @(200)
$cases += Test-Case "observer_assim_tasks" GET "$AssimUrl/api/v1/assimilation/tasks" $ob $null @(200)
$cases += Test-Case "observer_observation_tasks" GET "$ObsUrl/api/v1/observation/tasks" $ob $null @(200)
$cases += Test-Case "observer_utm_airspaces" GET "$UtmUrl/api/v1/airspaces" $ob $null @(200)
$cases += Test-Case "observer_flight_plans" GET "$UtmUrl/api/v1/flight-plans" $ob $null @(200)
$cases += Test-Case "observer_utm_conflicts" GET "$UtmUrl/api/v1/utm/conflict-alerts" $ob $null @(200)
$cases += Test-Case "observer_planning_tasks" GET "$PlanningUrl/api/v1/planning/tasks" $ob $null @(200)
$cases += Test-Case "observer_platform_403" GET "$PlatformUrl/api/v1/algorithms" $ob $null @(403)
$cases += Test-Case "observer_weather_403" POST "$WeatherUrl/api/v1/weather/point" $ob $weatherBody @(403)
$cases += Test-Case "observer_risk_403" POST "$RiskUrl/api/v1/risk/assess" $ob $riskBody @(403)
$cases += Test-Case "observer_assim_403" POST "$AssimUrl/api/v1/assimilation/tasks/999/cancel" $ob $null @(403)
$cases += Test-Case "observer_observation_403" POST "$ObsUrl/api/v1/observation/tasks/999/status?status=RUNNING" $ob $null @(403)
$cases += Test-Case "observer_utm_403" POST "$UtmUrl/api/v1/flight-plans/999/approve" $ob $null @(403)
$cases += Test-Case "observer_planning_403" POST "$PlanningUrl/api/v1/planning/mission" $ob $missionBody @(403)
$cases += Test-Case "no_token_planning" GET "$PlanningUrl/api/v1/planning/tasks" "" $null @(401, 403)

Write-Step "rotation drill (temporary user)"
$rot = New-TestUser -roleName "OPERATOR" -roleId 3
$newPw = "Rot#$(Get-Random -Minimum 100000 -Maximum 999999)!"
$rr = Invoke-Api -Method POST -Url "$PlatformUrl/api/v1/users/$($rot.UserId)/reset-password" -Token $adminToken -Body @{ password = $newPw }
$oldLogin = Get-Token $rot.Name $rot.Password
$newLogin = Get-Token $rot.Name $newPw
$rotation = [ordered]@{
    reset_http = $rr.Status
    old_password_rejected = ($null -eq $oldLogin)
    new_password_works = ($null -ne $newLogin)
    pass = ($rr.Status -eq 200 -and $null -eq $oldLogin -and $null -ne $newLogin)
}
$rotation.GetEnumerator() | ForEach-Object { Write-Host ("rotation: $($_.Key)=$($_.Value)") }

Write-Step "seed idempotency"
$seedFiles = @(
    (Join-Path $v2Root "scripts\seed-observer-perms.sql"),
    (Join-Path $v2Root "scripts\seed-rbac-phase3-perms.sql"),
    (Join-Path $v2Root "scripts\seed-rbac-endpoint-grants.sql")
)
$seedResults = @()
foreach ($f in $seedFiles) {
    if (-not (Test-Path $f)) { throw "seed 文件不存在: $f" }
    $name = Split-Path $f -Leaf
    docker cp $f "${dbContainer}:/tmp/$name" | Out-Null
    $permBefore = Get-TableCount "sys_permission"
    $rpBefore = Get-TableCount "sys_role_permission"
    docker exec -e "MYSQL_PWD=$MySQLRootPassword" $dbContainer sh -c "mysql --force -uroot uav_platform < /tmp/$name" | Out-Null
    $permAfter1 = Get-TableCount "sys_permission"
    $rpAfter1 = Get-TableCount "sys_role_permission"
    docker exec -e "MYSQL_PWD=$MySQLRootPassword" $dbContainer sh -c "mysql --force -uroot uav_platform < /tmp/$name" | Out-Null
    $permAfter2 = Get-TableCount "sys_permission"
    $rpAfter2 = Get-TableCount "sys_role_permission"
    $seedResults += [ordered]@{
        seed = $name; permissions_before = $permBefore; permissions_after_run1 = $permAfter1; permissions_after_run2 = $permAfter2
        grants_before = $rpBefore; grants_after_run1 = $rpAfter1; grants_after_run2 = $rpAfter2
        pass = ($permAfter1 -eq $permAfter2 -and $rpAfter1 -eq $rpAfter2)
    }
}

$observerPost = [int]((Invoke-Db "SELECT COUNT(*) FROM sys_role_permission rp JOIN sys_permission p ON p.id=rp.permission_id WHERE rp.role_id=4 AND p.resource_key LIKE '%:POST%'").Trim())
$failed = @($cases | Where-Object { -not $_.pass })
$result = [ordered]@{
    timestamp = (Get-Date).ToString("yyyy-MM-ddTHH:mm:sszzz")
    admin = @{ roles = $adminClaims.roles; permissions = @($adminClaims.permissions).Count }
    roles = ($users.GetEnumerator() | ForEach-Object {
        $c = Get-TokenClaims $_.Value.Token
        [ordered]@{ role = $_.Key; user = $_.Value.Name; permissions = @($c.permissions).Count }
    })
    cases = $cases
    rotation = $rotation
    seed_idempotency = $seedResults
    observer_post_permissions = $observerPost
    passed = ($failed.Count -eq 0 -and $rotation.pass -and (@($seedResults | Where-Object { -not $_.pass }).Count -eq 0) -and $observerPost -eq 0)
}
$evidenceDir = Join-Path $repoRoot "docs\evidence\ch7"
New-Item -ItemType Directory -Force -Path $evidenceDir | Out-Null
$outFile = Join-Path $evidenceDir "p7_3_security_regression_$stamp.json"
$result | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $outFile -Encoding utf8

$cases | ForEach-Object { "{0,-30} http={1,-4} expect={2,-6} pass={3}" -f $_.name, $_.status, $_.expected, $_.pass }
Write-Host ("`npassed=" + $result.passed + " cases=" + $cases.Count + " failed=" + $failed.Count + " evidence=" + $outFile)

if (-not $KeepTestUsers) {
    Write-Step "cleanup test users"
    foreach ($u in $testUsernames) {
        Invoke-Db "DELETE ur FROM sys_user_role ur JOIN sys_user u ON u.id=ur.user_id WHERE u.username='$u'; DELETE FROM sys_user WHERE username='$u';" | Out-Null
    }
    Write-Host ("cleaned " + $testUsernames.Count + " test users")
}

if (-not $result.passed) { exit 1 }







