#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WrfProvider —— SWC-WRF（论文真值）的模型层接入

这一层缺的**不是"再研究"，是"包一层"**
----------------------------------------
WRF 本身已经跑通（3 km 成都域 24 h 用 **44 min** ⇒ ≈**1.8 min/预报小时**）。
缺的是三件工程件：

1. **作业提交 / 排队 / 登记**（现在还是 SSH 手工 + shell 脚本）
2. ★ **配置指纹** —— `namelist` + `be.dat` md5 + 观测来源。
   本项目已经因为"这份 `gts_omb_oma_01` 是哪次跑的"栽过一次
   （`docs/26 §1.4`：同名文件被同配置的另一次运行覆盖，文档百分比再也复现不出来）。
   ⇒ **没有指纹的产物一律不收**（`WrfConfig.fingerprint()` 是强制的）。
3. **后处理 → CFO**：直接复用已修复并红→绿验证过的
   `wrf_processor.py`（md5 `E59D9F46…`），而不是另写一套解析。

⚠️ 性能约束（实测）：≈1.8 min/预报小时 ⇒ 6 h 预报约 **11 min**。
   ⇒ **WRF 只能当"准实时 / 夜间批量"，10 min 级更新靠不上它。**
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np

from cfo import CFO, Field, config_hash
from providers.base import Provider, ProviderUnavailable

JOB_STATES = ("submitted", "running", "succeeded", "failed")


def _md5(path: str) -> str:
    if not os.path.exists(path):
        return "MISSING"
    h = hashlib.md5()
    with open(path, "rb") as fh:
        for blk in iter(lambda: fh.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


@dataclass
class WrfConfig:
    """一次 WRF 运行的完整身份。**没有它，产物不可信。**"""
    namelist: str                       # namelist.input 路径
    be_dat: str = ""                    # WRFDA 背景误差 B（cv_options=5 时必填）
    obs_source: str = ""                # 观测来源（如 PREPBUFR 的 URL/日期）
    domain: str = "chengdu3km"
    extra: Dict[str, str] = field(default_factory=dict)

    def fingerprint(self) -> str:
        """配置指纹 = namelist md5 + be.dat md5 + 观测来源 + 域。

        ★ 这里刻意**不做兜底**：`be_dat` 路径给了但文件不在，
          指纹里会出现 `MISSING` —— 让"看起来跑了其实配置丢了"暴露出来。
        """
        parts = {
            "namelist": _md5(self.namelist),
            "be_dat": _md5(self.be_dat) if self.be_dat else "(none)",
            "be_dat_path": os.path.basename(self.be_dat) if self.be_dat else "",
            "obs_source": self.obs_source or "(none)",
            "domain": self.domain,
            **self.extra,
        }
        return config_hash(parts)

    def describe(self) -> Dict[str, Any]:
        return {"namelist": os.path.basename(self.namelist),
                "namelist_md5": _md5(self.namelist),
                "be_dat": os.path.basename(self.be_dat) if self.be_dat else None,
                "be_dat_md5": _md5(self.be_dat) if self.be_dat else None,
                "obs_source": self.obs_source or None,
                "domain": self.domain,
                "fingerprint": self.fingerprint()}


class WrfJobRegistry:
    """作业登记表（JSON 落盘，**幂等、可续跑**）。

    为什么不用内存字典：本项目有过"挂着挂着就没了"的教训，
    登记的产物必须能跨进程、跨重启查得到。
    """

    def __init__(self, path: str):
        self.path = path
        self.jobs: Dict[str, Dict[str, Any]] = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                self.jobs = json.load(fh)

    def _save(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        tmp = self.path + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.jobs, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def submit(self, init_time: datetime, cfg: WrfConfig,
               expected_hours: int = 24) -> str:
        jid = "wrf-%s-%s" % (init_time.strftime("%Y%m%dT%H%M"), uuid.uuid4().hex[:6])
        self.jobs[jid] = {
            "job_id": jid, "state": "submitted",
            "init_time": init_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expected_hours": expected_hours,
            "submitted_at": datetime.utcnow().isoformat(),
            "config": cfg.describe(),
            "artifacts": [], "error": None,
        }
        self._save()
        return jid

    def set_state(self, jid: str, state: str, error: str = "") -> None:
        if state not in JOB_STATES:
            raise ValueError("非法状态 %r" % state)
        self.jobs[jid]["state"] = state
        self.jobs[jid]["error"] = error or None
        self.jobs[jid]["updated_at"] = datetime.utcnow().isoformat()
        self._save()

    def register(self, jid: str, artifacts: List[Dict[str, Any]]) -> None:
        """登记产物。每个产物必须带它自己的 config fingerprint。"""
        for a in artifacts:
            if not a.get("fingerprint"):
                raise ValueError("产物 %r 没有 config fingerprint —— 拒绝登记"
                                 % a.get("path"))
        self.jobs[jid]["artifacts"].extend(artifacts)
        self.jobs[jid]["state"] = "succeeded"
        self.jobs[jid]["updated_at"] = datetime.utcnow().isoformat()
        self._save()

    def find(self, init_time: datetime, domain: str = "") -> List[Dict[str, Any]]:
        iso = init_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        out = [j for j in self.jobs.values()
               if j["init_time"] == iso and j["state"] == "succeeded"]
        if domain:
            out = [j for j in out if j["config"]["domain"] == domain]
        return out

    def summary(self) -> Dict[str, Any]:
        s: Dict[str, Any] = {}
        for j in self.jobs.values():
            s[j["state"]] = s.get(j["state"], 0) + 1
        return s


class WrfProvider(Provider):
    model_id = "swc-wrf"
    model_version = "4.7.1+30s+B"
    license = "WRF public domain（输出无限制）"
    kind = "local-nwp"

    def __init__(self, registry_path: str, parser_path: str,
                 python_exe: str = "", timeout: int = 1800):
        self.registry = WrfJobRegistry(registry_path)
        self.parser_path = parser_path
        self.python_exe = python_exe or sys.executable
        self.timeout = timeout

    def availability(self) -> Dict[str, Any]:
        if not os.path.exists(self.parser_path):
            return {"available": False, "source": "unavailable",
                    "reason": "后处理器缺失：%s" % self.parser_path}
        n_ok = len([j for j in self.registry.jobs.values()
                    if j["state"] == "succeeded" and j.get("artifacts")])
        if n_ok == 0:
            return {"available": False, "source": "unavailable",
                    "reason": "登记表里没有已完成的产物（WRF 需在 VM 上跑，"
                              "≈1.8 min/预报小时；本机无法代替）",
                    "detail": {"registry": self.registry.path,
                               "states": self.registry.summary()}}
        return {"available": True, "source": "real", "reason": "ok",
                "detail": {"n_succeeded": n_ok, "states": self.registry.summary(),
                           "parser": os.path.basename(self.parser_path)}}

    # ── 后处理：复用已验证的 wrf_processor.py ────────────────────────────
    def parse_wrfout(self, wrfout: str, stride: int = 1,
                     levels: Optional[List[float]] = None) -> Dict[str, Any]:
        with open(os.path.join(os.path.dirname(self.registry.path),
                               "_wrf_params.json"), "w", encoding="utf-8") as fh:
            json.dump({"filePath": wrfout, "stride": stride,
                       **({"levels": levels} if levels else {})}, fh)
        pf = os.path.join(os.path.dirname(self.registry.path), "_wrf_params.json")
        p = subprocess.run([self.python_exe, self.parser_path, "parse", pf],
                           capture_output=True, text=True, timeout=self.timeout,
                           encoding="utf-8", errors="replace")
        raw = (p.stdout or "").strip() or (p.stderr or "").strip()
        for line in reversed(raw.splitlines()):
            if line.strip().startswith("{"):
                try:
                    return json.loads(line.strip())
                except json.JSONDecodeError:
                    continue
        raise ProviderUnavailable("wrf_processor 无 JSON 输出：%s" % raw[:300])

    def forecast(self, init_time: datetime, leads: List[int],
                 grid: Dict[str, Any]) -> List[CFO]:
        self.require_available()
        jobs = self.registry.find(init_time)
        if not jobs:
            raise ProviderUnavailable("登记表里没有 %s 的成功作业" % init_time)
        res: List[CFO] = []
        for job in jobs:
            for art in job["artifacts"]:
                if not os.path.exists(art["path"]):
                    continue
                res.extend(self._artifacts_to_cfo(job, art, leads, grid))
        if not res:
            raise ProviderUnavailable("作业有登记但产物文件都不在盘上")
        return res

    def _artifacts_to_cfo(self, job: Dict[str, Any], art: Dict[str, Any],
                          leads: List[int], grid: Dict[str, Any]) -> List[CFO]:
        payload = self.parse_wrfout(art["path"])["payload"]
        lat = np.asarray(payload["grid"]["lat"], dtype=np.float64)
        lon = np.asarray(payload["grid"]["lon"], dtype=np.float64)
        g = {"name": "wrf-domain", "ny": lat.size, "nx": lon.size,
             "lat": lat.tolist(), "lon": lon.tolist(),
             "lat0": float(lat[0]), "lat1": float(lat[-1]),
             "lon0": float(lon[0]), "lon1": float(lon[-1])}

        def lvl(name: str, idx: int) -> np.ndarray:
            return np.asarray(payload[name][idx], dtype=np.float32)

        levels = [float(x) for x in payload["grid"]["levels"]]
        i2 = 0 if levels and abs(levels[0] - 2.0) < 0.5 else None
        i10 = next((k for k, v in enumerate(levels) if abs(v - 10.0) < 0.5), None)
        fields: List[Field] = []
        if i2 is not None:
            fields.append(Field("t2m", None, lvl("temperature", i2)))
        if i10 is not None:
            u = lvl("u", i10)
            v = lvl("v", i10)
            fields.append(Field("u10", None, u))
            fields.append(Field("v10", None, v))
            fields.append(Field("wind10", None, np.sqrt(u * u + v * v)))
        if not fields:
            raise ProviderUnavailable(
                "payload 里没有 2 m / 10 m 层，无法映射到 CFO"
                "（levelNames=%s）" % payload.get("levelNames", [])[:4])

        # lead：产物是逐时 wrfout，用文件里的时间与 init 之差定
        t = payload.get("time") or art.get("valid_time")
        lead = 0
        if t:
            try:
                vt = datetime.strptime(str(t)[:19].replace("_", "T"),
                                       "%Y-%m-%dT%H:%M:%S")
                lead = int(round((vt - init_time).total_seconds() / 3600.0))
            except Exception:                                      # noqa: BLE001
                lead = 0
        if leads and lead not in leads:
            return []
        return [CFO(model_id=self.model_id,
                    model_version=job["config"].get("domain", "?") + "+"
                                  + job["config"]["fingerprint"],
                    init_time=init_time, lead_hours=lead, grid=g, fields=fields,
                    source="real", license=self.license,
                    fetched_at=datetime.utcnow(),
                    config_fingerprint=job["config"]["fingerprint"],
                    notes=["namelist md5=%s" % job["config"]["namelist_md5"],
                           "be.dat md5=%s" % job["config"]["be_dat_md5"],
                           "obs=%s" % job["config"]["obs_source"],
                           "实测 ≈1.8 min/预报小时 ⇒ 准实时/夜间批量"])]
