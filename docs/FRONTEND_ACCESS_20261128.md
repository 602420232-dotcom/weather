# 前端访问手册（P4-2，2026-11-28）

## 一、服务与端口

| 地址 | 是什么 | 预期行为 |
|---|---|---|
| `http://localhost:3000/` | **主前端**（Vue SPA，nginx 容器 `trae-uav-frontend`） | 200，跳登录/首页 |
| `http://localhost:3000/login` | 主前端登录页 | 200，登录表单 |
| `http://localhost:3000/dashboard` | 主前端驾驶舱 | HTTP **200**（nginx 返回 SPA shell），未登录时**浏览器端路由守卫**跳 `/login?redirect=/dashboard`；登录后正常渲染 |
| `http://localhost:8088/` | API 网关（Spring Cloud Gateway） | `/api/**` 路由；无页面 |
| `http://localhost:8080/` | **uav-platform 后端 API**（Spring Boot），不是前端 | 401（安全过滤）；探活用 `/actuator/health` |
| `http://localhost:8086/login` | `trae-uav-weather` 天气服务自带登录页 | 200，独立服务页面（"Please sign in"），不是主前端 |

## 二、登录（演示账号）

- 用户名 `admin`，密码来自平台根 `.env` 的 `SECURITY_USER_PASSWORD`（不写入文档）
- 登录成功后 `localStorage`：`uav_auth_token_v1`（JSON `{token,payload,expiresAt}`）、`uav_auth_user`
- 前端路由守卫读 Pinia `useTokenManager`；token 必须是 JSON 格式（裸字符串会导致 401 循环）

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
