# 根栈（trae）legacy 归档说明（2026-11-29）

> **状态：已停用，仅保留代码与卷用于回滚/复现。** 生产与联调请使用 V2 栈（`uav-platform-v2/`）。

## 为什么 legacy

- 2026-11-28 晚用户拍板"停根栈、以 V2 为主"；根栈 13 个容器已 `docker compose -p trae down`，卷保留。
- V2 已覆盖业务能力：console、gateway、platform/weather/risk/assimilation/observation/utm/planning API、algorithm-engine、model-engine、监控。
- 根栈的 `/api/planning/jobs`（P4-4 异步任务）与 `/full` 批处理端点不再维护；V2 使用 `planning-api` 的任务模型（Kafka + algorithm-engine）。

## V2 对应关系

| 根栈（legacy） | V2 替代 |
|---|---|
| `trae-uav-frontend` :3000 | `uav-console` :3002 |
| `trae-uav-gateway` :8088 | `uav-gateway` :8258（management 8089） |
| `trae-uav-platform` :8080 | `uav-platform-api` :8251 |
| `trae-uav-weather` :8086 | `uav-weather-api` :8252 |
| `trae-uav-fengwu` :8085 | `uav-weather-api` / `uav-assimilation-api` |
| `trae-wrf-processor` | `uav-assimilation-api` + 外部 WRF 数据 |
| `trae-path-planning`（jobs/full） | `uav-planning-api` :8256 + `uav-algorithm-engine` :9095 |
| `trae-uav-model-engine` :8087 | `uav-model-engine` :8087（已并入 V2） |

## 重启（仅回滚用）

```bash
cd D:/Developer/workplace/py/iteam/trae
docker compose -p trae up -d
```

注意：根栈与 V2 共用外部网络/基础设施时端口可能冲突；回滚前先停 V2 对应服务。

## 明确 deprecated

- `POST /api/planning/jobs`、`GET /api/planning/jobs/{id}`：根栈实现，已随根栈停用；V2 用 `POST /api/v1/planning/mission` + `GET /api/v1/planning/tasks/{id}`。
- 根栈 `docker-compose.override.yml` 为开发配置，不要用于生产。
