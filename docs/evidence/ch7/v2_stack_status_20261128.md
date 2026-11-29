# V2 栈状态（2026-11-28）

> 澄清：仓库里有**两套并行栈**——根 `trae/`（14 服务，前端 `trae-uav-frontend`:3000）与
> `uav-platform-v2/`（V2 平台，前端 `uav-console`:3002）。两套可同时运行，端口不冲突。

## V2 服务（`docker compose -p uav-platform-v2`）

| 容器 | 宿主端口 | 状态 |
|---|---|---|
| uav-console（V2 前端） | 3002 | healthy（`UAV Platform Console`，nginx `/api/` → `api-gateway:8088`） |
| uav-gateway | 8258 | healthy |
| uav-platform-api | 8251 | healthy |
| uav-weather-api | 8252 | healthy |
| uav-assimilation-api | 8253 | healthy |
| uav-risk-api | 8254 | healthy |
| uav-observation-api | 8255 | healthy |
| uav-planning-api | 8256 | healthy |
| uav-utm-api | 8259 | healthy |
| uav-algorithm-engine | 9095 | healthy（102 algorithms） |
| **uav-model-engine（model-layer 能力）** | **8087** | healthy，device=cuda；挂 gpr/scorecard 卷 |
| uav-prometheus | 19091 | healthy（默认启动，非 profile） |
| uav-grafana | 3001 | healthy（admin，密码见 .env `GF_SECURITY_ADMIN_PASSWORD`） |
| uav-alertmanager | 19093 | healthy |
| uav-mysql / uav-redis / uav-nacos / uav-kafka / uav-zookeeper | 3307/6380/8950/19092/2181 | 基础设施 |

## 关键差异与坑

1. **两套前端不是同一个应用**：`:3000` = 根栈前端（"无人机路径规划系统"）；`:3002` = V2 console（"UAV Platform Console"）。
2. **`docker-compose.override.yml` 是开发用**：自动加载会把 algorithm-engine 换成 debugpy 启动（镜像无 debugpy → exit 127）。
   起 V2 生产形态要用 `-f docker-compose.yml` 显式忽略 override，或删/改名 override。
3. **API 服务根路径 403/404 正常**：它们只有 `/api/**` 与 `/actuator/health`。
4. **V2 console 健康检查**：原 `wget -qO-` 在容器内失败，已改为 `test -f index.html && nginx -t`。
5. **zookeeper 端口**：默认不发布；已补 `127.0.0.1:2181:2181`。

## 启动/停止

```bash
cd D:/Developer/workplace/py/iteam/trae/uav-platform-v2
# 起全部（忽略开发 override）
docker compose -p uav-platform-v2 -f docker-compose.yml up -d
# 只起前端
docker compose -p uav-platform-v2 -f docker-compose.yml up -d --no-deps console
```


## 栈切换（2026-11-28 晚，用户拍板）

- **V2 为主**：根栈（`docker compose -p trae`，14 服务）已 `down`（容器删除、卷保留）；V2 15 容器全部 healthy。
- 前端唯一入口：**http://localhost:3002**（`UAV Platform Console`，管理员密码已轮换（`admin123` 已失效，见 `.secrets`））。
- 根栈重启命令：`cd D:/Developer/workplace/py/iteam/trae && docker compose -p trae up -d`。
- 已验证：V2 登录 200 → `/dashboard` 渲染（总租户/API Key/实验/服务健康 6/6）。
- 已知项：`127.0.0.1:3002` 因 V2 网关镜像内 CORS 白名单未含该 origin 返回 403（compose 已补环境变量，重建镜像后生效）；重建 uav-gateway 后需重启 uav-console（nginx 缓存上游 IP）；`vite.svg` 404 为静态资源缺失。
- 根菜单点：`D:\_dsh_scratch_20261128\`（本次会话在 D 盘根目录生成的 75 个临时脚本已归档，含 README 清单）。


## model-engine 已并入 V2（2026-11-28 晚）

- V2 compose 新增 `model-engine` 服务：镜像 `ghcr.io/602420232-dotcom/weather/model-engine:latest`，端口 8087，GPU 预留（nvidia，count all），内存上限 8G。
- 挂载：`../docs/evidence/ch7/gpr:/app/model-layer-artifacts:ro`、`../docs/evidence/ch7/scorecard:/app/model-layer-scorecards:ro`。
- 实测：
  - `/health` → 200，`device=cuda`；
  - `/api/v1/model-layer/status` → `available=true`（`/app/model-layer/cfo.py`）；
  - `/api/v1/model-layer/risk?lat=30.6&lon=104.0` → 200，GPR 1.494 m/s，truth_caliber 告警，scorecard 依据（ARCO 17 例）。
- 根栈已停，但 model-layer 能力不再丢失：现在由 V2 的 `uav-model-engine` 提供。

## 目录关系更正

`D:\weather\platform\uav-platform-v2` 与 `D:\Developer\workplace\py\iteam\trae\uav-platform-v2`
是**同一物理目录**（`docker-compose.yml` 的 NTFS File ID 完全相同），不是两份副本。
2026-11-28 曾误当副本归档，已恢复；**不要**再做"去重/归档"。


## P4-4 批处理在 V2 落地（2026-11-28 晚）

- 链路：`planning-api`（Kafka `uav.algorithm.tasks`）→ `algorithm-engine`（vrptw）→ Kafka `uav.algorithm.results` → `planning-api` consumer → `mission_plan`。
- 修复项：
  1. `@PreAuthorize` 改为 `hasAnyRole('ADMIN','OPERATOR')` / `hasAnyRole(...,'VIEWER')`（原 `hasAuthority('planning:write')` 无人拥有）；
  2. planning-api 补 `spring-boot-starter-kafka`（Boot 4 拆分模块，原构建缺 KafkaTemplate）；
  3. Kafka producer `delivery.timeout.ms` 30000→120000（必须 ≥ linger+request.timeout）；
  4. planning-api mission 参数补 VRPTW 契约（start/waypoints/num_vehicles/capacity/speed）；
  5. **algorithm-engine 补 Kafka task consumer**（原先只有 HTTP submit，任务永远不被消费）；
  6. scheduler 支持外部 task_id（沿用 Java UUID），结果状态改大写 `SUCCESS/FAILED`；
  7. planning-api consumer 支持 `routes` 结构落库。
- 实测（`perf/v2_mission_10x200_20261128.json`）：10 架 / **200 单 → 38 条路线、4.7 s、SUCCESS、mission_plan 已落库**。
- 已知偏差（已修复）：原 VRPTW 未使用 `num_vehicles`（38 条路线 > 10 架）。2026-11-28 晚加“车队上限强制归并”（方向感知最佳归并 + 均衡重打包兜底），实测 **10 架/200 单 → 恰好 10 条路线、4.1 s**，证据 `perf/v2_mission_10x200_fleet10_20261128.json`。
  随后加入**负载均衡惩罚项 + 再均衡局部搜索**：10 条路线每架负载均 =20（spread 0）、4.1 s，证据 `perf/v2_mission_10x200_balanced_20261128.json`。
  规划请求支持 `balanceWeight` 透传（0=关闭均衡，越大越均衡）；对比证据 `perf/v2_mission_balance_weight_compare_20261128.json`：weight=0 → spread 37，weight=3 → spread 1（7 条路线，代价 +5.4%）。

## 接口文档

- `uav-platform-v2/docs/api/planning-api.md`：planning-api 任务规划接口（含 `balanceWeight` 字段说明与实测参考）。


## V2 console 四大模块（2026-11-28）

| 模块 | 路由 | 页面 |
|---|---|---|
| 业务中台 | `/` | 仪表盘、气象数据、路径规划、数据同化、风险/适航、观测决策、UTM 管理、算法管理、操作手册 |
| 科研平台 | `/research` | 科研沙箱、算法实验室、实验管理、报告中心、WRF 地形分析、边界层分析、积云参数化 |
| API 运营 | `/api-ops` | 运营仪表盘、用量分析、告警规则、UTM 环境配置（租户/API Key/服务健康已去重移除） |
| 系统管理 | `/system` | 租户、API Key、用户、角色、数据库、气象数据源 |

## 监控默认启动（2026-11-28 起）

- prometheus / grafana / alertmanager 在 `docker-compose.yml` 中**无 profile**，`docker compose up -d` 默认全启；实测三者 healthy：
  - Prometheus `http://127.0.0.1:19091`（`/-/healthy` 200）
  - Grafana `http://127.0.0.1:3001`（`/api/health` 200）
  - Alertmanager `http://127.0.0.1:19093`（`/-/healthy` 200）
- Grafana 管理员密码来自 `.env` 的 `GF_SECURITY_ADMIN_PASSWORD`（不写入文档）。


## 前端去重（2026-11-28）

- 删除与「系统管理」重复的 API 运营页：`/api-ops/tenants`（租户管理）、`/api-ops/api-keys`（API Key 管理）。
- 删除空壳页 `/api-ops/health`（仅一句话占位，服务健康已在运营仪表盘展示）。
- 移除对应 Sidebar / ApiOpsLayout 菜单项与 3 个未引用视图文件；新增 catch-all 路由，旧地址回落 `/dashboard`。
- 验证（Playwright）：菜单无重复项；`/api-ops/tenants|api-keys|health` 均跳 `/dashboard`；截图 `docs/evidence/ch7/frontend_probe/13_console_slim.png`。


## P5-1 联调后修正（2026-11-28）

- Prometheus 抓取 gateway `/actuator/prometheus` 会被网关自身路由成慢请求 → gateway OOM(137)；已从 `monitoring/prometheus.yml` 移除该 job，gateway 稳定。
- console nginx `/api/` 增加 `proxy_set_header Origin "";`，解决同源 POST 被下游 CORS 白名单拒绝（403 Invalid CORS request）。
- `common-web` CORS 默认白名单仍只有 5173/3000；如需直接跨域访问服务，需自行加 3002 或统一网关。
- 业务接口全部 200（weather/risk/observation/assimilation/utm/planning），详见 `p5_frontend_integration_20261128.md`。


## 网关管理端口与指标（2026-11-28，P5-1 收尾）

- `gateway/api-gateway/application.yml`：`management.server.port=8089`，`management.endpoints.web.exposure.include=health,info,metrics,prometheus`；移除 `actuator` 自引用路由。
- 网关健康检查改探 `http://localhost:8089/actuator/health`（compose）。
- 其余 7 个 Java 服务 actuator 已放行；Prometheus target 10/10 up。
- Prometheus 目标 `uav-gateway:8089` **up**；网关不再因抓取而 OOM。
- ~~其余 Java 服务 `/actuator/prometheus` 403~~ → 已在 `common-security` 放行 `/actuator/**` 并重建 7 个服务；2026-11-29 实测 **10/10 Prometheus target 全部 up**。
- 系统管理页权限表补齐：`scripts/patch-20261128-rbac.sql`（sys_user/sys_role/sys_permission 列差异）。


## 2026-11-29 收尾

- `/actuator/**` 在 `common-security` permitAll（内网）；7 个 Java 服务重建后指标端点全部 200。
- console `public/vite.svg` 补齐（288 B UAV 图标），`/vite.svg` 200。
- `scripts/patch-20261128-rbac.sql` 已挂入 MySQL init 目录并加入 `deploy.sh` 部署步骤（幂等，重复列错误忽略）。
- conflict-alerts 支持 `offset`/`limit` 分页：`limit=1&offset=1`、`status` 过滤、`limit=999` 上限 200 均实测通过。


## 2026-11-29 Swagger / zookeeper / deploy.sh

- **Swagger 放行**：`common-security` 增加 `/v3/api-docs/**`、`/swagger-ui/**`、`/swagger-ui.html` permitAll；重建 7 个 Java 服务后 `curl /v3/api-docs` 全部 200（8251/8252/8253/8254/8255/8256/8259）。
- **zookeeper healthcheck**：compose 增加 `echo srvr | nc -w 2 localhost 2181 | grep -q Mode`；重建后 `healthy`。
- **deploy.sh 幂等验证**：默认会先 build_all（本机 Dockerfile 构建失败），已支持 `SKIP_BUILD=1` 复用镜像；`SKIP_BUILD=1 bash scripts/deploy.sh` 连续跑通，RBAC 补丁重复应用不报错、列保持不变、19 容器恢复 healthy。
- **JWT_SECRET 修复**：`.env` 的 JWT_SECRET 不是合法 Base64，服务重建后 `JwtService` 校验失败导致 7 个服务退出；已轮换为 48 字节 Base64（64 字符），重建后全部 healthy。
- 注意：deploy.sh 会 recreate gateway，**必须重启 console**（nginx 缓存上游 IP），否则登录 502。


## 2026-11-29 构建与密钥收尾

- **构建缺 mvn 根因**：Java 服务 Dockerfile 的 builder 阶段是 `eclipse-temurin:21-jdk`（不含 Maven），却执行 `mvn` → exit 127。已把 8 个 Dockerfile（7 services + gateway）builder 改为 `maven:3.9-eclipse-temurin-21`。
- **deploy.sh 构建路径**：改为复用预构建 jar——gateway 用 `gateway/Dockerfile.simple`，服务用 `Dockerfile.jre --build-arg JAR_FILE=services/<svc>/target/<svc>-2.0.0.jar`。两条路径已实测 docker build 成功（本地 `test/*-validate` 镜像）；`maven:3.9-eclipse-temurin-21` 未缓存，源码构建路径首次需联网拉取。
- **deploy.sh 自动刷新 console**：gateway 就绪后自动 `--force-recreate console` 并等待 healthy；实测日志"刷新前端控制台"→ console Recreated/healthy，登录 200，无需手工重启。
- **密钥备份**：JWT_SECRET 已用 Windows DPAPI 加密备份到 `G:\FILES\weather\.secrets\jwt_secret_20261129.dpapi.txt`（ACL 仅当前用户，README 说明解密方法；不在 git 仓库内）。
- 新 JWT 登录复验：console `admin/admin123` 登录后 dashboard 正常、dashboard 三接口 200（截图 `frontend_probe/20_new_jwt_login.png`）。


## P5 收尾与 P6 入口（2026-11-29）

- P5-1 ✅ 前端业务页联调、P5-2 ✅ Swagger 放行、P5-3 ✅ 监控默认启动；P5-4/P5-5 并入 P6。
- **遗留风险**（P6 处理）：
  - 权限命名三套并存（`ROLE_*` / `api:v1:*` 资源键 / 旧 `hasAuthority('x:read')`，controller 已改角色校验但未统一）；
  - actuator/swagger 当前全放行，仅适合内网；对外部署前收敛；
  - deploy.sh 构建 tag（`ghcr.io/uav-platform/*`）与 compose 镜像名（`uav-platform-v2-*`）未统一；
  - JWT 密钥本地 DPAPI 备份，生产需 Vault/KMS。
- 规划文档：`D:\weather\docs\141_P6任务规划_20261129.md`。


## P6 进展（2026-11-29）

- **P6-1 ✅ 部署/镜像一致性**：deploy.sh 本地镜像名统一为 `uav-platform-v2-<service>:latest`（与 compose 默认一致），`--push` 时 retag 到 `PUSH_REGISTRY`；python Dockerfile 的 COPY 改为上下文相对路径；`bash scripts/deploy.sh --build-only` 全链路成功（Java 8 个 + python + console），日志 `build_only_20261129.log`。
- **P6-2 ✅ 根栈 legacy**：新增 `trae/docs/LEGACY_ROOT_STACK_20261129.md`，根 `docker-compose.yml` 顶部加 LEGACY banner；写明 jobs 端点废弃与 V2 对应关系。
- 下一步：P6-3 并发回归、P6-4 可观测性、P6-5 安全加固、P6-6 API 文档聚合。


## P6 进展（2026-11-29 续）

- **P6-3 ✅ 并发回归**：3 个并发 10 架/200 单全部 SUCCESS（15.2–17.3 s），mission_plan +3 一致；证据 `perf/p6_concurrency_3x10x200.json`。
- **P6-4 🟡 可观测性**：Prometheus 10/10 up、14 组/39 条规则；Alertmanager ready；Grafana 5 dashboards，数据源 `prometheus:9090` 健康 OK（此前误配 19091）；Grafana 密码 DPAPI 存 `.secrets`。**日志聚合/告警通知渠道待拍板**。
- 记录：`p6_concurrency_observability_20261129.md`。


## P6-4 / P6-5 / P6-6 进展（2026-11-29）

- **P6-4 通知闭环 ✅（日志聚合暂缓）**：Alertmanager 只推 critical+resolved 到 `alert-receiver` 容器；critical 送达、resolved 送达、warning 被过滤、接收器停掉后 `notification_requests_failed_total=7` 可发现；记录 `p6_alert_notification_20261129.md`。
- **P6-5 入口/凭据 🟡**：`/v3/api-docs` 未认证 403、带 token 200；服务端口绑定 `127.0.0.1`；健康详情 `never`；**管理员密码已轮换**（admin123 失效，新密码 DPAPI 存 `.secrets/admin_20261129.dpapi.txt`）；deploy.sh 增加默认凭据门禁（实测"默认管理员凭据已禁用"）；访问矩阵 `docs/SECURITY_ACCESS_MATRIX_20261129.md`。**JWT/RBAC 身份迁移未执行（按计划先矩阵后迁移）**。
- **P6-6 文档索引 ✅**：`uav-platform-v2/docs/api/README.md` 索引 + weather/risk/assimilation/utm 契约；OpenAPI 运行时 500 已标记为不可用；airworthiness 网关 404、tracking/ws 业务异常均标注；不做实时聚合。
- 剩余：P6-5 身份迁移、P6-4 日志聚合（后续 Loki）、P6-7 外部项。


## 2026-11-29 RBAC 迁移阶段 1 / GC 误报修复

- JWT 增加 `permissions` claim（角色保留）；过滤器加载权限 authorities；`PermissionChecker` bean；planning-api mission/tasks 双轨校验。
- 实测：admin 75 权限、OBSERVER 38 权限；OBSERVER 写被拒/读 200；admin mission 成功。
- 迁移文档：`docs/P6_RBAC_MIGRATION_20261129.md`；剩余：其他服务迁移、AccessDenied→403。
- **GC 告警误报修复**：原 `rate(sum)/rate(count) > 5` 在计数器重置/重启时除零放大；改为 `max by (job)(jvm_gc_pause_seconds_max) > 2`（严重）/`> 0.5`（警告），重载后 rules inactive，0 活跃告警。


## RBAC 阶段 2（2026-11-29）

- 6 服务 41 端点双轨迁移；AccessDenied 统一 HTTP 403；读回退含 OBSERVER。
- OBSERVER 复测 10/10（7 读 200 / 3 写 403）；admin 写回归成功；seed 幂等 38→38。
- 剩余约 50 端点角色回退待补权限键；证据 `perf/p6_rbac_phase2_observer.json`。


## RBAC 阶段 3（2026-11-29）

- 剩余 50 端点迁移完成，全仓无纯角色注解；新增 32 权限键（107 总数），seed 幂等。
- 角色权限基数：1/2/3/4/5 → 107/92/53/40/23。
- OBSERVER+admin 复测 15/15（读 200、越权 403）；证据 `perf/p6_rbac_phase3.json`。
- 角色回退保留，待 OPERATOR/TENANT_ADMIN 回归后再移除。


## RBAC 阶段 4（权限-only，2026-11-29）

- 移除 91 处角色回退，全仓 `hasAnyRole`=0；新增 223 条端点授权 seed（幂等 340→340）。
- 角色权限 107/92/76/42/23；admin/operator/tenant 允许 200，observer 读 200/越权 403，无 token 403。
- 证据 `perf/p6_rbac_permission_only.json`、`perf/p6_rbac_permission_only_observer.json`。


## 告警投递自监控（2026-11-29）

- Prometheus 新增 alertmanager 抓取（alertmanager:9093，up）；规则 `AlertmanagerNotificationFailing`（increase 失败 >0，5m 窗口）。
- 演练：停接收器后失败计数 7→15，规则 firing（value≈9.63）；恢复接收器可正常送达；证据 `p6_alertmanager_selfmonitor_20261129.md`。


## Loki 日志聚合（提前完成，2026-11-29）

- Loki 2.9.8 + Promtail 2.9.8 接入 V2（10 个容器）；Grafana Loki 数据源健康 OK，新增「UAV Platform - 日志检索」dashboard（3 panels）。
- 同一 taskId `ab55966b86d74b8aa7c7c80516df64db` 在 planning-api 与 algorithm-engine 各命中 1 条；按日志行文本检索，不记录原始请求体。
- 限制：Promtail 未做 JSON 解析（避免纯文本丢行）；未设 retention。证据 `p6_loki_20261129.md`。
- Alertmanager 失败演练复跑：失败计数 15→22，自监控规则 firing（value≈7.37），接收器恢复后通知送达（P6Recovery2 收到）。


## Loki retention 与看板 taskId（2026-11-29）

- Loki retention=168h（1w），compactor 已启用并 ACTIVE；`/config` 已确认生效；实际删除需等待 compactor 周期与 >7d 数据，未观察到物理删除。
- Grafana 日志看板新增 `taskId` 变量；浏览器打开带 `var-taskId=ab55966b86d74b8aa7c7c80516df64db` 可看到该任务日志，截图 `frontend_probe/p6_loki_dashboard_taskid.png`。


## Loki retention 物理删除测试（2026-11-29）

- 配置最终：retention 168h、compactor enabled、compaction_interval 10m、delete delay 2h、ingester max_chunk_age 2h、reject_old_samples true。
- 8 天旧日志注入成功；retention marker 扫描执行（`action="deleted"` table 20778=1），但按 table-age 语义不会立即删除落在当前 table 的回填旧样本；通过 delete request 由 compactor 物理删除，compactor 日志 `delete request for user added`，查询归零。
- taskId 报错日志：注入 FAILED 结果 `p6errlog20261129`，Grafana taskId 变量命中 FAILED 行（截图 p6_loki_error_taskid.png）。
- kind 端口：registry 5000→1273（/v2/ 200）；cloud-provider 2376/12375（上游当前无 listener）。


## P6 收尾 / P7 入口（2026-11-29 晚）

- **P6-1～P6-6 完成**：部署镜像一致、legacy 归档、并发回归、可观测性（Loki/Promtail + 告警自监控）、权限-only RBAC、API 文档索引。
- **P6-7 外部项挂起**：UTM/雷达北斗/适航/正式服务器/PX4 均无输入，不可触发；核对见 `P6-7_UNWARP_STATUS_20261129.md`。
- 新增运行组件：Loki 2.9.8（uav-loki:3100）、Promtail 2.9.8（uav-promtail）；Grafana 6 dashboards（含日志检索 taskId 变量）。
- 关键限制：Loki retention 按 table 年龄；回填旧时间戳不会立即删；真实告警渠道 URL 未接；OpenAPI 仍 500；kind cloud-provider 无后端 listener（端口代理见 `scripts/kind-open-ports.ps1`）。
- 管理员密码已轮换（`admin123` 失效）；JWT secret 在 `.secrets`。
- **P7 规划**：`D:\weather\docsb_P7任务规划_20261129.md`（Loki 运维收口、告警渠道、安全自动化、部署/E2E、容量回归）。


## P7-1 retention 物理删除验证（2026-11-29）

- 隔离 Loki（retention 1m，compactor 1m/10s）验证：`retention_marker_count_total{index_20786}=1`、`processed_total{action="deleted"}=1`、chunk 文件 0、查询空；测试实例已删除，V2 未受影响。
- 证据：`p7_1_loki_retention_20261129.md`、`loki_retention_test_result.json`、`loki_retention_test.log`。
- 注意：V2 的 7d retention 对当前 table 回填旧数据不会立即删除；避免回填超 retention 的旧数据。


## P7-1 自监控/level/备份（2026-11-29）

- Prometheus 新增 loki/promtail/node targets（均 up），5 条自监控规则；node-exporter 127.0.0.1:19100。
- Promtail 解析 level：Loki labels 含 level，planning-api INFO 命中，未丢行。
- 备份脚本 `scripts/loki-backup.ps1` 演练成功（archive 151,757 B，健康恢复）；runbook `docs/runbooks/loki-backup-restore.md`。


## P7-3 安全回归（2026-11-29）

- `scripts/p7-security-regression.ps1`：四角色 24/24 通过；7 服务 AccessDenied 均 HTTP 403；seed 幂等；临时用户轮换演练通过。
- OBSERVER seed 修复：从“所有 GET + 历史 POST”收紧为业务 GET 白名单（39 权限，无 POST）。
- 新增凭据轮换 runbook/脚本（validate/admin/jwt-plan）；admin/JWT 真实轮换未执行，需窗口。
- 已知：TENANT_ADMIN `/tenants`、`/experiments` 仍 500（租户上下文待修）；前端已补 X-Tenant-Id。


## P7-4/P7-5 完成（2026-11-29）

- **P7-4**：deploy.sh 全量重跑成功（seed 无警告、console 自动重建、默认凭据门禁通过、汇总 URL 修正）；TENANT_ADMIN 租户/实验 500 修复（Tenant 列映射 + Experiment 日期惰性解析）；springdoc 明确降级（/v3/api-docs 需认证但 404，源码契约）；前端 11 页 Playwright 冒烟无错误。
- **P7-5**：5 并发 wall 31.1s / 10 并发 wall 53.5s，15/15 SUCCESS 且 mission_plan 一致；Kafka 两消费组 LAG=0；Loki 1h 写入约 2.49MB/16,371 行；对比 3 并发 15–17s 呈近似线性。
- 证据：`p7_4_deploy_frontend_20261129.md`、`p7_5_capacity_20261129.md`、`perf/p7_capacity_{5,10}x10x200.json`、`frontend_probe/p7_frontend_smoke.json`。


## P7 收尾 / P8 入口（2026-11-29）

- P7-1/3/4/5 完成；P7-2 待真实 webhook；P7-6 外部项挂起。
- P7-4 修复租户/实验 500、springdoc 降级 404、deploy seed 无警告；前端 11 页冒烟无错误。
- P7-5：5 并发 31.1s / 10 并发 53.5s，15/15 SUCCESS；Kafka lag=0。
- **P8 规划**：`D:\weather\docsc_P8任务规划_20261129.md`（多租户 E2E、容量边界、运维自动化、交付准备）。


## P8-1 多租户 E2E（2026-11-29）

- 修复 Experiment 租户写入/列表过滤/详情校验；Tenant 列表/详情按 X-Tenant-Id 过滤。
- A/B 租户 API 隔离通过（实验、租户列表互不串；跨租户详情 404）；租户 UI 4 页无错误，请求携带 X-Tenant-Id。
- 证据：`p8_1_tenant_e2e_20261129.md`、`p8_1_tenant_isolation_20261129.json`、`frontend_probe/p8_tenant_ui_smoke.json`。


## P8-2 容量边界（2026-11-29）

- 20 并发 × 10 UAV/200 单：20/20 SUCCESS，wall 109.8s，mission_plan 20/20 一致；Kafka 两消费组 LAG=0。
- 5/10/20 并发耗时 31.1/53.5/109.8s，近似线性；瓶颈为 engine 串行，不是 Kafka。
- 证据：`p8_2_capacity_20261129.md`、`perf/p8_capacity_20x10x200.json`。


## P8-3 运维自动化（2026-11-29）

- Windows 计划任务 `UAV-Loki-Backup`（每日 03:00）已创建 Ready；隔离卷恢复演练解包 40 个文件。
- kind 端口用 Startup `uav-kind-ports.cmd` 持久化（ONLOGON schtasks 无管理员权限被拒）。
- 真实告警渠道仍待 webhook URL；其他通知链路已完成。
- 证据：`p8_3_ops_automation_20261129.md`。


## P8-4 发布准备（2026-11-29）

- 版本 `2.1.0-p8`，本地 tag `v2.1.0-p8`；CHANGELOG/VERSION/RELEASE_CHECKLIST 已更新。
- 本地镜像 10 个已就绪；远端推送需镜像仓库凭据（未提供）。
- 发布清单包含 env/secret、部署/验证/回滚步骤与外部阻塞项；生产迁移待服务器窗口。
- 剩余外部：镜像仓库凭据、告警 webhook、正式服务器。


## P8 收尾 / P9 入口（2026-11-29）

- P8-1/2/3 完成；P8-4 版本 2.1.0-p8 与发布清单完成，镜像推送/生产迁移外部阻塞。
- 当前基线：安全回归 28/28；11 页前端冒烟；5/10/20 并发（20 并发 20/20，109.8s）；Loki 备份每日 03:00 计划任务；kind 端口 Startup 持久化。
- **P9 规划**：`D:\weather\docsd_P9任务规划_20261129.md`（多租户全覆盖、容量扩展、正式发布回滚、告警运维演练、安全运营）。


## P9-1 多租户全覆盖（2026-11-29）

- 修复 planning/observation/assimilation/risk/api-keys 的租户写入、列表过滤、详情/状态/取消校验。
- A/B 交叉验证：planning 89/90、observation 1/2、assimilation 1/2 互不可见；跨租户详情均 404/任务不存在；api-key 跨租户 403/404。
- 测试数据已清理；天气公共接口/UTM 全局资源不在租户域。
- 证据：`p9_1_tenant_coverage_20261129.md`。


## P9-2 容量扩展（2026-11-29）

- 20/30/50 并发 × 10 UAV/200 单：109.8/118.5/200.2s，全部成功；mission_plan 与任务数一致；Kafka LAG=0。
- 生产建议承诺 20 并发（<2min），30 试运行；50 仅作边界，需 engine 扩展/限流。
- 压测期间 C 盘满导致 Docker 停机：清理 39.86GB trivy 缓存 + 临时转储，恢复 44.57GB，重启 Docker 与 V2；需定期清理/磁盘告警真实通知。
- 证据：`p9_2_capacity_ext_20261129.md`、`perf/p9_capacity_{30,50}x10x200.json`。


## P9 中期 / P10 入口（2026-11-29）

- P9-1 多租户全覆盖、P9-2 容量扩展（20/30/50 并发）完成；P9-3/4/5 外部/维护窗口阻塞。
- 当前基线：V2 healthy；安全回归 28/28；50 并发 50/50（200.2s）；C 盘 44.57GB。
- C 盘满导致 Docker 停机已处置：清理 39.86GB trivy 缓存+约 1.1GB 临时转储，重启 Docker/Kafka，V2 恢复。
- **P10 规划**：`D:\weather\docse_P10任务规划_20261129.md`（发布回滚、磁盘自愈、告警运维、引擎扩容、安全运营）。


## P10-1 磁盘/自愈（2026-11-29）

- `disk-cleanup.ps1` 仅清理 trivy/dmp/临时 jar，每日 04:00 计划任务 Ready；C 盘 44.24GB。
- 新增 HostCDiskUsageHigh/Critical 告警（node-exporter /mnt/host/c），promtool 23 条通过并已 reload。
- `docker-health.ps1` + Startup `uav-docker-health.cmd`：检查/重启 Docker、拉起 V2、Kafka 重试；实测 22 容器全部 healthy。
- 证据：`p10_1_disk_selfheal_20261129.md`。


## P10-4 引擎扩展（2026-11-29）

- engine 并发 10→20，新增 `algorithm-engine-2` 共用 Kafka 消费组，6 分区 3/3 分担。
- 50 并发两次：108.5s / 102.7s，50/50 成功，mission_plan 50/50，Kafka LAG=0；较单副本 200s 约 1.9x。
- 证据：`p10_4_engine_scaling_20261129.md`、`perf/p10_capacity_50_2replica*.json`。
