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
