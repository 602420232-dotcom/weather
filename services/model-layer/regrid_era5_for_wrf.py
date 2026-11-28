#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 **ERA5 分析场**重网格到 WRF 域 —— 与风乌走**完全相同**的插值路径

为什么需要它（这一组对照决定了整个实验能不能解释）
--------------------------------------------------
第一轮实验的缺陷：风乌在 2026-09-20 00:00 的场是 **init 09-19 12:00 的 +12 小时预报**，
而对照组用的是 **GFS 00Z 分析场**。拿"12 小时预报"当初始条件去和"分析场"比，
**必然变差，而且这与风乌好不好无关** —— 结论不可解释。

⇒ 补一组 **ERA5 分析场**作对照。这样：
    · ERA5 分析 vs 风乌（+12h 预报）：**同一个数据族**，唯一差别是"分析 vs 预报"
      ⇒ 这才单独隔离出「用 AI 预报场作初边界」的代价
    · GFS 分析 vs ERA5 分析：说明"分析源不同"带来的差异

★ 三个 run 的陆面/土壤/地形全部相同（都来自 GFS 的 met_em）⇒ 仍是单变量。

用法
    python regrid_era5_for_wrf.py --met-em <met_em> --parts <parts 目录> \
        --date 2026-09-20 --hours 0,6 --out era5_wrfdomain.nc
"""
from __future__ import annotations

import argparse
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import netCDF4 as nc
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regrid as RG                                            # noqa: E402
from providers.fengwu import LEVELS, SURF, UPPER               # noqa: E402
from run_fengwu_for_wrf import read_grid, SLAT, SLON           # noqa: E402


def load69(parts: str, date: str, hour: int) -> np.ndarray:
    """按官方通道序组装 (69,721,1440)。"""
    def rd(name):
        p = os.path.join(parts, "%s_%02d_%s.npy" % (date, hour, name))
        if not os.path.exists(p):
            sys.exit("缺部件 %s" % p)
        return np.load(p)

    chans = [rd(v) for v in SURF]
    for name in UPPER:
        for L in LEVELS:
            p = os.path.join(parts, "%s_%02d_%s_L%04d.npy" % (date, hour, name, L))
            if not os.path.exists(p):
                sys.exit("缺部件 %s" % p)
            chans.append(np.load(p))
    arr = np.stack(chans, axis=0).astype(np.float32)
    assert arr.shape == (69, 721, 1440), arr.shape
    return arr


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--met-em", required=True)
    ap.add_argument("--parts", required=True)
    ap.add_argument("--date", default="2026-09-20")
    ap.add_argument("--hours", default="0,6")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    hours = [int(x) for x in a.hours.split(",")]
    g = read_grid(a.met_em)
    print("目标网格：M%s U%s V%s" % (g["m"][0].shape, g["u"][0].shape, g["v"][0].shape))

    frames = {}
    for h in hours:
        arr = load69(a.parts, a.date, h)
        print("  %02dZ: t2m %.2f~%.2f K | q50 %.4g~%.4g | NaN=%d"
              % (h, arr[2].min(), arr[2].max(), arr[4 + 13].min(), arr[4 + 13].max(),
                 int((~np.isfinite(arr)).sum())), flush=True)
        assert np.isfinite(arr).all(), "%02dZ 有 NaN/Inf" % h
        frames[h] = arr

    out = {}
    for h in hours:
        f = frames[h]
        rec = {}
        for v in ("t2m", "msl", "u10", "v10"):
            rec[v] = RG.regrid_to_curvilinear(f[SURF.index(v)], v, SLAT, SLON,
                                              g["m"][0], g["m"][1])
        for name in UPPER:
            tgt = {"z": "m", "q": "m", "t": "m", "u": "u", "v": "v"}[name]
            for L in LEVELS:
                ch = 4 + UPPER.index(name) * 13 + LEVELS.index(L)
                rec["%s%d" % (name, L)] = RG.regrid_to_curvilinear(
                    f[ch], name, SLAT, SLON, g[tgt][0], g[tgt][1])
        out[h] = rec
        print("     %02dZ 重网格完成（%d 个场）" % (h, len(rec)), flush=True)

    with nc.Dataset(a.out, "w", format="NETCDF4") as d:
        d.createDimension("lead", len(hours))
        d.createDimension("level", len(LEVELS))
        for dim, (ny, nx) in (("", g["m"][0].shape), ("_u", g["u"][0].shape),
                              ("_v", g["v"][0].shape)):
            d.createDimension("sn" + dim, ny)
            d.createDimension("we" + dim, nx)
        d.init_time = "%s (ERA5 分析场)" % a.date
        d.levels_hpa = np.array(LEVELS, dtype="f4")
        d.leads_hours = np.array(hours, dtype="i4")     # ★ 这里就是 UTC 小时，不是 lead
        for dim, arr, dd in (("m", g["m"], ("sn", "we")),
                             ("u", g["u"], ("sn_u", "we_u")),
                             ("v", g["v"], ("sn_v", "we_v"))):
            for k, nm in ((0, "lat"), (1, "lon")):
                vv = d.createVariable("%s%s" % (nm, dim), "f8", dd)
                vv[:] = arr[k]
        vv = d.createVariable("hgt_m", "f8", ("sn", "we"))
        vv[:] = g["hgt"]
        for i, h in enumerate(hours):
            for name, arr in out[h].items():
                sh = arr.shape
                if sh == g["m"][0].shape:
                    dd = ("sn", "we")
                elif sh == g["u"][0].shape:
                    dd = ("sn_u", "we_u")
                else:
                    dd = ("sn_v", "we_v")
                if name not in d.variables:
                    d.createVariable(name, "f4", ("lead",) + dd)
                d.variables[name][i] = arr
    print("\n✅ %s（%.1f MB）  leads_hours=%s"
          % (a.out, os.path.getsize(a.out) / 1e6, hours))
    return 0


if __name__ == "__main__":
    sys.exit(main())
