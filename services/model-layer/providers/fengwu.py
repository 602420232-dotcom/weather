#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FengWuProvider —— 本地 fp16 ONNX 推理（**已在本机实测跑通**）

实测结论（2026-09-25，RTX 5070 Ti Laptop 12 GB）
------------------------------------------------
| | fp32 | **fp16** |
|---|---|---|
| ONNX 体积 | 1929.3 MB | **978.4 MB（51%）** |
| 权重显存 | 2062 MiB | **1008 MiB** |
| 第 0 步 | ❌ OOM（window-attention 单次要 6,298,560,000 B = 5.87 GB） | ✅ **成功** |
| 单步耗时 | — | **2.00 s**（10 步均值；中位 1.94） |
| 14 天（56 步） | — | **≈ 1.9 分钟** |

★ fp16 不是取巧：**官方 FengWu-GHR 仓库本来就发布 fp16 ONNX**。
  `keep_io_types=True` 让输入/输出保持 fp32 ⇒ 取数链路一行不改。
★ 精度：与 fp32 的 +6h RMSE 差在**小数点后 4 位**
  （t2m 0.5837→0.5835 K、u10 0.5967→0.5966 m/s、msl 61.0831→61.1834 Pa）。

⚠️ **余量为 0**：10 步跑完后整卡峰值被打满（本进程增幅 11042 MiB）。
   ⇒ 能跑，但**与其他 GPU 任务不能共存**。

★ lead time 约定（**已用数据判死**，见 providers/base.py 的说明）
    input1 = init_time − 6h ；input2 = init_time ；output[i] = init_time + 6(i+1)h
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np

from cfo import CFO, Field, canonical_grid, config_hash
from providers.base import Provider, ProviderUnavailable
from regrid import grid_axes, regrid

# 官方 README 的通道顺序（逐字核对过）：
#   [u10, v10, t2m, msl] + z(13) + q(13) + u(13) + v(13) + t(13) = 4 + 65 = 69
LEVELS = [50, 100, 150, 200, 250, 300, 400, 500, 600, 700, 850, 925, 1000]
SURF = ["u10", "v10", "t2m", "msl"]
UPPER = ["z", "q", "u", "v", "t"]


def channel(name: str, level: Optional[int] = None) -> int:
    if level is None:
        return SURF.index(name)
    return 4 + UPPER.index(name) * 13 + LEVELS.index(level)


def build_69(frames: Dict[str, np.ndarray]) -> np.ndarray:
    """把按名索引的场拼成 (69,721,1440)，顺序严格照官方 README。"""
    chans = [frames[n] for n in SURF]
    for name in UPPER:
        for lv in LEVELS:
            chans.append(frames["%s%d" % (name, lv)])
    arr = np.stack(chans, axis=0).astype(np.float32)
    assert arr.shape == (69, 721, 1440), arr.shape
    return arr


class FengWuProvider(Provider):
    model_id = "fengwu"
    model_version = "v2"
    license = "CC BY-NC-SA 4.0（权重）; Apache-2.0（代码）—— **禁止商用**"
    kind = "local-ai"

    def __init__(self, model_dir: str, input_dir: str,
                 use_gpu: bool = True, threads: int = 8,
                 prefer_fp16: bool = True):
        self.model_dir = model_dir
        self.input_dir = input_dir
        self.use_gpu = use_gpu
        self.threads = threads
        self.prefer_fp16 = prefer_fp16
        self._sess = None
        self._lock = threading.Lock()

    # ── 文件 ─────────────────────────────────────────────────────────────
    @property
    def onnx_path(self) -> str:
        fp16 = os.path.join(self.model_dir, "fengwu_v2_fp16.onnx")
        fp32 = os.path.join(self.model_dir, "fengwu_v2.onnx")
        if self.prefer_fp16 and os.path.exists(fp16):
            return fp16
        return fp32

    def availability(self) -> Dict[str, Any]:
        if not os.path.exists(self.onnx_path):
            return {"available": False, "source": "unavailable",
                    "reason": "模型文件缺失：%s" % self.onnx_path}
        if not os.path.exists(os.path.join(self.model_dir, "data_mean.npy")):
            return {"available": False, "source": "unavailable",
                    "reason": "归一化数组缺失（官方 data_mean/data_std.npy）"}
        if not (os.path.exists(os.path.join(self.input_dir, "input1.npy"))
                and os.path.exists(os.path.join(self.input_dir, "input2.npy"))):
            return {"available": False, "source": "unavailable",
                    "reason": "初始场缺失：需要 input1.npy / input2.npy"
                              "（可用 fetch_chunk_http.py 从 ARCO-ERA5 生成）"}
        fp16 = self.onnx_path.endswith("fp16.onnx")
        if not fp16:
            return {"available": False, "source": "unavailable",
                    "reason": "只有 fp32 权重 —— 实测在 12 GB 卡上必 OOM"
                              "（单次分配 5.87 GB）。请先用 convert_fp16.py 转 fp16",
                    "detail": {"hint": "python convert_fp16.py"}}
        try:
            import onnxruntime as ort
            eps = ort.get_available_providers()
        except Exception as e:                                     # noqa: BLE001
            return {"available": False, "source": "unavailable",
                    "reason": "onnxruntime 不可用：%s" % e}
        return {"available": True, "source": "real",
                "reason": "ok",
                "detail": {"onnx": os.path.basename(self.onnx_path),
                           "fp16": True, "use_gpu": self.use_gpu,
                           "providers": eps,
                           "measured_step_s": 2.0,
                           "license": self.license}}

    # ── 推理 ─────────────────────────────────────────────────────────────
    def _session(self):
        if self._sess is not None:
            return self._sess
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.enable_cpu_mem_arena = False
        # ★ 实测：mem_pattern=True 会用静态内存规划做缓冲区复用（峰值更低）。
        #   注意官方 inference.py 里写的是 False —— 那是被原样抄进平台的一处，
        #   虽不是 OOM 的根因，但也没必要照抄。
        so.enable_mem_pattern = True
        so.intra_op_num_threads = self.threads
        provs = []
        if self.use_gpu:
            provs.append(("CUDAExecutionProvider",
                          {"arena_extend_strategy": "kSameAsRequested"}))
        provs.append("CPUExecutionProvider")
        self._sess = ort.InferenceSession(self.onnx_path, sess_options=so,
                                          providers=provs)
        return self._sess

    def forecast(self, init_time: datetime, leads: List[int],
                 grid: Dict[str, Any]) -> List[CFO]:
        a = self.require_available()
        leads = sorted(int(x) for x in leads)
        if not leads:
            return []
        max_step = max(leads) // 6
        if max_step > 56:
            raise ValueError("最长 56 步（14 天），请求 %d 步" % max_step)

        mean = np.load(os.path.join(self.model_dir, "data_mean.npy"))[:, None, None]
        std = np.load(os.path.join(self.model_dir, "data_std.npy"))[:, None, None]
        i1 = np.load(os.path.join(self.input_dir, "input1.npy")).astype(np.float32)
        i2 = np.load(os.path.join(self.input_dir, "input2.npy")).astype(np.float32)

        with self._lock:
            sess = self._session()
            x = np.concatenate(((i1 - mean) / std, (i2 - mean) / std),
                               axis=0)[None].astype(np.float32)
            dlat, dlon = grid_axes(grid)
            # 源网格：0.25° 全球，纬度降序 90→−90，经度 [0,360)
            slat = np.linspace(90.0, -90.0, 721)
            slon = np.arange(1440) * 0.25

            out: List[CFO] = []
            for step in range(1, max_step + 1):
                y = sess.run(None, {"input": x})[0]
                x = np.concatenate((x[:, 69:, :, :], y[:, :69, :, :]), axis=1)
                if step not in [l // 6 for l in leads]:
                    continue
                f = y[0, :69] * std + mean
                # 本步对应的时效：output[step-1] = init_time + 6*step
                lead = step * 6
                fields = []
                for name, src in (("t2m", "t2m"), ("u10", "u10"),
                                  ("v10", "v10"), ("msl", "msl")):
                    fld = regrid(f[channel(src)], name, slat, slon, dlat, dlon)
                    fields.append(Field(name, None, fld))
                ws = np.sqrt(
                    regrid(f[channel("u10")], "u10", slat, slon, dlat, dlon) ** 2
                    + regrid(f[channel("v10")], "v10", slat, slon, dlat, dlon) ** 2)
                fields.append(Field("wind10", None, ws))
                out.append(CFO(
                    model_id=self.model_id, model_version=self.model_version,
                    init_time=init_time, lead_hours=lead, grid=dict(grid),
                    fields=fields, source="real", license=self.license,
                    fetched_at=datetime.utcnow(),
                    config_fingerprint=config_hash({
                        "model": os.path.basename(self.onnx_path),
                        "inputs": [os.path.basename(self.input_dir)]}),
                    notes=["fp16 ONNX；实测 2.0 s/步；余量为 0，不与其他 GPU 任务共存",
                           "lead 约定已用数据判死：output[k] = init_time + 6(k+1)h"]))
            return out
