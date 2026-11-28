#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""build_met_em.py 的垂直插值自检（不需要任何外部数据）

判据设计
--------
1. **解析廓线**：`T = a + b·ln p` 在 log-p 线性插值下**应精确**（插值格式本身是线性的）
2. **端点钳制方向**：风乌的层是**降序**（1000→50 hPa），排序后
   `lns[0]` 对应 50 hPa（模式顶侧）、`lns[-1]` 对应 1000 hPa（地面侧）。
   第一版把这两个名字写反了 —— 行为对但语义错，这里用**非对称廓线**把它钉死：
   若方向搞反，端点值会取到另一端，数值立刻不对。
3. **单调廓线保持单调**：插值不应引入反转
4. **超范围**：高于 50 hPa / 低于 1000 hPa 的目标层分别钳到两端

用法: python tests/test_vinterp.py
"""
from __future__ import annotations

import os
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from build_met_em import vinterp_logp, LEVELS          # noqa: E402

PASS, FAIL = "PASS", "FAIL"
_res = []


def check(name, ok, detail=""):
    _res.append((name, PASS if ok else FAIL, detail))
    print("  [%s] %s%s" % (PASS if ok else FAIL, name, ("  — " + detail) if detail else ""))
    return ok


def main() -> int:
    print("=" * 74)
    print("met_em 垂直插值自检（log-p 线性，风乌 13 层 → met_em 层）")
    print("=" * 74)
    sp = np.array(LEVELS, dtype=np.float64) * 100.0          # Pa，降序
    ny, nx = 3, 4

    # ── 1. 解析廓线精确性 ────────────────────────────────────────────────
    print("\nA. 解析廓线（T = a + b·ln p 在 log-p 线性插值下应精确）")
    # 风乌的 13 层是降序；把它写成 (13, ny, nx)，每格点一条不同的廓线
    a = np.linspace(200.0, 260.0, ny)[:, None] * np.ones((1, nx))
    b = np.linspace(2.0, 6.0, nx)[None, :] * np.ones((ny, 1))
    prof = a[None] + b[None] * np.log(sp)[:, None, None]
    # 目标层：混入层内插值点 + 超范围点
    tgt_levels = [1050e2, 1000e2, 962.5e2, 875e2, 650e2, 100e2, 30e2]   # Pa
    tgt = np.broadcast_to(np.array(tgt_levels)[:, None, None], (len(tgt_levels), ny, nx))
    got = vinterp_logp(prof, sp, tgt)
    for k, p in enumerate(tgt_levels):
        if 100e2 <= p <= 1000e2:
            want = a + b * np.log(p)
            ok = np.allclose(got[k], want, atol=1e-8)
            check("A%d p=%7.1f hPa 精确（层内插值）" % (k, p / 100), ok,
                  "max|Δ|=%.2e" % float(np.max(np.abs(got[k] - want))))

    # ── 2. 端点钳制方向 ─────────────────────────────────────────────────
    print("\nB. ★ 端点钳制方向（风乌层是**降序**，这里把方向钉死）")
    # ★★ 第一版测试**把方向写反了**，四条全红。诊断过程留档：
    #   `LEVELS = [1000, 925, …, 50]` ⇒ `prof[0]` 是 **1000 hPa（地面侧）**、
    #   `prof[-1]` 是 **50 hPa（模式顶侧）**。我却在测试里拿 `prof[-1]` 当
    #   "1000 hPa 的值"去比 ⇒ 差 18.0 K，正好是 `b·ln(1000/50)=3b`（b∈[2,6]）的量级。
    #   **代码是对的（它先 argsort 到升序再取端点），错的是测试。**
    #   ⇒ 与本项目 `validate_physics.py` 开头那句一致：判 FAIL 时**两边都要怀疑**。
    got_lo = vinterp_logp(prof, sp, np.full((1, ny, nx), 1100e2))
    want_lo = prof[0]                       # 1100 hPa 低于风乌底(1000) ⇒ 取 1000 hPa
    check("B1 p=1100 hPa（低于风乌底）⇒ 取 **1000 hPa** 的值",
          np.allclose(got_lo[0], want_lo, atol=1e-10),
          "max|Δ|=%.2e" % float(np.max(np.abs(got_lo[0] - want_lo))))
    got_hi = vinterp_logp(prof, sp, np.full((1, ny, nx), 20e2))
    want_hi = prof[-1]                      # 20 hPa 高于风乌顶(50) ⇒ 取 50 hPa
    check("B2 p=20 hPa（高于风乌顶）⇒ 取 **50 hPa** 的值",
          np.allclose(got_hi[0], want_hi, atol=1e-10),
          "max|Δ|=%.2e" % float(np.max(np.abs(got_hi[0] - want_hi))))
    # ★ 反证：如果方向搞反，B1 会拿到 50 hPa 的值 —— 两者必须差得出来
    check("B3 ★ 反证：1000 hPa 与 50 hPa 的值差异足够大（否则 B1/B2 无鉴别力）",
          float(np.abs(want_lo - want_hi).min()) > 3.0,
          "最小差 %.1f K（= b·ln(1000/50) = 3b，b∈[2,6] ⇒ 6~18 K）"
          % float(np.abs(want_lo - want_hi).min()))

    # ── 3. 单调性保持 ───────────────────────────────────────────────────
    print("\nC. 单调性（温度随高度递减不应被插值破坏）")
    tt = 300.0 - 25.0 * np.log(1000e2 / sp)           # 1000hPa=300K，50hPa=225K
    prof_t = np.broadcast_to(tt[:, None, None], (13, ny, nx)).copy()
    got_t = vinterp_logp(prof_t, sp, np.broadcast_to(sp[:, None, None], (13, ny, nx)))
    # ★ 方向：`argsort(sp)` 把降序的 sp 变成 **50 hPa → 1000 hPa**（自顶向下），
    #   温度沿这个方向应当**递增**。第一版写成"递减"，也是测试的方向错。
    g_asc = got_t[np.argsort(sp)]
    check("C1 自顶(50 hPa)向下(1000 hPa) 温度单调递增",
          bool(np.all(np.diff(g_asc, axis=0) >= -1e-9)),
          "顶 %.1f K → 底 %.1f K（Δ=%+.1f K）"
          % (g_asc[0, 0, 0], g_asc[-1, 0, 0], g_asc[-1, 0, 0] - g_asc[0, 0, 0]))
    check("C2 在风乌自己的层上重采样 == 原值（恒等）",
          np.allclose(got_t, prof_t, atol=1e-9),
          "max|Δ|=%.2e" % float(np.max(np.abs(got_t - prof_t))))

    n_f = sum(1 for _, s, _ in _res if s == FAIL)
    print("\n" + "=" * 74)
    print("汇总: %d PASS / %d FAIL" % (len(_res) - n_f, n_f))
    for n, s, d in _res:
        if s == FAIL:
            print("  ✗ %s: %s" % (n, d))
    print("=" * 74)
    return 1 if n_f else 0


if __name__ == "__main__":
    sys.exit(main())
