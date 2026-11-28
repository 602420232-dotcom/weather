#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""共享重网格化 —— **模型层的公共件，不是每家 adapter 各写一份**

为什么必须是共享件
------------------
风乌是 0.25° 全球、WRF 是 3 km 成都域、CMA 产品又是别的网格。
若每家 adapter 自己写插值，就会出现"同一份融合场里三套插值口径"，
而且**没人能说清哪个是对的**。

★ 经度约定是这里最容易出错的地方，本层显式处理：
    FengWu **v1** 经度是 **[0, 360]**（721×1440，0.25°）
    FengWu **GHR** 经度是 **[-180, 180]**（2001×4000，0.09°）
    WRF/CMA 多为 **[0, 360]** 或区域坐标
  二者混用会**静默取到地球另一侧的数据**（不报错，只是全错）。
  ⇒ 统一在入口做 `normalize_lon()`，并在 regrid 内部用**环形缠绕**索引，
    这样 `[0,360]` 与 `[-180,180]` 都能正确工作。

★ 插值方法按变量类型分派（`METHOD_BY_VAR`）：
    风/温/湿 —— **双线性**（场量，可平滑）
    降水/通量 —— **守恒**（强度量，平滑会造出/抹掉水量）
  别把两者混用。
"""
from __future__ import annotations

from typing import Dict, Tuple

import numpy as np

# 强度量必须守恒（面积加权），场量用双线性
METHOD_BY_VAR: Dict[str, str] = {
    "tp": "conservative",
    "t2m": "bilinear", "u10": "bilinear", "v10": "bilinear",
    "msl": "bilinear", "sp": "bilinear", "wind10": "bilinear",
    "z": "bilinear", "q": "bilinear", "t": "bilinear",
    "u": "bilinear", "v": "bilinear",
}


def normalize_lon(lon: np.ndarray, convention: str = "auto") -> np.ndarray:
    """把经度统一到 [-180, 180)。`convention` 只为显式声明，结果一致。"""
    lon = np.asarray(lon, dtype=np.float64)
    out = ((lon + 180.0) % 360.0) - 180.0
    # -180 与 180 视为同一条经线，统一取 -180
    out[np.isclose(out, 180.0)] = -180.0
    return out


def _bracket(axis: np.ndarray, targets: np.ndarray,
             wrap: bool = False) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """求 targets 在 axis 中的包围区间与线性权重。

    返回 (i0, i1, w)：value = (1-w)*axis[i0] + w*axis[i1]。
    `wrap=True` 时把越界的一端环到另一端（经度用）。
    """
    a = np.asarray(axis, dtype=np.float64)
    t = np.asarray(targets, dtype=np.float64)
    if a.size < 2:
        raise ValueError("坐标轴至少要有 2 个点")
    asc = a[0] <= a[-1]
    if not asc:
        a = a[::-1]
    n = a.size
    i1 = np.searchsorted(a, t, side="left")
    i1 = np.clip(i1, 1, n - 1)
    i0 = i1 - 1
    span = a[i1] - a[i0]
    w = np.where(span > 0, (t - a[i0]) / np.where(span > 0, span, 1.0), 0.0)
    if wrap:
        # 超出 [a0, a[-1]] 的目标点：环到另一端并线性外推
        over = t > a[-1]
        under = t < a[0]
        if np.any(over):
            period = 360.0
            t2 = t[over] - period
            i1o = np.clip(np.searchsorted(a, t2, side="left"), 1, n - 1)
            i0o = i1o - 1
            so = a[i1o] - a[i0o]
            wo = np.where(so > 0, (t2 - a[i0o]) / np.where(so > 0, so, 1.0), 0.0)
            i0[over], i1[over], w[over] = i0o, i1o, wo
        if np.any(under):
            period = 360.0
            t2 = t[under] + period
            i1u = np.clip(np.searchsorted(a, t2, side="left"), 1, n - 1)
            i0u = i1u - 1
            su = a[i1u] - a[i0u]
            wu = np.where(su > 0, (t2 - a[i0u]) / np.where(su > 0, su, 1.0), 0.0)
            i0[under], i1[under], w[under] = i0u, i1u, wu
    # 若原轴是降序，索引反一下
    if not asc:
        i0, i1 = n - 1 - i0, n - 1 - i1
    return i0, i1, w


def _sorted_lon(f: np.ndarray, slon: np.ndarray):
    """★ 归一化后的经度轴**不单调**：`[0,0.25,…,179.75, -180,…, -0.25]`。
    而 `searchsorted` 要求单调 ⇒ 必须先排序，并**把同一置换施加到场数据上**。

    这是本层最容易错的一处：第一版没排序，`searchsorted` 在非单调数组上
    给出无意义的结果 —— 表现为"经度环绕失效"，**不报错、只是取到错的地方**
    （判据 C2 实得 cos(1°) 而期望 cos(104°)）。
    """
    order = np.argsort(slon)
    if not np.array_equal(order, np.arange(order.size)):
        return np.ascontiguousarray(f[:, order]), np.ascontiguousarray(slon[order])
    return f, slon


def regrid_bilinear(field: np.ndarray,
                    src_lat: np.ndarray, src_lon: np.ndarray,
                    dst_lat: np.ndarray, dst_lon: np.ndarray,
                    lon_wrap: bool = True) -> np.ndarray:
    """双线性重网格。纬度须为 1-D 升/降序，经度按行常数（规则网格）。"""
    f = np.asarray(field, dtype=np.float64)
    if f.ndim != 2:
        raise ValueError("只支持二维场，实得 %s" % (f.shape,))
    slat = np.asarray(src_lat, dtype=np.float64).ravel()
    slon = np.asarray(src_lon, dtype=np.float64).ravel()
    dlat = np.asarray(dst_lat, dtype=np.float64).ravel()
    dlon = np.asarray(dst_lon, dtype=np.float64).ravel()
    if f.shape != (slat.size, slon.size):
        raise ValueError("场形状 %s 与坐标 (%d,%d) 不符"
                         % (f.shape, slat.size, slon.size))

    # ★ 经度：归一化 → 排序（含数据置换）→ 再插值
    f = np.where(np.isfinite(f), f, 0.0)
    f, slon = _sorted_lon(f, normalize_lon(slon))
    dlon = normalize_lon(dlon)

    y0, y1, wy = _bracket(slat, dlat, wrap=False)
    x0, x1, wx = _bracket(slon, dlon, wrap=lon_wrap)

    row0 = (1 - wx)[None, :] * f[:, x0] + wx[None, :] * f[:, x1]
    out = (1 - wy)[:, None] * row0[y0, :] + wy[:, None] * row0[y1, :]
    return out.astype(np.float32)


def regrid_conservative(field: np.ndarray,
                        src_lat: np.ndarray, src_lon: np.ndarray,
                        dst_lat: np.ndarray, dst_lon: np.ndarray,
                        lon_wrap: bool = True) -> np.ndarray:
    """守恒重网格（面积加权），用于降水/通量这类**强度量**。

    做法：把每个目标格点当作以它为中心的盒，按**球面面积**加权平均源格点。
    比双线性慢，但不会凭空造出/抹掉水量。
    """
    f = np.asarray(field, dtype=np.float64)
    slat = np.asarray(src_lat, dtype=np.float64).ravel()
    slon = np.asarray(src_lon, dtype=np.float64).ravel()
    dlat = np.asarray(dst_lat, dtype=np.float64).ravel()
    dlon = np.asarray(dst_lon, dtype=np.float64).ravel()

    # ★ 与双线性同一条修：归一化后必须排序（含数据置换）
    f = np.where(np.isfinite(f), f, 0.0)
    f, slon = _sorted_lon(f, normalize_lon(slon))
    dlon = normalize_lon(dlon)

    # 目标格点间距（度）的中位数，作为盒半宽
    ddy = np.median(np.abs(np.diff(dlat))) if dlat.size > 1 else 0.25
    ddx = np.median(np.abs(np.diff(dlon))) if dlon.size > 1 else 0.25

    # 每个源格点的球面面积权重 ∝ cos(lat)
    w_src = np.cos(np.deg2rad(slat))[:, None] * np.ones((1, slon.size))

    out = np.empty((dlat.size, dlon.size), dtype=np.float32)
    for j, la in enumerate(dlat):
        my = np.abs(slat - la) <= ddy
        if not np.any(my):
            my = np.zeros_like(slat, dtype=bool)
            my[np.argmin(np.abs(slat - la))] = True
        for i, lo in enumerate(dlon):
            d = np.abs(((slon - lo + 180.0) % 360.0) - 180.0)
            mx = d <= ddx
            if not np.any(mx):
                mx = np.zeros_like(slon, dtype=bool)
                mx[np.argmin(d)] = True
            sub = f[np.ix_(np.flatnonzero(my), np.flatnonzero(mx))]
            ww = w_src[np.ix_(np.flatnonzero(my), np.flatnonzero(mx))]
            out[j, i] = float(np.sum(sub * ww) / max(np.sum(ww), 1e-30))
    return out


def regrid(field: np.ndarray, var: str,
           src_lat: np.ndarray, src_lon: np.ndarray,
           dst_lat: np.ndarray, dst_lon: np.ndarray,
           method: str = "", lon_wrap: bool = True) -> np.ndarray:
    """按变量类型的默认方法分派。**这是模型层对外只暴露的一个入口。**"""
    m = method or METHOD_BY_VAR.get(var, "bilinear")
    if m == "conservative":
        return regrid_conservative(field, src_lat, src_lon, dst_lat, dst_lon, lon_wrap)
    if m == "bilinear":
        return regrid_bilinear(field, src_lat, src_lon, dst_lat, dst_lon, lon_wrap)
    raise ValueError("未知插值方法 %r（只支持 bilinear / conservative）" % (m,))


def sample_curvilinear(field: np.ndarray, lat2d: np.ndarray, lon2d: np.ndarray,
                       tlat, tlon, iters: int = 8) -> np.ndarray:
    """在**曲线网格**上按经纬度取点（「曲线源 → 任意点」，与 `regrid_points` 方向相反）。

    为什么需要单独一个函数
    ----------------------
    `regrid_points` 做的是「**规则**源网格 → 任意目标点」，它内部依赖源网格可分离
    （用一维 `searchsorted`）。而这里要做的是**反过来**：WRF 的场在 Lambert
    曲线网格上（129×149，经纬度都是二维的），要把站点经纬度映射回网格下标。
    ★ 本项目实测 `XLONG_M` 偏离"只随 i 变" 最大 0.117°（≈4 个格点）
      ⇒ **不能**把 WRF 网格当成规则经纬网去 `searchsorted`，否则站点会落到错的格点。

    做法
    ----
    1. 先取最近的格点定位候选单元（曲线网格上这步必须用二维距离，不能用一维轴）
    2. 在该单元内用**双线性反解**（牛顿迭代）求出单元内坐标 (s,t)
    3. 用 (s,t) 对场做双线性插值

    自证：`sample_curvilinear(f, lat2d, lon2d, lat2d[j,i], lon2d[j,i])` 应精确等于
    `f[j,i]`（见 `tests/test_model_layer.py` 的 C10）。
    """
    f = np.asarray(field, dtype=np.float64)
    la = np.asarray(lat2d, dtype=np.float64)
    lo = np.asarray(lon2d, dtype=np.float64)
    if f.shape != la.shape:
        raise ValueError("场与经纬网格形状不一致：%s vs %s" % (f.shape, la.shape))
    ny, nx = la.shape
    tl = np.atleast_1d(np.asarray(tlat, dtype=np.float64)).ravel()
    to = np.atleast_1d(np.asarray(tlon, dtype=np.float64)).ravel()
    out = np.full(tl.shape, np.nan)

    # ★★ 候选单元不能只取 (j0−1, i0−1)。
    #    实测反例（tests 的 C11）：目标点是格点 (5,5) 与 (5,6) 的中点，
    #    最近格点是 (5,5) ⇒ 旧写法取单元 (4,4)，而**目标点在该单元之外**，
    #    (s,t) 被 clip 到 (1,1) ⇒ **静默返回了角点值 fld[5,5]**（509.99 而非 510.045）。
    #    这类错误不会报错，只会让站点采样系统性偏向最近的格点。
    #    ⇒ 在最近点周围的 4 个单元里逐个试，**取解落在单元内的那个**。
    for k in range(tl.size):
        dla = la - tl[k]
        dlo = ((lo - to[k] + 180.0) % 360.0) - 180.0
        d2 = dla * dla + (dlo * np.cos(np.deg2rad(tl[k]))) ** 2
        j0, i0 = np.unravel_index(np.argmin(d2), d2.shape)
        tgt = np.array([tl[k], to[k]])

        best = None                     # (残余, 值)
        for dj in (-1, 0):
            for di in (-1, 0):
                j = int(np.clip(j0 + dj, 0, ny - 2))
                i = int(np.clip(i0 + di, 0, nx - 2))
                P00 = np.array([la[j, i], lo[j, i]])
                P01 = np.array([la[j, i + 1], lo[j, i + 1]])
                P10 = np.array([la[j + 1, i], lo[j + 1, i]])
                P11 = np.array([la[j + 1, i + 1], lo[j + 1, i + 1]])
                s, t = 0.5, 0.5
                for _ in range(iters):
                    P = ((1 - s) * (1 - t) * P00 + s * (1 - t) * P01
                         + (1 - s) * t * P10 + s * t * P11)
                    dPds = (1 - t) * (P01 - P00) + t * (P11 - P10)
                    dPdt = (1 - s) * (P10 - P00) + s * (P11 - P01)
                    try:
                        ds, dt = np.linalg.solve(np.array([dPds, dPdt]).T, tgt - P)
                    except np.linalg.LinAlgError:
                        break
                    s += float(ds)
                    t += float(dt)
                    if abs(ds) < 1e-10 and abs(dt) < 1e-10:
                        break
                # 解在单元内 ⇒ 直接用（这是"目标点确实落在这个单元里"的判据）
                inside = (-1e-6 <= s <= 1 + 1e-6) and (-1e-6 <= t <= 1 + 1e-6)
                sc, tc = float(np.clip(s, 0.0, 1.0)), float(np.clip(t, 0.0, 1.0))
                P = ((1 - sc) * (1 - tc) * P00 + sc * (1 - tc) * P01
                     + (1 - sc) * tc * P10 + sc * tc * P11)
                resid = float(np.hypot(*(tgt - P)))
                val = ((1 - sc) * (1 - tc) * f[j, i] + sc * (1 - tc) * f[j, i + 1]
                       + (1 - sc) * tc * f[j + 1, i] + sc * tc * f[j + 1, i + 1])
                if inside:
                    best = (resid, val)
                    break
                if best is None or resid < best[0]:
                    best = (resid, val)
            if best is not None and best[0] < 1e-9:
                break
        out[k] = best[1] if best is not None else np.nan
    return out


def regrid_points(field: np.ndarray,
                  src_lat: np.ndarray, src_lon: np.ndarray,
                  tlat2d: np.ndarray, tlon2d: np.ndarray,
                  lon_wrap: bool = True) -> np.ndarray:
    """★ 目标坐标是**二维（曲线网格）**时的双线性插值 —— WRF 的 Lambert 域必须用这个。

    为什么不能拿"第 0 列 / 第 0 行"当经纬轴
    ----------------------------------------
    本项目成都域实测（`MAP_PROJ=1`，Lambert，129×149）：
        `XLAT_M`  偏离"只随 j 变" 最大 **0.030°**（≈3.3 km，**正好一个格点**）
        `XLONG_M` 偏离"只随 i 变" 最大 **0.117°**（≈11 km，**约 4 个格点**）
    ⇒ 若按可分离网格处理，**经度方向会有最多 4 个格点的位置误差**。
      这个量级足以把成都西侧龙门山的陡坡平移到盆地里 —— 不报错，只是全错。

    源网格是规则的（风乌 0.25° 全球），目标任意 ⇒ 直接在目标点上求值即可。
    """
    f = np.asarray(field, dtype=np.float64)
    if f.ndim != 2:
        raise ValueError("只支持二维场，实得 %s" % (f.shape,))
    slat = np.asarray(src_lat, dtype=np.float64).ravel()
    slon = np.asarray(src_lon, dtype=np.float64).ravel()
    f = np.where(np.isfinite(f), f, 0.0)
    f, slon = _sorted_lon(f, normalize_lon(slon))

    tla = np.asarray(tlat2d, dtype=np.float64)
    tlo = normalize_lon(np.asarray(tlon2d, dtype=np.float64))
    shape = tla.shape
    tla_f, tlo_f = tla.ravel(), tlo.ravel()

    y0, y1, wy = _bracket(slat, tla_f, wrap=False)
    x0, x1, wx = _bracket(slon, tlo_f, wrap=lon_wrap)

    top = (1.0 - wx) * f[y0, x0] + wx * f[y0, x1]
    bot = (1.0 - wx) * f[y1, x0] + wx * f[y1, x1]
    out = (1.0 - wy) * top + wy * bot
    return out.reshape(shape).astype(np.float32)


def regrid_to_curvilinear(field: np.ndarray, var: str,
                          src_lat: np.ndarray, src_lon: np.ndarray,
                          tlat2d: np.ndarray, tlon2d: np.ndarray) -> np.ndarray:
    """曲线目标网格的入口。强度量在曲线网格上暂不支持守恒插值 ⇒ **显式报错**，
    不静默降级成双线性（那会把降水平滑掉，而且没人知道）。"""
    if METHOD_BY_VAR.get(var, "bilinear") == "conservative":
        raise ValueError(
            "%s 是强度量，需要守恒插值；曲线目标网格上尚未实现 ⇒ "
            "拒绝静默降级为双线性" % var)
    return regrid_points(field, src_lat, src_lon, tlat2d, tlon2d)


def grid_axes(grid: Dict) -> Tuple[np.ndarray, np.ndarray]:
    """从 CFO 的 grid 描述造出 1-D 经纬轴（格点中心）。

    ★ 优先用显式数组：WRF 域在 Lambert 投影下**不是**规则经纬网，
      用 lat0/lat1 线性内插会引入系统性位置误差。
      ⇒ 允许 grid 里直接带 `lat`/`lon` 数组（信息不丢），
        只有拿到规则盒描述时才退回线性内插。
    """
    if grid.get("lat") is not None and grid.get("lon") is not None:
        return (np.asarray(grid["lat"], dtype=np.float64).ravel(),
                np.asarray(grid["lon"], dtype=np.float64).ravel())
    ny, nx = int(grid["ny"]), int(grid["nx"])
    lat = np.linspace(float(grid["lat0"]), float(grid["lat1"]), ny)
    lon = np.linspace(float(grid["lon0"]), float(grid["lon1"]), nx)
    return lat, lon
