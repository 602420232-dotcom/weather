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
- 前端唯一入口：**http://localhost:3002**（`UAV Platform Console`，默认 `admin/admin123`）。
- 根栈重启命令：`cd D:/Developer/workplace/py/iteam/trae && docker compose -p trae up -d`。
- 已验证：V2 登录 200 → `/dashboard` 渲染（总租户/API Key/实验/服务健康 6/6）。
- 已知项：`127.0.0.1:3002` 因 V2 网关镜像内 CORS 白名单未含该 origin 返回 403（compose 已补环境变量，重建镜像后生效）；重建 uav-gateway 后需重启 uav-console（nginx 缓存上游 IP）；`vite.svg` 404 为静态资源缺失。
- 根菜单点：`D:\_dsh_scratch_20261128\`（本次会话在 D 盘根目录生成的 75 个临时脚本已归档，含 README 清单）。
