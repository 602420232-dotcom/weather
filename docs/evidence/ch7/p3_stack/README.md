# P3-1：原生 dockerd 小栈起跑（2026-11-28）

> 验证"独立 Docker 引擎（WSL 原生 dockerd）能否真正把平台跑起来"——不只是构建成功。
> 结论：**7 个容器 healthy，登录/注册/真实 wrfout 统计/前端 全 200**。

## 环境

- WSL2 Ubuntu-24.04 内原生 dockerd（`/var/lib/docker-native`，socket `/var/run/docker-native.sock`），与 Docker Desktop **不是同一个引擎**
- 镜像来自 P2-3 的 13/13 源码构建（`native_build_20261128.md`）
- WSL 网络为 mirrored 模式 → **不发布宿主端口**，避免与 Windows 上的 Desktop 栈冲突；平台服务端口改用 18xxx

## 起的服务（7 个）

| 容器 | 端口（容器/宿主） | 来源 |
|---|---|---|
| uav-mysql | 3306 / 不发布 | `uav-platform-v2/docker-compose.yml` + `p3-infra-override.yml` |
| uav-redis | 6379 / 不发布 | 同上（密码取仓库约定值，`.env` 的 REDIS_PASSWORD 为空） |
| uav-nacos | 8848 / 不发布 | 同上（需先导入 `scripts/nacos-mysql-schema.sql`） |
| trae-uav-platform | 8080 / **18080** | 根 `docker-compose.yml` + `p3-override.yml` |
| trae-uav-gateway | 8088 / **18088** | 同上 |
| trae-wrf-processor | 8081 / **18081** | 同上（`/data` 挂 `/mnt/d/weather/_platform_data/wrf:ro`） |
| trae-uav-frontend | 80 / **18000** | 同上 |

## 冒烟结果（全部通过）

| 步骤 | 命令 | 结果 |
|---|---|---|
| 登录 | `POST /api/auth/login`（网关 18088） | ✅ token 304 字符 |
| 注册真实 wrfout | `POST /api/wrf/upload`（filePath `/data/wrfout_d01_2026-09-15_00_00_00`） | ✅ `fileId=wrf_53064115` |
| 真实统计 | `GET /api/wrf/stats?fileId=...` | ✅ HTTP 200（真实数据，见 `smoke_stats.json`） |
| 前端 | `GET /`（18000） | ✅ HTTP 200 |
| 容器 | `docker ps` | ✅ 7/7 healthy |

## 过程中解决的问题

1. **`.env` 不能 `source`**（CRLF + 含空格的值）→ 只按 key 提取所需变量（不打印值）；
2. **redis 密码为空**（根 `.env` 的 `REDIS_PASSWORD=` 为空）→ 用仓库约定的 redis 密码重建；
3. **nacos 起不来**：`config_info namespace migrate pre check failed` → 手工导入 `uav-platform-v2/scripts/nacos-mysql-schema.sql` 后恢复；
4. **端口冲突**（WSL mirrored + Windows 栈占用 6380 等）→ 基础设施不发布端口，平台服务改 18xxx；
5. **Windows 路径在 WSL 不存在** → wrf 数据卷改 `/mnt/d/...`。

## 与 Desktop 栈的关系

- 两套栈**同时运行**、互不干扰（不同 dockerd、不同容器命名空间；平台端口 18xxx vs 8088/3000）；
- 镜像同源（都是本仓源码构建），可对比"同一份镜像在两种引擎上的行为"。

## 停止 / 清理

```bash
export DOCKER_HOST=unix:///var/run/docker-native.sock
cd /mnt/d/Developer/workplace/py/iteam/trae
docker compose -p p3 -f docker-compose.yml -f docs/evidence/ch7/p3_stack/p3-override.yml down
docker compose -p uav-platform-v2 -f uav-platform-v2/docker-compose.yml \
  -f docs/evidence/ch7/p3_stack/p3-infra-override.yml down
# 彻底回收数据（可选）：
pkill -f "dockerd.*docker-native"; sudo rm -rf /var/lib/docker-native
```
