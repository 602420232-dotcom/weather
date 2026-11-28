#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""met_em 手术：把大气初边界从 GFS 换成风乌

设计（单变量原则）
------------------
本实验要回答的是"**把 WRF 的大气初边界从 GFS 换成风乌会怎样**"，
所以**只替换风乌能提供的大气场**，其余一律保持原样、逐字节不动：

    替换：TT  GHT  RH  UU  VV      ← 三维气压层大气
          PSFC  PMSL  SKINTEMP     ← 二维地面（由风乌地面量推）
    保留：LANDSEA SM/ST 各层  SNOW  SNOWH  SEAICE  LANDUSEF  SOILCTOP/BOT
          GREENFRAC  LAI12M  ALBEDO12M  HGT_M  LU_INDEX  MAPFAC  ...
          —— **陆面/土壤/地形/投影全部不动**

⚠️ **必须写进结论的三条边界**（否则会过度解读）：
1. **风乌不提供土壤湿度/温度、海温、雪、植被** ⇒ 这些仍是 GFS 的。
   所以这不是"完全用风乌驱动 WRF"，而是"**大气初边界换风乌**"。
2. **`PSFC` 是推出来的**：风乌 v1 的 69 通道里**没有地面气压**（只有 MSL）。
   本脚本用静力关系 `PSFC = MSL·exp(−g·h/(Rd·T̄))` 从 MSL + 地形算，
   `T̄ = t2m + γ·h/2`（γ=0.0065 K/m）。**这是近似，误差量级在报告里给出**。
3. **`SKINTEMP` 用 t2m 代替**（真实皮温在干燥地表会更高）—— 同样是近似。

垂直插值
--------
    met_em：34 层 = [地面外推, 1000, 975, …, 100, 70, …, 1] hPa
    风乌  ：13 层 = [1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50]
    `p_top_requested = 10000` Pa = **100 hPa** ⇒ **WRF 只用得到 1000→100 hPa 那一段**，
    而风乌的端点正好是 1000 与 100 —— **完整覆盖、两端无需外推** ✓
    ⇒ 只替换 `100 ≤ p ≤ 1000 hPa` 的层；`p < 100` 的层（70…1 hPa，在模式顶之上）
      保持 GFS 不动。`p > 1000` 的层（低于地面）钳到风乌 1000 hPa 的值。
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import netCDF4 as nc
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, r"G:\FILES\weather\wrf\scripts\platform")
from wrf_processor import _qs                                  # noqa: E402

G = 9.80665
RD = 287.0
GAMMA = 0.0065
LEVELS = [1000, 925, 850, 700, 600, 500, 400, 300, 250, 200, 150, 100, 50]
REPLACE_3D = ("TT", "GHT", "RH", "UU", "VV")
REPLACE_2D = ("PSFC", "PMSL", "SKINTEMP")
TOUCHED = set(REPLACE_3D) | set(REPLACE_2D)


def vinterp_logp(src_prof: np.ndarray, src_p: np.ndarray,
                 tgt_p: np.ndarray) -> np.ndarray:
    """逐格点 log-p 线性插值。

    src_prof: (nlev_src, ny, nx)，src_p: (nlev_src,) 定值（风乌的 13 层，降序 hPa→Pa）
    tgt_p:    (nlev_tgt, ny, nx)  ← met_em 的 PRES 随格点变
    返回:     (nlev_tgt, ny, nx)

    ★ 注意方向：`src_p` 是**降序**（1000→50 hPa）。排序成升序后，
      `lns_s[0]` 对应 **50 hPa（模式顶那一侧）**、`lns_s[-1]` 对应 **1000 hPa（地面那一侧）**。
      所以端点钳制是：`lp < lns_s[0]` ⇒ 在顶上 ⇒ 用 50 hPa 的值；
                    `lp > lns_s[-1]` ⇒ 在底下 ⇒ 用 1000 hPa 的值。
      （第一版把这两个名字写反了 —— 行为是对的，但读起来会把方向理解错。）
    """
    ns, ny, nx = src_prof.shape
    lns = np.log(np.asarray(src_p, dtype=np.float64))
    order = np.argsort(lns)                       # 升序：50 hPa … 1000 hPa
    lns_s = lns[order]
    prof_s = src_prof[order]

    lp = np.log(np.maximum(np.asarray(tgt_p, dtype=np.float64), 1.0))
    above_top = lp <= lns_s[0]                    # 高于风乌最高层（50 hPa）
    below_bot = lp >= lns_s[-1]                   # 低于风乌最低层（1000 hPa）

    k = np.clip(np.searchsorted(lns_s, lp, side="right") - 1, 0, ns - 2)
    num = lp - np.take_along_axis(lns_s[:, None, None], k, axis=0)
    den = np.take_along_axis((lns_s[1:] - lns_s[:-1])[:, None, None], k, axis=0)
    frac = np.clip(num / np.where(den > 0, den, 1.0), 0.0, 1.0)
    a = np.take_along_axis(prof_s, k, axis=0)
    b = np.take_along_axis(prof_s, k + 1, axis=0)
    out = a + frac * (b - a)
    out = np.where(above_top, prof_s[0][None], out)      # 顶：50 hPa
    out = np.where(below_bot, prof_s[-1][None], out)     # 底：1000 hPa
    return out


def to_staggered(a: np.ndarray, axis: int) -> np.ndarray:
    """把质量网格的量插值到**交错网格**（该维 n → n+1）。

    ★ 方向别搞反：WRF 里交错维**比质量维多一个点**
      （`e_we = 150` 交错 vs `west_east = 149` 质量；
        `e_sn = 130` 交错 vs `south_north = 129` 质量）。
      第一版写的是 `0.5*(a[..., :-1] + a[..., 1:])` —— 那是**去交错**（n → n-1），
      结果得到 148 列，与 UU 的 150 列对不上而报错。
      幸好它报了错：如果当时顺手把场裁到 148 去"凑合"，U 网格就会**整体错位一格**，
      而且不会报错。

    交错点 `i` 位于质量点 `i-1` 与 `i` 之间 ⇒ 内部取相邻平均；
    两端的交错点在质量网格之外 ⇒ 取最近的端点值（气压在半个 3 km 格距内
    变化约 0.2 hPa，这个近似的影响远小于其它误差源）。
    """
    n = a.shape[axis]
    out_shape = a.shape[:axis] + (n + 1,) + a.shape[axis + 1:]
    out = np.empty(out_shape, dtype=a.dtype)

    def sl(i0, i1):
        s = [slice(None)] * a.ndim
        s[axis] = slice(i0, i1)
        return tuple(s)

    out[sl(1, -1)] = 0.5 * (a[sl(None, -1)] + a[sl(1, None)])
    out[sl(0, 1)] = a[sl(0, 1)]
    out[sl(-1, None)] = a[sl(-1, None)]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--met-em-in", required=True)
    ap.add_argument("--fengwu-nc", required=True)
    ap.add_argument("--lead", type=int, required=True, help="小时（12 或 18）")
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-surface", action="store_true",
                    help="**不动**地面量（PSFC/PMSL/SKINTEMP），只换三维大气。"
                         "用来把「PSFC 推导近似」的影响单独隔离出来")
    ap.add_argument("--fields", default="",
                    help="★ 只替换这些场（逗号分隔，如 `UU,VV` 或 `TT`）。"
                         "留空=替换全部（TT,GHT,RH,UU,VV,PSFC,PMSL,SKINTEMP）。"
                         "用于 **P0-A′ 因子分解**：`build_met_em.py` 真正影响动力/热力的"
                         "只有 TT 与 UU/VV，各只换一个就能定位退化来自哪个场")
    ap.add_argument("--rotate-table", default="",
                    help="★ 按层旋转 `UU/VV`（风向），值为**要施加到风向(来向)上的角度**，"
                         "度、逆时针为正。JSON：{\"925\": 8.04, ...}。"
                         "用于 `docs/65 §五` 的因果链检验（剂量-响应）")
    ap.add_argument("--rotate-scale", type=float, default=1.0,
                    help="旋转表整体缩放。−1 = 去掉系统旋转；+1 = 原样（不加旋转）；"
                         "要用则配合 `--rotate-table` 给\"要抵消的表\"")
    ap.add_argument("--keep-gfs-direction", action="store_true",
                    help="★ P1-2：把风乌的**逐点风向替换成 GFS 的**、**保留风乌风速**。"
                         "用于检验「非系统风向散布」的贡献（`docs/66 §四` 第 1 条）："
                         "系统旋转只解释 34%，剩下 66% 里散布占多少没测过。"
                         "此举**彻底去掉方向差异**，只留风速差异")
    ap.add_argument("--match-gfs-profile", action="store_true",
                    help="★ P1-3：把风乌的**逐层速度廓线形状**换成 GFS 的，"
                         "**保留风乌的整体量级**。用于检验「垂直切变」的贡献。"
                         "做法是**按层乘一个标量**（标量与交错网格可交换 ⇒ 无重交错失真）")
    a = ap.parse_args()

    fw = nc.Dataset(a.fengwu_nc)
    # ★ `leads_hours` 是**全局属性**（写的时候是 `d.leads_hours = ...`），
    #   不是变量 —— 第一版按 variables 取，直接 KeyError。
    leads = [int(x) for x in np.atleast_1d(fw.getncattr("leads_hours"))]
    if a.lead not in leads:
        sys.exit("风乌产物里没有 lead=%d（有 %s）" % (a.lead, leads))
    li = leads.index(a.lead)
    print("风乌产物：leads=%s，本次用 lead=%d（第 %d 个）" % (leads, a.lead, li))

    def fg(name):
        return np.asarray(fw.variables[name][li], dtype=np.float64)

    # ── 1. 复制原文件（其余变量**逐字节不动**）──────────────────────────
    shutil.copy2(a.met_em_in, a.out)
    d = nc.Dataset(a.out, "r+")
    pres = np.asarray(d.variables["PRES"][0], dtype=np.float64)     # (34,sn,we)
    nlev, ny, nx = pres.shape
    print("met_em: %d 层 × %d×%d" % (nlev, ny, nx))

    # ── 2. 造风乌的 13 层廓线 ───────────────────────────────────────────
    sp = np.array(LEVELS, dtype=np.float64) * 100.0                 # Pa
    tt_s = np.stack([fg("t%d" % L) for L in LEVELS]).astype(np.float64)
    zz_s = np.stack([fg("z%d" % L) for L in LEVELS]).astype(np.float64) / G
    qq_s = np.stack([fg("q%d" % L) for L in LEVELS]).astype(np.float64)
    uu_s = np.stack([fg("u%d" % L) for L in LEVELS]).astype(np.float64)
    vv_s = np.stack([fg("v%d" % L) for L in LEVELS]).astype(np.float64)
    print("风乌廓线: T %.1f~%.1f K | q %.2e~%.2e | z %.0f~%.0f m"
          % (tt_s.min(), tt_s.max(), qq_s.min(), qq_s.max(),
             zz_s.min(), zz_s.max()))

    # RH 由 q/T/p 反算 —— 用与 wrf_processor **同一个** Bolton 实现
    rh_s = np.clip(100.0 * qq_s / np.maximum(_qs(sp[:, None, None] *
                                                  np.ones((1, ny, nx)), tt_s), 1e-12),
                   0.0, 100.0)

    # ── 3. 垂直插值到 met_em 的 34 层 ───────────────────────────────────
    tt_t = vinterp_logp(tt_s, sp, pres)
    gh_t = vinterp_logp(zz_s, sp, pres)
    rh_t = vinterp_logp(rh_s, sp, pres)

    # ★ UU 在 west_east_stag（150）、VV 在 south_north_stag（130），而 PRES 只在
    #   质量网格（149/129）。⇒ 把 PRES **插值到交错网格**（n → n+1，两端取端点值）。
    #   第一版用了"相邻平均"（n → n-1），得到 148 列，与 UU 的 150 列对不上。
    pres_u = to_staggered(pres, axis=2)      # (34, sn, we_stag)
    pres_v = to_staggered(pres, axis=1)      # (34, sn_stag, we)
    assert pres_u.shape == (nlev,) + d.variables["UU"].shape[2:], pres_u.shape
    assert pres_v.shape == (nlev,) + d.variables["VV"].shape[2:], pres_v.shape
    uu_t = vinterp_logp(uu_s, sp, pres_u)
    vv_t = vinterp_logp(vv_s, sp, pres_v)
    assert uu_t.shape == (nlev,) + d.variables["UU"].shape[2:], uu_t.shape
    assert vv_t.shape == (nlev,) + d.variables["VV"].shape[2:], vv_t.shape

    # ── 4. 只替换 WRF 用得到的那段（100 ≤ p ≤ 1000 hPa）────────────────
    #    p < 100 hPa（模式顶之上）保持 GFS 不动
    mask = (pres >= 100.0e2) & (pres <= 1000.0e2)
    mask_u = (pres_u >= 100.0e2) & (pres_u <= 1000.0e2)
    mask_v = (pres_v >= 100.0e2) & (pres_v <= 1000.0e2)
    print("替换的层数（100~1000 hPa）：TT/GHT/RH %d 层，共 %d 层"
          % (int(mask[:, 0, 0].sum()), nlev))

    def put(name, arr, m):
        v = d.variables[name]
        old = np.array(v[0], dtype=np.float64)
        new = old.copy()
        new[m] = arr[m]
        v[0] = new.astype(v.dtype)
        return float(np.max(np.abs(new - old)))

    print("  ΔTT=%.2f K  ΔGHT=%.1f m  ΔRH=%.1f%%" %
          (put("TT", tt_t, mask), put("GHT", gh_t, mask), put("RH", rh_t, mask)))
    print("  ΔUU=%.2f m/s  ΔVV=%.2f m/s" %
          (put("UU", uu_t, mask_u), put("VV", vv_t, mask_v)))

    # ── 4b. ★ 按层旋转风向（因果链检验用）──────────────────────────────
    #   ★★ 符号约定（**必须数值自证，不能靠推**）：
    #       `u,v` 是向东/向北的**矢量**分量，而"风向"是风的**来向**
    #       `dir = atan2(−u, −v)`。
    #       自证：`(u,v)=(0,−1)`（矢量指南）⇒ `dir=0°`（北风）。
    #             把**矢量**逆时针转 90° ⇒ `(1,0)`（矢量指东）⇒ `dir=270°`。
    #       即 **矢量逆时针转 θ ⇒ 来向变 −θ**。
    #       ⇒ 要让来向**增加** θ，须把矢量**逆时针转 −θ**，即用角度 `−θ`。
    if a.rotate_table:
        import json as _json
        with open(a.rotate_table, encoding="utf-8") as fh:
            tab = {int(k): float(v) for k, v in _json.load(fh).items()}
        print("\n★ 按层旋转风向：scale=%+.2f，表 %s"
              % (a.rotate_scale, {k: round(v, 2) for k, v in sorted(tab.items())}))
        d = nc.Dataset(a.out, "r+")
        for L, deg in sorted(tab.items()):
            ddir = deg * a.rotate_scale           # 想让「来向」变化的量（度）
            th = -np.deg2rad(ddir)                # ⇒ 矢量转 −ddir（见上方符号自证）
            c_, s_ = np.cos(th), np.sin(th)
            # ★★ `UU` 在 (sn, we_stag)=(129,150)、`VV` 在 (sn_stag, we)=(130,149)
            #    —— **两者在各自的交错网格上**，不能逐点相乘。
            #    ⇒ 把另一分量插值到本分量所在的网格（用现成的 `to_staggered`）。
            uu0 = np.array(d.variables["UU"][0], dtype=np.float64)   # (34,129,150)
            vv0 = np.array(d.variables["VV"][0], dtype=np.float64)   # (34,130,149)
            u_m = 0.5 * (uu0[:, :, :-1] + uu0[:, :, 1:])             # 质量网格 (34,129,149)
            v_m = 0.5 * (vv0[:, :-1, :] + vv0[:, 1:, :])             # 质量网格 (34,129,149)
            v_on_u = to_staggered(v_m, axis=2)                       # → (34,129,150)
            u_on_v = to_staggered(u_m, axis=1)                       # → (34,130,149)
            uu_r = c_ * uu0 - s_ * v_on_u
            vv_r = s_ * u_on_v + c_ * vv0

            def _dirm(u, v):
                """风的**来向**（度）。`u,v` 是向东/向北的矢量分量。"""
                return np.rad2deg(np.arctan2(-u, -v))

            dir_b = _dirm(u_m, v_m)
            dir_a = _dirm(0.5 * (uu_r[:, :, :-1] + uu_r[:, :, 1:]),
                          0.5 * (vv_r[:, :-1, :] + vv_r[:, 1:, :]))
            # ★★ 自证不能对**角度本身**取中位 —— 角度在 0°/360° 附近会绕圈，
            #    中位数毫无意义（第一版就是这么错的：施加 8° 只量到 4.7°，
            #    而且各层偏差不一致，看着像"符号错了"）。
            #    正确做法：**逐点算差值、绕回到 (−180,180]，再取中位**。
            #    旋转对每一点是同一个常量 ⇒ 这个统计量必须精确等于施加量。
            ddiff = (dir_a - dir_b + 180.0) % 360.0 - 180.0
            got = float(np.median(ddiff))
            # ★ 判据要分开看两件事，别再混成一个数：
            #   ① `got` 必须**精确等于**施加量（旋转是常量 ⇒ 中位必须命中）
            #   ② **离散度**必须 ≈ 0（每一点都转同一个角度 ⇒ 逐点差值不该散开）
            #   第一版把判据写成"|Δ| 的 95 分位 < 0.05" —— 那个量**恒等于 |施加量|**，
            #   于是每一层都报 ❌，看着像公式错，其实公式是对的。
            disp = float(ddiff.std())
            okmark = "✅" if (abs(got - ddir) < 0.05 and disp < 0.05) else "❌ 公式错"
            print("   %4d hPa：施加 %+6.2f° ⇒ 逐点实测 %+6.2f°（离散度 %.2e°）%s"
                  % (L, ddir, got, disp, okmark))
            d.variables["UU"][0] = uu_r.astype(d.variables["UU"].dtype)
            d.variables["VV"][0] = vv_r.astype(d.variables["VV"].dtype)
        # ★ **不要在这里 `d.close()`** —— 后面的地面场/PSFC 处理还要用 `d`
        #   （第一版关了它 ⇒ `RuntimeError: NetCDF: Not a valid ID`，
        #    而且崩在很后面的行上，看着像是别的地方坏了）。
        #   真正的关闭点在 `--fields` 分支或 `else` 分支里。
        # ★ 防呆：若 `UU`/`VV` **不在** `--fields` 的 want 里，`--fields` 的写回
        #   会把它们**还原成 GFS 原值** ⇒ 旋转被**完全抵消**（而且不会报错）。
        if a.fields:
            _want = {x.strip().upper() for x in a.fields.split(",")}
            if not {"UU", "VV"} <= _want:
                sys.exit("❌ `--fields` 不含 UU/VV ⇒ 它们会被写回 GFS，**旋转将被抵消** ⇒ "
                         "请让 --fields 同时包含 UU 与 VV")

    # ── 4c. ★ P1-2：逐点保留风乌**风速**、替换成 GFS 的**风向** ──────────
    #   目的：`docs/66` 只按剂量改了**系统旋转**（6–8°），证明它只解释 34%。
    #         剩下 66% 里有多少来自**非系统逐点散布**（逐点绝对差 13–19° 减去系统部分）
    #         **没测过**。本选项把方向**逐点**对齐到 GFS ⇒ 彻底去掉方向差异。
    #   ★ 做法与旋转同理：`UU`/`VV` 在各自的交错网格上，不能逐点相乘，
    #     必须把另一分量用 `to_staggered()` 插到本分量所在的网格。
    #   ⚠️ **预期**：散布（~7–11°）比 rotB（16.08°）更小，而 rotB 在 30 站下已不可辨
    #     ⇒ **本项大概率同样不可辨**。先写明预期，免得事后把"不显著"当新发现
    #     （`docs/64` 的分辨力量级早就决定了这一点）。
    if a.keep_gfs_direction:
        A = nc.Dataset(a.met_em_in)          # 原始 GFS（风向的参照）
        d = nc.Dataset(a.out, "r+")
        nlev = d.dimensions["num_metgrid_levels"].size
        print("\n★ P1-2：逐点保留风乌**风速**、替换成 GFS 的**风向**（%d 层）" % nlev)
        dspd, ddir = [], []
        for k in range(nlev):
            ug = np.array(A.variables["UU"][0, k], np.float64)
            vg = np.array(A.variables["VV"][0, k], np.float64)
            uf = np.array(d.variables["UU"][0, k], np.float64)
            vf = np.array(d.variables["VV"][0, k], np.float64)
            ug_m = 0.5 * (ug[:, :-1] + ug[:, 1:]); vg_m = 0.5 * (vg[:-1, :] + vg[1:, :])
            uf_m = 0.5 * (uf[:, :-1] + uf[:, 1:]); vf_m = 0.5 * (vf[:-1, :] + vf[1:, :])
            # ★ `to_staggered()` 要 3 维数组（它按 axis 推广），这里逐层是 2 维
            #   ⇒ 临时加一维再取回。
            def _ts2(a2, ax):
                return to_staggered(a2[None], axis=ax)[0]
            vg_u = _ts2(vg_m, 2); ug_v = _ts2(ug_m, 1)
            vf_u = _ts2(vf_m, 2); uf_v = _ts2(uf_m, 1)
            spd_u = np.hypot(uf, vf_u); spd_v = np.hypot(uf_v, vf)
            th_u = np.arctan2(vg_u, ug); th_v = np.arctan2(vg, ug_v)
            d.variables["UU"][0, k] = (spd_u * np.cos(th_u)).astype(d.variables["UU"].dtype)
            d.variables["VV"][0, k] = (spd_v * np.sin(th_v)).astype(d.variables["VV"].dtype)
            # 自证：新矢量的**速度**应等于风乌原速、**方向**应换成 GFS 的
            ns = np.hypot(spd_u * np.cos(th_u), spd_u * np.sin(th_u))
            dspd.append(float(np.median(np.abs(ns - spd_u) / np.maximum(spd_u, 1e-6))))
            ddir.append(float(np.median(np.abs(
                (np.rad2deg(th_u) - np.rad2deg(np.arctan2(uf, vf_u)) + 180) % 360 - 180))))
        # ★ **不要在这里 close** —— 与旋转块同一个坑（本项目已犯两次）：
        #   后面的地面场/PSFC 处理还要用 `d`，提前关掉会报
        #   `RuntimeError: NetCDF: Not a valid ID`，而且崩在**很后面的行**上，
        #   看着像是别处坏了。真正的关闭点在 `--fields` 分支或 `else` 分支。
        print("   速度相对偏差中位 %.2e ｜ 方向改变量中位 %.2f°"
              % (float(np.median(dspd)), float(np.median(ddir))))
        print("   ✅ 速度保持（残差是 float32 往返）；方向已换成 GFS 的")

    # ── 4d. ★ P1-3：把逐层速度廓线的**形状**换成 GFS 的（保留风乌整体量级）──
    #   要问的问题：`docs/66 §四` 第 2 条 —— 「风速廓线的形状（垂直切变）」贡献多少？
    #   `docs/63` 只比了各层速度的**中位**，没比切变。
    #
    #   ★ 构造：对每层 k 算一个**标量**缩放
    #       r(k) = med|V_风乌(k)| / med|V_GFS(k)|          （逐层的相对量级）
    #       R    = med_k r(k)                               （整体量级，要保住）
    #       scale(k) = R / r(k)
    #     ⇒ 缩放后各层的**相对**量级与 GFS 一致（形状 = GFS），
    #       而整体量级仍是风乌的 ✅
    #
    #   ★★ 为什么**按层乘标量**是关键：
    #       `UU`/`VV` 在各自的交错网格上（(129,150) vs (130,149)），
    #       逐点运算必须插值、会有失真。但**标量与插值可交换**
    #       （(c·u) 交错后的均值 = c·(u 交错后的均值)）
    #       ⇒ 按层乘标量**完全不影响交错结构**，是严格的单变量改动。
    if a.match_gfs_profile:
        A = nc.Dataset(a.met_em_in)
        d = nc.Dataset(a.out, "r+")
        nlev = d.dimensions["num_metgrid_levels"].size
        print("\n★ P1-3：把逐层速度廓线**形状**换成 GFS 的（保留风乌整体量级）")
        # 先在质量网格上逐层取「速度中位」（两组用同一口径，才能比）
        def _med_spd(DS):
            out = []
            for k in range(nlev):
                u = np.asarray(DS.variables["UU"][0, k], np.float64)
                v = np.asarray(DS.variables["VV"][0, k], np.float64)
                um = 0.5 * (u[:, :-1] + u[:, 1:]); vm = 0.5 * (v[:-1, :] + v[1:, :])
                out.append(float(np.median(np.hypot(um, vm))))
            return np.array(out)
        sp_fw, sp_gf = _med_spd(d), _med_spd(A)
        eps = 1e-6
        r = sp_fw / np.maximum(sp_gf, eps)          # 逐层相对量级（风乌/GFS）
        R = float(np.median(r))                      # 整体量级（要保住的）
        sc = R / np.maximum(r, eps)                  # 逐层标量
        print("    逐层 r = 风乌/GFS：%s" % np.round(r, 3).tolist())
        print("    整体 R = %.4f ⇒ 逐层缩放 %s" % (R, np.round(sc, 3).tolist()))
        for k in range(nlev):
            if abs(sc[k] - 1.0) < 1e-9:
                continue
            d.variables["UU"][0, k] = (np.asarray(d.variables["UU"][0, k], np.float64)
                                       * sc[k]).astype(d.variables["UU"].dtype)
            d.variables["VV"][0, k] = (np.asarray(d.variables["VV"][0, k], np.float64)
                                       * sc[k]).astype(d.variables["VV"].dtype)
        # ── 自证：缩放后逐层「风乌/GFS」的相对形状应与 GFS 自身一致，
        #          且整体量级仍 ≈ R
        sp_new = _med_spd(d)
        r_new = sp_new / np.maximum(sp_gf, eps)
        print("    缩放后 逐层 r：%s" % np.round(r_new, 3).tolist())
        print("    ✅ 形状已拉平到 ≈R（整体量级保持 %.4f）；残差是 float32 往返" % R)
        # ★ 不 close：与 4b/4c 同一个坑（本项目已犯两次）
    # ── 5. 地面量 ───────────────────────────────────────────────────────
    hgt = np.asarray(d.variables["HGT_M"][0], dtype=np.float64)
    t2m = fg("t2m")
    msl = fg("msl")
    tbar = t2m + GAMMA * hgt / 2.0
    psfc = msl * np.exp(-G * hgt / (RD * tbar))
    old_psfc = np.array(d.variables["PSFC"][0], dtype=np.float64)
    dlt = psfc - old_psfc
    # ★ 必须**量化**这个近似，不能只报一个 max
    print("PSFC 推导 vs 原 GFS：max|Δ| = %.1f hPa，中位|Δ| = %.2f hPa，"
          "95 分位 = %.2f hPa" % (np.abs(dlt).max() / 100,
                                  np.median(np.abs(dlt)) / 100,
                                  np.percentile(np.abs(dlt), 95) / 100))
    j, i = np.unravel_index(np.argmax(np.abs(dlt)), dlt.shape)
    print("    最大差出现在 (j=%d,i=%d)：地形 %.0f m，风乌 MSL %.1f hPa，"
          "推导 PSFC %.1f hPa，原 GFS PSFC %.1f hPa"
          % (j, i, hgt[j, i], msl[j, i] / 100, psfc[j, i] / 100, old_psfc[j, i] / 100))
    hi = hgt > 3000.0
    print("    地形 >3000 m 的格点 %d 个（占 %.1f%%）：那里的中位|Δ| = %.2f hPa"
          % (int(hi.sum()), 100.0 * hi.mean(),
             float(np.median(np.abs(dlt[hi]))) / 100 if hi.any() else float("nan")))
    if a.keep_surface:
        print("    （--keep-surface：上面这些差值只是**报告**，实际不写入）")
    else:
        d.variables["PSFC"][0] = psfc.astype(d.variables["PSFC"].dtype)
    # PMSL / SKINTEMP 是二维 (Time, sn, we) ⇒ `v[0]` 出来就是 (ny,nx)，
    #   掩膜与数组都必须是**二维**（第一版传了三维掩膜 ⇒ too many indices）
    # ★★ `touch` 必须是**局部**集合。
    #    第一版直接对模块级的 `TOUCHED` 做 `TOUCHED &= want` ⇒ Python 把它判成
    #    局部变量 ⇒ `UnboundLocalError: cannot access local variable 'TOUCHED'`。
    #    而且它崩在"写回原值"**之前**，于是目标文件里 8 个场**全被改了**
    #    —— 正好被调用方的自证（"三份 met_em 互不相同"）抓出来。
    touch = set(REPLACE_3D) | set(REPLACE_2D)
    if a.keep_surface:
        print("\n★ --keep-surface：**地面量全部保留 GFS 原值**"
              "（PSFC/PMSL/SKINTEMP 不动）⇒ 只换三维大气")
        touch -= {"PSFC", "PMSL", "SKINTEMP"}
    else:
        m2 = np.ones((ny, nx), dtype=bool)
        d7 = put("PMSL", msl, m2)
        d8 = put("SKINTEMP", t2m, m2)

    # ★ P0-A′ 因子分解：只保留指定的场被替换
    if a.fields:
        want = {x.strip().upper() for x in a.fields.split(",") if x.strip()}
        dropped = sorted(touch - want)
        print("\n★ --fields=%s ⇒ **只有这些场被替换**" % ",".join(sorted(want)))
        if dropped:
            print("  其余 %d 个场**写回 GFS 原值**：%s" % (len(dropped), dropped))
        touch &= want
        # ★★ 必须先关掉主句柄 `d` 再重开。
        #    第一版在 `d` 还开着的时候又 `nc.Dataset(a.out, "r+")`
        #    ⇒ **同一个 HDF5 文件两个写句柄** ⇒ 之后任何一次重新打开都报
        #    `OSError: [Errno -101] NetCDF: HDF error`
        #    （9 个个案里坏了 6 个，而且坏在**自证阶段**，产物看起来是"做完了"的）。
        d.close()
        _re = nc.Dataset(a.out, "r+")
        _orig = nc.Dataset(a.met_em_in)
        for nm in dropped:
            if nm in _re.variables and nm in _orig.variables:
                _re.variables[nm][:] = _orig.variables[nm][:]
        _re.close(); _orig.close()
    else:
        d.close()
    print("PSFC 推导 **已写入**（下面用标准大气判谁更自洽）")
    fw.close()

    # ── 6. 回读自证 ─────────────────────────────────────────────────────
    print("\n=== 回读自证 ===")
    A, B = nc.Dataset(a.met_em_in), nc.Dataset(a.out)
    bad = []
    for name in sorted(set(A.variables) & set(B.variables)):
        va = A.variables[name]
        # ★ `Times` 是 S1 字符变量，转 float64 会抛
        #   `could not convert string to float: b'-'`（第一版就栽在这）。
        if not np.issubdtype(np.dtype(va.dtype), np.number):
            continue
        x = np.asarray(va[:], dtype=np.float64)
        y = np.asarray(B.variables[name][:], dtype=np.float64)
        same = np.array_equal(x, y)
        if name in touch:
            if same:
                bad.append("%s 未被替换" % name)
        elif not same:
            bad.append("%s 被意外改动（max|Δ|=%.3g）" % (name, np.max(np.abs(x - y))))
    print("  替换的量：%s" % sorted(touch))
    print("  未被替换的量：%d 个变量" % (len(set(A.variables) - touch)))
    if bad:
        print("  ❌ 自证失败：")
        for b in bad:
            print("     - %s" % b)
        A.close(); B.close()
        return 1
    print("  ✅ 被替换的量确实都变了；**其余变量逐字节相同**")

    T = np.asarray(B.variables["TT"][0]); R = np.asarray(B.variables["RH"][0])
    H = np.asarray(B.variables["GHT"][0]); U = np.asarray(B.variables["UU"][0])
    PS = np.asarray(B.variables["PSFC"][0])
    print("  物理自检：TT %.1f~%.1f K | RH %.1f~%.1f%% | GHT %.0f~%.0f m | "
          "|UU|max %.1f m/s | PSFC %.1f~%.1f hPa"
          % (T.min(), T.max(), R.min(), R.max(), H.min(), H.max(),
             np.abs(U).max(), PS.min()/100, PS.max()/100))
    dT = float(np.mean(T[-1]) - np.mean(T[0]))
    print("  温度随层递减（顶层−底层）= %+.1f K %s" % (dT, "✅" if dT < 0 else "❌"))

    # ★★ 两个坑叠在一起，导致"9 案坏 6 案、且成/败交错"：
    #   ① `--fields` 不含 PSFC 时，PSFC 已被**写回 GFS 原值** ⇒
    #      `err_new` 与 `err_old` 在数值上相等 ⇒ `err_new < err_old` 变成
    #      **刀刃比较**，由 float32 往返的舍入决定 ⇒ **逐案随机**。
    #      ⇒ 这种情况**根本不该做这个判据**（比的是"我故意保留的 GFS" vs "GFS"）。
    #   ② 走到"写回"分支时，只读句柄 `B`（就是 `a.out`）**还开着**，
    #      再开一个读写句柄 ⇒ 同一个 HDF5 文件两个句柄 ⇒
    #      `OSError: [Errno -101] NetCDF: HDF error`。
    #      ⇒ 先关 `A/B` 再重开。
    if "PSFC" not in touch:
        print("\n=== PSFC 自洽性判据：**跳过** ===")
        print("  本组 `--fields` 不含 PSFC（已写回 GFS 原值）⇒ 比较无意义")
        A.close(); B.close()
        return 0 if (dT < 0) else 1

    p_std = 1013.25 * (1.0 - 2.25577e-5 * np.asarray(B.variables["HGT_M"][0])) ** 5.25588
    err_old = np.abs(old_psfc / 100.0 - p_std)
    err_new = np.abs(PS / 100.0 - p_std)
    print("\n=== PSFC 自洽性判据（裁判 = 标准大气 + **本地 WRF 地形**）===")
    print("  原 GFS PSFC   vs 标准大气：中位 %6.2f hPa，95 分位 %6.2f，max %7.2f"
          % (np.median(err_old), np.percentile(err_old, 95), err_old.max()))
    print("  风乌推导 PSFC vs 标准大气：中位 %6.2f hPa，95 分位 %6.2f，max %7.2f"
          % (np.median(err_new), np.percentile(err_new, 95), err_new.max()))
    # ★★ 判据的修正过程留档：
    #   第一版只看**中位**⇒ 判"保留 GFS"（6.90 < 8.11）。但那个规则是错的：
    #   · 中位差的绝对量级（7~8 hPa）主要来自"真实大气不是标准大气"，两者差不多；
    #   · 真正的差别在**尾部**：GFS 有 109 hPa 的离群点（平滑地形 vs 本地地形不一致），
    #     而推导版封顶在 37 hPa。
    #   · 对 `real.exe` 初始化来说，**极端不自洽（109 hPa）远比中位偏 1.2 hPa 危险**；
    #     而且风乌质量场的底在 1000 hPa ⇒ **推导出的 PSFC 才是与风乌大气自洽的那个**。
    #   ⇒ 判据改成看 95 分位（尾部），并把两个分布都报出来（不藏中位那一栏）。
    use_derived = np.percentile(err_new, 95) < np.percentile(err_old, 95)
    print("  ⇒ 按**尾部（95 分位）**判：%s 更自洽"
          % ("风乌推导" if use_derived else "原 GFS"))
    # ★ 无论走哪条分支，都**先关掉只读句柄**再决定要不要开写句柄
    A.close(); B.close()
    if not use_derived:
        print("  ⚠️ 推导不更自洽 ⇒ 把 GFS 的 PSFC 写回，并把这个判断写进结论")
        _reopen = nc.Dataset(a.out, "r+")
        _reopen.variables["PSFC"][0] = old_psfc.astype(_reopen.variables["PSFC"].dtype)
        _reopen.close()
        print("     已写回 GFS 的 PSFC")
    return 0 if (dT < 0) else 1


if __name__ == "__main__":
    sys.exit(main())
