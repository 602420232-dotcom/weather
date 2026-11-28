#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析 PREPBUFR 转出的 little_r（SYNOP）→ 与 METAR 同一套观测表

为什么需要它（P0-2）
-------------------
`docs/44 §3` 的硬限制是「域内只有 2 个 METAR 站」⇒ 站点分块自助的可分辨力很弱
（t2m 的 CI 半宽 ≈ 19.5%）。实测 little_r 里有 **10 个不重复的域内 SYNOP 测点**，
且空间分布铺满盆地（101.97°E–106.13°E / 29.52°N–31.90°N），远好于 3 个机场站。

⚠️ 但 **NOMADS 只保留 ~3 天** ⇒ 本项目的归档里只有 20260922–0925 有用
（0915–0921 已永久缺失）。所以本脚本只能**补那 2 个个案**。

格式（**实测标定，不是照抄文档**）
--------------------------------
```
INFO : A12,1X,A19,1X,A40,1X,I6,3(F12.3,11X),6X,A40
       [0:12]平台  [13:32]时刻  [33:73]名称/站号  [74:80]层数
       [80:92]纬度  [103:115]经度  [126:138]海拔  [144:184]ID
SRFC : (F12.3,I4,F7.2, F12.3,I4,F7.3)     共 46 字符
       [0:12]SLP(Pa)  [23:35]PW
EACH : (3(F12.3,I4,F7.2),11X, 3(F12.3,I4,F7.2),11X, F12.3,I4,F7.2)   共 183 字符
       q1 PRES[0:12]  q2 SPEED[23:35]  q3 DIR[46:58]
       q4 HEIGHT[80:92]  q5 TEMP[103:115]  q6 DEWPT[126:138]  q7 HUMID[160:172]
```
★ 两次踩过的坑都在"间距"上：
  · INFO 行的 `3(F12.3,11X)` ⇒ **经度是 [103:115]，不是 [92:104]**（差在 11X）
  · EACH 行长 **183** 而不是 229 —— 因为末组只有**一个**量（`F12.3,I4,F7.2`），
    不是 `3(...)`。按 229 猜会把 HUMID 读成空格。

单位：TEMP/DEWPT = **K**、SPEED = **m/s**、DIR = **度（风的来向）**、SLP = **Pa**。
缺测一律是 `-888888.0`，QC=-88。

用法
    python parse_littler.py --littler <gdas.t06z.little_r> --cycle 20260924_06 \
        --out obs/synop.csv [--box 100,108,27,34]
"""
from __future__ import annotations

import argparse
import csv
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np

MISSING = -888888.0
UNIT = 1000.0     # 单位标记（-777777 / -888888 都算缺测）


def fnum(s: str) -> float:
    """按固定列取一个数；空串或哨兵值一律给 NaN。"""
    s = s.strip()
    if not s:
        return float("nan")
    try:
        v = float(s)
    except ValueError:
        return float("nan")
    # little_r 的缺测哨兵：绝对值大于 777777 的一律当缺测
    if abs(v) >= 777777.0:
        return float("nan")
    return v


def parse(path: str, box=None) -> list:
    w, e, s_, n_ = box if box else (-180.0, 180.0, -90.0, 90.0)
    recs = []
    cur = None
    n_bad = 0
    with open(path, "rb") as fh:
        for raw in fh:
            ln = raw.decode("utf-8", "replace").rstrip("\r\n")
            if ln.startswith("FM-"):
                if cur:
                    recs.append(cur)
                try:
                    plat = ln[0:12].strip()
                    valid = ln[13:32].strip()               # 2026-09-24_06:00:00
                    name = ln[33:73].strip()                # "ADPSFC 56196"
                    nlev = int(ln[74:80])
                    lat = fnum(ln[80:92])
                    lon = fnum(ln[103:115])
                    elev = fnum(ln[126:138])
                except Exception:                          # noqa: BLE001
                    cur = None
                    n_bad += 1
                    continue
                sid = name.split()[-1] if name.split() else "?"
                cur = {"plat": plat, "valid": valid.replace("_", " ")[:16],
                       "sid": sid, "nlev": nlev, "lat": lat, "lon": lon,
                       "elev": elev, "levels": [], "slp": float("nan")}
                if cur["nlev"] == 0:                            # SRFC 行紧跟其后
                    pass
                continue
            if cur is None or not ln.strip():
                continue
            # 46 字符 = SRFC 行；183 字符 = EACH 行
            if len(ln) <= 50:
                cur["slp"] = fnum(ln[0:12])
            elif ln[0] == " " or ln[0] == "-":
                cur["levels"].append({
                    "pres": fnum(ln[0:12]), "spd": fnum(ln[23:35]),
                    "dir": fnum(ln[46:58]), "hgt": fnum(ln[80:92]),
                    "temp": fnum(ln[103:115]), "dewp": fnum(ln[126:138]),
                })
    if cur:
        recs.append(cur)

    out = []
    for r in recs:
        if not (np.isfinite(r["lat"]) and np.isfinite(r["lon"])):
            continue
        if not (w <= r["lon"] <= e and s_ <= r["lat"] <= n_):
            continue
        # 取最低层（气压最大的一层）作为"地面"
        lv = [x for x in r["levels"] if np.isfinite(x["pres"])]
        if not lv:
            continue
        lo = max(lv, key=lambda x: x["pres"])
        spd, drct = lo["spd"], lo["dir"]
        if np.isfinite(spd) and np.isfinite(drct):
            th = np.deg2rad(drct)
            u10, v10 = -spd * np.sin(th), -spd * np.cos(th)
        else:
            u10 = v10 = float("nan")
        out.append({"sid": "S" + r["sid"], "valid": r["valid"],
                    "lat": r["lat"], "lon": r["lon"],
                    "t2m": lo["temp"], "u10": u10, "v10": v10,
                    "pmsl": r["slp"], "plat": r["plat"], "nlev": r["nlev"],
                    "hgt": lo["hgt"]})
    return out, len(recs), n_bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--littler", required=True)
    ap.add_argument("--box", default="100,108,27,34", help="W,E,S,N")
    ap.add_argument("--out", required=True)
    ap.add_argument("--append", action="store_true", help="追加到已存在的 out")
    a = ap.parse_args()
    box = tuple(float(x) for x in a.box.split(","))

    recs, n_all, n_bad = parse(a.littler, box)
    print("%s" % os.path.basename(a.littler))
    print("  报文总数 %d（解析失败 %d）；域内 %d 条" % (n_all, n_bad, len(recs)))
    if not recs:
        return 1
    sids = sorted({r["sid"] for r in recs})
    print("  测点 %d 个: %s" % (len(sids), sids))
    for v in ("t2m", "u10", "v10", "pmsl"):
        ok = sum(1 for r in recs if np.isfinite(r[v]))
        print("    %-6s 有效 %3d/%3d" % (v, ok, len(recs)))
    tt = [r["t2m"] for r in recs if np.isfinite(r["t2m"])]
    if tt:
        print("    t2m 范围 %.2f~%.2f K" % (min(tt), max(tt)))
    uu = [r["u10"] for r in recs if np.isfinite(r["u10"])]
    if uu:
        print("    |u10|max %.2f m/s" % max(abs(x) for x in uu))

    mode = "a" if (a.append and os.path.exists(a.out)) else "w"
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    keys = ["sid", "valid", "lat", "lon", "t2m", "u10", "v10", "pmsl",
            "plat", "nlev", "hgt"]
    with open(a.out, mode, newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=keys)
        if mode == "w":
            wr.writeheader()
        for r in recs:
            wr.writerow({k: r.get(k, "") for k in keys})
    print("  → %s（%s）" % (a.out, "追加" if mode == "a" else "新建"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
