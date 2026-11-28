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
