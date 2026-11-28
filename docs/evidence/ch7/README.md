# 第 7 章（原型系统）证据清单

> 目的：给学位论文第 7 章「原型系统与真实链路」提供**可核验证据**，避免"只写文字没有证据"（docs/80 §5.7 的"缺一整层证据"）。
> 证据规范：全部落 `docs/evidence/`（**不放 `target/`**，否则 `mvn clean` 即丢）；每条给"文件 + 复现命令 + 结论"。
> 更新时间：2026-11-28（P2 收口：补入 11/12/13/19/8/14/4 与口径核定）

---

## 一、证据总表

| # | 证据项 | 论文位置 | 状态 | 证据文件 |
|---|---|---|---|---|
| 1 | 平台栈可运行：14 服务 + 基础设施 healthy | 7.x 系统实现 | ✅ | `../platform_smoke_20261128/smoke_results.md`、`../platform_auth_20261128/auth_evidence.md` |
| 2 | 统一入口与鉴权：网关路由 + demo 登录（200/401/503） | 7.x 系统架构 | ✅ | `../platform_auth_20261128/*` |
| 3 | 真实 `wrfout` 数据流：`/data` 挂载 → 注册 → 解析 | 7.x 数据流 | ✅ | `wrf_api_chain_20261128.json`、`fileId.txt` |
| 4 | **真实统计量**（`/api/wrf/stats`，`placeholder:false`） | 7.x 数值证据 | ✅ | `wrf_stats.json`（温度 −2.93~20.45 °C、风速 0~4.8 m/s、能见度 50~13927 m、19221 格点） |
| 5 | 三个风险量（湍流/能见度/闪电）来自真实 wrfout | 7.x 风险量化 | ✅ | `wrf_turbulence.json`、`wrf_visibility.json`、`wrf_lightning-risk.json` |
| 6 | 逐层结构（`/height-layers`，12 层） | 7.x 数据接口 | ✅ | `wrf_height-layers.json` |
| 7 | **C1 浏览器端到端（容器部署路径）**：登录 → `/netcdf-preview` → 分片上传 19.68 MB wrfout → 合并 → 解析 → 页面出真实结果 | 7.x 系统实现 | ✅ | `browser_e2e/*.png`、`result.json`（`realDataLoaded=true`） |
| 8 | 部署路径正确性：22 个坑逐条实测与修复 | 7.x 可复现性 | ✅ | `../pitfall_audit_20261128.json`、`docs/PITFALL_AUDIT_20261128.md` |
| 9 | 一键复现（真实 wrfout 全端点） | 7.x 附录 | ✅ | `smoke_ch7.sh` |
| 10 | **条 19 续航冗余**：`usable_endurance = max×(1−ratio)`，ratio=15%（可配 15–20%） | 7.x 规划可行性 | ✅ | `planning_vrptw_20261128.json`（1200→1020） |
| 11 | **条 13 熵权法**：VRPTW 选点用熵权多目标（距离/时间/载荷），权重可查 | 7.x 决策链 | ✅ | `planning_entropy_20261128.json`（`entropy_weights`/`entropy_weighting`） |
| 12 | **条 12 动态重规划**：A* p95 210–228 ms、DWA p95 200 ms（≤5 s） | 7.x 实时性 | ✅ | `planning_replan_latency_20261128.json` |
| 13 | **条 11 临近预报**：`/api/forecast/nowcast` 持久性+线性外推 10–15 min，阈值预警 | 7.x 预警 | ✅ | `nowcast_20261128.json`（0→15 min 风速 4.43→6.33 m/s，WARNING@5 min） |
| 14 | **条 8 GPR 权重产物**：真实残差训练（test RMSE 0.72、R² 0.79），可加载 | 7.x 风险模型 | ✅ | `gpr/`（artifact + metrics + 脚本 + README） |
| 15 | **条 14 多机仿真**：5/10/20 架冲突检测（1.4 ms@20 架）、V 编队最小间距 38.42 m | 7.x 多机 | ✅ | `multi_uav_result_20261128.json`、`multi_uav_README.md` |
| 16 | **条 1/2/16 口径核定**：≤0.5 m/s 无数据支撑（0 h 即 ≈1.0）、5 min/次对 WRF 不成立、3 km 属中尺度 | 7.x 指标口径 | ✅ | `claims_1_2_16_20261128.md`、`wind_rmse_100m_20261128.json` |
| 17 | **条 4 性能压测（不达标）**：10 架/200 点 4G 仍 OOM，`full` 搜索阶段无界增长 | 7.x 局限说明 | ❌ 不达标 | `perf/README.md`、`perf/results.json` |
| 18 | 三个科学问题的系统级映射（SQ1/SQ2/SQ3 → 接口/数据） | 7.x 讨论 | 🟡 待论文侧成文 | 需与第 3–6 章口径对齐 |
| 19 | 模型层（`model-layer`）落地 trae | 7.x 模型接入 | ✅ 主体完成（11-28） | 入仓 + 服务引用（`/api/v1/model-layer/status` available）+ 两份记分卡（WRF t2m 6.92K / 风乌 t2m 5.81K，n=500）；GPU 已启用；**冷偏差待查、provider 重跑缺初始场** |
| 20 | **独立 dockerd 全量构建 13/13 镜像**（WSL，~47 GB；含 model-engine 修复） | 7.x 可复现性 | ✅ | `native_build_20261128.md` |
| 21 | **WSL CUDA 三层验证**：宿主 nvidia-smi / `cuInit=0` 设备数 1 / 容器 torch cuda True | 7.x 运行环境 | ✅ | `native_build_20261128.md` §CUDA |
| 22 | **原生 dockerd 小栈起跑**：7 容器 healthy，登录/注册真实 wrfout/stats/前端全 200 | 7.x 可复现性 | ✅ | `p3_stack/`（README + override + smoke 证据） |
| 23 | **规划防 OOM 改造**：10 架/200 点从 OOM 变为 39.9 s 有界返回（success、path_truncated）；≤5 s 未达标 | 7.x 局限/工程 | 🟡 部分 | `perf/README.md` §P3-2、`full_10x200_guarded_20261128.json` |
| 24 | **model-layer 在线接入**：`GET /api/v1/model-layer/risk`（GPR 权重 + scorecard 门控；无卡拒绝融合） | 7.x 模型接入 | ✅ | `scorecard/README.md`、`scorecard/model_layer_risk_endpoint_20261128.json` |
| 25 | **17 例 ARCO 真值记分卡**：WRF T+6 t2m 3.00 K / 风乌 1.61/1.54/1.34 K（n=8500） | 7.x 数值证据 | ✅ | `scorecard/scorecard_arco_17cases_20261128.json`、`figures/scorecard_lead_rmse.png`、`TRUTH_CALIBER.md` |

---

## 二、复现入口

| 场景 | 命令 |
|---|---|
| 全端点冒烟 | `bash docs/evidence/ch7/smoke_ch7.sh` |
| 浏览器 E2E | `SECURITY_USER_PASSWORD=*** node docs/evidence/ch7/browser_e2e.mjs` |
| 条 4 压测 | `node docs/evidence/ch7/perf/load_test.mjs --drones 10 --tasks 200` |
| 多机仿真 | `docker exec trae-path-planning python3 /tmp/multi_uav_sim.py`（先 docker cp） |
| GPR 训练 | 见 `gpr/README.md` |

前提：平台栈已起（14/14 healthy）；`wrf-processor` 挂 `/data`；详见 `../../DEPLOY_SERVER_20261128.md`。

---

## 三、写论文时的可用 / 不可用

**可用（有证据，必须带口径）**
- 真实 `wrfout` → 解析 → 统计/风险量（数值与文件一一对应）；
- 网关/鉴权/服务发现的可运行形态与容器部署路径（含 22 个坑的修复记录）；
- 规划侧：15% 续航冗余、熵权选点、A*/DWA ≤5 s 局部重规划；
- 临近预报最小版（10–15 min，持久性+线性外推，非对流尺度）；
- GPR 风险权重（单例、单提前量，**sklearn 版**）；
- 多机几何级冲突检测与编队保持（无飞控闭环）。

**不可用（没证据 / 不达标，不要写）**
- "风速误差 ≤0.5 m/s"：实测 0 h ≈1.0、O−B 24 h 0.85/1.60 ⇒ 只能写目标值或区间；
- "5 分钟/次更新（WRF）"：WRF 1.8 min/预报小时 ⇒ 24 h≈44 min，只能写"AI 层 5 min 级"；
- "10 架/200 点 ≤5 s / 20 并发 / 95% 成功率"：**实测 OOM，不达标**；
- "预警准确率 +60%""UTM 对接""适航评估""PX4 原生"：项目申报口径，无实现/无数据；
- 模型层"已集成/已验证"：只能写 design。

---

## 四、状态小结

- ✅ 证据充分：数据流、鉴权、C1 E2E、部署路径、规划三项（19/13/12）、nowcast、GPR、多机、口径核定；
- ❌ 明确不达标：条 4 性能（`full` 搜索 OOM，改造挂 TODO 板）；
- ✅ Linux 侧：独立 dockerd 13/13 构建成功、CUDA 三层验证通过；
- ✅ Linux 侧：13/13 构建、CUDA 验证、原生引擎小栈 7 容器 healthy（P3-1）、规划防 OOM（P3-2 部分）、model-layer 在线接入（P3-5）；
- ❌ 明确不达标：条 4 ≤5 s / 20 并发（39.9 s 有界返回，未达标）；记分卡 17 例扩展缺逐例真值。

---

## 五、记分卡数值证据（ARCO 真值，17 例 × 06/12/18）

真值口径见 `scorecard/TRUTH_CALIBER.md`（`truth_surf.npz` 已废弃：实为 2022-07-01 数据）。

| 模型 | 提前量 | t2m RMSE / bias | u10 RMSE | v10 RMSE |
|---|---|---|---|---|
| WRF 3 km | T+6 | **3.00 K / −1.17 K** | 1.23 m/s | 1.33 m/s |
| 风乌 v2 | T+6 | **1.61 K / −0.16 K** | 0.62 | 0.70 |
| 风乌 v2 | T+12 | **1.54 K / −0.03 K** | 0.58 | 0.62 |
| 风乌 v2 | T+18 | **1.34 K / +0.08 K** | 0.54 | 0.56 |

每例 500 个域内格点，17 例共 8500 点。图：`scorecard/figures/scorecard_lead_rmse.png`。
结论：模型无系统性冷偏差；风乌三档 t2m 误差 1.3–1.6 K、风场 0.5–0.7 m/s；WRF 3 km 比风乌差 1.4–1.9 K。
