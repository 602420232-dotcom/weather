# 独立 dockerd 全量构建 13 镜像（WSL Linux，2026-11-28）

> 目的：回答"干净 Linux + 独立 Docker 引擎能否从源码构建整套平台"。
> 环境：WSL2 Ubuntu-24.04，**根目录内独立 dockerd**（非 Docker Desktop），数据根 `/var/lib/docker-native`，socket `/var/run/docker-native.sock`。

## 结果：13/13 全部构建成功

| 镜像 | 大小 |
|---|---|
| model-engine | 9.79 GB |
| meteor-forecast | 5.17 GB |
| path-planning | 3.72 GB |
| fenglei-service | 1.27 GB |
| wrf-processor | 1.16 GB |
| data-assimilation | 930 MB |
| uav-platform | 872 MB |
| weather-collector | 786 MB |
| api-gateway | 741 MB |
| edge-cloud-coordinator | 639 MB |
| fengwu-service | 580 MB |
| tianzi-service | 461 MB |
| frontend | 47.4 MB |

- 镜像合计 **45.56 GB**；构建缓存 30.18 GB（`docker system df`）。
- 时间线：13:27 首次启动 → 15:19:29 最后一个（model-engine）rc=0；期间含 3 次镜像源注入与重启。
- 引擎：Docker **29.1.3**、overlayfs 驱动。

## 过程中解决的问题（全部只作用于独立 daemon，**未改仓库**）

| # | 问题 | 现象 | 处理 |
|---|---|---|---|
| 1 | Docker Hub 被 DNS 污染 | 拉取报 `dial tcp 31.13.83.34:443: connection refused`（Facebook IP） | `/etc/docker/daemon.json` 配 `registry-mirrors`（daocloud/1ms/xuanyuan），alpine 拉取验证通过 |
| 2 | Maven 下载被限速 | 5–90 kB/s，单服务 300 s+ | 派生镜像注入 `settings.xml`（aliyun 镜像），retag 为 `maven:3.9.9-eclipse-temurin-17` |
| 3 | pip 走 pypi.org 限速 | numpy 110 kB/s、torch 依赖要数小时 | 派生 `python:3.11-slim` 注入 `PIP_INDEX_URL`（aliyun），实测 2.5–9 MB/s |
| 4 | apt（deb.debian.org）限速 | gcc/gfortran 22 分钟未装完 | 同一派生镜像里把 `debian.sources` 换成 `mirrors.aliyun.com`，20 秒装完 |
| 5 | Java 镜像内 pip 无源 | wrf-processor / meteor-forecast 在 temurin jammy 里 `pip3 install` 走默认源 | 派生 `eclipse-temurin:17-jre-jammy` 注入 pip 源 |
| 6 | bake 模式反复重启后卡住 | 日志停在 `load local bake definitions` 不动 | 改为**逐服务** `docker compose build <svc>`（并行 3 组） |
| 7 | 后台构建被 SIGHUP 杀掉 | 父 shell 退出后 `pgrep` 为空、日志中断 | `setsid nohup` 重启 |
| 8 | Compose 参数写错 | `build --parallel 2` 报 `no such service: 2` | `--parallel` 是布尔开关，去掉值 |

## CUDA 验证（第二项任务）

| 层级 | 命令 | 结果 |
|---|---|---|
| WSL 宿主 | `nvidia-smi` | RTX 5070 Ti Laptop，驱动 621.40，12227 MiB，compute 12.0 |
| WSL 用户态 | `cuInit(0)` / `cuDeviceGetCount` | rc=0、设备数 1 |
| 容器（Desktop 引擎，从 WSL 发起） | `docker run --gpus all ... torch` | torch 2.12.0+cu130、`cuda True`、设备名正确 |

**未覆盖**：独立 dockerd 未配置 `nvidia-container-toolkit`（WSL 内需额外安装 + daemon runtime 配置），因此上述 GPU 验证用的是 Docker Desktop 引擎，不是本次原生引擎。

## 边界（如实标注）

1. 构建用的是 `/mnt/d` 上的**工作区源码**（含未提交改动），不是干净 `git clone`；
2. 仅"构建成功"，**未在原生引擎上 `up` 跑起来**（端口/网络与现有栈冲突，需要独立端口映射或停现有栈）；
3. 镜像源注入是环境层 hack（retag 基础镜像），不是仓库/CI 的正式方案；正式服务器建议在 `daemon.json` + `~/.m2/settings.xml` + `pip.conf` 层面配置；
4. 构建缓存 30 GB 未清理（`docker builder prune` 可回收）。

## 构建后抽检（重要：构建成功 ≠ 镜像可用）

对构建产物做启动/内容抽检，发现 **model-engine 首次"构建成功"但缺 fastapi/uvicorn**：

- 原因：Dockerfile 原写法 `pip install -r requirements.txt 2>/dev/null || pip install numpy scipy torch`——
  首次安装在下载 539 MB torch 时 **read timeout**，stderr 被丢弃，静默回退只装了 3 个包；
- 现象：`docker run` 报 `exec: "uvicorn": executable file not found in $PATH`；
- 修复（已入仓 `services/model-engine/Dockerfile`）：
  1. 去掉 `2>/dev/null || fallback`，失败即构建失败；
  2. 加 `ENV PIP_DEFAULT_TIMEOUT=180` 与 `--timeout 180 --retries 10`；
- 重建结果：model-engine **10.8 GB**，`fastapi 0.165.0 / uvicorn 0.54.0 / torch 2.15.0+cu132`，
  `docker run` 能起 uvicorn（日志显示设备 cpu，原生引擎未配 GPU runtime）。

其余镜像抽检：

| 镜像 | 检查 | 结果 |
|---|---|---|
| api-gateway | `/app/app.jar` 存在 | ✅ 76 MB |
| frontend | `nginx -v` + html 资产 | ✅ nginx 1.31.10 |
| model-engine | fastapi/uvicorn/torch + 启动 | ✅（修复后） |

## 环境清理提示

原生 dockerd 仍在 WSL 内运行（data-root `/var/lib/docker-native`，约 43 GB）。回收：

```bash
# 只清构建缓存（保留镜像）
DOCKER_HOST=unix:///var/run/docker-native.sock docker builder prune -af
# 或彻底停掉并删除数据
pkill -f "dockerd.*docker-native"; sudo rm -rf /var/lib/docker-native
```
