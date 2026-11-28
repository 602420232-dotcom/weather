#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Provider 抽象 —— 一个接口，三类后端，**异步语义完全不同**

| 后端 | 代表 | 触发 | 延迟 | 主要失败模式 |
|---|---|---|---|---|
| 本地 NWP | SWC-WRF | 提交作业 | 分钟–小时 | 磁盘满 / CFL / 整机挂死 |
| 本地 AI | 风乌 | 定时/按需 | 秒–分钟 | 显存不足、权重缺失 |
| 远程 API | 风清/风雷 | 轮询 | 不可控 | 无凭据、限流、停服 |

⇒ 接口统一，但**可用性必须显式**（`availability()`），
  且**降级必须看得见**（`quality_flag != "ok"`）。
  绝不允许"没有数据就悄悄返回一个看起来合理的数"。
"""
from __future__ import annotations

import os
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from cfo import CFO, CFOError


class Provider(ABC):
    """所有后端的公共形状。"""

    model_id: str = "?"
    model_version: str = "?"
    license: str = ""
    kind: str = "?"          # local-nwp | local-ai | remote-api

    # ── 可用性：**必须先问，再取数** ──────────────────────────────────────
    @abstractmethod
    def availability(self) -> Dict[str, Any]:
        """返回 {available, source, reason, detail}。

        `source` ∈ real|fixture|unavailable；`available=False` 时
        `forecast()` **必须**抛 `ProviderUnavailable`，不得返回占位数。
        """

    @abstractmethod
    def forecast(self, init_time: datetime, leads: List[int],
                 grid: Dict[str, Any]) -> List[CFO]:
        """取一批时效的预报。返回的每个 CFO 都必须自带 manifest 字段。"""

    # ── 公共工具 ─────────────────────────────────────────────────────────
    def require_available(self) -> Dict[str, Any]:
        a = self.availability()
        if not a.get("available"):
            raise ProviderUnavailable(
                "%s 当前不可用（source=%s）：%s"
                % (self.model_id, a.get("source"), a.get("reason")))
        return a

    def __repr__(self) -> str:                                      # pragma: no cover
        return "<%s %s/%s kind=%s>" % (type(self).__name__, self.model_id,
                                       self.model_version, self.kind)


class ProviderUnavailable(RuntimeError):
    """**不可用就报错，不返回占位数据。**

    ★ 这条规则是被事故换来的：`services/fenglei-service` 的每个端点都返回
      `np.random.normal`，包括自称 "current analysis" 的 `/api/v1/analysis`；
      `model-engine` 对风乌发了真 HTTP 却把响应丢弃、改用 `torch.randn`，
      三个网络还从未加载过权重。⇒ 下游**看不出**自己拿的是假数据。
    """


class ForecastRequest:
    """一次取数请求（带配置指纹）。"""

    def __init__(self, init_time: datetime, leads: List[int],
                 grid: Dict[str, Any], config: Optional[Any] = None):
        self.init_time = init_time
        self.leads = sorted(int(x) for x in leads)
        self.grid = grid
        self.config = config

    @property
    def valid_times(self) -> List[datetime]:
        return [self.init_time + timedelta(hours=h) for h in self.leads]


def assert_lead_consistency(cfo: CFO, init_time: datetime) -> None:
    """★ 硬规则 3 的执行点：有效时刻只能由 init_time + lead_hours 推出。

    FengWu 那条"可能整体差 6 小时"的疑点，已在 2026-09-25 用数据判死：
        input1 = T00, input2 = T06  ⇒  output[0] = T12 = **input2 + 6h**
        （4/4 变量：output[0] 对 +6h 的 RMSE 全面优于 +12h）
    ⇒ 因此 `init_time` 一律指 **input2 的时刻**（起报时刻），
      而 `lead_hours` 从 6 开始。任何 provider 若把 init_time 理解成 input1，
      这里会直接抛出。
    """
    want = init_time + timedelta(hours=int(cfo.lead_hours))
    if cfo.valid_time != want:
        raise CFOError("valid_time(%s) ≠ init_time(%s) + lead(%dh) = %s"
                       % (cfo.valid_time, init_time, cfo.lead_hours, want))
