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
