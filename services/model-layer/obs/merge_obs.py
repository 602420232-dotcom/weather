#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 METAR 与 little_r SYNOP 合并成**统一的观测表**（并提供距离去重）

★ 为什么必须去重
----------------
`verify_metar.py` 用的是**站点分块自助** —— 它的可分辨力取决于**独立块数**。
而 `SZUUU`（SYNOP，30.58°N/103.95°E）与 `ZUUU`（METAR，30.667°N/104.017°E）
**是同一个机场**（成都双流），相距约 11 km。
把同一地点的两套报文当两个块 ⇒ **虚增独立块数 ⇒ 假性提高显著性**。
这正是 `docs/45 §三` 里那条自证要求的对象
（"测点的空间分布要覆盖盆地的不同位置，不能全挤在一起"）。

做法
----
1. 统一到同一套列（sid/valid/lat/lon/t2m/u10/v10/pmsl/source）
2. 按 `--dedup-deg`（默认 0.2°，约 22 km）做贪心去重：
   **METAR 优先保留**（时间分辨率更高、逐小时），其附近的 SYNOP 丢弃并**打印清单**
3. 输出合并表 + 一份统计（每站条数、每源条数）

用法
    python merge_obs.py --metar <metar.csv> --synop <synop1.csv> <synop2.csv> ... \
        --out obs/obs_all.csv [--dedup-deg 0.2]
"""
from __future__ import annotations

import argparse
import collections
import csv
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np

KEYS = ["sid", "valid", "lat", "lon", "t2m", "u10", "v10", "pmsl", "elev", "source"]


def station_elev() -> dict:
    """从 Iowa State 的 CN__ASOS 站点表取**海拔**（不要硬编码）。

    ★ 为什么必须要海拔：SYNOP 里有 3300 m 的高山站，而 WRF 是 3 km 格点。
      直接拿 2m 温度相比，差的是**地形**不是预报技巧
      （实测：不订正时 t2m RMSE 从 1.06 K 暴涨到 **4.08 K**）。
      有了两侧海拔才能做递减率订正（见 `verify_metar.py`）。
    """
    import requests
    try:
        r = requests.get("https://mesonet.agron.iastate.edu/geojson/network/CN__ASOS.geojson",
                         timeout=40, headers={"User-Agent": "Mozilla/5.0 (compatible; research)"})
        r.raise_for_status()
        out = {}
        for f in r.json().get("features", []):
            p = f.get("properties", {})
            if p.get("sid"):
                out[p["sid"]] = p.get("elevation")
        return out
    except Exception as e:                                         # noqa: BLE001
        print("  ⚠️ 取站点海拔失败（%s）⇒ METAR 的 elev 留空" % str(e)[:60])
        return {}


def num(v):
    try:
        f = float(v)
        return f if np.isfinite(f) else float("nan")
    except (TypeError, ValueError):
        return float("nan")


def read(path, source, elev_map=None):
    out = []
    with open(path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            # SYNOP 的 little_r 里自带 hgt（观测的**地面**高度）；METAR 用站点表
            el = num(r.get("hgt"))
            if not np.isfinite(el) and elev_map:
                el = num(elev_map.get(r.get("sid", "")))
            out.append({"sid": r.get("sid", "?"), "valid": (r.get("valid") or "").strip(),
                        "lat": num(r.get("lat")), "lon": num(r.get("lon")),
                        "t2m": num(r.get("t2m")), "u10": num(r.get("u10")),
                        "v10": num(r.get("v10")), "pmsl": num(r.get("pmsl")),
                        "elev": el, "source": source})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metar", default="")
    ap.add_argument("--synop", nargs="*", default=[])
    ap.add_argument("--out", required=True)
    ap.add_argument("--dedup-deg", type=float, default=0.2)
    a = ap.parse_args()

    recs = []
    em = station_elev()
    print("站点表海拔：取到 %d 个站" % len(em))
    if a.metar and os.path.exists(a.metar):
        recs += read(a.metar, "METAR", em)
    for p in a.synop:
        if os.path.exists(p):
            recs += read(p, "SYNOP", em)
    print("原始：%d 条（METAR %d / SYNOP %d）"
          % (len(recs), sum(1 for r in recs if r["source"] == "METAR"),
             sum(1 for r in recs if r["source"] == "SYNOP")))

    # ── 位置去重：METAR 优先 ────────────────────────────────────────────
    #   先收集每套观测系统的站点位置
    def sites(src):
        s = {}
        for r in recs:
            if r["source"] != src or not (np.isfinite(r["lat"]) and np.isfinite(r["lon"])):
                continue
            s[r["sid"]] = (r["lat"], r["lon"])
        return s
    sm, ss = sites("METAR"), sites("SYNOP")
    drop = set()
    detail = []
    for sid, (la, lo) in sorted(ss.items()):
        for sid2, (la2, lo2) in sm.items():
            # 经度按纬度收紧（1° 经度 ≈ cos(lat) 度纬度的距离）
            d = np.hypot(la - la2, (lo - lo2) * np.cos(np.deg2rad(la)))
            if d <= a.dedup_deg:
                drop.add(sid)
                detail.append("  %s (%.3f,%.3f) ≈ %s (%.3f,%.3f)  距离 %.3f°"
                              % (sid, la, lo, sid2, la2, lo2, d))
                break
    if drop:
        print("★ 去重：%d 个 SYNOP 站与 METAR 站重合，已丢弃（METAR 优先）" % len(drop))
        for d in detail:
            print(d)
    kept = [r for r in recs if r["sid"] not in drop]

    # ── 同站同时刻：**逐字段合并**，不是"保留第一条" ────────────────────
    #    ★★ little_r 里同站同刻会出现**两条互补**的记录：
    #       一条带温度（u10=NaN）、一条带风（t2m=NaN）。
    #       第一版按"同站同时刻保留第一条"去重 ⇒ **把风全丢了**
    #       （结果 SYNOP 的 t2m 只剩 6 条、u10 却有 279 条，一眼就不对）。
    #       ⇒ 正确做法是**逐字段取首个非缺测**。
    def isnan(v):
        return not np.isfinite(v)

    merged = {}
    order = []
    for r in kept:
        k = (r["sid"], r["valid"])
        if k not in merged:
            merged[k] = dict(r)
            order.append(k)
            continue
        tgt = merged[k]
        for f in ("t2m", "u10", "v10", "pmsl", "lat", "lon", "elev"):
            if isnan(tgt[f]) and not isnan(r[f]):
                tgt[f] = r[f]
    uniq = [merged[k] for k in order]
    print("  同站同时刻合并后：%d 条（原始去重前 %d 条）" % (len(uniq), len(kept)))

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=KEYS)
        wr.writeheader()
        wr.writerows(uniq)

    # ── 统计 ────────────────────────────────────────────────────────────
    print("\n✅ %s（%d 条）" % (a.out, len(uniq)))
    print("  按源：%s" % dict(collections.Counter(r["source"] for r in uniq)))
    for v in ("t2m", "u10", "v10"):
        ok = sum(1 for r in uniq if np.isfinite(r[v]))
        print("  %-5s 有效 %4d/%4d" % (v, ok, len(uniq)))
    per = collections.Counter(r["sid"] for r in uniq)
    print("  ★ 独立站点数：%d" % len(per))
    print("     %s" % dict(sorted(per.items())))
    days = collections.Counter(r["valid"][:10] for r in uniq)
    print("  按日期：%s" % dict(sorted(days.items())))
    # ★ 海拔必须报出来：它决定了要不要做递减率订正
    els = [r["elev"] for r in uniq if np.isfinite(r["elev"])]
    print("  站点海拔：%d/%d 条有值，范围 %.0f~%.0f m"
          % (len(els), len(uniq), min(els) if els else float("nan"),
             max(els) if els else float("nan")))
    hi = sorted({(r["sid"], round(r["elev"])) for r in uniq
                 if np.isfinite(r["elev"]) and r["elev"] > 1500}, key=lambda x: -x[1])
    if hi:
        print("  ⚠️ 海拔 >1500 m 的站 %d 个（与 3 km 格点直接比温度会失真）: %s"
              % (len(hi), hi[:10]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
