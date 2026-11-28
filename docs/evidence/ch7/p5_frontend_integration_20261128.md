# P5-1 前端业务页联调（2026-11-28）

## 目标
V2 console 业务页（气象/规划/风险/观测/同化/UTM）调用真实 V2 API，不再依赖 mock。

## 修复清单

| 问题 | 根因 | 修复 |
|---|---|---|
| 登录后页面卡住 / 401 | **Prometheus 抓取 gateway `/actuator/prometheus`** 被网关自身路由成 10s 慢请求，15s 一次 → gateway OOM(137) | `monitoring/prometheus.yml` 移除 api-gateway 抓取任务；gateway 稳定 healthy |
| 气象页 POST 403 `Invalid CORS request` | 各服务 `common-web/WebConfig` 的 CORS 默认白名单只有 5173/3000，不含 3002；浏览器同源 POST 仍带 Origin | console nginx `/api/` 增加 `proxy_set_header Origin "";`（同源代理，无需下游 CORS） |
| 气象查询 400 `must not be null` | 前端发 `lon/lat`，后端 DTO 要 `longitude/latitude` | `console/src/api/weather.ts` 双向字段映射（请求 longitude/latitude，响应归一到 lon/lat） |
| 风险/同化/观测/UTM 接口 500 Access Denied | `@PreAuthorize hasAuthority('risk:read')` 等与 JWT 的 `ROLE_*` 不匹配 | 12 个 controller 改为 `hasAnyRole('ADMIN','OPERATOR')`（读加 VIEWER） |
| 4 服务启动失败（KafkaTemplate 缺失） | Boot 4 拆分 Kafka 自动配置，common-kafka 用户缺 `spring-boot-starter-kafka` | weather/assimilation/observation 三个 pom 补 starter |
| UTM 空域/飞行计划 404 | 网关 utm-api 路由未覆盖 `/api/v1/airspaces/**`、`/api/v1/flight-plans/**`、`/api/v1/tracking/**` | gateway `application.yml` 路由补齐 |

## 验证（经 console nginx → gateway → 服务）

| 接口 | 结果 |
|---|---|
| POST /api/v1/weather/point | 200（返回真实温度/风速/湿度） |
| GET /api/v1/weather/region | 200 |
| GET /api/v1/risk/history、POST /risk/assess、GET /risk/map | 200 |
| GET /api/v1/observation/tasks | 200 |
| GET /api/v1/assimilation/tasks | 200 |
| GET /api/v1/airspaces、/flight-plans | 200 |
| GET /api/v1/planning/tasks | 200（17 条历史任务） |

UI 实测（Playwright）：气象页单点查询出结果（位置 116.4,39.9 / 风速 2.6 m/s / 温度 20.1°C / 湿度 49.1%）、风险页评估历史渲染、观测/同化/UTM 页面无 5xx。证据：`perf/p5_business_api_20261128.json`、截图 15–17。

## 剩余
- `/api/v1/utm/conflict-alerts` 后端未实现（404），前端已标注"后端待实现"；
- 风险"发起评估"对话框完整提交流程建议人工点一遍；
- 监控：api-gateway 指标抓取已移除，后续可用 management 端口单独暴露。


## 追加修复（2026-11-28 晚，第二轮）

1. **conflict-alerts 后端接口落地**：`GET /api/v1/utm/conflict-alerts?status=&limit=`（`ConflictAlertController` + `UavTrackingService.listAlerts`），返回 `conflict_alert` 表数据；UTM 服务默认 `uav.mock.enabled=true` 会绕过 DB，已用 `JAVA_TOOL_OPTIONS=-Duav.mock.enabled=false` 关闭。实测插入 ACTIVE 行后接口返回该行，随后清理。
2. **网关管理端口**：`management.server.port=8089`，暴露 health/metrics/prometheus；移除自引用 `/actuator/**` 路由；compose 健康检查改探 8089；Prometheus 目标 `uav-gateway:8089` **up**，网关 OOM 未再出现。
3. **系统管理页 500**：补 `sys_user.role/deleted`、`sys_role.status/deleted`、`sys_permission` 缺失列（`scripts/patch-20261128-rbac.sql`）；`DatabaseController` 修复 `rows/columns` 保留字别名；网关补 `/users,/roles,/permissions,/database,/experiments` 路由；RoleList 做后端 snake_case → 前端字段映射。
4. **catch-all 回归**：26 个真实路由 + 3 个已删除路由 + 3 个未知路径 = **32/32 通过**；未知/旧地址均回落 `/dashboard`；全站仅剩 `/vite.svg` 404（静态图标缺失，无功能影响）。证据 `perf/catch_all_regression_20261128.json`、截图 18/19。


## 第三轮修复（2026-11-29）

1. **actuator 全放行**：`common-security/SecurityConfig` 增加 `/actuator/**` permitAll；重建 platform/weather/risk/assimilation/observation/utm/planning 七个服务，指标端点全部 200；Prometheus target 10/10 up。
2. **/vite.svg**：新增 `console/public/vite.svg`（UAV 图标），重建 console 后 `/vite.svg` 200。
3. **RBAC 补丁入部署**：`scripts/patch-20261128-rbac.sql` 挂到 MySQL `docker-entrypoint-initdb.d`，并在 `deploy.sh` 启动 MySQL 后执行（幂等）。
4. **conflict-alerts 分页**：新增 `offset` 参数（`LIMIT offset, limit`，limit 上限 200）；curl 实测：
   - `limit=1` → 1 条；`limit=1&offset=1` → 第 2 条；
   - `status=RESOLVED` → 仅 RESOLVED 行；`status=ACTIVE&limit=1&offset=1` 组合正确；
   - `limit=999` → 服务端按 200 封顶。
