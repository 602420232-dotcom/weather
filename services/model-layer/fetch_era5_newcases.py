#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""任务③ 的前置：为**新日期**取齐风乌输入所需的 ERA5 分片

为什么需要
----------
扩到 17 个个案要补 **20260925–20261002**（`docs/60 §十四` 的结构性约束：
ERA5 只到 20261004、GFS 在 NOMADS 只有 20261005 起，唯一能补的就是这一段）。

每个个案要两个时刻的 ERA5（风乌 init 在 D 00Z）：
    · **D−1 18Z**  → `input1`
    · **D   00Z**  → `input2`
每个时刻 **69 个通道**（`msl/t2m/u10/v10` + `q/t/u/v/z` × 13 层），
每片约 4 MB ⇒ **每案约 550 MB**，8 案共约 **4.4 GB**。

★ 幂等：分片已存在且非空就跳过（长任务中断可直接重跑）。
★ **串行**：网络是当前瓶颈（实测 GCS ~365 KB/s），并发只会和 GFS 下载互抢。
   靠 `--jobs` 控制并行度，默认 2（与 GFS 下载各占一半）。

用法
    python fetch_era5_newcases.py --dates 20260925,...,20261002 --jobs 2
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
FETCH = r"D:\Developer\FengWu_All\fengwu_run\fetch_chunk_http.py"
PY = sys.executable

# ★★ 这里**必须传 ARCO 的原生变量名**（9 个），不是拆分后的 69 个通道名。
#    `fetch_chunk_http.py` 的 `ARCO` 字典只有
#        z q u v t u10 v10 t2m msl
#    九个键；它内部把三维场**拆成逐层部件**（`q_L0050` 等）写进 `parts/`。
#    ⇒ 第一版我按 `parts/` 里的文件名传了 69 个"通道名"，
#      于是 142 个 `KeyError: 'q_L0600'` 之类，**一个都没取到**。
ARCO_VARS = ["z", "q", "u", "v", "t", "u10", "v10", "t2m", "msl"]
# 拆分后的期望通道（用于判断"是否取齐"）
LEV = [50, 100, 150, 200, 250, 300, 400, 500, 600, 700, 850, 925, 1000]
CHANNELS = (["msl", "t2m", "u10", "v10"]
            + ["%s_L%04d" % (v, L) for v in ("q", "t", "u", "v", "z") for L in LEV])


def need(d, h, outdir):
    """返回该时刻尚缺的**拆分后通道**列表（用于判断是否取齐）。"""
    miss = []
    for v in CHANNELS:
        p = os.path.join(outdir, "%s_%02d_%s.npy" % (d, h, v))
        if not (os.path.exists(p) and os.path.getsize(p) > 0):
            miss.append(v)
    return miss


def need_raw(d, h, outdir):
    """该时刻是否还缺**原始**取数（缺通道 ⇒ 需要重取原始场）。"""
    return len(need(d, h, outdir)) > 0


def do_one(dstr, hour, outdir, logf, retries):
    if not need_raw(dstr, hour, outdir):
        return 0, 0
    ok = bad = 0
    for v in ARCO_VARS:
        cmd = [PY, "-u", FETCH, "--var", v, "--hour", str(hour), "--date", dstr,
               "--outdir", outdir, "--conn", "4", "--retries", str(retries)]
        with open(logf, "a", encoding="utf-8") as fh:
            fh.write("\n$ %s\n" % " ".join(cmd))
            r = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT)
        if r.returncode == 0:
            ok += 1
        else:
            bad += 1
    return ok, bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", required=True)
    ap.add_argument("--cases-root", default=r"D:\Developer\FengWu_All\fengwu_run\cases")
    ap.add_argument("--log", default=r"D:\Developer\FengWu_All\wrf_case\era5_newcases.log")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--retries", type=int, default=3)
    a = ap.parse_args()

    dates = [x.strip() for x in a.dates.split(",") if x.strip()]
    tasks = []
    for D in dates:
        dd = date(int(D[:4]), int(D[4:6]), int(D[6:]))
        d_prev = (dd - timedelta(days=1)).strftime("%Y-%m-%d")
        d_cur = dd.strftime("%Y-%m-%d")
        # ★ `fetch_chunk_http.py` **自己会在 outdir 下再加一层 `parts/`**
        #   ⇒ 这里必须传**个案目录本身**，否则会落成 `parts/parts/`，
        #     而 `need()` 查的是 `parts/<file>` ⇒ 永远判"缺" ⇒ **无限重取**。
        #   （实测踩过：`cases\20260925\parts\parts\2026-09-25_00_z_L1000.npy`）
        outdir = os.path.join(a.cases_root, D, "parts")
        os.makedirs(outdir, exist_ok=True)
        tasks.append((d_prev, 18, os.path.join(a.cases_root, D)))
        tasks.append((d_cur, 0, os.path.join(a.cases_root, D)))

    print("个案 %d 个 ⇒ %d 个（日期,时刻）组合；每个 %d 个原始变量（拆成 %d 个通道），共 %d 次取数"
          % (len(dates), len(tasks), len(ARCO_VARS), len(CHANNELS),
             len(tasks) * len(ARCO_VARS)))
    t0 = time.time()
    for rnd in range(a.rounds):
        todo = [t for t in tasks if need(t[0], t[1], t[2])]
        if not todo:
            print("\n✅ 全部取齐"); break
        print("\n=== 第 %d/%d 轮：待取 %d 个时刻（%d 个通道）==="
              % (rnd + 1, a.rounds, len(todo), sum(len(need(*t)) for t in todo)), flush=True)
        with ThreadPoolExecutor(max_workers=a.jobs) as ex:
            rs = list(ex.map(lambda t: do_one(t[0], t[1], t[2], a.log, a.retries), todo))
        print("  本轮 ok=%d bad=%d" % (sum(r[0] for r in rs), sum(r[1] for r in rs)), flush=True)
    left = sum(len(need(*t)) for t in tasks)
    print("\n=== 结束：仍缺 %d 个通道，用时 %.1f min ===" % (left, (time.time() - t0) / 60))
    return 0 if left == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
