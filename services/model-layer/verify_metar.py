#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用**真实观测**（METAR 地面站）评估：初值 GFS + 侧边界 GFS vs 侧边界风乌

为什么换成观测真值
------------------
上一轮（`docs/43`）用 **ERA5 当真值**，而 ERA5 同时是参评组的初始场来源 ⇒
**"自己验自己"**。而且实测 ERA5 分析组本身显著更差 —— 这既可能是真的，
也可能是这条路径的问题。**换成独立观测就没有这个嫌疑。**

★ 必须先说清的硬限制（否则会过度解读）
    本域（101.6–106.4°E, 28.85–32.34°N）**只有 2 个 METAR 站在域内**
    （ZUUU 双流、ZUTF 天府），域外边缘另有 ZUCK 重庆 1 个。
    本项目 `fetch_prepbufr_daily.sh` 自己就写过：
    "成都域一天只有 12 份报文，**任何'改善百分比'都不可信**"。
    ⇒ 所以本脚本**不只报 RMSE**，还必须报：
        · 配对样本数（站 × 时效 × 个案）
        · **站点分块自助**的 95% 置信区间
        · 以及"**在当前样本量下能否分辨差异**"的明确结论

方法
----
    · 观测：METAR 逐小时，T2/U10/V10（`fetch_metar.py` 产出）
    · 模式：把 wrfout 的 T2/U10/V10 用**双线性**插到站点经纬度
      （WRF 域是 Lambert 曲线网格 ⇒ 必须用二维坐标插值，见 `regrid_points`）
    · 配对：同一站、同一时刻，两个 run 都取到才算一对
    · 统计：RMSE / bias（配对集合上）+ **站点分块自助** CI

用法
    python verify_metar.py --runs "控制=<npz>,侧边界风乌=<npz>,…" --cases <目录> --obs <metar.csv>
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import regrid as RG                                            # noqa: E402

VARS = (("t2m", "K"), ("u10", "m/s"), ("v10", "m/s"), ("wind10", "m/s"))

# ★ 温度递减率，用于把观测订正到**模式地形高度**
#   为什么必须做：SYNOP 里有海拔 3950 m 的高山站，而 WRF 是 3 km 格点。
#   直接比 2m 温度，差的是**地形**不是预报技巧 —— 实测未订正时
#   t2m RMSE 从 1.06 K 暴涨到 **4.08 K**（纯属虚假误差）。
#   订正：T_obs@模式高度 = T_obs − Γ·(hgt_模式 − hgt_站)
#   符号自检：站 500 m 处 300 K，模式地形 1000 m ⇒ 订正后 296.75 K ✓（更高更冷）
GAMMA = 0.0065


def load_obs(path: str) -> list:
    out = []
    with open(path, encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            def f(k):
                try:
                    v = float(r.get(k, ""))
                    return v if np.isfinite(v) else np.nan
                except (TypeError, ValueError):
                    return np.nan
            out.append({"sid": r["sid"], "valid": r["valid"],
                        "lat": f("lat"), "lon": f("lon"),
                        "t2m": f("t2m"), "u10": f("u10"), "v10": f("v10"),
                        "elev": f("elev")})
    for o in out:
        if np.isfinite(o["u10"]) and np.isfinite(o["v10"]):
            o["wind10"] = float(np.hypot(o["u10"], o["v10"]))
        else:
            o["wind10"] = np.nan
    return out


def sample(npz: dict, var: str, ti: int, lat: float, lon: float) -> float:
    """把模式场插到站点位置。

    ★ 这里必须用 `sample_curvilinear`（**曲线源 → 点**），
      而不是 `regrid_points`（**规则源 → 点**）。第一版用错了方向，
      直接把 129×149 的 WRF 场当成 721×1440 的规则网格喂进去，
      结果是 `IndexError: index 720 is out of bounds for axis 1 with size 149`
      —— 而且它的外层 `except` 会把它吞掉，表现成"**配对样本 0 个**"这种
      看不出原因的现象。这正是"判 FAIL / 出怪数时先怀疑自己"的又一例。
    """
    f = np.asarray(npz[var], dtype=np.float64)
    if f.ndim == 3:
        f = f[ti]
    la2, lo2 = np.asarray(npz["xlat"]), np.asarray(npz["xlong"])
    if la2.ndim == 3:
        la2, lo2 = la2[0], lo2[0]
    v = RG.sample_curvilinear(f, la2, lo2, [lat], [lon])
    return float(v[0])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True, help="名称=目录（目录里放每案的 <CASE>.npz）")
    ap.add_argument("--obs", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--max-lead", type=int, default=6)
    ap.add_argument("--only-cases", default="",
                    help="逗号分隔的个案白名单（如 20260923,20260924）。"
                         "用来把「站点变多」的效果与「个案不同」隔离")
    ap.add_argument("--tol-min", type=int, default=30,
                    help="观测与模式时次的最大允许间隔（分钟）。默认 30 — "
                         "little_r 的 SYNOP 报在 :30，METAR 在 :00")
    a = ap.parse_args()

    runs = []
    for part in a.runs.split(","):
        nm, _, pth = part.partition("=")
        runs.append((nm.strip(), pth.strip()))
    obs = load_obs(a.obs)
    sids = sorted({o["sid"] for o in obs})
    valid_times = sorted({o["valid"][:13] for o in obs})
    print("观测：%d 条，%d 个站 %s，%d 个时刻" % (len(obs), len(sids), sids, len(valid_times)))
    for v, u in VARS:
        n = sum(1 for o in obs if np.isfinite(o[v]))
        print("   %-8s 有效 %4d/%4d" % (v, n, len(obs)))

    # ── 逐 (run, 个案, 站点, 时效) 配对采样 ─────────────────────────────
    # ★★ 每个变量**各自**带一份对齐的元数据。
    #    第一版把 `used` 放在变量循环**外面**追加，而 `pairs[v]` 在变量缺测时会被
    #    `continue` 跳过 ⇒ 两者长度不一致（u10/v10 有 242 条缺测，必然错位），
    #    自助重采样会切到错的样本上 —— 而且**不会报错**，只是结果悄悄变错。
    cases = sorted({os.path.splitext(f)[0] for f in os.listdir(runs[0][1])
                    if f.endswith(".npz")})
    if a.only_cases:
        want = {x.strip() for x in a.only_cases.split(",") if x.strip()}
        cases = [c for c in cases if c[:8] in want]
    print("\n个案（%d 个）: %s" % (len(cases), cases))

    errs = {v: {nm: [] for nm, _ in runs} for v, _ in VARS}
    meta = {v: [] for v, _ in VARS}
    errk = {}
    doff = []
    dz = []
    for c in cases:
        if not re.match(r"\d{8}", c):
            continue
        date = "%s-%s-%s" % (c[:4], c[4:6], c[6:8])
        data = {}
        for nm, d in runs:
            p = os.path.join(d, c + ".npz")
            data[nm] = dict(np.load(p, allow_pickle=True)) if os.path.exists(p) else None
            if data[nm] is None:
                print("   ⚠️ 缺 %s 的 %s" % (nm, p))
        if any(v is None for v in data.values()):
            continue
        times = [str(t) for t in data[runs[0][0]]["times"]]
        # ★ 模式时次（"2026-09-24_06:00:00"）→ 当天分钟数
        tmin = []
        for t in times:
            hh_, mm_ = int(t[11:13]), int(t[14:16])
            tmin.append(hh_ * 60 + mm_)
        for o in obs:
            if not o["valid"].startswith(date):
                continue
            # ★ 观测时刻**不一定整点**：little_r 的 SYNOP 是 :30。
            #   第一版只按小时匹配 ⇒ 把 23:30 的观测配到 23:00 的模式场，
            #   引入 30 分钟的代表性偏差（对两组同等，但会抬高绝对 RMSE）。
            #   ⇒ 改成**取最近的模式时次**并限容差。
            try:
                oh = int(o["valid"][11:13])
                om = int(o["valid"][14:16])
            except (ValueError, IndexError):
                continue
            oabs = oh * 60 + om
            best, bestd = None, 1e9
            for k, tm in enumerate(tmin):
                d = abs(tm - oabs)
                if d < bestd:
                    best, bestd = k, d
            if best is None or bestd > a.tol_min:
                continue
            hh = tmin[best] // 60
            if hh < 1 or hh > a.max_lead:
                continue
            ti = best
            doff.append(bestd)
            for v, _ in VARS:
                if not np.isfinite(o[v]):
                    continue
                vals = {}
                for nm, _ in runs:
                    try:
                        vals[nm] = sample(data[nm], v, ti, o["lat"], o["lon"])
                    except Exception as e:                         # noqa: BLE001
                        vals[nm] = np.nan
                        # ★ 不要静默吞掉：第一版就是被这里吞成了一个
                        #   "配对样本 0 个" 的无头现象。现在留痕、限次打印。
                        key = "%s:%s" % (type(e).__name__, str(e)[:60])
                        errk[key] = errk.get(key, 0) + 1
                        if errk[key] <= 2:
                            print("   ⚠️ 取样失败（%s/%s）：%s: %s"
                                  % (nm, v, type(e).__name__, str(e)[:90]))
                if not all(np.isfinite(x) for x in vals.values()):
                    continue
                # ★ 温度按**模式地形**做递减率订正；风速不做（不受高度影响）
                obs_v = o[v]
                if v == "t2m" and np.isfinite(o["elev"]):
                    try:
                        hmod = sample(data[runs[0][0]], "hgt", ti, o["lat"], o["lon"])
                        if np.isfinite(hmod) and hmod > 0:
                            dz.append(hmod - o["elev"])
                            obs_v = o[v] - GAMMA * (hmod - o["elev"])
                    except Exception:                              # noqa: BLE001
                        pass
                for nm, _ in runs:
                    errs[v][nm].append(float(vals[nm] - obs_v))
                meta[v].append((c, o["sid"], hh))       # ← 与 errs[v] 严格同序同长

    n_pair = {v: len(errs[v][runs[0][0]]) for v, _ in VARS}
    print("\n配对样本数：%s" % {v: n for v, n in n_pair.items()})
    if doff:
        import collections as _c
        print("  观测−模式时次间隔（分钟）：%s"
              % dict(sorted(_c.Counter(doff).items())))
    if dz:
        a_ = np.abs(np.array(dz))
        print("  地形订正：%d 个样本，|模式地形−站点海拔| 中位 %.0f m、"
              "90 分位 %.0f m、max %.0f m ⇒ 对应温度订正 %.2f / %.2f / %.2f K"
              % (len(dz), np.median(a_), np.percentile(a_, 90), a_.max(),
                 GAMMA * np.median(a_), GAMMA * np.percentile(a_, 90), GAMMA * a_.max()))
    for v, _ in VARS:
        if meta[v]:
            import collections
            print("   %-8s 每站 %s | 每时效 %s"
                  % (v, dict(collections.Counter(s for _, s, _ in meta[v])),
                     dict(sorted(collections.Counter(h for _, _, h in meta[v]).items()))))

    res = {}
    print("\n%-8s %-5s%7s" % ("变量", "单位", "对数")
          + "".join("%16s" % ("%s RMSE" % nm) for nm, _ in runs)
          + "".join("%14s" % ("%s bias" % nm) for nm, _ in runs))
    for v, unit in VARS:
        n = n_pair[v]
        if n == 0:
            print("%-8s %-5s%7d  无有效配对" % (v, unit, n))
            continue
        arr = {nm: np.array(errs[v][nm], dtype=float) for nm, _ in runs}
        rms = {nm: float(np.sqrt(np.mean(e ** 2))) for nm, e in arr.items()}
        bia = {nm: float(np.mean(e)) for nm, e in arr.items()}
        print("%-8s %-5s%7d" % (v, unit, n)
              + "".join("%16.4f" % rms[nm] for nm, _ in runs)
              + "".join("%14.4f" % bia[nm] for nm, _ in runs))
        res[v] = {"unit": unit, "n": n, "rmse": rms, "bias": bia}

    # ── ★ 站点分块自助：判断"当前样本量能不能分辨差异" ─────────────────
    print("\n=== 站点分块自助（判「差异能否分辨」）===")
    print("  ★ 为什么按**站**分块：同一站的时序观测**高度相关**，")
    print("    把它当独立样本会把显著性夸大。重采样单位 = 站点。")
    rng = np.random.default_rng(20261013)
    for v, unit in VARS:
        n = n_pair[v]
        if n == 0:
            continue
        idx_by_sid = {}
        for pos, (_, sid, _) in enumerate(meta[v]):
            idx_by_sid.setdefault(sid, []).append(pos)
        if len(idx_by_sid) < 2:
            print("  %-8s 只有 %d 个站 ⇒ 站点自助不可用（如实报告，不假装有区间）"
                  % (v, len(idx_by_sid)))
            continue
        keys = list(idx_by_sid.keys())
        arr = {nm: np.array(errs[v][nm], dtype=float) for nm, _ in runs}
        for k in range(1, len(runs)):
            nm = runs[k][0]
            d = []
            for _ in range(600):
                pick = rng.choice(len(keys), size=len(keys), replace=True)
                idx = np.concatenate([idx_by_sid[keys[p]] for p in pick])
                d.append(np.sqrt(np.mean(arr[nm][idx] ** 2))
                         - np.sqrt(np.mean(arr[runs[0][0]][idx] ** 2)))
            d = np.array(d)
            lo, hi = np.percentile(d, [2.5, 97.5])
            sig = "**可分辨**" if (lo > 0 or hi < 0) else "**不可分辨**"
            print("  %-8s %-12s vs %-12s：ΔRMSE 95%%CI = [%+.4f, %+.4f] %s ⇒ %s"
                  % (v, nm, runs[0][0], lo, hi, unit, sig))

    print("\n★ 判读纪律：")
    print("  · 「不可分辨」**不等于**「两组一样」—— 只能说**当前样本量不足以分辨**。")
    print("  · 本域域内只有少数 METAR 站 ⇒ 站点自助的可分辨力天然很弱，")
    print("    这与本项目 `fetch_prepbufr_daily.sh` 的自我警告一致。")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump({"n_pairs": n_pair, "stations": sids, "vars": res},
                      fh, ensure_ascii=False, indent=2)
        print("\n→ %s" % a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
