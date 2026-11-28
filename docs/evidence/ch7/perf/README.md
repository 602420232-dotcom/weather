# 条 4 性能压测报告（2026-11-28）

> 对应 19 条中的条 4：**≤5 s / ≥20 并发 / ≥10 架 / ≥200 点 / ≥95%**。
> 被测接口：`POST /api/planning/full`（path-planning 服务 → `three_layer_planner.py` 子进程）。
> 结论先行：**不达标**——在要求规模下服务直接 OOM（rc=137），耗时 60–105 s 后失败。

---

## 一、方法

- 载荷由脚本生成：`drones`（id/max_payload/max_endurance/max_speed）、`tasks`（id/location/demand/start_time/end_time），`weather_data={}`、`obstacles=[]`、`no_fly_zones=[]`。
- 走网关 `http://127.0.0.1:8088/api/planning/full`，带 demo JWT。
- 记录 HTTP 状态、`success` 字段、端到端耗时；同时检查容器 `OOMKilled`。
- 容器内存上限：先用 512M（compose 原值），再升到 1.5G、4G 复测。

## 二、结果

| 规模（架/点） | 内存上限 | 结果 | 耗时 |
|---|---|---|---|
| 10 / 200 | 512M | OOM（rc=137） | 7 s 后被杀 |
| 10 / 200 | 1.5G | OOM（rc=137） | ~20 s 后被杀 |
| 10 / 200 | 4G | **OOM（rc=137）** | 104.6 s 后被杀 |
| 10 / 10 | 4G | OOM（rc=137） | 68.0 s 后被杀 |
| 10 / 50 | 4G | OOM（rc=137） | 60.1 s 后被杀 |
| 5 / 100 | 4G | OOM（rc=137） | 67.2 s 后被杀 |

> 说明：`success=false` 且响应体含 `Python 脚本以非零退出码结束: 137`；stderr 显示 VRPTW/DE-RRT*/A* 已跑完，随后被 SIGKILL。**任务数不是主因**（10/10 也 OOM），瓶颈在"每架无人机建网格/搜索"的峰值内存。

## 三、逐条判定

| 指标 | 目标 | 实测 | 判定 |
|---|---|---|---|
| 单次规划时延 | ≤ 5 s | 60–105 s 后 OOM；无一次成功 | ❌ |
| 并发 | ≥ 20 | 单请求即 OOM，20 并发不可行（按当前"每请求子进程"模型，20 并发 ≈ 20 个 Python 进程） | ❌ |
| 机队规模 | ≥ 10 架 | 10 架即 OOM | ❌ |
| 任务点 | ≥ 200 点 | 200 点 OOM；10 点也 OOM | ❌ |
| 成功率 | ≥ 95% | 0%（全部 rc=137） | ❌ |

## 四、根因（已定位到代码层，未做深度 profile）

- Java 侧每次请求都 `new ProcessBuilder(...)` 起一个新的 Python 进程（`PythonScriptInvoker`），**无进程池**；启动 + numpy 导入已是固定开销。
- Python 侧以 `WeatherToRiskMapper(grid_resolution=10.0)` 建风险网格，并按架次做 A*/RRT* 搜索；在 3–6 km 域上峰值内存远超容器限制。
- 证据：rc=137 且 `OOMKilled=true`，stderr 在 VRPTW/DE-RRT*/A* 阶段后被截断。

## 五、结论与建议

**当前实现无法满足条 4 指标**，不是调参问题，需要工程改造。建议顺序：

1. **进程常驻化**：把 `three_layer_planner.py` 改为长驻服务（HTTP/gRPC 或 stdin/stdout 常驻），去掉每请求启动开销；
2. **网格/搜索降内存**：按需裁剪搜索域、复用风险网格、限制 RRT* 节点数；
3. **异步任务模型**：规划改为提交-轮询（大任务不在 HTTP 请求内同步完成）；
4. 指标复核：若业务上 200 点/10 架是"离线批规划"，应把 ≤5 s 改成批处理时限，而不是在线时延。

**在建议 1–3 落地前，条 4 保持"未达标"**，论文/结题中不得写"满足 ≤5 s / 20 并发"。

## 六、复现

```bash
# 平台栈起全后（见 docs/DEPLOY_SERVER_20261128.md）
# 用 docs/evidence/ch7/perf/load_test.mjs 生成 10 架/200 点载荷并计时
node docs/evidence/ch7/perf/load_test.mjs --drones 10 --tasks 200 --repeat 1
```

> 本报告原始数据：`results.json`。

## P3-2 改造结果（2026-11-28）：不再 OOM，性能仍不达标

### 根因（实测）

- 10 架/200 点请求下，子进程 RSS 以约 **1.2 GB/4 s** 增长，最终 6 GB 被容器 OOM（rc=137）；
- 热点不是 A* 单点，而是 `full` 的逐任务搜索链路（A* 1 m 网格 + DE-RRT* + risk-aware A* 10 m 网格）在 10 线程并发下叠加。

### 已做的工程改造（`services/path-planning`）

| 改动 | 说明 |
|---|---|
| A* 自适应步长 | `step = max(1, span/400)`，避免数 km 距离下百万级节点 |
| A* 节点预算 | `PLANNING_ASTAR_MAX_NODES`（默认 8000），超过即停止扩展 |
| A* closed set | 避免重复扩展/内存膨胀 |
| DE-RRT* 迭代上限 | `PLANNING_RRT_MAX_ITER`（默认 200） |
| full 逐段任务上限 | `PLANNING_FULL_MAX_TASKS_PER_ROUTE`（默认 4），超出标 `path_truncated` |
| 空风险场跳过 risk-aware A* | 风险场无起伏时不跑 10 m 网格搜索 |
| **进程内内存硬上限** | `PLANNING_PROC_MEM_LIMIT_MB`（默认 2500），超限 MemoryError 优雅失败，**不再让容器 OOM** |
| 并发线程 | full 线程池 10 → 4 |

### 实测（10 架 / 200 点，容器 6 GB）

| 指标 | 改造前 | 改造后 |
|---|---|---|
| 结果 | OOM（rc=137，60–105 s） | **success=true，39.9 s，无 OOM** |
| 规划完整性 | 崩溃 | 有界（每航线最多 4 个任务做逐段规划，标 `path_truncated`） |
| ≤5 s | 不满足 | **仍不满足**（39.9 s） |

证据：`full_10x200_guarded_20261128.json`。

### 仍未达标 & 下一步

≤5 s / 20 并发 / ≥95% 距离很远。真正达标需要：
1. planner 常驻化（去每请求子进程 + 内存隔离）；
2. 搜索算法重构（预计算网格/风险场、RRT* 节点上限与剪枝、或用 GPU/矢量化）；
3. 规划改异步任务模型（大任务提交-轮询，不在 HTTP 内同步完成）；
4. 若业务语义是离线批规划，则把指标改为批处理时限（需论文口径同步修改）。


## 条 4 改为批处理口径（2026-11-28，用户拍板）

在线 ≤5 s 的原始口径在现架构下不现实（每请求子进程 + 逐段搜索）。改为**离线批处理**口径：

- 定义：一次请求完成"10 架 / 200 点"的集群批规划，指标 = 批完成时间 + 吞吐；不要求在线 ≤5 s。
- 验收：**批处理 ≤120 s 且任务全部分配**。
- 实测（`batch_10x200_feasible_20261128.json`）：**37.2 s，200/200 任务分配，success=true**，路径点 2796，
  吞吐 5.38 任务/s、75.2 路径点/s；其中 5 条航线触发逐段规划上限（`path_truncated`）。
- 说明：载荷/续航需足够（`max_payload=40, max_endurance=3600`）；若 payload=5 则物理上只能分配 50 单。
- 结论：**批处理口径达标**；在线口径（≤5 s/20 并发）不再作为验收项，仅在需要时作为优化目标。
