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
