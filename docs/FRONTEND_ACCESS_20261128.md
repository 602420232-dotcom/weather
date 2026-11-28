# 前端访问手册（P4-2，2026-11-28；**2026-11-28 晚更新：V2 为主**）

> **当前主栈 = V2**：根栈（trae 项目）已于 2026-11-28 停掉（保留卷，可随时 `docker compose -p trae up -d` 重启）。
> 日常访问用 **V2 console：http://localhost:3002**（默认账号 `admin / admin123`，见 `uav-platform-v2/docs/deployment-guide.md`）。

## 一、服务与端口

| 地址 | 是什么 | 预期行为 |
|---|---|---|
| `http://localhost:3002/` | **V2 主前端**（`uav-console`，nginx，SPA） | 200，未登录跳 /login；登录后 /dashboard |
| `http://localhost:3002/login` | V2 登录页（默认 admin/admin123） | 200 |
| `http://localhost:3002/dashboard` | V2 仪表盘 | 登录后 200 正常渲染（总租户/API Key/实验/服务健康 6/6） |
| `http://localhost:8258/` | V2 API 网关（Spring Cloud Gateway） | `/api/**` 路由；无页面 |
| `http://localhost:8251/` | V2 platform-api 后端，不是前端 | 403/404 正常；探活 `/actuator/health` |
| 根栈遗留地址（:3000/:8080/:8086/:8088） | 根栈已停 | 连接拒绝或不响应；需要时重启根栈 |

## 二、登录（演示账号）

- 用户名 `admin`，密码来自平台根 `.env` 的 `SECURITY_USER_PASSWORD`（不写入文档）
- 登录成功后 `localStorage`：`uav_auth_token_v1`（JSON `{token,payload,expiresAt}`）、`uav_auth_user`
- 前端路由守卫读 Pinia `useTokenManager`；token 必须是 JSON 格式（裸字符串会导致 401 循环）

## 二·四、V2 console 四大模块

| 模块 | 路由 | 页面 |
|---|---|---|
| 业务中台 | `/` | 仪表盘、气象数据、路径规划、数据同化、风险/适航、观测决策、UTM、算法管理、操作手册 |
| 科研平台 | `/research` | 科研沙箱、算法实验室、实验管理、报告中心、WRF/边界层/积云分析 |
| API 运营 | `/api-ops` | 运营仪表盘、用量分析、告警规则、UTM 环境配置 |
| 系统管理 | `/system` | 租户、API Key、用户、角色、数据库、气象数据源 |

## 二·五、V2 已知限制

1. **请用 `http://localhost:3002` 而不是 `127.0.0.1:3002`**：V2 网关镜像里 CORS 白名单硬编码了 localhost（`127.0.0.1` 会 403）；已在 compose 补 CORS 环境变量，重建网关镜像后两者都可用。
2. **重建 uav-gateway 后要重启 uav-console**：nginx 启动时解析上游 IP 并缓存，网关换 IP 后 console 的 `/api` 会 `Host is unreachable`。
3. `vite.svg` 404 是 V2 console 镜像缺静态图标，不影响功能。
4. 默认账号 `admin / admin123` 来自 V2 RBAC 种子数据；生产部署必须改。

## 三、自查命令

```bash
# 页面可达
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3000/login
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:3000/dashboard   # 200（跳转在浏览器端）
# 网关与后端
curl -s http://127.0.0.1:8088/actuator/health
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8080/            # 401 正常
```

浏览器端到端（仓库自带 Playwright，Edge channel）：

```bash
cd D:/Developer/workplace/py/iteam/trae
node docs/evidence/ch7/frontend_probe_dash.mjs   # 需 DEMO_PW 环境变量
```

## 四、常见"看起来像 bug"的现象

| 现象 | 原因 | 处理 |
|---|---|---|
| 打开 `/dashboard` 直接跳登录 | 未登录，前端路由守卫（HTTP 仍是 200） | 正常；先登录 |
| `:8080/` 返回 401 / 空白 | 这是后端 API，不是前端 | 访问 `:3000` 或走 `:8088` 网关 |
| `:8086/login` 是英文 "Please sign in" | 天气服务自带登录页 | 正常；主前端在 `:3000` |
| 登录后仍回登录页 | token 格式/过期，或 CORS | 清 localStorage 重登；检查网关 CORS_ORIGINS |
| 深链刷新 404 | nginx SPA fallback | 已配 `try_files`；若换 nginx 需保留 |
| `/api` 全部 502 | nginx 上游容器名不对 | 见 `docs/DEPLOY_SERVER_20261128.md` 坑 #12 |

## 五、证据（Playwright 实测，2026-11-28）

- `docs/evidence/ch7/frontend_probe/verify_frontend_manual.json`：6 项 HTTP 检查 + 登录后 dashboard 断言
  （3000/ 200、3000/login 200、3000/dashboard 200、8088 health 200、8080/ 401、8086/login 200；登录后 URL=/dashboard、含“服务模块/项目简介”，consoleErrors=[]）
- 截图：`07_manual_verify_dashboard.png`
- 探针脚本：`verify_frontend_manual.mjs`、`frontend_probe*.mjs`

> 2026-11-28 前端去重：`/api-ops/{tenants,api-keys,health}` 已移除，租户/API Key 统一在 `/system` 下；旧地址回落 `/dashboard`。
