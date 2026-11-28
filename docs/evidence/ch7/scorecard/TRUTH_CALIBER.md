# 真值口径治理（P4-1，2026-11-28）

> 本文件是记分卡真值的**唯一权威说明**。新增记分卡前必须先读它。

## 一、唯一可用真值：ARCO ERA5 原始 chunk（GCS）

- 路径：`https://storage.googleapis.com/gcp-public-data-arco-era5/ar/full_37-1h-0p25deg-chunk-1.zarr-v3`
- 变量对象：`2m_temperature`、`10m_u_component_of_wind`、`10m_v_component_of_wind`
- chunk key：`<var>/<i>.0.0`，其中 `i = hours since 1900-01-01 00:00:00 UTC`
- 解码：blosc（lz4, clevel 5, shuffle 1）→ float32 → reshape `(721, 1440)`（纬度降序 90→−90，经度 [0,360)）
- 已验证：2026 及更早数据存在（时间轴 1,323,648 小时，约覆盖到 2050）

## 二、已废弃：`truth_surf.npz`

- 位置：`D:\weather\fengwu\fengwu_run\truth_surf.npz`
- **实际内容 = ARCO 2022-07-01 06Z**（t2m/u10 与 ARCO 该时刻相关 1.0000、平均绝对差 0.000）
- 根因：`assemble_inputs.py` 的 `DATE` 默认 `2022-07-01`，生成时未传 `--date`
- 影响：所有以它为真值的记分卡 t2m 列作废（旧"冷偏差 −5~−6 K"即由此产生）
- 已加保护：脚本现在写 `_meta_date/_meta_hours/_meta_source` 进 npz；取真值前必须核对 `_meta_date`

## 三、证据资产状态

| 资产 | 状态 | 说明 |
|---|---|---|
| `scorecard_arco_17cases_20261128.json` | ✅ 有效 | 17 例 × 06/12/18，WRF + 风乌 |
| `scorecard_arco_truth_20261128.json` | ✅ 有效 | 单例（20260915）明细 |
| `arco_model_cmp_20261128.json` / `arco_truth_check_20261128.json` | ✅ 有效 | 模型 vs ARCO / truth vs ARCO 对照 |
| `arco_vs_truthfile_spotcheck_20261128.md` | ✅ 有效 | 抽查记录 |
| `scorecard_wrf_era5.json` | ⚠️ 作废（t2m 列） | 仅"管道打通"证据 |
| `scorecard_fengwu_lead{6,12,18}_20261128.json`、`scorecard_fengwu_multilead_20261128.json` | ⚠️ 作废（t2m 列） | 同上 |
| `p33_diag_20261128.json` | ⚠️ 历史诊断 | 结论已被 ARCO 比对更正 |
| `figures/scorecard_lead_rmse.png` | ✅ 有效 | 17 例 ARCO 口径图 |

## 四、代码状态

| 文件 | 状态 |
|---|---|
| `build_scorecard_generic.py` | 仍接受 `SC_TRUTH`（默认 truth_surf）；**新用途请改传 ARCO 导出或改用 arco_score 流程** |
| `build_scorecard_wrf_era5.py` | **DEPRECATED**（基于 truth_surf）— 仅作历史复现 |
| `assemble_inputs.py` | 已写 `_meta_date`；生成后必须校验 |
| `services/model-engine/api/main.py` | 端点返回 `truth_caliber` 告警，门控用 ARCO 17 例聚合 |

## 五、新增记分卡检查清单

1. 真值来源必须是 ARCO chunk（或明确标注的站点观测），**禁止** `truth_surf.npz`；
2. 记录案例日期、时次、变量、n、域内掩膜（距最近 WRF 格点 ≤0.05°）；
3. 新 JSON 写入 `docs/evidence/ch7/scorecard/`，并在 README 表格登记；
4. 若用旧脚本，先确认其真值路径已改为 ARCO 导出。

## 六、复现（ARCO 直取）

```python
i = int((datetime(2026,9,15,6) - datetime(1900,1,1)).total_seconds() // 3600)
raw = requests.get(f"{BASE}/2m_temperature/{i}.0.0").content
arr = np.frombuffer(numcodecs.blosc.decompress(raw), dtype=np.float32).reshape(1,721,1440)[0]
```
