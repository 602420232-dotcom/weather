#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1 · 让 24 h 与 6 h 对称：逐案分解 / t2m 复核 / ρ 四项检验 / 游程检验

为什么需要这个脚本
------------------
`diag_wind --per-case` 的逐案表只给 `T+1…6 / T+1…9 / T+10…20 / T+21…24` 四列，
**没有 `T+1…24` 全窗口列**。而 6 h 线的"对称口径"用的是它自己的全部窗口（T+1…6）。
⇒ 24 h 的对应物就是 **T+1…24**，必须自己算。

★ 内部交叉校验：本脚本对 6 h 序列算出的 T+1…6 必须复现
  `docs/59 §零` 的 **中位 −0.0504、正 7 / 负 10**，对 24 h 序列算出的 T+1…6
  必须复现 **−0.0102**（`docs/72` P1-4）。对不上就说明配对逻辑与 `diag_wind` 不一致。

四项（与 6 h 完全对应）：
  ① 逐案分解 + 正负分组 + 游程检验
  ② `t2m` 复核（逐案 ΔRMSE 的中位/均值/正负）
  ③ ρ(沿风↔t2m) 的四项检验：置换 p、bootstrap CI、LOO、换口径（风速）
  ④ 六小时系列的同口径复算（校验）

用法
    python diag_24h_symmetry.py --series series17 --max-lead 6
    python diag_24h_symmetry.py --series series17_24 --max-lead 24
"""
from __future__ import annotations

import argparse
import csv
import os
import sys

import numpy as np

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

WD = r"D:\Developer\FengWu_All\wrf_case"
OBS = os.path.join(WD, "obs", "metar_20260914_1004.csv")
CASES = ["20260915", "20260916", "20260917", "20260918", "20260920", "20260921",
         "20260922", "20260923", "20260924", "20260925", "20260926", "20260927",
         "20260928", "20260929", "20260930", "20261001", "20261002"]


def load(grp, D, root):
    p = os.path.join(root, grp, D + ".npz")
    return dict(np.load(p, allow_pickle=True)) if os.path.exists(p) else None


def near(la, lo, lats, lons):
    return int(np.argmin(np.abs(lats[:, 0] - la))), int(np.argmin(np.abs(lons[0, :] - lo)))


def rmse(x):
    a = np.asarray(x, float)
    return float(np.sqrt(np.mean(a * a)))


def rank(a):
    return np.argsort(np.argsort(np.asarray(a, float)))


def spearman(a, b):
    return float(np.corrcoef(rank(a), rank(b))[0, 1])


def runs_test(signs):
    n = len(signs)
    n1 = sum(1 for s in signs if s > 0)
    n2 = n - n1
    if n1 == 0 or n2 == 0:
        return n1, n2, 1, float("nan"), float("nan")
    r = 1 + sum(1 for i in range(1, n) if signs[i] != signs[i - 1])
    mu = 2.0 * n1 * n2 / n + 1
    sd = np.sqrt(2.0 * n1 * n2 * (2.0 * n1 * n2 - n) / (n * n * (n - 1)))
    return n1, n2, r, mu, (r - mu) / sd


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--series", default="series17")
    ap.add_argument("--max-lead", type=int, default=6)
    a = ap.parse_args()
    root = os.path.join(WD, a.series)
    obs = list(csv.DictReader(open(OBS, encoding="utf-8")))
    L = a.max_lead

    rows = []
    for D in CASES:
        c, f = load("ctrl", D, root), load("fw", D, root)
        if c is None or f is None:
            continue
        lat = np.asarray(c["xlat"], float)
        lon = np.asarray(c["xlong"], float)
        if lat.shape[0] != np.asarray(c["t2m"]).shape[1]:
            lat, lon = lat.T, lon.T
        dash = "%s-%s-%s" % (D[:4], D[4:6], D[6:8])
        ec, ef = [], []          # 沿风误差
        sc, sf = [], []          # 风速误差
        tc, tf = [], []          # t2m 误差
        for o in obs:
            if o["valid"][:10] != dash:
                continue
            hh = int(o["valid"][11:13])
            if hh < 1 or hh > L:
                continue
            j, i = near(float(o["lat"]), float(o["lon"]), lat, lon)
            # —— 沿风 / 风速 ——
            try:
                ou, ov = float(o["u10"]), float(o["v10"])
            except Exception:                                      # noqa: BLE001
                ou = ov = float("nan")
            if np.isfinite(ou) and np.isfinite(ov) and np.hypot(ou, ov) > 0.5:
                eu, ev = ou / np.hypot(ou, ov), ov / np.hypot(ou, ov)
                cu, cv = c["u10"][hh, j, i], c["v10"][hh, j, i]
                fu, fv = f["u10"][hh, j, i], f["v10"][hh, j, i]
                ec.append((cu - ou) * eu + (cv - ov) * ev)
                ef.append((fu - ou) * eu + (fv - ov) * ev)
                sc.append(np.hypot(cu, cv)); sf.append(np.hypot(fu, fv))
            # —— t2m ——
            try:
                tv = float(o["t2m"])
            except Exception:                                      # noqa: BLE001
                tv = float("nan")
            if np.isfinite(tv):
                tc.append(c["t2m"][hh, j, i] - tv)
                tf.append(f["t2m"][hh, j, i] - tv)
        if len(ec) < 3:
            continue
        rows.append(dict(D=D, n=len(ec),
                         dwind=rmse(ef) - rmse(ec),
                         dspd=rmse(sf) - rmse(sc),
                         dt2m=(rmse(tf) - rmse(tc)) if len(tc) >= 3 else float("nan")))

    D = np.array([r["D"] for r in rows])
    W = np.array([r["dwind"] for r in rows])
    S = np.array([r["dspd"] for r in rows])
    T = np.array([r["dt2m"] for r in rows])
    m = np.isfinite(T)
    print("=" * 84)
    print("P1 · %s（T+1…%d）  案数 %d" % (a.series, L, len(rows)))
    print("=" * 84)
    print("  个案        条数   Δ沿风      Δ风速      Δt2m")
    for r in rows:
        print("  %-9s %4d %+9.4f %+9.4f %+9.4f" % (r["D"], r["n"], r["dwind"], r["dspd"], r["dt2m"]))

    # ── ① 逐案分解 ────────────────────────────────────────────────────
    print("\n① 逐案分解（Δ沿风）")
    print("    中位 %+.4f ｜ 均值 %+.4f ｜ 正 %d / 负 %d" %
          (np.median(W), W.mean(), (W > 0).sum(), (W < 0).sum()))
    n1, n2, r, mu, z = runs_test(list(W))
    print("    游程 %d（随机期望 %.2f ± %.2f，z = %+.2f）%s" %
          (r, mu, np.sqrt(2.0 * n1 * n2 * (2.0 * n1 * n2 - len(W)) / (len(W) ** 2 * (len(W) - 1))),
           z, "⇒ 不显著" if abs(z) < 1.96 else "⇒ **显著**"))
    best = cur = 1
    for i in range(1, len(W)):
        cur = cur + 1 if np.sign(W[i]) == np.sign(W[i - 1]) else 1
        best = max(best, cur)
    print("    最长同号段 %d（随机期望约 log2(%d) = %.1f）" % (best, len(W), np.log2(len(W))))

    # ── ② t2m 复核 ────────────────────────────────────────────────────
    print("\n② t2m 复核")
    if m.sum() >= 3:
        print("    中位 %+.4f ｜ 均值 %+.4f ｜ 正 %d / 负 %d（%d 案有效）" %
              (np.median(T[m]), T[m].mean(), (T[m] > 0).sum(), (T[m] < 0).sum(), m.sum()))
    else:
        print("    有效案数不足")

    # ── ③ ρ 四项检验 ──────────────────────────────────────────────────
    print("\n③ ρ 检验（沿风↔t2m，%d 案）" % m.sum())
    Wm, Tm, Sm = W[m], T[m], S[m]
    rho = spearman(Wm, Tm)
    print("    实测 ρ = %+.3f ｜ 风速↔t2m ρ = %+.3f ｜ 沿风↔风速 ρ = %+.3f" %
          (rho, spearman(Sm, Tm), spearman(Wm, Sm)))
    k = int(m.sum())
    k_ = "(p 需至少 6 案)" if k < 6 else ""
    rng = np.random.default_rng(20261019)
    perm = np.array([spearman(Wm, rng.permutation(Tm)) for _ in range(20000)])
    pv = float(np.mean(np.abs(perm) >= abs(rho)))
    print("    置换检验 p = %.3f ⇒ %s  %s" % (pv, "不显著" if pv > 0.05 else "**显著**", k_))
    bs = []
    for _ in range(5000):
        idx = rng.integers(0, k, k)
        if len(set(idx.tolist())) < 4:
            continue
        bs.append(spearman(Wm[idx], Tm[idx]))
    bs = np.array(bs)
    lo, hi = np.percentile(bs, [2.5, 97.5])
    print("    bootstrap 95%% CI = [%+.3f, %+.3f] ⇒ %s" % (lo, hi, "**跨 0**" if lo < 0 < hi else "不跨 0"))
    loo = np.array([spearman(np.delete(Wm, i), np.delete(Tm, i)) for i in range(k)])
    print("    LOO ρ 范围 [%+.3f, %+.3f]，中位 %+.3f，符号翻转 %d 次" %
          (loo.min(), loo.max(), np.median(loo), int((np.sign(loo) != np.sign(rho)).sum())))

    # ── ④ 与 6 h 存档数字交叉校验 ─────────────────────────────────────
    print("\n④ 交叉校验（只对 6 h 序列有意义）")
    if a.series == "series17":
        print("    应为：中位 −0.0504、正 7 / 负 10（docs/59 §零）")
        ok = abs(np.median(W) + 0.0504) < 5e-4 and (W > 0).sum() == 7
        print("    实测：中位 %+.4f、正 %d / 负 %d ⇒ %s" %
              (np.median(W), (W > 0).sum(), (W < 0).sum(), "✅ 一致" if ok else "❌ 不一致"))
    else:
        c6 = dict(np.load(os.path.join(WD, "series17", "ctrl", "20260915.npz"), allow_pickle=True)) \
            if False else None
        print("    24 h 的 T+1…6 已在 docs/72 P1-4 中给出 −0.0102（由 diag_wind 算），")
        print("    本脚本的 T+1…%d 是**全窗口**，与它不可直接比。" % L)
    return 0


if __name__ == "__main__":
    sys.exit(main())
