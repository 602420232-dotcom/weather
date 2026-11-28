# 平台"七个坑"审计（2026-11-28）

> 对应 `docs/DEPLOY_SERVER_20261128.md` §11，逐条按当前运行态核对。
> 机器可读结果：`docs/evidence/pitfall_audit_20261128.json`。核对方式均为**运行态实测**，不是读代码。

| # | 坑 | 期望 | 实测 | 结论 |
|---|---|---|---|---|
| 1 | 镜像 jar 路径 `/app.jar`（WORKDIR 为空） | 容器 `/app.jar` 哈希 == 本次构建 jar | `md5=542d0c95…`（与 host 一致） | ✅ |
| 2 | 网关 `lb://` 服务名带 `-service` | 无裸名 | 实际：`data-assimilation-service / meteor-forecast-service / path-planning-service / uav-platform-service / uav-weather-collector / wrf-processor-service`，无裸名 | ✅ |
| 3 | `StripPrefix=1` 必须删 | 0 处 | `count=0` | ✅ |
| 4 | JWT_SECRET ≥64 且注入 | len≥64 且登录 200 | `wrf/len=98`、登录 200 | ✅ |
| 5 | DB 密码一致 + 5 个库 | 0 缺库 | `wrf_processor/data_assimilation/path_planning/meteor_forecast/uav_weather` 全在 | ✅ |
| 6 | kafka 不得因陈旧 znode 退出 | running healthy | `running healthy` | ✅ |
| 7 | 登录必须走 `/api/auth/**` | 网关 `/api/auth` 错口令=401；直连 `/api/v1` 被过滤器拦=401 | `401 / 401` | ✅ |

## 今天新增的两个坑（原手册没有，补进 §11）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 8 | **镜像内 Python 解析器是旧版** | `/turbulence` 等返回"解析器未返回 risk 块"；手动跑脚本报 `No such file or directory: 'parse'` | ghcr 镜像 6 月构建，`/app/python/wrf_processor.py` 是旧版（把 `argv[1]` 当文件路径），9-24 的重写版只在源码里 | 重建镜像时 `COPY services/wrf-processor/src/main/python/ /app/python/` |
| 9 | **`uav.python.script-path` 默认 `src/main/python`** | 子进程无法启动（`ProcessBuilder.directory` 指向容器内不存在的目录），接口报"未返回 risk 块" | Java 侧未配置该属性，默认值是源码目录布局 | compose 设 `UAV_PYTHON_SCRIPT_PATH: /app/python` |

## 复现命令

```bash
# 1
docker exec trae-uav-platform md5sum /app.jar
# 2/3
grep -E 'lb://|StripPrefix' services/api-gateway/src/main/resources/application.yml
# 4
docker exec trae-wrf-processor sh -c 'v=$(printenv JWT_SECRET); echo ${#v}'
curl -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8088/api/auth/login \
  -H 'Content-Type: application/json' -d '{"username":"admin","password":"<SECURITY_USER_PASSWORD>"}'
# 5
docker exec -e MYSQL_PWD=$MYSQL_ROOT_PASSWORD uav-mysql mysql -uroot -N -e 'show databases'
# 6
docker inspect uav-kafka --format '{{.State.Status}} {{.State.Health.Status}}'
# 7
curl -s -o /dev/null -w '%{http_code}\n' -X POST localhost:8088/api/auth/login -H 'Content-Type: application/json' -d '{"username":"admin","password":"wrong-password-123"}'
# 8/9
docker exec trae-wrf-processor head -3 /app/python/wrf_processor.py   # 应是"重写版 v2"
```

## 补充（2026-11-28，C1 浏览器 E2E 过程中新发现，已全部修复）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 11 | 前端 nginx 上游名不存在 | `/api/*` 502 | nginx 写 `uav-gateway:8088`，实际容器 `trae-uav-gateway` | 上游改为实际容器名（gateway/fengwu/model-engine/tianzi/fenglei） |
| 12 | 前端镜像 dist 是旧构建 | `/netcdf-preview` 显示 404（SPA 路由不存在） | 镜像 6 月构建，9-26 新增路由只在源码 | 本地 `npm run build` 后重建镜像 |
| 13 | 分片上传 413 | 5 MB 分片被拒 | nginx `client_max_body_size` 默认 1 MB | server 级设 256 MB |
| 14 | 浏览器分片 403（空 body） | curl 同 token 200、浏览器 403 | 网关 CORS 白名单不含 `http://127.0.0.1:3000` | 网关 `CORS_ORIGINS` 加该 origin |
| 15 | 分片落盘失败 FileSystemException | `{"error":"分片落盘失败: FileSystemException"}` | `/data` 只读挂载，但 chunk 写 `<wrf.data-path>/chunks` | `WRF_DATA_PATH=/app/data`（可写），样例仍从 `/data` 只读读 |
| 16 | 浏览器 401 | 分片请求不带 Authorization | `useTokenManager` 要求 localStorage 存 `{token,payload,expiresAt}` JSON，E2E 只存了裸 token | E2E 按真实格式注入 |

## 补充（2026-11-28，条 4 压测过程中新发现，已修复/已记录）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 17 | 规划服务脚本路径失效 | `/api/planning/*` 500 `Script not in allowed list` / `Script file does not exist` | `planning.python-script: ${user.dir}/src/main/python/...` 在容器内不存在；且 invoker 白名单只认**文件名**不认绝对路径 | compose 设 `UAV_PYTHON_SCRIPT_PATH=/app/python`、`PLANNING_PYTHON_SCRIPT=three_layer_planner.py` |
| 18 | `/api/planning/full` 契约不成立 | 数组形式的 `drones/tasks` 无法反序列化进 `Map` 字段；且 Java 发 `weatherData`，脚本读 `weather_data` | DTO 字段类型与脚本契约不一致 | DTO 改为 `Object` 忠实透传 + 键名规范化（controller） |
| 19 | 超时/内存双重不足 | 30 s 超时；512M 限制下 Python 子进程被 SIGKILL（rc=137） | `uav.python.timeout` 默认 30 s；每架建 10 m 风险网格 | 超时设 180 s、内存上限提高；**根因（OOM）未解决**，见 perf 报告 |

## 补充（2026-11-28，条 19 过程中新发现）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 20 | 规划脚本结果写进 stderr | `/api/planning/vrptw` 返回 `{"success":false,"error":"Failed to parse result","raw":""}` | 脚本用 `logger.info(json.dumps(result))`（日志走 stderr），Java 解析 stdout | 加 `_emit()` 把结果 print 到 stdout（20 处替换） |
| 21 | 条 19 续航冗余缺失 | 规划直接把 `max_endurance` 当可用续航 | 无安全余量 | 新增 `usable_endurance = max_endurance × (1 − ratio)`，ratio 默认 15%（可配 15–20%），`/vrptw` 响应含 `endurance_reserve` |

另：`/api/planning/vrptw` 实测 **0.48 s**（3 架/10 点），而 `/api/planning/full` 在 A*/RRT* 阶段即使 3 架/10 点也会 OOM —— 说明 OOM 是 `full` 的搜索阶段无界增长，与输入规模弱相关（已记入 perf 报告）。

## 补充（2026-11-28，条 11 nowcast 过程中新发现）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 22 | 服务 jar 实际路径与镜像构建位置不一致（第二种） | `/api/forecast/nowcast` 返回 500 `No static resource api/forecast/nowcast`（新端点不存在） | meteor-forecast 容器 `cwd=/app`，`java -jar app.jar` 实际加载 **`/app/app.jar`**；补丁被拷到 `/app.jar` | 镜像同时写 `/app/app.jar` 与 `/app.jar`（并 rc）。**每个服务都要确认 cwd 与 jar 路径**（uav-platform 是 `/app.jar`，meteor-forecast 是 `/app/app.jar`） |

## 补充（2026-11-28，P2-2 model-layer 落地过程）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 23 | 仓库版 `model-engine/api/main.py` 缺 `import os` | 用仓库版覆盖镜像后容器崩溃：`NameError: name 'os' is not defined`（L74 `os.getenv`） | 部署镜像里的 main.py 是旧版（有 import），仓库版重构时漏了 import | 补 `import os`；**用仓库覆盖运行中镜像前，先确认该文件能独立跑起来** |

## 补充（2026-11-28，Linux 部署演练 / 独立构建）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 24 | Windows 工作区脚本 CRLF | WSL 经 `/mnt/d` 执行报 `$'\r': 未找到命令` | `core.autocrlf` 让工作区为 CRLF（仓库 blob 本身是 LF） | 工作区转 LF + `.gitattributes`（`*.sh text eol=lf`）；**真实服务器 clone 不受影响** |
| 25 | Dockerfile 静默回退吞错 | model-engine "构建成功"但容器起不来：`exec: "uvicorn" not found` | `pip install -r requirements.txt 2>/dev/null \|\| pip install numpy scipy torch`，首次超时后静默装 3 个包 | 去掉回退，失败即失败；加 `PIP_DEFAULT_TIMEOUT=180`/`--retries 10`；重建验证 |
| 26 | compose bake 重复重启后卡死 | 日志停在 `load local bake definitions` 不动 | bake 会话状态残留 | 改逐服务 `docker compose build <svc>`；必要时重启 dockerd |
| 27 | Docker Hub DNS 被污染 | 拉取报 `dial tcp 31.13.83.34:443`（Facebook IP） | DNS 污染 | `/etc/docker/daemon.json` 配 `registry-mirrors`（daocloud 可用）；pip/maven/apt 同理换国内源 |

## 补充（2026-11-28，条 4 性能改造）

| # | 坑 | 现象 | 根因 | 处理 |
|---|---|---|---|---|
| 28 | `/api/planning/full` 内存无界增长 | 10 架/200 点在 60–105 s 被 OOM（rc=137），子进程 RSS 约 1.2 GB/4 s 增长 | A* 1 m 网格无上限 + 每任务搜索 + 10 线程并发 + risk-aware A* 10 m 网格 | A* 步长/节点预算/closed set、RRT/逐段上限、空风险场跳过、脚本内 `RLIMIT_AS` 硬上限；实测 39.9 s 有界返回、不再 OOM（≤5 s 未达标） |
