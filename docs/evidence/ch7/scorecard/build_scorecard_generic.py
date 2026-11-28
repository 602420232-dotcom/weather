# ⚠️ 注意（2026-11-28）：默认 SC_TRUTH=/tmp/truth_surf.npz 已废弃（实为 2022-07-01 数据）。
#    新用途请改用 ARCO 原始 chunk 作为真值，见 TRUTH_CALIBER.md。
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用记分卡：任意模型（WRF/FengWu）在 WRF 域上的场 → ERA5 0.25° 域内子集打分。

环境变量：
  SC_FIELDS   npz（lat2d/lon2d/t2m/u10/v10）  [必填]
  SC_MODEL_ID 模型 id（如 wrf-pathplan / fengwu-v2-fp16）
  SC_MODEL_VER 版本字符串
  SC_INIT     init_time（ISO，UTC，如 2026-09-15T00:00:00）
  SC_LEAD     提前量小时（默认 6）
  SC_OUT      输出 JSON 路径
  SC_TRUTH    truth_surf.npz 路径（默认 /tmp/truth_surf.npz）

⚠️ 口径：真值 = ERA5 分析场（非观测）；单例、单提前量；ERA5 网格落在 WRF 域 bbox 内的子集。
"""
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import numpy as np

sys.path.insert(0, "/app/model-layer")
from cfo import CFO, Field, canonical_grid  # noqa: E402
from regrid import sample_curvilinear  # noqa: E402
from scorecard import NpzTruth, build, write  # noqa: E402

FIELDS_NPZ = os.environ["SC_FIELDS"]
TRUTH_NPZ = os.environ.get("SC_TRUTH", "/tmp/truth_surf.npz")
MODEL_ID = os.environ.get("SC_MODEL_ID", "wrf-pathplan")
MODEL_VER = os.environ.get("SC_MODEL_VER", "generic")
INIT = os.environ.get("SC_INIT", "2026-09-15T00:00:00")
LEAD = int(os.environ.get("SC_LEAD", "6"))
OUT = os.environ.get("SC_OUT", "/tmp/scorecard_generic.json")

d = np.load(FIELDS_NPZ)
lat2d, lon2d = d["lat2d"], d["lon2d"]

lat = np.linspace(90.0, -90.0, 721)
lon = np.linspace(0.0, 359.75, 1440)
grid = dict(canonical_grid("global025"), lat=lat, lon=lon)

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
    model_id=MODEL_ID,
    model_version=MODEL_VER,
    init_time=datetime.fromisoformat(INIT).replace(tzinfo=timezone.utc),
    lead_hours=LEAD,
    grid=grid,
    fields=[
        Field("t2m", 2.0, fields["t2m"], "K"),
        Field("u10", 10.0, fields["u10"], "m s-1"),
        Field("v10", 10.0, fields["v10"], "m s-1"),
    ],
    source="real",
    config_fingerprint=fp,
)

truth = NpzTruth(TRUTH_NPZ, INIT[:10], grid=grid)
sc = build({MODEL_ID: [cfo]}, truth, vars_=["t2m", "u10", "v10"])
sc["meta"] = {
    "case": INIT[:10],
    "init_time": INIT + "Z",
    "lead_hours": LEAD,
    "target_points": int(TLAT.size),
    "target_grid": "ERA5 global 0.25deg (bbox subset, NaN outside)",
    "truth": "ERA5 analysis (truth_surf.npz), NOT observations",
    "fields_npz": os.path.basename(FIELDS_NPZ),
}
write(sc, OUT)
print(json.dumps(sc, ensure_ascii=False, indent=2)[:2500])
print("saved:", OUT)
