#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CmaApiProvider —— 中国气象局风清/风雷（MOAP / 天擎）适配器

当前状态：**完全没账号、没申请路径**（用户 2026-09-25 确认）
-----------------------------------------------------------
公开事实（[中国气象局](https://www.cma.gov.cn/ztbd/2025zt/20250103/202501/t20250106_6776914.html)）：
  · **风清**（全球中短期 AI 大模型）：2024-09-10 业务化，
    **通过气象开放应用平台 MOAP 与气象大数据云平台"天擎"面向全国提供服务**
  · **风雷**（临近预报 AI 大模型）：集成于 SWAN，预警提前量 3 h、强回波技巧 +25%
⇒ 接口真实存在，但**要账号**（多为单位/项目渠道）。

⚠️ 平台配置里写的 `https://api.cma.cn/tianzi/v1/forecast`
  （`data_pipeline/config.py:39-46`）**没有任何依据**，是示例性质的，
  **不要当接口文档用**。

工程纪律（无凭据也要能开发、能演示、能复现）
--------------------------------------------
1. **不进关键路径。** 论文/演示的所有结论必须能在无网、无凭据下复现。
2. **凭据集中一处**（环境变量），不散落进代码。
3. **每个响应落盘缓存** ⇒ 停服也能演示；记 `fetched_at`，超期打 **`stale`**。
4. ★ **绝不允许硬编码常量兜底** —— 没数据就报 `unavailable`。
5. **开发不被凭据阻塞**：先录一份真实响应当 **fixture**，
   adapter 对着 fixture 写完，凭据到位只换 `base_url + token`。
6. **申请凭据时要一并问清"有没有历史回算数据"** —— 没有历史就没法做评分。
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import numpy as np

from cfo import CFO, Field, config_hash
from providers.base import Provider, ProviderUnavailable

STALE_AFTER_H = 6.0


class CmaApiProvider(Provider):
    kind = "remote-api"
    license = "CMA 服务条款（需账号；不得转售/再分发）"

    def __init__(self, model_id: str, base_url: str = "",
                 token_env: str = "CMA_TOKEN",
                 cache_dir: str = "", fixture_path: str = "",
                 timeout: int = 30):
        self.model_id = model_id
        self.model_version = "api"
        self.base_url = base_url
        self.token_env = token_env
        self.cache_dir = cache_dir
        self.fixture_path = fixture_path
        self.timeout = timeout
        if cache_dir:
            os.makedirs(cache_dir, exist_ok=True)

    # ── 可用性 ───────────────────────────────────────────────────────────
    def availability(self) -> Dict[str, Any]:
        tok = os.environ.get(self.token_env, "")
        if self.base_url and tok:
            return {"available": True, "source": "real", "reason": "ok",
                    "detail": {"base_url": self.base_url, "auth": "env:%s" % self.token_env}}
        if self.fixture_path and os.path.exists(self.fixture_path):
            return {"available": True, "source": "fixture",
                    "reason": "无凭据 ⇒ 走**已录制的真实响应 fixture**；"
                              "结论只能在 fixture 覆盖的范围内成立",
                    "detail": {"fixture": self.fixture_path,
                               "needs": ["%s 环境变量" % self.token_env,
                                         "CMA/MOAP 账号（单位/项目渠道）",
                                         "★ 历史回算数据（否则无法评分）"]}}
        return {"available": False, "source": "unavailable",
                "reason": "既无凭据（%s）也无 fixture ⇒ 明确不可用。"
                          "**不返回任何占位数据。**" % self.token_env,
                "detail": {"base_url": self.base_url or "(未配置)",
                           "fixture": self.fixture_path or "(未配置)"}}

    # ── 取数 ─────────────────────────────────────────────────────────────
    def _cache_path(self, init_time: datetime, lead: int) -> str:
        return os.path.join(self.cache_dir,
                            "%s_%s_%03dh.json" % (self.model_id,
                                                  init_time.strftime("%Y%m%dT%H%M"), lead))

    def _fetch_raw(self, init_time: datetime, lead: int) -> Dict[str, Any]:
        """真实 HTTP 取数。凭据/网络问题一律抛出去，不吞。"""
        import requests
        tok = os.environ.get(self.token_env, "")
        url = "%s/forecast" % self.base_url.rstrip("/")
        r = requests.get(url, params={"model": self.model_id,
                                      "init": init_time.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                      "lead": lead},
                         headers={"Authorization": "Bearer %s" % tok},
                         timeout=self.timeout)
        r.raise_for_status()
        return r.json()

    def _load_fixture(self) -> Dict[str, Any]:
        with open(self.fixture_path, encoding="utf-8") as fh:
            return json.load(fh)

    def forecast(self, init_time: datetime, leads: List[int],
                 grid: Dict[str, Any]) -> List[CFO]:
        a = self.require_available()
        res: List[CFO] = []
        for lead in sorted(int(x) for x in leads):
            raw, src, stale = None, a["source"], False
            cp = self._cache_path(init_time, lead) if self.cache_dir else ""

            # ① 真实接口（仅在有凭据时）
            if a["source"] == "real":
                try:
                    raw = self._fetch_raw(init_time, lead)
                    if cp:
                        tmp = cp + ".part"
                        with open(tmp, "w", encoding="utf-8") as fh:
                            json.dump({"fetched_at": datetime.utcnow().isoformat(),
                                       "payload": raw}, fh, ensure_ascii=False)
                        os.replace(tmp, cp)          # ★ 先落盘再解析
                except Exception as e:                             # noqa: BLE001
                    # ② 回退到缓存 —— 但要**打 stale 标记**，不静默
                    if cp and os.path.exists(cp):
                        with open(cp, encoding="utf-8") as fh:
                            blob = json.load(fh)
                        raw = blob["payload"]
                        age_h = (datetime.utcnow()
                                 - datetime.fromisoformat(blob["fetched_at"])
                                 ).total_seconds() / 3600.0
                        stale = age_h > STALE_AFTER_H
                        self._last_reason = ("接口失败(%s) ⇒ 用 %s 前的缓存"
                                             % (type(e).__name__, "%.1fh" % age_h))
                    else:
                        raise ProviderUnavailable(
                            "%s 接口失败且无缓存：%s" % (self.model_id, e))

            # ③ fixture
            if raw is None and a["source"] == "fixture":
                raw = self._load_fixture()

            if raw is None:
                raise ProviderUnavailable("%s 拿不到任何数据" % self.model_id)

            res.append(self._to_cfo(raw, init_time, lead, grid, src, stale))
        return res

    # ── 解析（契约映射集中在这里）────────────────────────────────────────
    def _to_cfo(self, raw: Dict[str, Any], init_time: datetime, lead: int,
                grid: Dict[str, Any], src: str, stale: bool) -> CFO:
        """把 CMA 的响应映射成 CFO。

        ⚠️ 真实字段名必须**拿到真实响应后再定**（用 fixture 录一份）。
           下面的映射是**占位约定**，拿到凭据后第一件事就是核对它。
        """
        ny, nx = int(grid["ny"]), int(grid["nx"])
        data = raw.get("data") or {}
        if not data:
            raise ProviderUnavailable(
                "%s 响应里没有 data 字段（顶层键：%s）—— "
                "拿到真实响应后需要先核对该接口的字段约定"
                % (self.model_id, sorted(raw.keys())[:8]))
        fields: List[Field] = []
        for name in ("t2m", "u10", "v10", "msl"):
            if name not in data:
                continue
            arr = np.asarray(data[name], dtype=np.float32)
            if arr.shape != (ny, nx):
                raise ProviderUnavailable(
                    "%s 的 %s 形状 %s 与目标网格 (%d,%d) 不符 —— "
                    "拒绝静默重采样" % (self.model_id, name, arr.shape, ny, nx))
            fields.append(Field(name, None, arr))
        if not fields:
            raise ProviderUnavailable("%s 响应里没有可识别的变量" % self.model_id)
        return CFO(model_id=self.model_id, model_version=self.model_version,
                   init_time=init_time, lead_hours=lead, grid=dict(grid),
                   fields=fields, source=src, license=self.license,
                   fetched_at=datetime.utcnow(),
                   config_fingerprint=config_hash({"base_url": self.base_url,
                                                   "fixture": self.fixture_path}),
                   quality_flag="stale" if stale else "ok",
                   notes=[getattr(self, "_last_reason", "fixture 数据")]
                         if src == "fixture" or stale else [])
