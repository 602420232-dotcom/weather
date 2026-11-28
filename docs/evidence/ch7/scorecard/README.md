> **真值口径（必读）**：本目录**唯一可用真值 = ARCO ERA5 原始 chunk**（GCS 直取）。
> `truth_surf.npz` 已废弃（实为 2022-07-01 数据，见 `TRUTH_CALIBER.md` 与 `D:\weather\docs\137 §9`）。
> 旧 `scorecard_wrf_era5.json` / `scorecard_fengwu_*` 的 t2m 列作废，仅作管道证据。

# P2-2 ③ 记分卡产物（2026-11-28）

> 路线 B（用户拍板先做）已出产物；随后把 **A（风乌）** 也跑通——GPU 已启用，风乌输出直接打分。
> 两份产物使用**同一批真值、同一批 500 个目标格点、同一套模型层 `scorecard.build()`**，可直接对比。

## 结果对比（T+6 h，2026-09-15，ERA5 T06 分析场为真值）

| 模型 | t2m RMSE | t2m bias | u10 RMSE | v10 RMSE | n |
|---|---|---|---|---|---|
| WRF 3 km（pathplan 06Z） | 6.92 K | −6.03 K | 2.12 m/s | 1.71 m/s | 500 |
| **FengWu v2 fp16**（WRF 域输出） | **5.81 K** | **−4.94 K** | **1.61 m/s** | **1.30 m/s** | 500 |

**解读**：风乌在三个变量上均优于 WRF 3 km（符合预期）；但两者都相对 ERA5 系统偏冷（−5～−6 K）。

## 关键核验（已验证）

1. `sample_curvilinear` 自采样精确性：在 WRF 格点自身坐标上误差 **0.0**；
2. t2m 空间相关：WRF vs ERA5 **0.93**（映射正确，不是错位）；
3. 朝向守卫通过（CFO 与真值网格同为纬度降序）；
4. 两份产物 n 均为 500（同一子集），可逐点比较。

## 必须警惕的系统性冷偏差（未解释，不得写成"模型误差 5–7 K"）

两个**独立**模型（WRF 3 km 与 FengWu）都相对 ERA5 冷 5–6 K，且东段（低地）偏差更大（WRF 东段 −7.8 K）。
若是"高原地形被 ERA5 平滑"，应西段偏差更大——**事实相反**。因此更可能是：

- ERA5 `t2m` 与该区域模式 2 m 温度的**地形代表性/口径差异**；或
- 真值文件时次/变量语义与预期不符（本卡已核时次：init 00Z + 6 h = 06Z，truth 键 `t2m_06` 匹配）。

**在查清之前，记分卡只证明"管道打通 + 模型间可比"，不能作为"绝对精度"结论。**

## 复现

```bash
# B：WRF 后处理场（pathplan 06Z）
docker cp export_wrf06.py trae-wrf-processor:/tmp/ && docker exec trae-wrf-processor python3 /tmp/export_wrf06.py
docker cp wrf06_fields.npz trae-uav-model-engine:/tmp/
docker exec trae-uav-model-engine python3 /tmp/build_scorecard_wrf_era5.py

# A：风乌输出（fengwu_wrfdomain.nc → npz，字段与 B 同口径）
#   export_fw.py 见本目录；然后：
docker exec trae-uav-model-engine sh -c 'SC_FIELDS=/tmp/fengwu_fields.npz SC_MODEL_ID=fengwu-v2-fp16 \
  SC_MODEL_VER=2026-09-15 SC_INIT=2026-09-15T00:00:00 SC_LEAD=6 \
  SC_OUT=/tmp/scorecard_fengwu_era5.json python3 /tmp/build_scorecard_generic.py'
```

## 边界

- 单例（2026-09-15）、单提前量（T+6 h）；ERA5 是**分析场**，不是观测；
- 仅 WRF 域 bbox 内 500 个 0.25° 格点，不是全球验证；
- 风乌用的是**已有输出**（`fengwu_wrfdomain.nc`，之前 GPU 跑出的案例），不是本轮重跑推理；
- **provider 重跑仍缺 `input1.npy/input2.npy`**（风乌 69 通道初始场，需 ERA5/ARCO 重新组装）；
- 模型层服务侧未自动调用记分卡（离线产物）。

## 多提前量扩展（2026-11-28，P3-4 部分完成）

数据：2026-09-15 单例；风乌 `fengwu_wrfdomain_24h.nc`（leads 6/12/18/24 h），WRF 仅 T+6（pathplan 00–06Z）。

| 模型 | lead | t2m RMSE / bias | u10 RMSE | v10 RMSE |
|---|---|---|---|---|
| WRF 3 km | 6 h | 6.92 / −6.03 | 2.12 | 1.71 |
| 风乌 v2 | 6 h | 5.81 / −4.94 | 1.61 | 1.30 |
| 风乌 v2 | 12 h | 5.66 / −5.31 | 1.39 | 1.07 |
| 风乌 v2 | 18 h | 4.14 / −3.78 | 0.85 | 0.72 |

**关键解释（别把表读成"预报越久越准"）**：RMSE 主要由 t2m 系统性冷偏差主导。
风乌三档 t2m 均值 289.1→287.9→287.0 K（越报越冷），而真值 `t2m_18` 是三个时次里最冷的（290.0 K）——
18 h 这一列"误差最小"是**偏差巧合**，不是技巧提升。u10/v10 随 lead 下降同样需要单独排查（可能是预报平滑 + 傍晚风速偏小的叠加）。

17 例 × 3 提前量扩展**未完成**：本地只有单日 `truth_surf.npz`（06/12/18 各一帧），其余 16 个案例缺逐例 ERA5 真值；
补齐需按 `fetch_all_cases.py` 逐例拉取 ARCO/ERA5（外部网络 + 凭据）。

产物：`scorecard_fengwu_lead{6,12,18}_20261128.json`、`scorecard_fengwu_multilead_20261128.json`。


## model-layer 在线接入（P3-5，2026-11-28）

`model-engine` 新增 `GET /api/v1/model-layer/risk?lat=&lon=`：

- 加载 `gpr_risk_artifact.joblib`（P1-7 产物）→ 输出 `gpr_abs_wind_residual_mps`；
- 读取记分卡 JSON（`MODEL_LAYER_SCORECARD`）作为**融合门控依据**：
  - 有记分卡 → `fusion_allowed=true`，并返回 scorecard 行（t2m/u10/v10 的 rmse/bias/n）；
  - 无记分卡 → `fusion_allowed=false`，`reason="no scorecard ⇒ 拒绝融合（model-layer 纪律）"`。

实测（30.6N, 104.0E）：GPR 1.494 m/s；有卡时 fusion_allowed=true；去掉 scorecard 路径后 fusion_allowed=false。
证据：`model_layer_risk_endpoint_20261128.json`。


## ⚠️ 重要更正（2026-11-28 晚）：旧 t2m 列作废

用 ARCO ERA5 原始 chunk 重新打分后确认：**`truth_surf.npz` 在域内比 ARCO 同刻暖 4–5 K，u10/v10 也与 ARCO 不一致**（全局相关 0.46）。
所以上文"冷偏差"结论作废——它是真值文件伪影，不是模型问题。

| 对比（500 格点） | t2m RMSE | t2m bias | u10 | v10 |
|---|---|---|---|---|
| WRF vs ARCO 06Z | 2.73 K | −1.21 K | 1.13 m/s | 1.16 m/s |
| 风乌 T+6 vs ARCO 06Z | 1.42 K | −0.12 K | 0.52 | 0.65 |
| 风乌 T+12/18 vs ARCO | 1.40 / 1.18 K | −0.01 / +0.16 K | 0.46 / 0.43 | 0.48 / 0.53 |
| truth 文件 vs ARCO（06/12/18） | 6.00 / 5.72 / 4.27 K | **+4.82 / +5.30 / +3.93 K** | — | — |

- 新产物：`scorecard_arco_truth_20261128.json`、`arco_model_cmp_20261128.json`、`arco_truth_check_20261128.json`；
- 上文的 `scorecard_wrf_era5.json`、`scorecard_fengwu_*` 仅保留为"管道打通"证据，**t2m 数值不得引用**；
- 复现：ARCO chunk 直取（`2m_temperature/<i>.0.0`，i = hours since 1900-01-01），解 blosc 后 reshape (721,1440)。

## 17 例 × 06/12/18 ARCO 真值（2026-11-28 完成）

真值：ARCO ERA5 原始 chunk（GCS HTTP 直取，`2m_temperature/10m_u/10m_v`，时次 06/12/18）。
每例 500 个域内格点；17 例共 8500 点。

| 模型 | 提前量 | t2m RMSE / bias | u10 RMSE | v10 RMSE |
|---|---|---|---|---|
| WRF 3 km | T+6 | **3.00 K / −1.17 K** | 1.23 m/s | 1.33 m/s |
| 风乌 v2 | T+6 | **1.61 K / −0.16 K** | 0.62 | 0.70 |
| 风乌 v2 | T+12 | **1.54 K / −0.03 K** | 0.58 | 0.62 |
| 风乌 v2 | T+18 | **1.34 K / +0.08 K** | 0.54 | 0.56 |

- 风乌三档偏差都很小（≤0.25 K），**不存在之前"5–6 K 冷偏差"**；
- 风乌误差随 lead 略降（1.61→1.34 K），但幅度小且与个例/时次混合有关，**不写成"越久越准"**；
- WRF 3 km 比风乌差约 1.4–1.9 K（t2m），风场差约 0.6–0.8 m/s，符合"区域模式转全球模型"的预期方向。

产物：`scorecard_arco_17cases_20261128.json`（含 per_case 明细与聚合 rows）。
复现：容器内 `/tmp/p34_batch.py`（17 例批量）+ `p34_retry.py`（失败重试）；数据 `/tmp/p34/<date>.npz`。
