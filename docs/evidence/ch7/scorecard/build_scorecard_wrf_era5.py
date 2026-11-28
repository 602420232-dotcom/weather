# ⚠️ DEPRECATED（2026-11-28）：本脚本以 truth_surf.npz 为真值，而该文件实为 ARCO 2022-07-01
#    数据（装错日期，见 docs/137 §9）。仅作历史复现；新记分卡请用 ARCO 直取（TRUTH_CALIBER.md）。
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P2-2 ③ 记分卡：WRF 后处理场（pathplan 06Z）vs ERA5 T06 分析场。

在 `trae-uav-model-engine` 容器内运行（model-layer 已烘进镜像 /app/model-layer）：
  docker cp ...:/tmp/wrf06_fields.npz; docker cp truth_surf.npz ...
  docker exec trae-uav-model-engine python3 /tmp/build_scorecard_wrf_era5.py

口径（必须随产物一起引用）：
- 单例（2026-09-15）、单提前量（T+6 h，00Z → 06Z）；
- 真值 = ERA5 0.25° **分析场**（truth_surf.npz），不是观测；
- WRF 3 km 曲线网格 → 仅采样 ERA5 网格落在 WRF 域内的格点（约 300 点），域外 NaN；
- 变量：t2m(u10/v10)（2 m 温度 / 10 m 风分量）。
"""
import hashlib
import json
import sys
from datetime import datetime, timezone

import numpy as np

sys.path.insert(0, "/app/model-layer")
from cfo import CFO, Field, canonical_grid  # noqa: E402
from regrid import sample_curvilinear  # noqa: E402
from scorecard import NpzTruth, build, write  # noqa: E402

FIELDS_NPZ = "/tmp/wrf06_fields.npz"
TRUTH_NPZ = "/tmp/truth_surf.npz"
OUT = "/tmp/scorecard_wrf_era5.json"

d = np.load(FIELDS_NPZ)
lat2d, lon2d = d["lat2d"], d["lon2d"]

# ERA5 / ARCO 原生网格：纬度降序 90→−90、经度 [0,360)
lat = np.linspace(90.0, -90.0, 721)
lon = np.linspace(0.0, 359.75, 1440)
grid = dict(canonical_grid("global025"), lat=lat, lon=lon)

# 域内目标格点（含 0.5° 余量）
i0 = int(np.floor((90.0 - (float(lat2d.max()) + 0.5)) / 0.25))
i1 = int(np.ceil((90.0 - (float(lat2d.min()) - 0.5)) / 0.25))
j0 = int(np.floor((float(lon2d.min()) - 0.5) / 0.25))
j1 = int(np.ceil((float(lon2d.max()) + 0.5) / 0.25))
tis = np.arange(max(0, i0), min(720, i1) + 1)
tjs = np.arange(max(0, j0), min(1439, j1) + 1)
TLAT, TLON = np.meshgrid(lat[tis], lon[tjs], indexing="ij")

fields = {}
for name in ("t2m", "u10", "v10"):
    sampled = sample_curvilinear(d[name], lat2d, lon2d, TLAT.ravel(), TLON.ravel())
    arr = np.full((721, 1440), np.nan, dtype=np.float32)
    arr[np.ix_(tis, tjs)] = sampled.reshape(TLAT.shape)
    fields[name] = arr

fp = hashlib.md5(open(FIELDS_NPZ, "rb").read()).hexdigest()[:16]
cfo = CFO(
    model_id="wrf-pathplan",
    model_version="2026-09-15+pathplan",
    init_time=datetime(2026, 9, 15, 0, 0, tzinfo=timezone.utc),
    lead_hours=6,
    grid=grid,
    fields=[
        Field("t2m", 2.0, fields["t2m"], "K"),
        Field("u10", 10.0, fields["u10"], "m s-1"),
        Field("v10", 10.0, fields["v10"], "m s-1"),
    ],
    source="real",
    config_fingerprint=fp,
)

truth = NpzTruth(TRUTH_NPZ, "2026-09-15", grid=grid)
sc = build({"wrf-pathplan": [cfo]}, truth, vars_=["t2m", "u10", "v10"])
sc["meta"] = {
    "case": "2026-09-15",
    "init_time": "2026-09-15T00:00:00Z",
    "valid_time": "2026-09-15T06:00:00Z",
    "lead_hours": 6,
    "target_points": int(TLAT.size),
    "target_grid": "ERA5 global 0.25deg (domain subset only, NaN outside)",
    "truth": "ERA5 analysis (truth_surf.npz), NOT observations",
    "model": "WRF post-processed 3 km fields (pathplan_20260915.nc index 06Z)",
    "caveat": "单例单提前量、小样本（约300点）；ERA5 为分析场，非观测真值",
}
write(sc, OUT)
print(json.dumps(sc, ensure_ascii=False, indent=2)[:3000])
print("saved:", OUT)
