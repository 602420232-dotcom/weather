#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓 METAR 地面观测（Iowa State 长期归档）→ 统一观测表

★ 为什么不用 NOMADS 的 PREPBUFR（本项目原先的路子）
-------------------------------------------------
NOMADS 的 prepbufr **只保留约 3 天**。本项目的 cron 是 2026-09-22 才挂上的，
所以 **0915–0921 的观测已经永久缺失**（实测：对 20260915 请求返回的是
一个标题为 "Request for Old Data" 的页面）。
而 8~9 个个案里有 7 个落在缺失区间 ⇒ 用 PREPBUFR 就只剩 2 个个案可验。

Iowa State 的 ASOS/METAR 归档是**长期**的（实测 2026-09 的数据 HTTP 200），
⇒ 一次解决"3 天过期"这个根本问题，且**不需要凭据**。

口径（必须写清，否则数会错）
---------------------------
    tmpf  华氏 → K：      T = (tmpf − 32)·5/9 + 273.15
    sknt  节   → m/s：     V = sknt · 0.514444
    drct  风的**来向**（气象习惯）⇒ u = −V·sin(θ)、v = −V·cos(θ)
    mslp  百帕 → Pa：      P = mslp · 100
    ⚠️ `drct` 为 0 且 `sknt` 为 0 时表示静风；`drct` 缺失时不能当 0（否则会造出北风）

用法
    python fetch_metar.py --start 2026-09-14 --end 2026-09-25 --out obs/metar.csv
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sys
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np
import requests

API = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
NET = "https://mesonet.agron.iastate.edu/geojson/network/%s.geojson"
HDR = {"User-Agent": "Mozilla/5.0 (compatible; wrf-research)"}
KT2MS = 0.514444


def stations_in_box(w: float, e: float, s: float, n: float) -> list:
    """从 CN__ASOS 站点表里筛出落在框内的站。"""
    r = requests.get(NET % "CN__ASOS", timeout=40, headers=HDR)
    r.raise_for_status()
    out = []
    for f in r.json().get("features", []):
        c = f.get("geometry", {}).get("coordinates")
        if not c:
            continue
        lon, lat = float(c[0]), float(c[1])
        p = f.get("properties", {})
        if w <= lon <= e and s <= lat <= n:
            out.append({"sid": p.get("sid"), "lat": lat, "lon": lon,
                        "elev": p.get("elevation"), "online": p.get("online")})
    return sorted(out, key=lambda x: x["sid"])


def fetch(sids: list, d0: str, d1: str) -> str:
    """按站逐月抓（API 一次只吃一个时间窗，多站用重复参数）。

    ★ 日期一律先去掉分隔符 —— 第一版直接 `d0[4:6]`，传 `2026-09-14` 时
      切出 `9-14` ⇒ `int()` 抛 ValueError。
    """
    d0 = "".join(ch for ch in d0 if ch.isdigit())
    d1 = "".join(ch for ch in d1 if ch.isdigit())
    if len(d0) != 8 or len(d1) != 8:
        raise SystemExit("日期必须是 YYYYMMDD 或 YYYY-MM-DD，实得 %r / %r" % (d0, d1))
    y0, m0, dd0 = int(d0[:4]), int(d0[4:6]), int(d0[6:])
    y1, m1, dd1 = int(d1[:4]), int(d1[4:6]), int(d1[6:])
    params = [("data", "all"), ("tz", "UTC"), ("format", "onlycomma"),
              ("latlon", "yes"), ("missing", "empty"), ("trace", "empty"),
              ("year1", y0), ("month1", m0), ("day1", dd0),
              ("year2", y1), ("month2", m1), ("day2", dd1)]
    for s in sids:
        params.append(("station", s))
    for att in range(4):
        try:
            r = requests.get(API, params=params, timeout=120, headers=HDR)
            r.raise_for_status()
            if "station,valid" not in r.text[:200]:
                raise RuntimeError("返回不像 CSV：%s" % r.text[:120])
            return r.text
        except Exception as e:                                     # noqa: BLE001
            if att == 3:
                raise
            print("      重试 %d：%s" % (att + 1, str(e)[:70]), flush=True)
            time.sleep(5 * (att + 1))
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2026-09-14")
    ap.add_argument("--end", default="2026-09-25")
    ap.add_argument("--box", default="100.5,107.5,27.8,33.4", help="W,E,S,N")
    ap.add_argument("--stations", default="", help="逗号分隔；留空=按框自动发现")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    w, e, s, n = [float(x) for x in a.box.split(",")]

    if a.stations:
        st = [{"sid": x.strip(), "lat": float("nan"), "lon": float("nan")}
              for x in a.stations.split(",") if x.strip()]
    else:
        st = stations_in_box(w, e, s, n)
    print("站点 %d 个：%s" % (len(st), [x["sid"] for x in st]))
    coord = {x["sid"]: (x["lat"], x["lon"]) for x in st}

    txt = fetch([x["sid"] for x in st], a.start, a.end)
    rows = list(csv.DictReader(io.StringIO(txt)))
    print("原始行数：%d" % len(rows))

    def f(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return float("nan")

    recs, drop = [], {"缺时刻": 0, "缺温": 0, "缺风": 0}
    for r in rows:
        ts = (r.get("valid") or "").strip()
        if not ts:
            drop["缺时刻"] += 1
            continue
        sid = (r.get("station") or "").strip()
        lat, lon = f(r.get("lat")), f(r.get("lon"))
        if not np.isfinite(lat) and sid in coord:
            lat, lon = coord[sid]
        t2m = (f(r.get("tmpf")) - 32.0) * 5.0 / 9.0 + 273.15
        spd, drct = f(r.get("sknt")), f(r.get("drct"))
        # ⚠️ drct 缺失 ≠ 0。drct=0 且 sknt=0 才是真静风。
        if not np.isfinite(spd):
            u10 = v10 = float("nan")
        elif not np.isfinite(drct):
            u10 = v10 = float("nan")
        else:
            V = spd * KT2MS
            th = np.deg2rad(drct)
            u10, v10 = -V * np.sin(th), -V * np.cos(th)
        pmsl = f(r.get("mslp")) * 100.0
        if not np.isfinite(t2m):
            drop["缺温"] += 1
        if not (np.isfinite(u10) and np.isfinite(v10)):
            drop["缺风"] += 1
        recs.append({"sid": sid, "valid": ts, "lat": lat, "lon": lon,
                     "t2m": t2m, "u10": u10, "v10": v10, "pmsl": pmsl,
                     "sknt": spd, "drct": drct, "tmpf": f(r.get("tmpf"))})

    if not recs:
        print("❌ 一条都没解析出来")
        return 1

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(recs[0].keys()))
        wr.writeheader()
        wr.writerows(recs)

    print("\n✅ %s（%d 条）" % (a.out, len(recs)))
    print("   丢弃：%s" % drop)
    arr = np.array([[r["t2m"], r["u10"], r["v10"], r["pmsl"]] for r in recs])
    names = ["t2m(K)", "u10", "v10", "pmsl(hPa/100)"]
    for i, nm in enumerate(names):
        col = arr[:, i]
        col = col[1:] if nm.startswith("pmsl") else col
        fin = np.isfinite(col)
        print("   %-12s 有效 %5d/%5d  范围 %9.2f ~ %9.2f"
              % (nm, int(fin.sum()), col.size,
                 np.nanmin(col) if fin.any() else float("nan"),
                 np.nanmax(col) if fin.any() else float("nan")))
    # 逐站计数（判断是不是只有 1~2 个站在供数）
    print("   逐站有效条数（t2m）：")
    for sid in sorted({r["sid"] for r in recs}):
        sub = [r for r in recs if r["sid"] == sid]
        ok = sum(1 for r in sub if np.isfinite(r["t2m"]))
        print("      %-6s %4d/%4d   t2m %.1f~%.1f K"
              % (sid, ok, len(sub),
                 min([r["t2m"] for r in sub if np.isfinite(r["t2m"])], default=float("nan")),
                 max([r["t2m"] for r in sub if np.isfinite(r["t2m"])], default=float("nan"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
