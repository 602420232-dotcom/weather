# P7-4 部署与前端 E2E 回归（2026-11-29）

## 1. deploy.sh 全量重跑
- 命令：`SKIP_BUILD=1 bash scripts/deploy.sh`（导出 .env 的 DB_* 变量）。
- 修正：
  - deploy.sh 兼容 `.env` 的 `DB_ROOT_PASSWORD/DB_PASSWORD`（原只认 `MYSQL_*`，导致 seed 空密码警告）；
  - 汇总 URL 修正为实际端口（gateway 8258 / console 3002 / Nacos 8950 / Prometheus 19091）。
- 结果：
  - seed 三步（endpoint/phase3/observer）**无失败警告**；
  - console 自动重建并 healthy；
  - **默认管理员凭据已禁用**（门禁通过）；
  - 部署完成，7 个 Java 服务 + console healthy（Loki/Promtail 独立运行）。

## 2. 租户 500 修复
| 问题 | 根因 | 修复 |
|---|---|---|
| TENANT_ADMIN `/api/v1/tenants` 500 | `Tenant.name` 未映射 `tenant_name` 列 | `@TableField("tenant_name")` |
| `/api/v1/experiments` 500 | `LocalDateTime.parse(null)` 在条件参数求值时提前执行 | 日期为空时惰性解析 |
- 复测：admin + TENANT_ADMIN（带 X-Tenant-Id）访问 tenants/experiments 均 200；tenant 访问 users 仍 403（正确）。
- 部署后 P7-3 安全回归：**28/28 通过**。

## 3. SpringDoc 降级（明确约定）
- 7 个服务设置 `SPRINGDOC_API_DOCS_ENABLED=false` / `SPRINGDOC_SWAGGER_UI_ENABLED=false`。
- `GlobalExceptionHandler` 补 `NoResourceFoundException/NoHandlerFoundException` → HTTP 404。
- 验证：带 token `/v3/api-docs` → **404 {"code":404,"message":"资源不存在"}**（不再是 500）；无 token 仍 403。
- API 文档以 `uav-platform-v2/docs/api/README.md` 的源码契约为准；运行时 Swagger 不再作为入口。

## 4. 前端冒烟（Playwright/Edge）
11 个页面全部无「服务器内部错误/无权限/请求失败」：

| 页面 | 路径 | 结果 |
|---|---|---|
| 仪表盘 | /dashboard | ✅ |
| 气象 | /weather | ✅ |
| 路径规划 | /planning | ✅ |
| 数据同化 | /assimilation | ✅ |
| 风险/适航 | /risk | ✅ |
| 观测决策 | /observation | ✅ |
| UTM | /utm | ✅ |
| 算法管理 | /algorithms | ✅ |
| 用户/角色/租户 | /system/users,/roles,/tenants | ✅ |

证据：`frontend_probe/p7_frontend_smoke.json` + `p7_page_*.png`。

## 结论
P7-4 验收全部通过：部署可复现、seed 幂等无警告、租户 500 修复、前端页面无错误、springdoc 明确降级为 404/源码契约。
