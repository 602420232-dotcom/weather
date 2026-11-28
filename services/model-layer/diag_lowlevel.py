#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0-B：风乌低层风偏弱的**来源分解**（并先做 B3 口径检查）

`docs/61 §五` 的原始结论
------------------------
外圈 10 格点为边界带、逐案配对比值（风乌 / GFS）：

| 层 | 边界带比值 |
|---|---|
| 1000 | 0.8404 |
| 925  | 0.8053 |
| 850  | 0.8711 |
| 700  | 1.0150 |

★ **但那个口径可能有问题（B3）**
本域地形 248–5773 m，**24% 的格点 >3000 m**。
1000 hPa 与 925 hPa 在大部分格点上**低于地面**，两边都经我的
「钳到 1000 hPa」处理（`build_met_em.py`）⇒ 那一栏衡量的是
「WRF 实际看到的」值，**不是自由大气的值**。
若按「只统计层气压高于地面气压」的格点重算，结论可能变。

三路证据（层层收窄，把管线效应消掉）
------------------------------------
    A. **B3 口径**：同一批量，分别在「全部格点」与「只统计高于地面的格点」下重算
    B. **B1 风乌自身偏差**：风乌 vs **ERA5 分析**，两者走**完全相同的网格与插值路径**
       （`fengwu_wrfdomain.nc` 与 `era5_wrfdomain.nc` 都是同一脚本产出的同构文件）
       ⇒ **管线效应被完全抵消**，剩下的只能是风乌模型自身的偏差
    C. **B2 插值**：若风乌≈ERA5 但两者都与 met_em 里的 GFS 差很多
       ⇒ 差异来自 GFS/ERA5 两个**分析源本身**，不是插值
       （插值若有问题，会同时作用于 ERA5 与风乌 ⇒ 抵消）

用法
    python diag_lowlevel.py --cases-root <fengwu cases> --metem-root <metem_all> \
        --era5 <era5_wrfdomain.nc 所在目录或单文件> --cases 20260915,...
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

LEVELS = [1000, 925, 850, 700, 600, 500]


def destagger(uu, vv):
    """UU 在 we_stag、VV 在 sn_stag ⇒ 各自去交错到质量网格。"""
    um = 0.5 * (uu[:, :-1] + uu[:, 1:])
    vm = 0.5 * (vv[:-1, :] + vv[1:, :])
    return um, vm


def bdy_mask(ny, nx, depth):
    m = np.zeros((ny, nx), dtype=bool)
    m[:depth, :] = m[-depth:, :] = True
    m[:, :depth] = m[:, -depth:] = True
    return m


def p_std(h_m):
    """标准大气在高度 h 处的气压（Pa）—— 用来判「该层是否高于地面」。"""
    return 1013.25 * np.power(np.clip(1.0 - 2.25577e-5 * h_m, 1e-6, None), 5.25588) * 100.0


def read_fw_nc(path, want_hour):
    """读 fengwu/era5 同构文件，取指定 lead（按 leads_hours 属性）。"""
    with nc.Dataset(path) as d:
        leads = [int(x) for x in np.atleast_1d(d.getncattr("leads_hours"))]
        if want_hour not in leads:
            return None
        li = leads.index(want_hour)
        out = {}
        for L in LEVELS:
            u = np.asarray(d.variables["u%d" % L][li], dtype=np.float64)
            v = np.asarray(d.variables["v%d" % L][li], dtype=np.float64)
            out[L] = destagger(u, v)
        out["hgt"] = np.asarray(d.variables["hgt_m"][:], dtype=np.float64)
    return out


def read_gfs_metem(path):
    """读原始 GFS 的 met_em，取与 LEVELS 最接近的层。"""
    with nc.Dataset(path) as d:
        pres = np.asarray(d.variables["PRES"][0], dtype=np.float64)
        pm = pres.mean(axis=(1, 2))
        out = {}
        for L in LEVELS:
            k = int(np.argmin(np.abs(pm - L * 100.0)))
            uu = np.asarray(d.variables["UU"][0, k], dtype=np.float64)
            vv = np.asarray(d.variables["VV"][0, k], dtype=np.float64)
            out[L] = destagger(uu, vv)
            # ★ 温度与位势也在同一层取出来 —— 改的是**气压梯度力**，
            #   只看风会把"为什么风变了"漏掉
            out["T%d" % L] = np.asarray(d.variables["TT"][0, k], dtype=np.float64)
            out["Z%d" % L] = np.asarray(d.variables["GHT"][0, k], dtype=np.float64)
            out["k%d" % L] = k
            out["p%d" % L] = float(pm[k]) / 100.0
        out["hgt"] = np.asarray(d.variables["HGT_M"][0], dtype=np.float64)
    return out


def read_fw_nc_scalars(path, want_hour, varname):
    """从 fengwu/era5 同构文件里取某个标量场（t / z）在各层的值。"""
    with nc.Dataset(path) as d:
        leads = [int(x) for x in np.atleast_1d(d.getncattr("leads_hours"))]
        if want_hour not in leads:
            return None
        li = leads.index(want_hour)
        return {L: np.asarray(d.variables["%s%d" % (varname, L)][li], dtype=np.float64)
                for L in LEVELS if ("%s%d" % (varname, L)) in d.variables}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases-root", required=True, help="<D>/fengwu_wrfdomain.nc 的父目录")
    ap.add_argument("--metem-root", required=True)
    ap.add_argument("--era5-root", default="",
                    help="**逐案**的 ERA5 目录：`<root>/<D>/era5_wrfdomain.nc`。"
                         "★ 必须是逐案的 —— 用单个文件套所有案会把日期搞错（静默出错）")
    ap.add_argument("--cases", required=True)
    ap.add_argument("--depth", type=int, default=10)
    ap.add_argument("--want-hour", type=int, default=6, help="取哪个 lead（06Z 是侧边界用的那个）")
    a = ap.parse_args()

    cases = [x.strip() for x in a.cases.split(",") if x.strip()]
    acc = {}
    for D in cases:
        dash = "%s-%s-%s" % (D[:4], D[4:6], D[6:8])
        fwp = os.path.join(a.cases_root, D, "fengwu_wrfdomain.nc")
        gfp = os.path.join(a.metem_root, D + "_00", "met_em.d01.%s_06_00_00.nc" % dash)
        if not (os.path.exists(fwp) and os.path.exists(gfp)):
            print("  跳过 %s（缺文件）" % D)
            continue
        F = read_fw_nc(fwp, a.want_hour)
        if F is None:
            print("  跳过 %s（风乌文件里没有 lead=%d）" % (D, a.want_hour))
            continue
        E = None
        if a.era5_root:
            ep = os.path.join(a.era5_root, D, "era5_wrfdomain.nc")
            if os.path.exists(ep):
                E = read_fw_nc(ep, a.want_hour)
        G = read_gfs_metem(gfp)

        ny, nx = F["hgt"].shape
        mk = bdy_mask(ny, nx, a.depth)
        for L in LEVELS:
            pstd = p_std(F["hgt"])
            above = pstd > (L * 100.0)          # 该层气压 **低于** 地面气压 ⇒ 在地面之上
            for tag, m in (("bdy", mk), ("inner", ~mk),
                           ("bdy_above", mk & above), ("inner_above", (~mk) & above),
                           ("all_above", above)):
                if m.sum() < 5:
                    continue
                key = (tag, L)
                acc.setdefault(key, ([], [], []))
                sg = np.hypot(*G[L])
                se = np.hypot(*E[L]) if E is not None else None
                sf = np.hypot(*F[L])
                acc[key][0].append(float(np.median(sg[m])))
                acc[key][1].append(float(np.median(se[m])) if se is not None else np.nan)
                acc[key][2].append(float(np.median(sf[m])))

            # ── ★ 温度与位势：只看风会漏掉"为什么风变了" ──────────────────
            FT = read_fw_nc_scalars(fwp, a.want_hour, "t")
            FZ = read_fw_nc_scalars(fwp, a.want_hour, "z")
            for tag, m in (("bdy_above", mk & above), ("inner_above", (~mk) & above)):
                if m.sum() < 5:
                    continue
                if FT is not None and ("T%d" % L) in G:
                    kk = ("T", tag, L)
                    acc.setdefault(kk, ([], [], []))
                    acc[kk][0].append(float(np.median(G["T%d" % L][m])))
                    acc[kk][2].append(float(np.median(FT[L][m])))
                if FZ is not None and ("Z%d" % L) in G:
                    # ★ met_em 的 `GHT` **本来就是米**；风乌的 `z` 是 m²/s² 才要除 g。
                    #   第一版对两者都除了 g ⇒ 比值恒为 **9.85**（正好是 g）——
                    #   这个"常数比值"就是错误自己的签名。
                    kk = ("Z", tag, L)
                    acc.setdefault(kk, ([], [], []))
                    acc[kk][0].append(float(np.median(G["Z%d" % L][m])))
                    acc[kk][2].append(float(np.median(FZ[L][m] / 9.80665)))

    print("\n" + "=" * 104)
    print("★ 结论表：逐案配对比值（中位数的比 —— 逐案先算比再取中位，避免样本错配）")
    print("=" * 104)
    print("%-10s %-6s %10s %10s %10s %10s %11s" %
          ("区域", "层(hPa)", "GFS", "ERA5", "风乌", "风乌/ERA5", "风乌/GFS"))
    for tag, tname in (("bdy", "边界带"), ("bdy_above", "边界带·仅地上"),
                       ("inner", "内部"), ("inner_above", "内部·仅地上"),
                       ("all_above", "全域·仅地上")):
        for L in LEVELS:
            key = (tag, L)
            if key not in acc:
                continue
            g, e, f = (np.array(x) for x in acc[key])
            # ★ 逐案先算比、再取中位（避免"中位数的比"这种样本错配）
            #    ERA5 列缺失时给 NaN，不参与
            ok = np.isfinite(e) & (e > 1e-9)
            r_fe = float(np.median(f[ok] / e[ok])) if ok.any() else float("nan")
            r_fg = float(np.median(f / np.maximum(g, 1e-9)))
            print("%-10s %-6d %10.3f %10.3f %10.3f %11s %11.4f"
                  % (tname, L, np.nanmean(g), np.nanmean(e), np.nanmean(f),
                     ("%.4f" % r_fe) if np.isfinite(r_fe) else "—", r_fg))
        print("-" * 104)

    print("\n" + "=" * 104)
    print("★★ 温度 / 位势（仅地上）—— 风变了，是不是气压梯度力变了？")
    print("=" * 104)
    print("%-14s %-6s %10s %10s %10s %11s" %
          ("区域", "层(hPa)", "GFS", "风乌", "差(风乌−GFS)", "比值"))
    for kind, kname, unit in (("T", "温度 K", "K"), ("Z", "位势高度 m", "m")):
        for tag, tname in (("bdy_above", "边界带·仅地上"), ("inner_above", "内部·仅地上")):
            for L in LEVELS:
                kk = (kind, tag, L)
                if kk not in acc:
                    continue
                g, _, f = (np.array(x) for x in acc[kk])
                print("%-14s %-6d %10.2f %10.2f %+11.2f %11.4f   %s"
                      % (tname, L, np.nanmean(g), np.nanmean(f),
                         np.nanmean(f) - np.nanmean(g),
                         float(np.nanmedian(f / np.maximum(g, 1e-9))), kname))
            print("-" * 104)

    print("\n★ 判读：")
    print("  · **B3**：若「仅地上」的比值与「全部格点」差很多 ⇒ 原结论受口径污染，要改")
    print("  · **B1**：风乌/ERA5 < 1 ⇒ 风乌相对**自己的初始场**就偏弱 ⇒ 模型偏差，订正有依据")
    print("  · **B2**：若 风乌/ERA5 ≈ 1 而风乌/GFS 仍 < 1 ⇒ 差异来自 GFS/ERA5 **分析源本身**，")
    print("         与风乌无关、也不是插值问题（插值会同时作用于两者 ⇒ 抵消）")
    print("  · **温度/位势**：若两组的 T/Z 差随高度系统变化 ⇒ 改的是**气压梯度力**，")
    print("         那么 10m 风速变差的机制应从这里找，而不是从低层风速本身")
    return 0


if __name__ == "__main__":
    sys.exit(main())
