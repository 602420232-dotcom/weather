# P2-2 ③ 记分卡产物：WRF 后处理场 vs ERA5 T06（2026-11-28）

> 路线 B（用户 2026-11-28 拍板：先 B，通过后再跑 A=风乌全球）。
> 目标：让模型层的 `scorecard.build()` **真正跑出一次记分卡 JSON**，而不是只停留在"代码存在"。

## 结果

`scorecard_wrf_era5.json`（`schema: scorecard/1`）：

| 变量 | RMSE | bias | n |
|---|---|---|---|
| t2m | **6.92 K** | −6.03 K | 500 |
| u10 | **2.12 m/s** | −0.85 m/s | 500 |
| v10 | **1.71 m/s** | −0.35 m/s | 500 |

- 模型：`wrf-pathplan`（`pathplan_20260915.nc` 的 06Z 场，T+6 h）
- 真值：ERA5 0.25° 分析场（`truth_surf.npz`，`t2m_06/u10_06/v10_06`）
- 网格：ERA5 全球 0.25°，仅填 WRF 域内 500 个格点，域外 NaN（`n_missing=1037740`）

## 正确性核验（已验证）

1. `sample_curvilinear` 自采样精确性：在 WRF 格点自身坐标上采样，误差 **0.0**；
2. 空间相关：t2m 空间相关 **0.93**（映射正确，不是错位）；
3. 形状/朝向守卫：`scorecard._orientation_guard` 通过（CFO 与真值网格同向，纬度降序）。

## 必须警惕的 t2m 偏差（未解释，不得直接写"WRF 误差 6.9 K"）

t2m 系统性冷偏差（WRF 比 ERA5 低约 6 K），分东西段后**东段反而更大**（−7.8 K），西段 −4.1 K——
如果是"高原地形被 ERA5 平滑"导致，应该西段偏差更大，**事实相反**。

结论：**偏差原因未定**，可能在：
- 该 pathplan 输出的 WRF 配置（辐射/陆面/初始化）；
- 或 `T2` 字段语义与 ERA5 `t2m` 不完全可比。

**在查清之前，该记分卡只能作为"管道已打通"的证据，不能作为"WRF 2 m 温度精度"的结论。**

## 复现

```bash
# 1) 从 pathplan nc 导出 06Z 场（wrf-processor 容器，有 netCDF4）
docker cp export_wrf06.py trae-wrf-processor:/tmp/ && docker exec trae-wrf-processor python3 /tmp/export_wrf06.py
# 2) 模型层打分（model-engine 容器，已烘入 /app/model-layer）
docker cp wrf06_fields.npz trae-uav-model-engine:/tmp/
docker cp truth_surf.npz trae-uav-model-engine:/tmp/
docker cp build_scorecard_wrf_era5.py trae-uav-model-engine:/tmp/
docker exec trae-uav-model-engine python3 /tmp/build_scorecard_wrf_era5.py
```

## 边界

- 单例（2026-09-15）、单提前量（T+6 h）；
- ERA5 是**分析场**，不是观测；
- 仅域内 500 个 0.25° 格点，不是全球验证；
- 服务侧未自动调用该脚本（当前是离线产物）。
