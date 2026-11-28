#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""对照实验评估：GFS 初边界 vs 风乌初边界

用同一批真值（ERA5/ARCO，0.25°）评两个 6 小时预报。
真值经**曲线网格插值**落到 WRF 域（`MAP_PROJ=1`，Lambert），
所以两侧在**同一个地理位置上**逐点比较。

★ 为什么不比 `PSFC`
    WRF 的 `PSFC` 与 ERA5 的 `surface_pressure` 都强烈依赖**各自的地形**。
    本域地形从 248 m 到 5773 m，两套地形不同 ⇒ 气压差主要来自地形差，
    而不是预报技巧。**拿它打分等于在量地形差异，不是在量预报。**
    ⇒ 明确排除，并在这里写明理由（而不是悄悄不报）。

用法
    python compare_runs.py --ctrl ctrl.npz --exp fengwu.npz --truth truth_20260920_06.npz
"""
from __future__ import annotations

import argparse
import json
import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regrid as RG                                            # noqa: E402

SLAT = np.linspace(90.0, -90.0, 721)
SLON = np.arange(1440) * 0.25
VARS = (("t2m", "K"), ("u10", "m/s"), ("v10", "m/s"), ("wind10", "m/s"))


def metrics(pred: np.ndarray, truth: np.ndarray) -> dict:
    m = np.isfinite(pred) & np.isfinite(truth)
    d = pred[m] - truth[m]
    return {"rmse": float(np.sqrt(np.mean(d * d))), "bias": float(np.mean(d)),
            "n": int(m.sum()), "n_missing": int(m.size - m.sum())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ctrl", default="", help="（兼容旧用法）单个对照 npz")
    ap.add_argument("--exp", default="", help="（兼容旧用法）单个实验 npz")
    ap.add_argument("--runs", default="",
                    help="多组： name=path,name=path,…（第一个作为基准算改善%%）")
    ap.add_argument("--truth", required=True, help="0.25° 全球真值 npz（键 t2m/u10/v10[/msl]）")
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    if a.runs:
        runs = []
        for part in a.runs.split(","):
            nm, _, pth = part.partition("=")
            runs.append((nm.strip(), pth.strip()))
    else:
        runs = [("GFS", a.ctrl), ("风乌", a.exp)]
    C = np.load(runs[0][1], allow_pickle=True)
    loaded = [(nm, np.load(p, allow_pickle=True)) for nm, p in runs]
    E = loaded[-1][1]

    T = np.load(a.truth, allow_pickle=True)
    print("真值键: %s" % sorted(T.files))
    tla, tlo = C["xlat"], C["xlong"]
    print("WRF 域: %s  纬度 %.3f~%.3f  经度 %.3f~%.3f"
          % (tla.shape, tla.min(), tla.max(), tlo.min(), tlo.max()))
    print("参评: %s" % ", ".join("%s(%s)" % (nm, os.path.basename(p)) for nm, p in runs))

    def truth_at(name):
        if name not in T.files:
            if name == "wind10" and "u10" in T.files and "v10" in T.files:
                u = RG.regrid_to_curvilinear(T["u10"], "u10", SLAT, SLON, tla, tlo)
                v = RG.regrid_to_curvilinear(T["v10"], "v10", SLAT, SLON, tla, tlo)
                return np.sqrt(u ** 2 + v ** 2)
            return None
        var = "u10" if name in ("u10", "v10") else "t2m"
        return RG.regrid_to_curvilinear(T[name], var, SLAT, SLON, tla, tlo)

    res = {}
    for name, unit in VARS:
        t = truth_at(name)
        if t is None:
            print("%-8s 真值里没有，跳过" % name)
            continue
        ms = [(nm, metrics(np.asarray(d[name], np.float64), t)) for nm, d in loaded]
        base = ms[0][1]["rmse"]
        head = "%-8s %-5s" % (name, unit) + "".join(
            "%14s" % ("%s RMSE" % nm) for nm, _ in ms) + "".join(
            "%12s" % ("%s bias" % nm) for nm, _ in ms) + "".join(
            "%11s" % ("%s 改善%%" % nm) for nm, _ in ms[1:])
        print(head)
        print("%-8s %-5s" % ("", "") + "".join("%14.4f" % m["rmse"] for _, m in ms)
              + "".join("%12.4f" % m["bias"] for _, m in ms)
              + "".join("%+11.2f" % (100.0 * (base - m["rmse"]) / base)
                        for _, m in ms[1:]))
        res[name] = {"unit": unit,
                     **{nm: m for nm, m in ms},
                     "improve_pct": {nm: 100.0 * (base - m["rmse"]) / base
                                     for nm, m in ms[1:]}}

    print("\n★ 判读：改善%% > 0 表示该组**比基准更好**（基准 = 第一组）。")
    print("  ⚠️ n 个格点**不是独立样本**（3 km 格点高度相关）⇒ 别用 n 算显著性，")
    print("     要判显著应做**空间分块自助**（本项目已有先例）。")
    print("  ⚠️ 本表**不能**直接回答「风乌好不好」—— 见下方对实验设计的说明。")

    print("\n--- 各组彼此差异（不作优劣判据，只说明改动幅度）---")
    ref = loaded[0][1]
    for nm, d in loaded[1:]:
        for name, _ in VARS:
            if name not in ref.files or name not in d.files:
                continue
            dd = np.asarray(d[name], np.float64) - np.asarray(ref[name], np.float64)
            print("  %-6s vs %-6s %-8s 最大|Δ|=%8.3f  rms(Δ)=%8.3f"
                  % (nm, loaded[0][0], name, np.abs(dd).max(), np.sqrt((dd ** 2).mean())))

    print("\n--- 空间分块自助（判「两组差异是否显著」）---")
    print("  ★ 为什么必须做：3 km 格点**高度相关**，n=19221 不是 19221 个独立样本。")
    print("    把格点当独立样本算 p 值会把显著性夸大一个量级。")
    print("    做法：按 10×10 的块重采样（块内相关被保留），B=400 次。")
    rng = np.random.default_rng(20261013)
    BLK, B = 10, 400
    for name, unit in VARS:
        t = truth_at(name)
        if t is None:
            continue
        ny, nx = t.shape
        bi = [(j, i) for j in range(0, ny, BLK) for i in range(0, nx, BLK)]
        errs = []
        for nm, d in loaded:
            e = np.asarray(d[name], np.float64) - t
            errs.append(e * e)
        base_e = errs[0]
        for k in range(1, len(loaded)):
            dif = []
            for _ in range(B):
                pick = rng.integers(0, len(bi), len(bi))
                num = den = 0.0
                for p in pick:
                    j, i = bi[p]
                    sl = (slice(j, min(j + BLK, ny)), slice(i, min(i + BLK, nx)))
                    num += float(np.nansum(errs[k][sl]))
                    den += float(np.nansum(base_e[sl]))
                n_ = sum((min(j + BLK, ny) - j) * (min(i + BLK, nx) - i)
                         for j, i in [bi[p] for p in pick])
                # 相对 RMSE 变化 = sqrt(SSE_k/SSE_0) - 1（同一批重采样块上比）
                dif.append(np.sqrt(num / max(den, 1e-30)) - 1.0)
            dif = np.array(dif)
            lo, hi = np.percentile(dif, [2.5, 97.5])
            sig = "显著" if (lo > 0 or hi < 0) else "**不显著**"
            print("  %-8s %-6s vs %-6s：ΔRMSE 相对变化 95%%CI = [%+.1f%%, %+.1f%%]  ⇒ %s"
                  % (name, loaded[k][0], loaded[0][0], 100 * lo, 100 * hi, sig))

    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump({"runs": [nm for nm, _ in runs], "vars": res,
                       "note": "n 非独立样本，勿据此算显著性"},
                      fh, ensure_ascii=False, indent=2)
        print("\n→ %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
