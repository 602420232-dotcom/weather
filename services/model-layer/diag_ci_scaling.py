#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0-C：把「有效独立块数」判据落地 —— **用实测的缩放律代替解析猜测**

问题（`docs/62 §三`）
--------------------
`docs/60` 原判据用了 `CI ∝ 1/√(块数)`，预告"3 → 45 个测点可把 CI 半宽从 19.5% 压到 5%"。
**实测：3 → 30 站只从 19.5% 改善到 15.0%（1.3 倍，而不是 3.2 倍）。**

原因：那个式子**假设每块信息量相同**，而实际 METAR 站每站 264 条、SYNOP 站每站仅 4–12 条。

★ 本脚本的做法：**再猜一次公式没有意义**，直接测
------------------------------------------------
1. **站点数扫描**：只取 k 个站（随机重复 R 次），实测分块自助的 **CI 半宽** ⇒ 得到 `CI(k)`
2. **个案数扫描**：只用 METAR，取 n 个个案（重复 R 次）⇒ 得到 `CI(n)`
3. 对两条曲线**拟合幂律** `CI ∝ k^(-α)`、`CI ∝ n^(-β)`，得到**实测指数**
4. 用实测指数反推："要压到 5% 需要多少" —— 并明确指出**加站与加个案哪个更划算**

★ 为什么必须重复 R 次
    单次随机会把"选到哪几个站"的偶然性当成缩放律。**报出 R 次的中位数与 5–95 分位**，
    而不是一个点。

用法
    python diag_ci_scaling.py --runs "控制=<dir>,侧边界=<dir>" --obs <csv> \
        [--only-cases ...] [--var t2m] [--reps 30] [--boot 400]
"""
from __future__ import annotations

import argparse
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_metar import load_obs, sample, GAMMA                 # noqa: E402


def build_pairs(a):
    """配对采样 → {'var': [(case, sid, err_ctrl, err_sb), …]}"""
    runs = []
    for part in a.runs.split(","):
        nm, _, pth = part.partition("=")
        runs.append((nm.strip(), pth.strip()))
    obs = load_obs(a.obs)
    cases = sorted({os.path.splitext(f)[0] for f in os.listdir(runs[0][1])
                    if f.endswith(".npz")})
    if a.only_cases:
        want = {x.strip() for x in a.only_cases.split(",") if x.strip()}
        cases = [c for c in cases if c[:8] in want]

    recs = []
    for c in cases:
        if not re.match(r"\d{8}", c):
            continue
        date = "%s-%s-%s" % (c[:4], c[4:6], c[6:8])
        data = {}
        for nm, d in runs:
            p = os.path.join(d, c + ".npz")
            data[nm] = dict(np.load(p, allow_pickle=True)) if os.path.exists(p) else None
        if any(v is None for v in data.values()):
            continue
        times = [str(t) for t in data[runs[0][0]]["times"]]
        tmin = [int(t[11:13]) * 60 + int(t[14:16]) for t in times]
        for o in obs:
            if not o["valid"].startswith(date) or not np.isfinite(o[a.var]):
                continue
            oh, om = int(o["valid"][11:13]), int(o["valid"][14:16])
            oabs = oh * 60 + om
            best, bestd = None, 1e9
            for k, tm in enumerate(tmin):
                if abs(tm - oabs) < bestd:
                    best, bestd = k, abs(tm - oabs)
            if best is None or bestd > a.tol_min or not (1 <= tmin[best] // 60 <= a.max_lead):
                continue
            obs_v = o[a.var]
            if a.var == "t2m" and np.isfinite(o["elev"]):
                try:
                    hm = sample(data[runs[0][0]], "hgt", best, o["lat"], o["lon"])
                    if np.isfinite(hm) and hm > 0:
                        obs_v = o[a.var] - GAMMA * (hm - o["elev"])
                except Exception:                                  # noqa: BLE001
                    pass
            vals = []
            for nm, _ in runs:
                try:
                    vals.append(sample(data[nm], a.var, best, o["lat"], o["lon"]))
                except Exception:                                  # noqa: BLE001
                    vals.append(np.nan)
            if not all(np.isfinite(x) for x in vals):
                continue
            recs.append((c, o["sid"], float(vals[0] - obs_v), float(vals[1] - obs_v)))
    return recs, [nm for nm, _ in runs]


def ci_halfwidth(idx_sets, e0, e1, boot, rng):
    """给定"块 → 下标数组"的映射，做分块自助，返回 ΔRMSE 的 95%CI 半宽（相对基准 RMSE）。"""
    keys = list(idx_sets.keys())
    if len(keys) < 2:
        return np.nan, np.nan, np.nan
    r0 = float(np.sqrt(np.mean(e0 ** 2)))
    r1 = float(np.sqrt(np.mean(e1 ** 2)))
    d = []
    for _ in range(boot):
        pick = rng.integers(0, len(keys), len(keys))
        idx = np.concatenate([idx_sets[keys[p]] for p in pick])
        a0 = np.sqrt(np.mean(e0[idx] ** 2))
        a1 = np.sqrt(np.mean(e1[idx] ** 2))
        d.append(a1 - a0)
    d = np.array(d)
    lo, hi = np.percentile(d, [2.5, 97.5])
    return (hi - lo) / 2.0 / max(r0, 1e-9), r0, (r1 - r0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True)
    ap.add_argument("--obs", required=True)
    ap.add_argument("--only-cases", default="")
    ap.add_argument("--var", default="t2m")
    ap.add_argument("--max-lead", type=int, default=6)
    ap.add_argument("--tol-min", type=int, default=30)
    ap.add_argument("--reps", type=int, default=30, help="每个 k 重复多少次随机抽样")
    ap.add_argument("--boot", type=int, default=400)
    ap.add_argument("--out", default="")
    a = ap.parse_args()

    recs, names = build_pairs(a)
    print("配对样本 %d 条（%s）" % (len(recs), " vs ".join(names)))
    if len(recs) < 20:
        print("❌ 样本太少，无法做缩放分析")
        return 1
    e0 = np.array([r[2] for r in recs])
    e1 = np.array([r[3] for r in recs])
    sids = sorted({r[1] for r in recs})
    cases = sorted({r[0] for r in recs})
    per = {s: [i for i, r in enumerate(recs) if r[1] == s] for s in sids}
    print("站点 %d 个，个案 %d 个" % (len(sids), len(cases)))
    print("  每站条数：%s" % {s: len(per[s]) for s in sids})
    r0_all = float(np.sqrt(np.mean(e0 ** 2)))
    print("  全域基准 RMSE（%s）= %.4f" % (a.var, r0_all))

    rng = np.random.default_rng(20261014)
    res = {}

    # ── 1. 站点数扫描 ───────────────────────────────────────────────────
    print("\n" + "=" * 92)
    print("1. ★ 站点数扫描（随机取 k 个站，重复 %d 次）" % a.reps)
    print("=" * 92)
    print("%6s %10s %12s %12s %12s" %
          ("k", "有效次数", "CI半宽(中位)", "5分位", "95分位"))
    ks = [k for k in (2, 3, 5, 8, 12, 16, 20, 24, len(sids)) if k <= len(sids)]
    ks = sorted(set(ks))
    res["station"] = {}
    for k in ks:
        vals = []
        for _ in range(a.reps):
            pick = rng.choice(len(sids), size=k, replace=False)
            idx_sets = {}
            for p in pick:
                idx_sets[sids[p]] = np.array(per[sids[p]])
            cw, _, _ = ci_halfwidth(idx_sets, e0, e1, a.boot, rng)
            if np.isfinite(cw):
                vals.append(cw)
        if not vals:
            continue
        vals = np.array(vals)
        res["station"][k] = (float(np.median(vals)),
                             float(np.percentile(vals, 5)),
                             float(np.percentile(vals, 95)))
        print("%6d %10d %12.4f %12.4f %12.4f"
              % (k, len(vals), np.median(vals),
                 np.percentile(vals, 5), np.percentile(vals, 95)))

    # ── 2. 个案数扫描（只用有完整时序的站，保证"加个案"是纯变量）──────
    print("\n" + "=" * 92)
    print("2. ★ 个案数扫描（只用**在每个案都有观测**的站，避免混入「某案只有少数站」）")
    print("=" * 92)
    full = [s for s in sids if len({r[0] for r in recs if r[1] == s}) == len(cases)]
    print("  每案都有的站：%d 个 %s" % (len(full), full))
    if len(full) >= 1 and len(cases) >= 3:
        per_c = {}
        for c in cases:
            per_c[c] = np.array([i for i, r in enumerate(recs)
                                 if r[0] == c and r[1] in full])
        print("%6s %10s %12s %12s %12s" %
              ("n_case", "有效次数", "CI半宽(中位)", "5分位", "95分位"))
        res["case"] = {}
        for n in range(3, len(cases) + 1):
            vals = []
            for _ in range(a.reps):
                pick = rng.choice(len(cases), size=n, replace=False)
                idx_sets = {cases[p]: per_c[cases[p]] for p in pick}
                cw, _, _ = ci_halfwidth(idx_sets, e0, e1, a.boot, rng)
                if np.isfinite(cw):
                    vals.append(cw)
            if not vals:
                continue
            vals = np.array(vals)
            res["case"][n] = (float(np.median(vals)),
                              float(np.percentile(vals, 5)),
                              float(np.percentile(vals, 95)))
            print("%6d %10d %12.4f %12.4f %12.4f"
                  % (n, len(vals), np.median(vals),
                     np.percentile(vals, 5), np.percentile(vals, 95)))

    # ── 3. 拟合实测幂律 + 外推 ─────────────────────────────────────────
    print("\n" + "=" * 92)
    print("3. ★★ 实测缩放律（幂律拟合，取对数后最小二乘）与外推")
    print("=" * 92)
    for tag, lab in (("station", "站点数"), ("case", "个案数")):
        if tag not in res or len(res[tag]) < 2:
            continue
        xs = np.array(sorted(res[tag]))
        ys = np.array([res[tag][x][0] for x in xs])
        ok = ys > 0
        if ok.sum() < 2:
            continue
        slope, intercept = np.polyfit(np.log(xs[ok]), np.log(ys[ok]), 1)
        pred = np.exp(intercept) * xs ** slope
        print("\n  【%s】 CI半宽 ∝ %s^(%.3f)" % (lab, lab[0], slope))
        print("    预测 vs 实测（相对偏差）：")
        for x, y, p in zip(xs, ys, pred):
            print("      %-5d 实测 %.4f  预测 %.4f  (%+.1f%%)"
                  % (x, y, p, 100 * (p - y) / max(y, 1e-9)))
        # 外推到目标阈值
        #   ★ 第一版写成 `xs[-1]*(cur/target)**(1/slope)` —— **分子分母反了**，
        #     于是报出"压到 5% 需要约 **0** 个站点"这种不可能值。
        #     正确形式： CI(k)=A·k^slope ⇒ k = (target/A)^(1/slope)，
        #     等价于 k = xs[-1]·(target/cur)^(1/slope)。
        #     （"0 个站点"这种荒谬数字本身就是公式错的签名 —— 与 `docs/63`
        #       里"位势比值恒为 9.85"是同一类线索。）
        cur = ys[-1]
        if slope < -1e-6:
            print("    实测幂律：CI(k) = %.4f · %s^(%.3f)" % (np.exp(intercept), lab[0], slope))
            for tgt in (0.10, 0.08, 0.05):
                need = xs[-1] * (tgt / cur) ** (1.0 / slope)
                # ★★ 公式本身没错，错的是**措辞**：
                #   当**当前值已经低于目标**（cur ≤ tgt）时，公式正确给出 need < xs[-1]
                #   ——含义是「**已经达标，不需要再加**」。
                #   第一版直接打印「需要约 0 个」，看着像公式坏了
                #   （而 `docs/62`/`docs/64` 早就记过"荒谬数字是公式错的签名"，
                #    所以这个措辞**会把人引向错误的排查方向**）。
                if cur <= tgt:
                    print("      ⇒ 目标 **%.0f%%**：**已经达标**（当前 %.2f%%），不需要再加%s"
                          % (tgt * 100, cur * 100, lab))
                    continue
                if need <= xs[-1] + 0.5:
                    print("      ⇒ 目标 **%.0f%%**：**当前 %d 个%s 已够**（当前 %.2f%%）"
                          % (tgt * 100, xs[-1], lab, cur * 100))
                    continue
                print("      ⇒ 压到 **%.0f%%** 需要约 **%.0f 个%s**"
                      "（在 %d 的基础上再加 %.0f 个）"
                      % (tgt * 100, need, lab, xs[-1], need - xs[-1]))
        else:
            print("    ⚠️ 实测指数 ≥ 0 ⇒ 加%s**不会**缩小 CI，需换思路" % lab)

    print("\n★ 判读纪律：")
    print("  · 幂律指数 α 若明显小于 0.5 ⇒ 就是 `docs/62 §三` 说的「每块信息量不均」")
    print("  · 「加站」与「加个案」的指数**不能直接比大小** —— 要看**单位成本**：")
    print("     加 1 个站 ≈ 0 额外 WRF 算力（只要归档里有）")
    print("     加 1 个个案 ≈ 20 min（取数 4 + 管道 5 + WRF 9 + 验证 2）")
    print("  · ★ 但**能加的站有上限**（本域归档里只有 ~30 个 SYNOP + 3 个 METAR），")
    print("     而**个案数没有上限** ⇒ 即使指数更差，加个案也可能是唯一可行的那条路")
    print("  · 本表只对 **%s** 有效，换变量要重跑" % a.var)
    if a.out:
        import json
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump({"var": a.var, "n_pairs": len(recs),
                       "stations": sids, "cases": cases,
                       "scaling": {k: {str(x): v for x, v in d.items()}
                                   for k, d in res.items()}},
                      fh, ensure_ascii=False, indent=2)
        print("\n→ %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
