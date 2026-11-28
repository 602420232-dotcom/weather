# WSL Linux 部署演练（P2-3，2026-11-28）

> 目的：在 Linux 用户态里把部署链路跑一遍，抓出只在 Linux 才暴露的问题（CRLF、路径、网络可达性、compose 解析）。
> 环境：WSL2 Ubuntu-24.04（与 Docker Desktop **共享同一个 daemon**，`docker info` 显示 `Name=docker-desktop`），仓库经 `/mnt/d` 挂载。

## 演练项与结果

| # | 步骤 | 命令 | 结果 |
|---|---|---|---|
| 1 | compose 解析 | `docker compose config -q` | ✅ 通过（仅 `version` 字段过时警告） |
| 2 | 脚本语法 | `bash -n $(git ls-files '*.sh')` | ✅ 全部通过（**修复 CRLF 后**） |
| 3 | 网关可达性 | `curl http://localhost:8088/actuator/health` | ✅ 200（`localhost`/`127.0.0.1`/`host.docker.internal` 均 200） |
| 4 | 生产环境检查脚本 | `bash scripts/check-production-env.sh` | ✅ 脚本可执行；因未设生产 env 返回 rc=1（**符合预期**，它会拦未配置的生产变量） |
| 5 | ch7 端到端冒烟 | `SECURITY_USER_PASSWORD=*** bash docs/evidence/ch7/smoke_ch7.sh` | ✅ 登录 → 注册真实 wrfout → 6 端点全部 HTTP 200 |

冒烟证据目录：`run_20261128_132044/`（`register.json`、`stats.json`、`data.json`、`height-layers.json`、`turbulence.json`、`visibility.json`、`lightning-risk.json`）。

## 发现并修复的问题（先纠一个口径）

**18 个 `.sh` 脚本在工作区是 CRLF**。在 WSL（经 `/mnt/d` 读 Windows 工作区）下直接报：

```
scripts/check-production-env.sh: 行 15: $'\r': 未找到命令
scripts/check-production-env.sh: 第 16 行： set: pipefail
: 无效的选项名
```

处理：
- 全部转 LF（26 个脚本，18 个转换、8 个原本已是 LF）；
- 新增 `.gitattributes`：`*.sh text eol=lf`、`*.bash text eol=lf`，防 Windows checkout 再写回 CRLF。

**重要纠正**：查 `git cat-file -p HEAD:scripts/check-production-env.sh` 确认**仓库 blob 本身是 LF（CRLF=0）**。
CRLF 只出现在 Windows 工作区（`core.autocrlf`），WSL 经 `/mnt/d` 读的是工作区文件才触发。
⇒ **真实 Linux 服务器 `git clone` 不会踩这个坑**；本次修复的价值是让 WSL 演练"faithful"、并给 Windows 侧一个确定性的 LF 工作区。

## 未覆盖 / 边界（如实标注）

1. **没有在"独立 dockerd"上做全新 Linux 构建**：本次用的是 Docker Desktop 共享 daemon，镜像仍是 Windows 侧已构建的；真正干净服务器的 `docker compose build`（14 镜像）未演练。
2. **WSL 内 GPU 未使用**：CUDA 只在 Windows Docker Desktop 容器里验证过（RTX 5070 Ti）。
3. **子模块 `uav-platform-v2` 的 `.sh` 未检查**：本次只覆盖根仓库。
4. 数据库初始化（`scripts/init-db.sql`）未在演练中重放（避免动现有库）；部署文档 §5 的幂等补库路径未在此验证。

## 复现命令

```bash
wsl -d Ubuntu-24.04
cd /mnt/d/Developer/workplace/py/iteam/trae
docker compose config -q
SECURITY_USER_PASSWORD=*** WRF_FILE=/data/wrfout_d01_2026-09-15_00_00_00 \
  bash docs/evidence/ch7/smoke_ch7.sh
```
