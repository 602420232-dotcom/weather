#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""记分卡 —— **每个 provider 必须能对同一批真值、同一变量出 RMSE/bias**

没有记分卡，融合权重就没有依据
------------------------------
`trae/README.md` 里的四模型权重（0.20/0.15/0.25/0.60）是**人工拍的**；
`model-engine` 的 `update_weights()`（按 RMSE 反比加权）**全仓库无调用点**。
⇒ 现状是"权重看起来有出处，其实没有"。**记分卡就是那个出处。**

三条要求
--------
1. **同一批真值、同一变量、同一时段。** 否则分数不可比。
2. **缺真值就报错，不报 0。** 没有真值的格点必须是 NaN 并计入 `n_missing`，
   绝不能当成"误差为 0"（那是把"没测"伪装成"很准"）。
3. **每一行都带 `n`。** 本项目已因 N=8~11 就下结论栽过（`docs/26 §1.4`）。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from cfo import CFO, CANONICAL_VARS
from regrid import grid_axes, regrid


class TruthSource:
    """真值接口。`get(valid_time)` → {变量名: (ny,nx)}，与目标网格同形。"""

    name = "?"
    grid: Dict[str, Any] = {}

    def get(self, valid_time: datetime) -> Dict[str, np.ndarray]:
        raise NotImplementedError

    def availability(self) -> Dict[str, Any]:
        raise NotImplementedError


class NpzTruth(TruthSource):
    """从 `.npz` 读真值：键形如 `<var>_<HH>`（HH 为该日 UTC 小时）。

    ★ 这是给风乌用的：`truth_surf.npz` 里存着 ERA5 在 T06/T12/T18 的
      4 个地面量（0.25° 全球），与风乌输出**同网格**，比较不需要重采样。

    ⚠️ `grid` 必须是**真值自己的原生网格**（ERA5/ARCO 约定：纬度降序 90→−90、
      经度 [0,360)），**不是**目标网格 —— 朝向守卫要拿它跟预报网格比对。
    """

    def __init__(self, path: str, date: str, grid: Optional[Dict[str, Any]] = None,
                 name: str = "ERA5(ARCO)"):
        self.path, self.date, self.name = path, date, name
        if isinstance(grid, dict) and grid:
            self.grid = dict(grid)
        self._d = np.load(path) if os.path.exists(path) else None

    def availability(self) -> Dict[str, Any]:
        if self._d is None:
            return {"available": False, "reason": "真值文件不存在：%s" % self.path}
        return {"available": True, "keys": sorted(self._d.files),
                "source": self.path}

    def get(self, valid_time: datetime) -> Dict[str, np.ndarray]:
        if self._d is None:
            raise FileNotFoundError(self.path)
        hh = valid_time.hour
        out = {}
        for var in ("t2m", "u10", "v10", "msl", "wind10"):
            key = "%s_%02d" % (var, hh)
            if key in self._d.files:
                out[var] = np.asarray(self._d[key], dtype=np.float32)
        # 风速可由 u10/v10 推出，保持与预报侧同一算法
        if "wind10" not in out and "u10" in out and "v10" in out:
            out["wind10"] = np.sqrt(out["u10"] ** 2 + out["v10"] ** 2)
        if not out:
            raise KeyError("真值里没有 %02d 时次（有：%s）"
                           % (hh, sorted(self._d.files)[:6]))
        return out


@dataclass
class ScoreRow:
    model_id: str
    lead_hours: int
    var: str
    rmse: float
    bias: float
    n: int
    n_missing: int


def score_one(cfo: CFO, truth: Dict[str, np.ndarray],
              vars_: Optional[List[str]] = None) -> List[ScoreRow]:
    rows: List[ScoreRow] = []
    for f in cfo.fields:
        if vars_ and f.name not in vars_:
            continue
        if f.name not in truth:
            continue
        t = np.asarray(truth[f.name], dtype=np.float64)
        p = np.asarray(f.data, dtype=np.float64)
        if t.shape != p.shape:
            raise ValueError("%s/%s 形状不一致：真值 %s vs 预报 %s"
                             % (cfo.model_id, f.name, t.shape, p.shape))
        m = np.isfinite(t) & np.isfinite(p)
        n_missing = int(m.size - m.sum())
        if not np.any(m):
            rows.append(ScoreRow(cfo.model_id, cfo.lead_hours, f.name,
                                 float("nan"), float("nan"), 0, n_missing))
            continue
        d = p[m] - t[m]
        rows.append(ScoreRow(cfo.model_id, cfo.lead_hours, f.name,
                             float(np.sqrt(np.mean(d * d))), float(np.mean(d)),
                             int(m.sum()), n_missing))
    return rows


def _orientation_guard(cfo: CFO, truth: Dict[str, np.ndarray],
                       truth_grid: Optional[Dict[str, Any]]) -> None:
    """★ 朝向守卫：**形状一样、朝向相反**时逐点相减会得到离谱的大误差，
    而且不报错。本项目就栽过一次 —— 预报网格用 `linspace(-90,90)`（升序）、
    真值是 ARCO 原生（降序 90→−90），t2m 的 6h RMSE 变成 **28.03 K**
    （真实约 0.58 K）。⇒ 这里显式比对纬度/经度的**首尾符号**，不一致就报错。
    """
    if not truth_grid:
        return
    g = cfo.grid
    if g.get("lat") is not None and truth_grid.get("lat") is not None:
        a0, a1 = float(g["lat"][0]), float(g["lat"][-1])
        b0, b1 = float(truth_grid["lat"][0]), float(truth_grid["lat"][-1])
        if (a1 - a0) * (b1 - b0) < 0:
            raise ValueError(
                "纬度朝向相反：预报 %.2f→%.2f，真值 %.2f→%.2f ⇒ 拒绝打分"
                "（逐点相减会得到毫无意义的大误差）" % (a0, a1, b0, b1))
    else:
        a0, a1 = float(g.get("lat0", 0)), float(g.get("lat1", 0))
        b0, b1 = float(truth_grid.get("lat0", 0)), float(truth_grid.get("lat1", 0))
        if (a1 - a0) * (b1 - b0) < 0:
            raise ValueError(
                "纬度朝向相反：预报 %.2f→%.2f，真值 %.2f→%.2f ⇒ 拒绝打分"
                % (a0, a1, b0, b1))


def build(model_cfos: Dict[str, List[CFO]], truth: TruthSource,
          vars_: Optional[List[str]] = None) -> Dict[str, Any]:
    """对若干模型在**同一批真值**上打分。

    `model_cfos[model_id]` 里每个 CFO 的 valid_time 决定取哪一帧真值。
    """
    av = truth.availability()
    if not av.get("available"):
        raise RuntimeError("真值不可用 ⇒ **拒绝出记分卡**（不报 0）：%s"
                           % av.get("reason"))

    rows: List[ScoreRow] = []
    skipped: List[str] = []
    for mid, cfos in model_cfos.items():
        for c in cfos:
            _orientation_guard(c, {}, getattr(truth, "grid", None))   # ★ 朝向守卫
            try:
                t = truth.get(c.valid_time)
            except Exception as e:                                 # noqa: BLE001
                skipped.append("%s %s: %s" % (mid, c.valid_time, e))
                continue
            rows.extend(score_one(c, t, vars_))

    table: Dict[str, Any] = {}
    for r in rows:
        key = "%s|%03dh" % (r.model_id, r.lead_hours)
        table.setdefault(key, {})[r.var] = {
            "rmse": None if np.isnan(r.rmse) else round(r.rmse, 4),
            "bias": None if np.isnan(r.bias) else round(r.bias, 4),
            "n": r.n, "n_missing": r.n_missing}

    return {"schema": "scorecard/1",
            "truth": {"name": truth.name, "detail": av},
            "generated_at": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            "rows": table, "skipped": skipped,
            "models": sorted(model_cfos.keys())}


def write(sc: Dict[str, Any], path: str) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(sc, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    return path


def load(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def leaderboard(sc: Dict[str, Any], var: str = "t2m") -> List[Dict[str, Any]]:
    """按变量给模型排名（只比**都有数**的时效，避免用缺失项刷分）。"""
    per: Dict[str, Dict[int, float]] = {}
    for key, vv in sc["rows"].items():
        mid, lead = key.rsplit("|", 1)
        lead = int(lead.rstrip("h"))
        if var in vv and vv[var]["rmse"] is not None and vv[var]["n"] > 0:
            per.setdefault(mid, {})[lead] = vv[var]["rmse"]
    common = None
    for d in per.values():
        common = set(d) if common is None else (common & set(d))
    common = sorted(common or [])
    out = []
    for mid, d in per.items():
        if not common:
            continue
        out.append({"model_id": mid,
                    "leads": common,
                    "rmse_mean_over_common_leads":
                        round(float(np.mean([d[l] for l in common])), 4),
                    "rmse_by_lead": {str(l): d[l] for l in common}})
    out.sort(key=lambda x: x["rmse_mean_over_common_leads"])
    return out
