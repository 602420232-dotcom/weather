#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0-1 机制验证：风乌与 GFS 在**边界带**的低层风速，谁更弱？

推理链
------
`diag_wind.py` 的结论是「变差几乎全部来自**沿风分量**，即风速被压得更低」，
且「Δ 随预报时效单调增长」⇒ 是**侧边界**把某个东西带进来的。

但 met_em **没有 U10/V10**（WRF 的 10m 风是「最低模式层 + 近地层方案」的**诊断量**）。
所以要验的是**上游**：两份 met_em 在**边界带**的三维风速是否本来就不同。

判据（含量级，不是"看起来不同"）
--------------------------------
1. **边界带**（外圈 N 格点）与**内部**（内圈）分别统计，用来区分
   "差异来自边界数据"还是"差异来自插值"
2. 分层看 **1000/925/850/700 hPa** 的模式风速中位数与均值
3. ★ 关键：算 **风速比** `V_fengwu / V_gfs`
   · 若显著 < 1 ⇒ **风乌的边界风本来就偏弱** ⇒ 机制成立
   · 若 ≈ 1 或 > 1 ⇒ 机制不成立，要回到 WRF 内部过程（近地层/边界层方案）

用法
    python diag_bdy_wind.py --cases-root <metem_all> --sb-root <cases> --cases 20260915,...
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


def bdy_mask(ny, nx, depth):
    """边界带掩膜：外圈 depth 个格点为 True。"""
    m = np.zeros((ny, nx), dtype=bool)
    m[:depth, :] = True
    m[-depth:, :] = True
    m[:, :depth] = True
    m[:, -depth:] = True
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases-root", required=True, help="含原始 GFS 的 06Z met_em")
    ap.add_argument("--sb-root", required=True, help="含 met_em_sb_06.nc")
    ap.add_argument("--cases", required=True)
    ap.add_argument("--depth", type=int, default=10, help="边界带厚度（格点数）")
    ap.add_argument("--levels", default="1000,925,850,700")
    a = ap.parse_args()

    cases = [x.strip() for x in a.cases.split(",") if x.strip()]
    lv = [int(x) for x in a.levels.split(",")]

    acc = {}          # (区域, 层) -> [gfs 列表, fw 列表]
    print("%-12s %-22s %8s %8s %8s %8s" %
          ("个案", "层(hPa)", "GFS中位", "风乌中位", "GFS均值", "风乌均值"))
    print("-" * 78)
    for D in cases:
        dash = "%s-%s-%s" % (D[:4], D[4:6], D[6:8])
        g = os.path.join(a.cases_root, D + "_00", "met_em.d01.%s_06_00_00.nc" % dash)
        f = os.path.join(a.sb_root, D, "met_em_sb_06.nc")
        if not (os.path.exists(g) and os.path.exists(f)):
            print("%-12s 缺文件" % D)
            continue
        with nc.Dataset(g) as dg, nc.Dataset(f) as df:
            pres = np.asarray(dg.variables["PRES"][0], dtype=np.float64)
            ny, nx = pres.shape[1], pres.shape[2]
            mk = bdy_mask(ny, nx, a.depth)
            for L in lv:
                # 找最接近该气压的层（PRES 随格点变，用域平均定位）
                k = int(np.argmin(np.abs(pres.mean(axis=(1, 2)) - L * 100.0)))
                ug = np.asarray(dg.variables["UU"][0, k], dtype=np.float64)
                vg = np.asarray(dg.variables["VV"][0, k], dtype=np.float64)
                uf = np.asarray(df.variables["UU"][0, k], dtype=np.float64)
                vf = np.asarray(df.variables["VV"][0, k], dtype=np.float64)
                # UU 在 we_stag(150)、VV 在 sn_stag(130) ⇒ 各自去交错到质量网格
                um_g = 0.5 * (ug[:, :-1] + ug[:, 1:])
                vm_g = 0.5 * (vg[:-1, :] + vg[1:, :])
                um_f = 0.5 * (uf[:, :-1] + uf[:, 1:])
                vm_f = 0.5 * (vf[:-1, :] + vf[1:, :])
                sg = np.hypot(um_g, vm_g)
                sf = np.hypot(um_f, vm_f)
                for tag, m in (("bdy", mk), ("inner", ~mk)):
                    acc.setdefault((tag, L), ([], []))
                    acc[(tag, L)][0].append(float(np.median(sg[m])))
                    acc[(tag, L)][1].append(float(np.median(sf[m])))
                if L == lv[0]:
                    print("%-12s %-22s" % (D, "%d (k=%d)" % (L, k)), end="")
                else:
                    print("%-12s %-22s" % ("", "%d (k=%d)" % (L, k)), end="")
                print("%8.3f %8.3f %8.3f %8.3f"
                      % (np.median(sg[mk]), np.median(sf[mk]),
                         sg[mk].mean(), sf[mk].mean()))

    print("\n" + "=" * 78)
    print("★ 汇总：边界带 vs 内部，风速比 V_fengwu / V_gfs")
    print("=" * 78)
    print("%-8s %-8s %12s %12s %10s %10s" %
          ("区域", "层(hPa)", "GFS中位", "风乌中位", "比值", "判定"))
    for tag in ("bdy", "inner"):
        for L in lv:
            key = (tag, L)
            if key not in acc:
                continue
            g, f = np.array(acc[key][0]), np.array(acc[key][1])
            # 逐案配对比值（不是"中位数的比"，避免样本错配）
            ratio = float(np.median(f / np.maximum(g, 1e-9)))
            verdict = ("风乌偏弱" if ratio < 0.97 else
                       "风乌偏强" if ratio > 1.03 else "基本一致")
            print("%-8s %-8d %12.3f %12.3f %10.4f %10s"
                  % ("边界带" if tag == "bdy" else "内部", L,
                     g.mean(), f.mean(), ratio, verdict))
    print("\n★ 判读：")
    print("  · 边界带比值 < 1 且内部接近 1 ⇒ **机制成立**：风乌的边界风本来就偏弱，")
    print("    WRF 从中吸收 ⇒ 10m 风速被压低。**这是驱动数据的问题，不是 WRF 的。**")
    print("  · 边界带与内部都 ≈ 1 ⇒ 机制不成立 ⇒ 回到 WRF 近地层/边界层方案去查。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
