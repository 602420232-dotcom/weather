#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""跑风乌 → 重网格到 WRF 域 → 存成紧凑 NetCDF（供 met_em 手术用）

为什么不在 WRF 域上直接算风乌
------------------------------
风乌是**全球 0.25° 模型**，输入必须是 69×721×1440 的全球场。
WRF 域是 3 km、149×129 —— 两者之间只差一步"重网格"。
本脚本顺序做：**先跑全球推理，再重网格到 WRF 的三套网格**，
中间不落全球场（否则每步 286 MB × 若干步，磁盘受不了）。

三套网格（met_em 的约定）
------------------------
    XLAT_M/XLONG_M  (129×149)  → TT / GHT / RH / PRES / 地面量
    XLAT_U/XLONG_U  (129×150)  → UU （west_east_stag）
    XLAT_V/XLONG_V  (130×149)  → VV （south_north_stag）

★ lead 约定（**已用数据判死**，见 docs/41 §4.4）
    input1 = init − 6h ；input2 = init ；output[k]（0-based）= init + 6(k+1) h
    本案例 init = 2026-09-19 12:00 ⇒ k=0 → 09-19 18、k=1 → 09-20 00、k=2 → 09-20 06
"""
from __future__ import annotations

import argparse
import os
import sys
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import netCDF4 as nc
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regrid as RG                                            # noqa: E402
from providers.fengwu import LEVELS, SURF, UPPER, channel      # noqa: E402

SLAT = np.linspace(90.0, -90.0, 721)          # ERA5/风乌原生：纬度降序
SLON = np.arange(1440) * 0.25                 # 且经度 [0,360)


def read_grid(met_em: str) -> dict:
    with nc.Dataset(met_em) as d:
        g = {}
        for tag, (la, lo) in (("m", ("XLAT_M", "XLONG_M")),
                              ("u", ("XLAT_U", "XLONG_U")),
                              ("v", ("XLAT_V", "XLONG_V"))):
            g[tag] = (np.asarray(d.variables[la][0], dtype=np.float64),
                      np.asarray(d.variables[lo][0], dtype=np.float64))
        g["hgt"] = np.asarray(d.variables["HGT_M"][0], dtype=np.float64)
        g["pres"] = np.asarray(d.variables["PRES"][0], dtype=np.float64)
    return g


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--met-em", required=True, help="用来取目标网格（只读经纬/地形）")
    ap.add_argument("--model-dir", default=r"D:\Developer\FengWu_All\FengWu")
    ap.add_argument("--input-dir", required=True)
    ap.add_argument("--init", default="2026-09-19T12:00:00")
    ap.add_argument("--steps", default="1,2", help="要哪几步（0-based，对应 lead=6(k+1)）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=8)
    a = ap.parse_args()

    want = [int(x) for x in a.steps.split(",")]
    maxstep = max(want)
    g = read_grid(a.met_em)
    print("目标网格：M%s  U%s  V%s" % (g["m"][0].shape, g["u"][0].shape, g["v"][0].shape))

    import onnxruntime as ort
    print("ORT", ort.__version__)
    mean = np.load(os.path.join(a.model_dir, "data_mean.npy"))[:, None, None]
    std = np.load(os.path.join(a.model_dir, "data_std.npy"))[:, None, None]
    i1 = np.load(os.path.join(a.input_dir, "input1.npy")).astype(np.float32)
    i2 = np.load(os.path.join(a.input_dir, "input2.npy")).astype(np.float32)
    assert i1.shape == (69, 721, 1440), i1.shape

    so = ort.SessionOptions()
    so.enable_cpu_mem_arena = False
    so.enable_mem_pattern = True          # ★ 实测：开静态内存规划峰值更低
    so.intra_op_num_threads = a.threads
    onnx = os.path.join(a.model_dir, "fengwu_v2_fp16.onnx")
    if not os.path.exists(onnx):
        sys.exit("缺 fp16 权重：%s（先跑 convert_fp16.py）" % onnx)
    sess = ort.InferenceSession(
        onnx, sess_options=so,
        providers=[("CUDAExecutionProvider",
                    {"arena_extend_strategy": "kSameAsRequested"}),
                   "CPUExecutionProvider"])
    print("EP:", sess.get_providers(), flush=True)

    x = np.concatenate(((i1 - mean) / std, (i2 - mean) / std),
                       axis=0)[None].astype(np.float32)

    out = {}
    for step in range(1, maxstep + 1):
        t0 = time.time()
        y = sess.run(None, {"input": x})[0]
        x = np.concatenate((x[:, 69:, :, :], y[:, :69, :, :]), axis=1)
        print("  step %d  %.1f s" % (step, time.time() - t0), flush=True)
        if step not in want:
            continue
        f = y[0, :69] * std + mean                     # 反归一化 → 全球场
        rec = {}
        # ★ 目标网格是 Lambert 曲线网格（MAP_PROJ=1）⇒ 必须用二维坐标插值。
        #   实测 XLONG_M 偏离"只随 i 变" 最大 0.117°（≈4 个格点），
        #   按规则经纬网处理会产生 4 个格点的位置误差。
        for v in ("t2m", "msl", "u10", "v10"):
            rec[v] = RG.regrid_to_curvilinear(f[channel(v)], v, SLAT, SLON,
                                              g["m"][0], g["m"][1])
        for name in UPPER:
            tgt = {"z": "m", "q": "m", "t": "m", "u": "u", "v": "v"}[name]
            for lv in LEVELS:
                rec["%s%d" % (name, lv)] = RG.regrid_to_curvilinear(
                    f[channel(name, lv)], name, SLAT, SLON,
                    g[tgt][0], g[tgt][1])
        out[step] = rec
        print("     重网格完成（%d 个场）" % len(rec), flush=True)

    # ── 存盘 ────────────────────────────────────────────────────────────
    with nc.Dataset(a.out, "w", format="NETCDF4") as d:
        d.createDimension("lead", len(want))
        d.createDimension("level", len(LEVELS))
        d.createDimension("sn", g["m"][0].shape[0])
        d.createDimension("we", g["m"][0].shape[1])
        d.createDimension("sn_u", g["u"][0].shape[0])
        d.createDimension("we_u", g["u"][0].shape[1])
        d.createDimension("sn_v", g["v"][0].shape[0])
        d.createDimension("we_v", g["v"][0].shape[1])
        d.init_time = a.init
        d.levels_hpa = np.array(LEVELS, dtype="f4")
        d.leads_hours = np.array([6 * s for s in want], dtype="i4")
        # ★ 三套网格的 lat/lon **各自用自己的维度**。
        #   第一版三套都写了 ("sn","we")=(129,149)，而 U 是 (129,150)、
        #   V 是 (130,149) ⇒ 赋值时 `broadcasted_shape` 报形状不匹配。
        #   （错在"我以为三套网格只是数值不同、形状一样"—— 其实形状就不同。）
        for dim, arr, dd in (("m", g["m"], ("sn", "we")),
                             ("u", g["u"], ("sn_u", "we_u")),
                             ("v", g["v"], ("sn_v", "we_v"))):
            for k, nm in ((0, "lat"), (1, "lon")):
                vv = d.createVariable("%s%s" % (nm, dim), "f8", dd)
                vv[:] = arr[k]
        v = d.createVariable("hgt_m", "f8", ("sn", "we"))
        v[:] = g["hgt"]
        for i, step in enumerate(want):
            rec = out[step]
            for name, arr in rec.items():
                sh = arr.shape
                if sh[0] == g["m"][0].shape[0] and sh[1] == g["m"][0].shape[1]:
                    dims = ("sn", "we")
                elif sh[1] == g["u"][0].shape[1]:
                    dims = ("sn_u", "we_u")
                else:
                    dims = ("sn_v", "we_v")
                key = name
                if key not in d.variables:
                    d.createVariable(key, "f4", ("lead",) + dims)
                d.variables[key][i] = arr
    print("\n✅ %s（%.1f MB）" % (a.out, os.path.getsize(a.out) / 1e6))
    print("   leads(h): %s" % [6 * s for s in want])
    return 0


if __name__ == "__main__":
    sys.exit(main())
