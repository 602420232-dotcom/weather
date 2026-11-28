#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CFO —— Canonical Forecast Object（统一预报对象）

这一层存在的唯一理由
--------------------
现在有四个模型服务，**四套格式**（NetCDF / JSON 嵌套 / 随机 dict），
下游（融合 → CNN → U-Net → 风险场 → 路径规划）被迫理解四种格式。
**格式统一必须发生在模型层内部，不能泄漏到下游。**

三条硬规则（都是被本项目的事故换来的）
------------------------------------
1. **`config_hash` 是刚需。** 本项目已因"这份 `gts_omb_oma_01` 是哪次跑的"栽过一次
   （`docs/26 §1.4`：同名文件被同配置的另一次运行覆盖，文档百分比再也复现不出来）。
   ⇒ 每一份产物必须能回答"你是用哪一版配置跑出来的"。
2. **`data_source` 必须显式**，取值 `real` / `fixture` / `unavailable`。
   **禁止用 `np.random` 或硬编码常量兜底** —— `fenglei-service` 每个端点返回
   `np.random.normal` 却自称 "current analysis"，就是反面教材。
3. **`valid` 与 `lead_hours` 的基准必须自明。**
   `services/fengwu-service` 里 `lead_hours=(i+1)*6` 在
   「input_0h=input1、input_6h=input2」的前提下才对；若把 `input_0h` 读成
   "起报时刻 T" 就**整体差 6 小时**。⇒ CFO 里同时存 `init_time`（起报时刻）
   与 `first_valid_time`，并由校验器强制 `valid_time = init_time + lead_hours`。
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

SCHEMA_VERSION = "cfo/1"

# 变量名 → (CF 标准名, 单位)。**只允许在这张表里的名字进 CFO**，
# 避免各 provider 自创命名（"temperature" / "temp" / "T2" 混用）。
CANONICAL_VARS: Dict[str, Dict[str, str]] = {
    "t2m":      {"cf": "air_temperature",                 "units": "K",     "level": "2m"},
    "u10":      {"cf": "eastward_wind",                   "units": "m s-1", "level": "10m"},
    "v10":      {"cf": "northward_wind",                  "units": "m s-1", "level": "10m"},
    "msl":      {"cf": "air_pressure_at_mean_sea_level",  "units": "Pa",    "level": "msl"},
    "sp":       {"cf": "surface_air_pressure",            "units": "Pa",    "level": "sfc"},
    "tp":       {"cf": "precipitation_amount",            "units": "mm",    "level": "sfc"},
    "wind10":   {"cf": "wind_speed",                      "units": "m s-1", "level": "10m"},
    "z":        {"cf": "geopotential",                    "units": "m2 s-2", "level": "pl"},
    "q":        {"cf": "specific_humidity",               "units": "kg kg-1", "level": "pl"},
    "t":        {"cf": "air_temperature",                 "units": "K",     "level": "pl"},
    "u":        {"cf": "eastward_wind",                   "units": "m s-1", "level": "pl"},
    "v":        {"cf": "northward_wind",                  "units": "m s-1", "level": "pl"},
}

VALID_SOURCES = ("real", "fixture", "unavailable")


class CFOError(ValueError):
    """契约违反。**一律抛异常，不做静默降级。**"""


def canonical_grid(name: str) -> Dict[str, Any]:
    """目标网格。默认 = SWC-WRF 3 km 成都域（论文真值，整条链已建在它上面）。"""
    if name == "chengdu3km":
        return {"name": "chengdu3km", "nx": 150, "ny": 130, "dx_m": 3000.0,
                "lat0": 28.85, "lat1": 32.34, "lon0": 101.61, "lon1": 106.39}
    if name == "global025":
        # ★ 纬度 **降序 90→−90**、经度 **[0,360)** —— 这是 ERA5 / ARCO **原生**约定，
        #   也是 FengWu v1 的约定。
        #   第一版写成 `linspace(-90, 90)`（升序），结果预报是升序、真值是降序，
        #   记分卡**逐点相减**得到 t2m RMSE **28.03 K**（应 0.58 K）——
        #   形状一样、数值离谱，正是"形状对、语义错"的典型。
        #   ⇒ 网格约定必须与真值来源一致，且记分卡要有朝向守卫（见 scorecard.py）。
        return {"name": "global025", "nx": 1440, "ny": 721, "dx_m": 27830.0,
                "lat0": 90.0, "lat1": -90.0, "lon0": 0.0, "lon1": 359.75}
    raise CFOError("未知目标网格: %s" % name)


def _dt(x) -> datetime:
    if isinstance(x, datetime):
        return x
    return datetime.fromisoformat(str(x))


def _iso(x) -> str:
    return _dt(x).strftime("%Y-%m-%dT%H:%M:%SZ")


def config_hash(config: Any) -> str:
    """对配置取指纹。dict / 文件路径 / 字节都支持。

    ★ 这是硬规则 1 的实现：产物必须能自证"用哪一版配置跑的"。
    """
    if isinstance(config, (str, os.PathLike)) and os.path.exists(str(config)):
        if os.path.isdir(str(config)):
            h = hashlib.sha256()
            for root, _dirs, files in os.walk(str(config)):
                for f in sorted(files):
                    p = os.path.join(root, f)
                    h.update(os.path.relpath(p, str(config)).encode("utf-8"))
                    with open(p, "rb") as fh:
                        h.update(fh.read())
            return h.hexdigest()[:16]
        with open(str(config), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()[:16]
    if isinstance(config, (bytes, bytearray)):
        return hashlib.sha256(bytes(config)).hexdigest()[:16]
    blob = json.dumps(config, sort_keys=True, ensure_ascii=False,
                      default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:16]


@dataclass
class Field:
    """一个变量在某个高度层上的二维场。"""
    name: str
    level: Optional[float]          # m AGL / hPa / None（单层量）
    data: np.ndarray                # (ny, nx) float32
    units: str = ""

    def __post_init__(self):
        a = np.asarray(self.data, dtype=np.float32)
        if a.ndim != 2:
            raise CFOError("Field.data 必须是二维 (ny,nx)，实得 %s" % (a.shape,))
        self.data = a
        if self.name not in CANONICAL_VARS:
            raise CFOError("变量 %r 不在 CANONICAL_VARS 里 —— 不允许自创命名"
                           % self.name)
        if not self.units:
            self.units = CANONICAL_VARS[self.name]["units"]


@dataclass
class CFO:
    """一份预报产物。**这是模型层对外的唯一接口形状。**"""
    model_id: str
    model_version: str
    init_time: datetime
    lead_hours: int
    grid: Dict[str, Any]
    fields: List[Field] = field(default_factory=list)
    source: str = "unavailable"          # real | fixture | unavailable
    license: str = ""
    fetched_at: Optional[datetime] = None
    config_fingerprint: str = ""
    quality_flag: str = "ok"             # ok | degraded | stale | unavailable
    notes: List[str] = field(default_factory=list)

    # ── 派生 ─────────────────────────────────────────────────────────────
    @property
    def valid_time(self) -> datetime:
        """硬规则 3：有效时刻**只能**由 init_time + lead_hours 推出。"""
        return self.init_time + timedelta(hours=int(self.lead_hours))

    def validate(self) -> None:
        if self.source not in VALID_SOURCES:
            raise CFOError("source 必须是 %s 之一，实得 %r"
                           % (VALID_SOURCES, self.source))
        if self.source == "unavailable":
            raise CFOError("source=unavailable 的对象**不允许**被当成预报使用")
        if self.quality_flag in ("unavailable",) :
            raise CFOError("quality_flag=unavailable 不允许参与下游计算")
        if not self.model_id or not self.model_version:
            raise CFOError("model_id / model_version 不能为空")
        if not self.config_fingerprint:
            raise CFOError("必须提供 config_fingerprint —— 否则无法回答"
                           "「这份产物是哪一版配置跑的」")
        if not self.fields:
            raise CFOError("fields 为空")
        want = (self.grid["ny"], self.grid["nx"])
        seen = set()
        for f in self.fields:
            if f.data.shape != want:
                raise CFOError("%s 形状 %s 与网格 %s 不一致"
                               % (f.name, f.data.shape, want))
            if f.units != CANONICAL_VARS[f.name]["units"]:
                raise CFOError("%s 单位 %r 与契约 %r 不一致（不做自动换算）"
                               % (f.name, f.units, CANONICAL_VARS[f.name]["units"]))
            key = (f.name, f.level)
            if key in seen:
                raise CFOError("重复字段 %s @ %s" % key)
            seen.add(key)

    # ── 序列化 ───────────────────────────────────────────────────────────
    def manifest(self) -> Dict[str, Any]:
        """**JSON manifest**：清单本身可被 Java / Python / 前端直接读。

        ★ 刻意**不含**场数据 —— manifest 是索引，不是数据。
        """
        self.validate()
        return {
            "schema": SCHEMA_VERSION,
            "model_id": self.model_id,
            "model_version": self.model_version,
            "init_time": _iso(self.init_time),
            "lead_hours": int(self.lead_hours),
            "valid_time": _iso(self.valid_time),
            "grid": dict(self.grid),
            "source": self.source,
            "license": self.license,
            "fetched_at": _iso(self.fetched_at) if self.fetched_at else None,
            "config_fingerprint": self.config_fingerprint,
            "quality_flag": self.quality_flag,
            "variables": sorted({f.name for f in self.fields}),
            "levels": sorted({f.level for f in self.fields if f.level is not None}),
            "n_fields": len(self.fields),
            "notes": list(self.notes),
        }

    def write(self, outdir: str) -> Dict[str, Any]:
        """落盘：`<outdir>/<model>_<init>_<lead>h.nc` + `.json` manifest。"""
        os.makedirs(outdir, exist_ok=True)
        stem = "%s_%s_%03dh" % (self.model_id, self.init_time.strftime("%Y%m%dT%H%M"),
                                int(self.lead_hours))
        nc_path = os.path.join(outdir, stem + ".nc")
        js_path = os.path.join(outdir, stem + ".json")

        import netCDF4 as nc
        with nc.Dataset(nc_path, "w", format="NETCDF4") as ds:
            ds.createDimension("lat", self.grid["ny"])
            ds.createDimension("lon", self.grid["nx"])
            ds.createDimension("level", len({f.level for f in self.fields}))
            ds.model_id = self.model_id
            ds.model_version = self.model_version
            ds.init_time = _iso(self.init_time)
            ds.valid_time = _iso(self.valid_time)
            ds.lead_hours = int(self.lead_hours)
            ds.source = self.source
            ds.config_fingerprint = self.config_fingerprint
            ds.license = self.license
            ds.schema = SCHEMA_VERSION
            for f in self.fields:
                lv = 0.0 if f.level is None else float(f.level)
                v = ds.createVariable(f.name, "f4", ("lat", "lon"),
                                      zlib=True, complevel=1)
                v[:] = f.data
                v.units = f.units
                v.cf_name = CANONICAL_VARS[f.name]["cf"]
                v.level = lv
        man = self.manifest()
        man["netcdf"] = os.path.basename(nc_path)
        man["bytes"] = os.path.getsize(nc_path)
        with open(js_path, "w", encoding="utf-8") as fh:
            json.dump(man, fh, ensure_ascii=False, indent=2)
        return man


# ═══════════════════════════════════════════════════════════════════════════
#  Manifest 索引：回答"哪些 (model, init_time, lead_time) 真实存在"
# ═══════════════════════════════════════════════════════════════════════════
class ManifestStore:
    """一个目录下的 manifest 索引。

    ★ 为什么需要它：融合层的"时效分层权重"只有在**知道哪些
      (init_time, lead_time) 真的存在**时才有意义。没有索引就会变成
      "有就用、没有就算 0" —— 那正是 `model-engine` 现在的做法。
    """

    def __init__(self, root: str):
        self.root = root

    def entries(self) -> List[Dict[str, Any]]:
        out = []
        if not os.path.isdir(self.root):
            return out
        for fn in sorted(os.listdir(self.root)):
            if not fn.endswith(".json"):
                continue
            try:
                with open(os.path.join(self.root, fn), encoding="utf-8") as fh:
                    m = json.load(fh)
            except Exception:                                      # noqa: BLE001
                continue
            m["_file"] = fn
            out.append(m)
        return out

    def available(self, model_id: Optional[str] = None,
                  init_time: Optional[datetime] = None) -> List[Dict[str, Any]]:
        res = self.entries()
        if model_id:
            res = [m for m in res if m.get("model_id") == model_id]
        if init_time:
            res = [m for m in res if m.get("init_time") == _iso(init_time)]
        res.sort(key=lambda m: (m.get("model_id", ""), m.get("init_time", ""),
                                m.get("lead_hours", 0)))
        return res

    def coverage(self) -> Dict[str, Any]:
        """按模型报告"有哪些 init_time × lead_hours"，**含 quality_flag 统计**。"""
        cov: Dict[str, Any] = {}
        for m in self.entries():
            d = cov.setdefault(m.get("model_id", "?"), {
                "source": m.get("source"), "license": m.get("license"),
                "init_times": set(), "leads": set(), "flags": {},
                "models_versions": set()})
            d["init_times"].add(m.get("init_time"))
            d["leads"].add(int(m.get("lead_hours", 0)))
            d["flags"][m.get("quality_flag", "?")] = \
                d["flags"].get(m.get("quality_flag", "?"), 0) + 1
            d["models_versions"].add(m.get("model_version"))
        for d in cov.values():
            d["init_times"] = sorted(x for x in d["init_times"] if x)
            d["leads"] = sorted(d["leads"])
            d["models_versions"] = sorted(x for x in d["models_versions"] if x)
        return cov

    def degraded(self) -> List[str]:
        """列出非 ok 的产物 —— 降级必须**看得见**。"""
        return [m["_file"] for m in self.entries()
                if m.get("quality_flag") not in (None, "ok")]
