#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""融合层 —— **没有记分卡支撑就拒绝运行**

为什么把"拒绝"写成硬约束
------------------------
`docs/41 §八` 的落地顺序里，融合排在第 8 位、最后一位，理由是：

  · 平台现状：权重 0.15/0.25/0.60 是**人工拍的**，动态权重函数**从未被调用**；
  · 而"在测出记分卡之前调权重"正是本项目反复记录的那类错误
    （用不可比的数当结论）。

⇒ 这一层把那条纪律**写成代码**：`Fusion(weights, scorecard_path)`
  在构造时就检查记分卡里是否有参与模型的条目；缺失的模型**直接拒绝**，
  而不是"给它一个默认权重"。

另外两条
--------
* **归一化**：平台 `fusion/ensemble.py:70-72` 已有 `result/total_weight`，
  这是对的（即使权重和是 1.20 也不会让场偏大 20%）。本层照做并显式记录。
* **降级可见**：任一输入 `quality_flag != ok` ⇒ 输出标 `degraded`，
  并在 notes 里写清是哪个模型降级了。
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cfo import CFO, Field, config_hash


class FusionRefused(RuntimeError):
    """缺少记分卡支撑 —— **这是设计上的拒绝，不是故障。**"""


class Fusion:
    def __init__(self, weights: Dict[str, float],
                 scorecard_path: str = "",
                 require_scorecard: bool = True,
                 max_rmse: Optional[Dict[str, float]] = None):
        if not weights:
            raise ValueError("weights 不能为空")
        if any(w < 0 for w in weights.values()):
            raise ValueError("权重不能为负")
        self.weights = dict(weights)
        self.scorecard_path = scorecard_path
        self.require_scorecard = require_scorecard
        self.max_rmse = max_rmse or {}
        self._sc: Optional[Dict[str, Any]] = None

        if require_scorecard:
            if not scorecard_path or not os.path.exists(scorecard_path):
                raise FusionRefused(
                    "拒绝融合：没有记分卡（scorecard_path=%r）。\n"
                    "  平台现状是权重人工拍定、动态权重函数从未被调用 ——\n"
                    "  在**测出记分卡**之前谈权重，就是拿不可比的数当结论。\n"
                    "  若确实只想做冒烟测试，显式传 require_scorecard=False。"
                    % scorecard_path)
            with open(scorecard_path, encoding="utf-8") as fh:
                self._sc = json.load(fh)
            have = set(self._sc.get("models") or [])
            missing = sorted(set(self.weights) - have)
            if missing:
                raise FusionRefused(
                    "拒绝融合：记分卡里没有这些模型的条目 %s（有的是 %s）。\n"
                    "  ⇒ 它们的权重没有任何依据。" % (missing, sorted(have)))
            # max_rmse 门禁：误差太大的模型不允许进融合
            for mid, thr in self.max_rmse.items():
                got = self._rmse_of(mid)
                if got is None:
                    raise FusionRefused("记分卡里 %s 没有可用的 rmse" % mid)
                if got > thr:
                    raise FusionRefused(
                        "%s 的 rmse=%.4f 超过阈值 %.4f ⇒ 拒绝进融合"
                        % (mid, got, thr))

    def _rmse_of(self, model_id: str, var: str = "t2m") -> Optional[float]:
        if not self._sc:
            return None
        vals = [v[var]["rmse"] for k, v in self._sc["rows"].items()
                if k.startswith(model_id + "|")
                and var in v and v[var]["rmse"] is not None and v[var]["n"] > 0]
        return float(np.mean(vals)) if vals else None

    # ── 融合 ─────────────────────────────────────────────────────────────
    def fuse(self, cfos: Sequence[CFO]) -> CFO:
        """把同一 (init_time, lead_hours)、同一网格的若干 CFO 融成一个。"""
        if len(cfos) < 2:
            raise ValueError("至少两份才能融合，实得 %d" % len(cfos))
        base = cfos[0]
        if not self.require_scorecard:
            pass
        for c in cfos[1:]:
            if c.init_time != base.init_time or c.lead_hours != base.lead_hours:
                raise ValueError("融合对象的 (init_time, lead) 必须一致："
                                 "%s/%dh vs %s/%dh"
                                 % (base.init_time, base.lead_hours,
                                    c.init_time, c.lead_hours))
            if (c.grid.get("ny"), c.grid.get("nx")) != (base.grid["ny"], base.grid["nx"]):
                raise ValueError("融合对象必须在同一网格上（请先 regrid）")
        for c in cfos:
            c.validate()

        used = [c for c in cfos if c.model_id in self.weights]
        if not used:
            raise ValueError("没有任何 CFO 的 model_id 在权重表里：%s"
                             % [c.model_id for c in cfos])
        tot = sum(self.weights[c.model_id] for c in used)
        if tot <= 0:
            raise ValueError("参与模型的权重之和为 0")

        # 变量交集：只融"大家都有"的量，缺的量**不补 0**，而是不带进结果
        per_var: Dict[str, List[tuple]] = {}
        for c in used:
            for f in c.fields:
                per_var.setdefault(f.name, []).append((c.model_id, f))
        common = {k: v for k, v in per_var.items() if len(v) == len(used)}
        dropped = sorted(set(per_var) - set(common))

        fields: List[Field] = []
        for name, items in sorted(common.items()):
            acc = None
            for mid, f in items:
                w = self.weights[mid] / tot          # ★ 归一化
                acc = (w * f.data.astype(np.float64)) if acc is None \
                    else acc + w * f.data.astype(np.float64)
            fields.append(Field(name, items[0][1].level, acc.astype(np.float32)))

        degraded = [c.model_id for c in used if c.quality_flag != "ok"]
        notes = ["权重（已归一化）: %s" % {m: round(self.weights[m] / tot, 4)
                                          for m in sorted({c.model_id for c in used})},
                 "参与模型: %s" % sorted({c.model_id for c in used})]
        if dropped:
            notes.append("因**不是所有模型都有**而未进结果的变量: %s"
                         "（不补 0，避免把'没有'当成'是 0'）" % dropped)
        if degraded:
            notes.append("★ 降级：%s 的 quality_flag != ok" % degraded)
        if self.scorecard_path:
            notes.append("记分卡: %s" % os.path.basename(self.scorecard_path))

        return CFO(
            model_id="fusion",
            model_version="+".join(sorted({c.model_id for c in used})),
            init_time=base.init_time, lead_hours=base.lead_hours,
            grid=dict(base.grid), fields=fields, source="real",
            license="叠加产物：受各成员许可约束（风乌为 CC BY-NC-SA 4.0，禁止商用）",
            fetched_at=datetime.utcnow(),
            config_fingerprint=config_hash({"weights": self.weights,
                                            "scorecard": self.scorecard_path}),
            quality_flag="degraded" if degraded else "ok",
            notes=notes)
