# 平台服务器部署手册（2026-11-28，基于本机实测）

> 来源：2026-11-28 在本机（Windows + Docker Desktop/WSL2）真实起栈、修 5 处配置缺陷、打通 demo 登录的完整过程。
> Linux 服务器（Docker Engine + compose v2）上步骤等价；**所有已知坑都写进对应步骤**，照做即可复现。

---

## 0. 先明确两套 compose 的关系

| 目录 | 作用 | 服务 |
|---|---|---|
| `uav-platform-v2/` | **基础设施 + 平台微服务**（mysql/redis/nacos/zookeeper/kafka + 19 个服务） | 网络名固定 `uav-platform-v2_uav-net` |
| 仓库根 `trae/` | **业务主栈**（14 服务：gateway、wrf-processor、path-planning、meteor-forecast、data-assimilation、uav-platform、weather-collector、edge-cloud、fengwu、model-engine、tianzi、fenglei、frontend、fenglei-cache） | 通过 `external: true` 引用上面那张网络 |

**必须先起 `uav-platform-v2`，且目录名保持 `uav-platform-v2`**（网络名依赖它），再起根目录栈。

---

## 1. 服务器前置

- Ubuntu 22.04 / 24.04，Docker 24+、Docker Compose v2
- **内存 ≥ 16 GB**（实测容器常驻合计约 8–9 GB：nacos 1.5 G、model-engine 855 M、7 个 Java 服务各 ~0.5 G、mysql 535 M、kafka 374 M、其余 <100 M）
- 4–8 vCPU、100 GB 磁盘（镜像约 12 GB + 数据卷 + WRF 数据另算）
- 出网：`docker compose build` 需要拉 maven/temurin 基础镜像与依赖；离线环境请改用私有 registry
- 端口：3000（前端）、8080–8088、8000/8085/8087/8090/8091；**只对外开 80/443**，其余绑 127.0.0.1

---

## 2. 获取代码

```bash
git clone https://github.com/602420232-dotcom/weather.git trae
cd trae
git submodule update --init --recursive   # uav-platform-v2
```

> 必须包含 2026-11-28 的修复提交：`217208e`（网关路由/compose JWT）、`cfeb4ad`（demo 登录/网关 /api/auth）、
> 以及 `uav-platform-v2/scripts/init-db.sql` 的补库提交。旧 tag 镜像（ghcr 上 6 月构建）**不含这些修复**。

---

## 3. 配置（最容易错的一步）

### 3.1 根 `.env`

```bash
cp .env.example .env
```

必须设置：

| 变量 | 要求 |
|---|---|
| `DB_PASSWORD` / `DB_ROOT_PASSWORD` | **必须等于 MySQL 实际 root 密码**（否则 `Access denied for 'root'@'...'`） |
| `JWT_SECRET` | **≥ 64 字符**（HS512 硬要求；短了所有 token 校验失败） |
| `SECURITY_USER_PASSWORD` | demo 登录密码；不配则 `/api/auth/login` 返回 503 |
| `REDIS_PASSWORD` | 与 `uav-platform-v2/docker-compose.yml` 里的 redis 密码一致 |

### 3.2 `uav-platform-v2/.env`

```bash
cd uav-platform-v2 && cp .env.example .env   # 若无 example，按 docker-compose.yml 里 ${VAR} 补
```

`MYSQL_ROOT_PASSWORD` 必须与根 `.env` 的 `DB_PASSWORD` **完全一致**。

> 根 compose 里 redis 密码是硬编码 `UavRedis2024!`，而 v2 用 `${REDIS_PASSWORD}` → 两处统一成同一个值。
> `.env` 已在 `.gitignore`，**不要提交**。

---

## 4. 起基础设施

```bash
cd uav-platform-v2
docker compose up -d mysql redis zookeeper kafka nacos
docker compose ps        # 等 mysql/redis/nacos healthy、kafka healthy
```

- 首次启动 MySQL 会执行 `scripts/init-db.sql`：建 `uav_*` 5 个库 + **根栈 5 个库**（wrf_processor / data_assimilation / path_planning / meteor_forecast / uav_weather）+ 表结构。
- 已有旧数据卷时 init 脚本不会重跑，需要手动补库（见 §5）。
- 端口绑定：mysql `127.0.0.1:3307`、redis `127.0.0.1:6380`（不暴露公网）。

---

## 5. 补库（幂等兜底）

```bash
docker exec -e MYSQL_PWD="$DB_ROOT_PASSWORD" uav-mysql mysql -uroot -e "
CREATE DATABASE IF NOT EXISTS wrf_processor   CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS data_assimilation CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS path_planning   CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS meteor_forecast CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS uav_weather     CHARACTER SET utf8mb4;"
```

服务侧 `spring.jpa.hibernate.ddl-auto=update`，表会自动建。

---

## 6. 构建镜像（14 个服务）

```bash
cd ..                 # 回到 trae 根目录
docker compose build  # 多阶段 Maven 构建；首次 20–40 分钟，磁盘峰值 ~15 GB
```

替代方案：把构建好的镜像推到私有 registry，服务器 `docker compose pull`。

---

## 7. 启动与验收

```bash
docker compose up -d
docker compose ps                    # 期望 14/14 healthy
curl -sf http://127.0.0.1:8088/actuator/health

# demo 登录
curl -s -X POST http://127.0.0.1:8088/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"<SECURITY_USER_PASSWORD>"}'

# 带 token 调业务（预期不再是 401）
TOKEN=<上一步返回的 token>
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8088/api/wrf/stats
```

验收判据：

| 项 | 期望 |
|---|---|
| `docker compose ps` | 14/14 `healthy` |
| 网关 health | 200，`status: UP` |
| 匿名访问 `/api/wrf/stats` | **401** |
| 带 token 访问 | 进入业务（当前返回 500 = 缺 WRF 数据，见 §8） |
| `/api/auth/login` 错口令 | **401** |

---

## 8. 数据面（必须做，否则 wrf 相关接口 500）

`wrf-processor` 容器内 `wrf.data-path=./data`，工作目录为 `/`。挂载 WRF 输出：

```yaml
# docker-compose.yml → wrf-processor
    volumes:
      - /data/wrf:/data:ro
```

或走前端分片上传：`/api/wrf/upload/chunk` → `/api/wrf/parse`。

> 2026-11-28 本机未挂数据，因此 `/api/wrf/*` 返回 500 属预期；挂上后应返回解析结果。

---

## 9. 反向代理（推荐 Nginx + HTTPS）

```nginx
server {
    listen 443 ssl http2;
    server_name your.domain;

    client_max_body_size 256m;          # wrfout/分片上传
    proxy_read_timeout 300s;

    location / { proxy_pass http://127.0.0.1:3000; }

    location /api/ {
        proxy_pass http://127.0.0.1:8088;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header Authorization $http_authorization;   # 必须透传
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";                # websocket
    }
}
```

- 只暴露 80/443；其余端口在 compose 里改成 `127.0.0.1:端口:端口`
- 若前端直连后端端口，需要同步改前端 `VITE_API_BASE`（或等价配置）

---

## 10. 运维

- 备份：`mysqldump`（各库）+ docker 卷快照；nacos/mysql 数据卷必须一起备份
- 日志：`LOG_PATH=/logs`，建议挂卷 + logrotate
- 资源限制：compose 已有 `deploy.resources`，按服务器规格调整
- 升级：`git pull && docker compose build <变更服务> && docker compose up -d`

---

## 11. 已知坑（按本次排查顺序，全部踩过）

| # | 现象 | 根因 | 处理 |
|---|---|---|---|
| 1 | 改了代码但行为不变 | `uav-platform` 镜像 `WORKDIR` 为空，ENTRYPOINT 实际加载 **`/app.jar`**（不是 `/app/app.jar`） | 补丁镜像必须 `COPY ... /app.jar`；源码 Dockerfile 本身就是落根路径，正确 |
| 2 | 网关 503 `No servers available for service: wrf-processor` | 注册名带 `-service` 后缀（`wrf-processor-service`），网关 `lb://` 名不匹配 | 网关路由改为实际注册名（本轮修 3 处） |
| 3 | 路由通了但 404/500 | 网关 `StripPrefix=1` 把 `/api/wrf/stats` 砍成 `/wrf/stats` | 删除该 filter |
| 4 | 全站 401，token 永远无效 | `JWT_SECRET` 只有 55 字符（HS512 要 ≥64），且 compose 只传 `UAV_JWT_SECRET` 没传 `JWT_SECRET` | 生成 ≥64 字符并在 compose 注入 `JWT_SECRET` |
| 5 | 服务启动即失败 | 缺 5 个库 / DB 密码与 mysql root 不一致 | `init-db.sql` 已补库；两处 `.env` 密码对齐 |
| 6 | kafka 启动即退出 `NodeExistsException` | zookeeper 里残留旧 broker 节点 `/brokers/ids/1` | 重建 zookeeper（清数据）或删该节点后重启 kafka |
| 7 | `http://.../api/v1/auth/login` 401 | JWT 过滤器只放行 `/api/auth/`、`/api/public/`、`/actuator/` | 登录走 `/api/auth/login` |
| 8 | 三个风险端点总返回"解析器未返回 risk 块" | ghcr 镜像里的 `/app/python/wrf_processor.py` 是**6 月旧版**（把 `argv[1]` 当文件路径），9-24 重写版只在源码里 | 重建镜像时 `COPY services/wrf-processor/src/main/python/ /app/python/` |
| 9 | Python 子进程起不来（接口仍报"未返回 risk 块"） | `uav.python.script-path` 默认 `src/main/python`，容器里不存在 → `ProcessBuilder.directory` 失败 | compose 设 `UAV_PYTHON_SCRIPT_PATH: /app/python`（`UAV_PYTHON_EXECUTABLE` 可选） |
| 10 | `/api/wrf/stats` 返回带 `placeholderNote` 的常量 | 该端点原本就是硬编码占位（代码里明写）；与解析链路无关 | 2026-11-28 已改为从真实 wrfout 计算（`placeholder:false`），镜像需含新 jar |

---

## 12. 回滚

- 代码：`git revert <提交>` 后重建受影响服务
- 数据：卷快照 / `mysqldump` 恢复
- 镜像：compose 固定 tag 或 digest，回滚即改 tag 后 `docker compose up -d`

---

## 13. 与"论文复现"相关的说明

- 本手册只覆盖**能跑起来**；论文用的**算法链路**（σ 场 → 选点 → 航线）还需要数据与接口对齐，见 `D:\weather\docs\134`。
- 冻结代码基线是 `D:\weather\platform_snapshot\`（2026-10-25，`b6de08c` / 子模块 `81921b3`），服务器部署请用 git 仓库而不是快照。

## 14. Linux 部署演练（WSL Ubuntu-24.04，2026-11-28）

演练记录见 `docs/evidence/ch7/wsl_deploy_rehearsal_20261128.md`。要点：

| 演练项 | 结果 |
|---|---|
| `docker compose config -q` | ✅（仅 version 字段过时警告） |
| `bash -n` 全部脚本 | ✅（**修复 CRLF 后**） |
| WSL → 网关 `:8088/actuator/health` | ✅ 200 |
| `scripts/check-production-env.sh` | ✅ 可执行；未设生产 env 时 rc=1（符合预期） |
| ch7 冒烟（登录→注册→6 端点） | ✅ 全部 200（`run_20261128_132044/`） |

**演练中遇到（#24，已纠正口径）**：Windows 工作区的 18 个 `.sh` 是 CRLF，WSL 经 `/mnt/d` 读取时报 `$'\r': 未找到命令`。
但 `git cat-file -p HEAD:<script>` 确认**仓库 blob 是 LF**，真实 Linux 服务器 `git clone` 不受影响；
仍已把工作区转 LF 并加 `.gitattributes`（`*.sh text eol=lf`）保证 Windows/WSL 一致。

**未覆盖**：独立 dockerd 上的全新构建（14 镜像）、WSL 内 CUDA、子模块 `uav-platform-v2` 的脚本、init-db 重放。真正上服务器前建议补做"干净 Linux + 从源码 build"的演练。

### 14.1 独立 dockerd 全量构建（2026-11-28 完成）

在 WSL 里起独立 dockerd（`/var/lib/docker-native`，socket `/var/run/docker-native.sock`），**13/13 服务镜像全部从源码构建成功**（约 47 GB）。详见 `docs/evidence/ch7/native_build_20261128.md`。

关键经验（正式服务器会复用）：

1. **Docker Hub 可能被 DNS 污染**：先配 `registry-mirrors` 再构建（本次用 daocloud/1ms/xuanyuan 三选一，daocloud 可用）；
2. **Maven/pip/apt 在国内会限速**：构建前在基础镜像层注入 aliyun 源（或服务器上配 `~/.m2/settings.xml`、`pip.conf`、`sources.list`），可把构build从数小时压到 ~1 小时；
3. `docker compose build` 的 bake 模式在多次中断/重启后可能卡在 `load local bake definitions`，逐服务构建更稳；
4. 后台构建务必 `setsid nohup`，否则父 shell 退出即被回收；
5. model-engine（CUDA + torch）是最大镜像（**10.8 GB**，重建后；首版 9.79 GB 缺 fastapi/uvicorn，见坑 #25），server 构建需预留 ≥50 GB 磁盘与 ≥30 GB 构建缓存空间。


### 14.2 构建后抽检（构建成功 ≠ 镜像可用）

13/13 构建成功后做了抽检，发现 **model-engine 首轮镜像缺 fastapi/uvicorn**：Dockerfile 的
`pip install -r requirements.txt 2>/dev/null || fallback` 在 torch 下载超时时**静默回退**，只装了 3 个包。
已修（去掉静默回退 + `PIP_DEFAULT_TIMEOUT=180` + `--retries 10`），重建后 10.8 GB、`fastapi 0.165/uvicorn 0.54/torch 2.15.0+cu132`，`docker run` 能起 uvicorn。

其余抽检：api-gateway `/app/app.jar` 76 MB ✅、frontend nginx 1.31.10 + 资产 ✅。

### 14.3 后续任务

原生引擎只做了构建、未起栈；小栈起跑、条 4 改造、冷偏差、记分卡扩展、model-layer 在线接入等
P3 任务与优先级见 `D:\weather\docs\138_P3任务规划_20261128.md`（平台侧执行计划）。


### 14.4 原生引擎小栈（P3-1）

已在本机 WSL 原生 dockerd 上起 7 容器（mysql/redis/nacos + platform/gateway/wrf/frontend），
端口 18080/18088/18081/18000；登录、注册真实 wrfout、`/api/wrf/stats`、前端全部 200。
复现与清理见 `docs/evidence/ch7/p3_stack/README.md`。

### 14.5 model-layer 在线接入（P3-5）

`GET /api/v1/model-layer/risk?lat=&lon=`：GPR 权重 + scorecard 融合门控（无卡拒绝融合）。
证据见 `docs/evidence/ch7/scorecard/README.md` 末节。


### 14.6 规划服务内存防护（P3-2）

`path-planning` 在 10 架/200 点下曾 OOM（rc=137，子进程 RSS 约 1.2 GB/4 s 增长）。已加：
A* 自适应步长/节点预算/closed set、DE-RRT* 迭代上限、逐段任务上限、空风险场跳过 risk-aware A*、
以及脚本内 `PLANNING_PROC_MEM_LIMIT_MB`（默认 2500）硬上限。
结果：39.9 s 有界返回、不再 OOM；**≤5 s 仍未达标**（需常驻化/算法重构/异步模型）。
容器内存上限相应提到 6 GB、Python 超时 300 s（见 `docker-compose.yml`）。
