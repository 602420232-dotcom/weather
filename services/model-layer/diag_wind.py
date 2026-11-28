#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0-1 诊断：为什么 **10m 风速**变差，而 u10/v10 分量各自都不可分辨？

已知（`docs/44 §2.3`，9 个个案、96 对风速样本、站点分块自助 B=600）
    控制GFS     RMSE: u10 1.3362 / v10 1.7395 / wind10 1.5506（bias −1.1722）
    侧边界风乌  RMSE: u10 1.3439 / v10 1.8567 / wind10 1.6395（bias −1.2246）
    ⇒ **只有 wind10 的 ΔRMSE 可分辨**（95%CI [+0.024, +0.142] m/s）

为什么这不矛盾
--------------
`wind10 = sqrt(u² + v²)` 是**凸函数**：即使 (u,v) 各自的误差分布不变，
只要**误差相对真实风的取向**变了，合成风速的误差就会变。
⇒ 必须把矢量误差分解成**沿风 / 横风**两个分量，才能看出是哪一部分动了。

坐标约定（写死，避免符号错）
--------------------------
    e_par  = ( u_o,  v_o) / |V_o|        沿观测风
    e_perp = (−v_o,  u_o) / |V_o|        垂直观测风（左手侧）
    d = V_m − V_o = (du, dv)
    d_par  = d · e_par  = ( du·u_o + dv·v_o) / |V_o|
    d_perp = d · e_perp = (−du·v_o + dv·u_o) / |V_o|
    ⇒ 合成风速误差 ≈ d_par（一阶），**风向误差 ≈ d_perp / |V_o|**
       ⇒ 若 d_perp 增大而 d_par 不变，就是**风向**问题（H1）

四个假设
--------
    H1 风向：横风分量 RMSE 增大而沿风不变
    H2 弱风段：变差集中在 <2 m/s（METAR 在 <3 kt 报 CALM ⇒ 代表性差）
    H3 最低模式层：风乌的 10m 风与 WRF 的 Monin-Obukhov 不匹配（需补抽 wrfout 最低层）
    H4 地形/海拔：变差集中在某一个站

用法
    python diag_wind.py --runs "控制=<dir>,侧边界=<dir>" --obs <metar.csv>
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
from verify_metar import load_obs, sample                        # noqa: E402

ELEV = {"ZUUU": 495.0, "ZUTF": 450.0, "ZUCK": 416.0}   # 站点海拔（m）


def ang_diff(a, b):
    """a−b 的最小角差（度，落在 (−180, 180]）。"""
    return (a - b + 180.0) % 360.0 - 180.0


def wdir(u, v):
    """气象风向（风的**来向**，度）。静风时无意义。"""
    return np.rad2deg(np.arctan2(-u, -v)) % 360.0


def decompose(ou, ov, mu, mv):
    """把矢量误差分解成沿风/横风（见文件头的坐标约定）。

    ★ 返回的第一个量必须是**模式**风速 `hypot(mu,mv)`。
      第一版返回的是**观测**风速 `hypot(ou,ov)` ⇒ 外层的
      `d["spd"] − SPDO` 恒等于 0 ⇒ 四张表全部报"风速RMSE = 0.0000"。
      幸好"RMSE 恰好为 0"是不可能值，一眼就能看出 —— 这正是
      **判据必须含量级**的用处：如果只报"改善了/变差了"，这个错会悄悄留着。
    """
    spd_o = np.hypot(ou, ov)
    spd_m = np.hypot(mu, mv)
    safe = np.maximum(spd_o, 1e-9)
    eu, ev = ou / safe, ov / safe
    du, dv = mu - ou, mv - ov
    d_par = du * eu + dv * ev
    d_perp = -du * ev + dv * eu
    return spd_m, du, dv, d_par, d_perp, eu, ev


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", required=True, help="名称=目录")
    ap.add_argument("--obs", required=True)
    ap.add_argument("--max-lead", type=int, default=6)
    ap.add_argument("--bootstrap", type=int, default=0,
                    help="★ 站点块 bootstrap 的重采样次数（0=不做）。"
                         "`docs/62` 已证：必须按**站点**重采样，"
                         "不能用格点、也不能用原始观测条数")
    ap.add_argument("--seed", type=int, default=20261014)
    ap.add_argument("--per-case", action="store_true",
                    help="★ P1-1：逐案分解 Δ（用来排掉「不同时效观测样本不同」假说）")
    a = ap.parse_args()

    runs = []
    for part in a.runs.split(","):
        nm, _, pth = part.partition("=")
        runs.append((nm.strip(), pth.strip()))
    obs = load_obs(a.obs)
    cases = sorted({os.path.splitext(f)[0] for f in os.listdir(runs[0][1])
                    if f.endswith(".npz")})

    # ── 采样 ────────────────────────────────────────────────────────────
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
        # ★★★ 时效表必须按**「与起报时刻的时差」**建，**不能按「时字符串」**。
        #
        #   我第一版写的是 `tmap = {t[11:13]: k ...}`（用小时数当键），
        #   在 6 h 序列上碰巧全对（起报 00Z ⇒ 时效 == 小时数，1…6 都不越日）。
        #   但在 **24 h 序列**上它会**静默丢掉 T+24**：
        #       时效 24 对应的是**次日 00 时**，时字符串是 `"00"` 而不是 `"24"`
        #       ⇒ 查表 `tmap.get("24")` 取不到 ⇒ 该样本被 `continue` 掉。
        #   更糟的是我加的断言**还通过了** —— 它只检查 `tmap["00"]` 指向最后一个
        #   时刻，而那个"巧合"恰好是真的；错的不是映射，是**查表用的键**。
        #   ⇒ 这正是本项目反复出现的那类错误：**结果对/断言过，但机制错**。
        #
        #   正确做法：`tmap[时效] = 索引`，时效由时刻与起报时刻之差算出。
        import datetime as _dt
        # ★ 两个来源的时刻格式**不同**（这正是原代码只取 `[11:13]` 小时子串的原因）：
        #     序列 times : `2026-09-15_00:00:00`（下划线、带秒）
        #     观测 valid : `2026-09-15 00:00`  （空格、无秒）
        #   ⇒ 写一个**容错解析**，两种都吃。
        def _parse(s):
            s = str(s).strip().replace("_", " ").replace("T", " ")
            for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
                try:
                    return _dt.datetime.strptime(s, f)
                except ValueError:
                    pass
            raise ValueError("认不出的时刻格式：%r" % s)
        def _lead(t):
            return int(round((_parse(t) - _parse(times[0])).total_seconds() / 3600.0))
        tmap = {_lead(t): k for k, t in enumerate(times) if _lead(t) > 0}
        if a.max_lead not in tmap:
            print("  ⚠️ 序列里没有 T+%d 这一档（只有 T+%s）⇒ 分层会缺这一档"
                  % (a.max_lead, ",T+".join(str(x) for x in sorted(tmap))))
        for o in obs:
            # ★★ 不能再用 `o["valid"].startswith(date)` 过滤！
            #   24 h 积分的 **T+24 观测落在次日 00:00**，字面匹配"本案当天"会把
            #   它整条挡掉 ⇒ 分层只到 T+23（实测如此）。
            #   ⇒ 改用**时效范围**判据：时效由"观测时刻 − 本案起报时刻"算出，
            #     `1 ≤ lead ≤ max_lead` 就是正确的接受域（跨天自然涵盖）。
            #     别的日期的观测算出的 lead 会远超范围，仍会被正确排除。
            lead = _lead(o["valid"])
            if lead < 1 or lead > a.max_lead or lead not in tmap:
                continue
            if not (np.isfinite(o["u10"]) and np.isfinite(o["v10"])):
                continue
            ti = tmap[lead]
            mu = {nm: sample(data[nm], "u10", ti, o["lat"], o["lon"]) for nm, _ in runs}
            mv = {nm: sample(data[nm], "v10", ti, o["lat"], o["lon"]) for nm, _ in runs}
            if not all(np.isfinite(x) for x in list(mu.values()) + list(mv.values())):
                continue
            recs.append({"case": c, "sid": o["sid"], "hh": lead,
                         "ou": o["u10"], "ov": o["v10"], "mu": mu, "mv": mv})
    n = len(recs)
    print("配对样本：%d 对（风）" % n)
    if n == 0:
        print("❌ 没有样本")
        return 1
    print("  每站 %s" % {s: sum(1 for r in recs if r["sid"] == s)
                         for s in sorted({r["sid"] for r in recs})})

    OU = np.array([r["ou"] for r in recs])
    OV = np.array([r["ov"] for r in recs])
    SPDO = np.hypot(OU, OV)
    DIRO = wdir(OU, OV)
    print("  观测风速 %.2f~%.2f m/s（中位 %.2f）；静风(<0.5) %d 条；"
          "有向样本(>0.5) %d 条"
          % (SPDO.min(), SPDO.max(), np.median(SPDO),
             int((SPDO < 0.5).sum()), int((SPDO > 0.5).sum())))

    S = {}
    for nm, _ in runs:
        MU = np.array([r["mu"][nm] for r in recs])
        MV = np.array([r["mv"][nm] for r in recs])
        spd, du, dv, dpar, dper, eu, ev = decompose(OU, OV, MU, MV)
        S[nm] = dict(spd=spd, du=du, dv=dv, par=dpar, per=dper, eu=eu, ev=ev,
                     dir=wdir(MU, MV))

    # ── A. 总体分解 —— 判 H1 ────────────────────────────────────────────
    print("\n" + "=" * 100)
    print("A. 矢量误差分解（沿风 / 横风）—— 判 H1")
    print("=" * 100)
    print("%-14s %9s %9s %9s %9s %9s %9s" %
          ("组", "风速RMSE", "风速bias", "矢量RMSE", "沿风RMSE", "横风RMSE", "风向MAE"))
    for nm, _ in runs:
        d = S[nm]
        m = SPDO > 0.5                      # 静风段方向无意义，必须排除
        print("%-14s %9.4f %9.4f %9.4f %9.4f %9.4f %9.1f" %
              (nm, np.sqrt(np.mean((d["spd"] - SPDO) ** 2)),
               np.mean(d["spd"] - SPDO),
               np.sqrt(np.mean(d["du"] ** 2 + d["dv"] ** 2)),
               np.sqrt(np.mean(d["par"] ** 2)), np.sqrt(np.mean(d["per"] ** 2)),
               np.mean(np.abs(ang_diff(d["dir"][m], DIRO[m])))))
    base = runs[0][0]
    print("\n  ★ 两组之差（第二组 − 第一组）：")
    for nm, _ in runs[1:]:
        A, B = S[base], S[nm]
        m = SPDO > 0.5
        print("    %-14s 沿风 %+8.4f | 横风 %+8.4f | 风向MAE %+7.2f度 | 风速 %+8.4f | "
              "矢量 %+8.4f"
              % (nm,
                 np.sqrt(np.mean(B["par"] ** 2)) - np.sqrt(np.mean(A["par"] ** 2)),
                 np.sqrt(np.mean(B["per"] ** 2)) - np.sqrt(np.mean(A["per"] ** 2)),
                 np.mean(np.abs(ang_diff(B["dir"][m], DIRO[m])))
                 - np.mean(np.abs(ang_diff(A["dir"][m], DIRO[m]))),
                 np.sqrt(np.mean((B["spd"] - SPDO) ** 2))
                 - np.sqrt(np.mean((A["spd"] - SPDO) ** 2)),
                 np.sqrt(np.mean(B["du"] ** 2 + B["dv"] ** 2))
                 - np.sqrt(np.mean(A["du"] ** 2 + A["dv"] ** 2))))

    # ── A2. ★ P0-2 站点块 bootstrap 置信区间 ────────────────────────────
    #   ★★ 为什么必须按**站点**重采样（`docs/62`）：
    #     同一个站不同时刻的观测**高度相关**（同一地点、同一仪器、同一天气系统），
    #     把它们当成独立样本会把 CI 严重**低估**。
    #     ⇒ 重采样单位是**站点**（块），不是格点、也不是原始观测条数。
    #   ★ 判读：若 Δ 的 95% CI **跨 0** ⇒ 该 Δ **不可辨**（这是一个可以写进结论的负结果）。
    if a.bootstrap:
        sids = sorted({r["sid"] for r in recs})
        idx_by_sid = {s: np.array([i for i, r in enumerate(recs) if r["sid"] == s])
                      for s in sids}
        rng = np.random.default_rng(a.seed)

        def _dpar(mask):
            v = [np.sqrt(np.mean(S[nm]["par"][mask] ** 2)) for nm, _ in runs]
            return v[-1] - v[0]

        def _boot(mask_full, n=None):
            """按站点重采样 n 次，返回 Δ沿风 的样本分布。"""
            out = []
            for _ in range(n or a.bootstrap):
                pick = rng.choice(sids, size=len(sids), replace=True)
                m = np.zeros(len(recs), bool)
                for s in pick:
                    m[idx_by_sid[s]] = True
                # ★★ 必须与**窗口掩码取交集**！
                #   第一版漏了这一步 ⇒ 无论传哪个窗口，重采样用的都是**全体**记录
                #   ⇒ 四个窗口打出**完全相同**的 CI（[−0.0539,+0.0676]）。
                #   那个"四行一样"就是 bug 的签名 —— 不同掩码不可能给出同一个分布。
                m &= mask_full
                if m.sum() >= 3:
                    out.append(_dpar(m))
            return np.array(out)

        allm = np.ones(len(recs), bool)
        print("\n" + "=" * 100)
        print("A2. ★ 站点块 bootstrap（重采样单位 = **站点**，%d 次，seed=%d）"
              % (a.bootstrap, a.seed))
        print("=" * 100)
        print("  站点块：%s（%d 个）" % (",".join(sids), len(sids)))
        print("  %-14s %8s %10s %20s %8s" % ("窗口", "条数", "Δ沿风", "95% CI", "可辨?"))

        def _report(tag, mask):
            d0 = _dpar(mask)
            bs = _boot(mask)
            lo, hi = np.percentile(bs, [2.5, 97.5])
            okmark = "✅ 是" if (lo > 0 or hi < 0) else "❌ 跨 0"
            print("  %-14s %8d %10.4f   [%+8.4f, %+8.4f] %8s"
                  % (tag, int(mask.sum()), d0, lo, hi, okmark))
            return d0, lo, hi

        _report("T+1…%d 全体" % a.max_lead, allm)
        for lo_l, hi_l in ((1, 6), (1, 9), (10, 20), (21, a.max_lead)):
            m = np.array([lo_l <= r["hh"] <= hi_l for r in recs])
            if m.sum() >= 5:
                _report("T+%d…T+%d" % (lo_l, hi_l), m)
        print("\n  ★ 判读：**跨 0 的档位不可辨**。不要对不可辨的档位下方向性结论 ——")
        print("     `docs/67 §4.1` 就是小样本下方向性翻盘的实例（3 案 CI≈21%）。")

    # ── A3. ★ P1-1 逐案分解：排掉「不同时效的观测样本不同」这个假说 ──────
    #   假说：T+1…6（96 对）与 T+1…24（437 对）用的观测不同 ⇒
    #         观察到的"衰减/变号"可能只是**样本构成**造成的。
    #   检验：把每个窗口的 Δ **逐案**算出来，看两个窗口的差异
    #     (a) 在**每个案上都同向** ⇒ 不是样本构成造成的（假说被排掉）
    #     (b) 只由**少数案驱动** ⇒ 假说成立
    #   ★ 逐案比较是**配对**的（同一批个案），所以不受"个案数不同"影响。
    if a.per_case:
        cases = sorted({r["case"] for r in recs})
        windows = [(1, 6), (1, 9), (10, 20), (21, a.max_lead)]
        # ★★ 补一列**全窗口**（T+1…max_lead）：
        #   6 h 线的"对称口径"用的是它自己的全部窗口；24 h 的对应物是 T+1…24。
        #   原先逐案表只有 (1,6)/(1,9)/(10,20)/(21,max_lead) 四列，**没有全窗口**，
        #   导致 24 h 的逐案分解无法与 6 h 对齐。
        #   只在 max_lead > 6 时追加，避免 6 h 时重复第 1 列。
        if a.max_lead > 6:
            windows.append((1, a.max_lead))
        print("\n" + "=" * 100)
        print("A3. ★ P1-1 逐案分解 —— 排掉「不同时效观测样本不同」假说")
        print("=" * 100)
        print("  %-12s %6s" % ("个案", "条数")
              + "".join("%14s" % ("T+%d…%d" % w) for w in windows))
        percase = {w: [] for w in windows}
        for c_ in cases:
            row, ns = [], 0
            for w in windows:
                # ★★★ 必须**排除静风**（`SPDO > 0.5`）——
                #   静风段的风向无意义，聚合表（下面的 B/C 段）一直是排除的；
                #   但原先逐案表**漏了这个过滤** ⇒ 逐案表的「中位/正负」与
                #   聚合表的「Δ」在**同一份文档里是两种口径**（本项目 `docs/59 §零`
                #   的 −0.0504 与 −0.0102 就是如此）。
                #   ⇒ 用与聚合表**同一掩码**，两张表才可比。
                m = np.array([(r["case"] == c_) and (w[0] <= r["hh"] <= w[1])
                              for r in recs]) & (SPDO > 0.5)
                if m.sum() < 3:
                    row.append(np.nan)
                else:
                    v = [np.sqrt(np.mean(S[nm]["par"][m] ** 2)) for nm, _ in runs]
                    row.append(v[-1] - v[0])
                    percase[w].append(v[-1] - v[0])
                ns = max(ns, int(m.sum()))
            print("  %-12s %6d" % (c_, ns) + "".join(
                "%14s" % ("  --  " if not np.isfinite(x) else "%+.4f" % x) for x in row))
        print("  %-12s %6s" % ("中位", "") + "".join(
            "%+14.4f" % np.nanmedian(percase[w]) if np.isfinite(percase[w]).any()
            else "%14s" % "--" for w in windows))
        # ★ 正负分组：**逐列各自统计**（不能把最后一列的计数复制到每一列 —— 那是误导）
        print("  %-12s %6s" % ("正/负", "") + "".join(
            "%14s" % ("  %d/%d" % (int((np.array([x for x in percase[w] if np.isfinite(x)]) > 0).sum()),
                                   int((np.array([x for x in percase[w] if np.isfinite(x)]) < 0).sum())))
            if any(np.isfinite(x) for x in percase[w]) else "%14s" % "--"
            for w in windows))
        # 关键判据：早窗与中窗**逐案同向**的比例
        e, mid = percase[windows[0]], percase[windows[2]]
        n = min(len(e), len(mid))
        if n:
            agree = sum(1 for i in range(n) if np.isfinite(e[i]) and np.isfinite(mid[i])
                        and np.sign(e[i]) != np.sign(mid[i]))
            print("\n  ★ T+%d…%d 与 T+%d…%d **逐案异号**的个数：%d / %d"
                  % (windows[0][0], windows[0][1], windows[2][0], windows[2][1], agree, n))
            print("    · 异号接近全部 ⇒ 翻转是**每个案都有的系统性行为**（假说被排掉）")
            print("    · 异号远少于一半 ⇒ 翻转**由少数案驱动**（假说成立）")

    # ── B. 按观测风速分段 —— 判 H2 ──────────────────────────────────────
    print("\n" + "=" * 100)
    print("B. 按观测风速分段 —— 判 H2（弱风段是不是变差来源）")
    print("=" * 100)
    print("%-9s %5s" % ("风速段", "条数")
          + "".join("%26s" % ("%s 风速RMSE | 风向MAE" % nm) for nm, _ in runs) + "%12s" % "Δ风速")
    for lo, hi, L in ((0.0, 2.0, "<2 m/s"), (2.0, 4.0, "2-4"),
                      (4.0, 6.0, "4-6"), (6.0, 1e9, ">6")):
        m = (SPDO >= lo) & (SPDO < hi)
        if m.sum() == 0:
            continue
        row = "%-9s %5d" % (L, int(m.sum()))
        vals = []
        for nm, _ in runs:
            d = S[nm]
            r = np.sqrt(np.mean((d["spd"][m] - SPDO[m]) ** 2))
            vals.append(r)
            mm = m & (SPDO > 0.5)
            dm = (np.mean(np.abs(ang_diff(d["dir"][mm], DIRO[mm])))
                  if mm.sum() else float("nan"))
            row += "%26s" % ("%.3f | %.1f" % (r, dm))
        row += "%12.4f" % (vals[-1] - vals[0])
        print(row)

    # ── C. 按站点 —— 判 H4 ──────────────────────────────────────────────
    print("\n" + "=" * 100)
    print("C. 按站点分层 —— 判 H4（变差是否集中在某一个站）")
    print("=" * 100)
    print("%-6s %6s %7s" % ("站", "条数", "海拔m")
          + "".join("%18s" % ("%s 风速RMSE" % nm) for nm, _ in runs) + "%12s" % "Δ")
    for sid in sorted({r["sid"] for r in recs}):
        m = np.array([r["sid"] == sid for r in recs])
        vals = [np.sqrt(np.mean((S[nm]["spd"][m] - SPDO[m]) ** 2)) for nm, _ in runs]
        print("%-6s %6d %7.0f" % (sid, int(m.sum()), ELEV.get(sid, float("nan")))
              + "".join("%18.4f" % v for v in vals) + "%12.4f" % (vals[-1] - vals[0]))

    # ── D. 按预报时效 ───────────────────────────────────────────────────
    # ★★ P0-1（`docs/69`）：分层**必须用沿风分量**，不能只用风速 RMSE。
    #   `docs/62` 已实测 wind10 这个口径**不稳**（站点 3→30 只把 CI 从 19.5% 收到 15.0%），
    #   而沿风分量才稳。原版此处只报风速 RMSE ⇒
    #   `docs/67` 那条"退化随时效衰减"**只有聚合口径支持、分层口径从未验证**。
    #   ⇒ 现在**两列都报**，让两种口径可以对照（不藏任何一个）。
    print("\n" + "=" * 100)
    print("D. 按预报时效 —— 看差异是否随时效变化（侧边界起作用的标志）")
    print("  ★ 主判据 = **沿风分量**（`docs/62`：wind10 不稳、沿风才稳）；风速 RMSE 仅作参考")
    print("=" * 100)
    for tag, key in (("沿风", "par"), ("横风", "per"), ("风速(参考)", "spd")):
        print("\n  ── %s RMSE ──" % tag)
        print("  %-7s %5s" % ("时效", "条数")
              + "".join("%16s" % nm for nm, _ in runs) + "%12s" % "Δ(末−首)")
        for hh in range(1, a.max_lead + 1):
            m = np.array([r["hh"] == hh for r in recs])
            if m.sum() == 0:
                continue
            if key == "spd":
                vals = [np.sqrt(np.mean((S[nm]["spd"][m] - SPDO[m]) ** 2)) for nm, _ in runs]
            else:
                vals = [np.sqrt(np.mean(S[nm][key][m] ** 2)) for nm, _ in runs]
            print("  T+%-5d %5d" % (hh, int(m.sum()))
                  + "".join("%16.4f" % v for v in vals) + "%12.4f" % (vals[-1] - vals[0]))

    # ── E. 凸性检验（回答"为什么分量判定不一致"）────────────────────────
    print("\n" + "=" * 100)
    print("E. ★ 凸性检验：合成风速 RMSE 对**误差取向**有多敏感？")
    print("=" * 100)
    A = S[base]

    def spd_rmse(dpar, dper):
        """把 (dpar, dper) 放回矢量，重建合成风速并算 RMSE。"""
        du = dpar * A["eu"] - dper * A["ev"]
        dv = dpar * A["ev"] + dper * A["eu"]
        return float(np.sqrt(np.mean((np.hypot(OU + du, OV + dv) - SPDO) ** 2)))

    print("  %-34s %14s" % ("误差取向处理", "合成风速RMSE"))
    print("  %-34s %14.4f" % ("原始（沿+横 全保留）", spd_rmse(A["par"], A["per"])))
    print("  %-34s %14.4f" % ("★ 只保留**沿风**分量", spd_rmse(A["par"], np.zeros_like(A["per"]))))
    print("  %-34s %14.4f" % ("★ 只保留**横风**分量", spd_rmse(np.zeros_like(A["par"]), A["per"])))
    for th in (45.0, 90.0, 180.0):
        t = np.deg2rad(th)
        dpar2 = A["par"] * np.cos(t) + A["per"] * np.sin(t)
        dper2 = -A["par"] * np.sin(t) + A["per"] * np.cos(t)
        print("  %-34s %14.4f" % ("整体旋转 %+.0f°" % th, spd_rmse(dpar2, dper2)))
    print("\n  参考：u10 的 RMSE = %.4f，v10 的 RMSE = %.4f（对取向**不敏感**）"
          % (np.sqrt(np.mean(A["du"] ** 2)), np.sqrt(np.mean(A["dv"] ** 2))))

    print("\n★ 判读：")
    print("  · A 段若「横风 RMSE 增大而沿风不变」⇒ **H1 成立（风向问题）**")
    print("  · B 段 Δ 集中在 <2 m/s ⇒ H2；C 段 Δ 集中在某站 ⇒ H4")
    print("  · E 段若「只保留横风」的风速 RMSE ≫「只保留沿风」"
          "⇒ 风速分**主要由横风(风向)驱动**")
    return 0


if __name__ == "__main__":
    sys.exit(main())
