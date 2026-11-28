#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 NOAA 的 GFS S3 长期归档并行下载 GFS（**分片独立落盘 + 可续传**）

为什么需要它
------------
加一个个案需要 **GFS 与 ERA5 同日期**，而
    · ERA5/ARCO 只到 20261004（约 10 天滞后）
    · GFS 在 NOMADS 只有 20261005 起（旧日期 `403 "Request for Old Data"`）
⇒ 唯一能补的是 **20260925–20261004**，而它们的 GFS **只在 S3 归档**：
    https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.<YYYYMMDD>/<CC>/atmos/gfs.t<CC>z.pgrb2.0p25.f<FFF>

★★ 第一版有两个致命缺陷（实测各栽了一次）
------------------------------------------
1. **整块攒在内存、最后才写盘**（注释却写着"每块落盘可续传"）
   ⇒ 磁盘上**没有任何中间产物**，崩溃即全丢；且每个文件 500 MB 常驻内存。
2. **worker 对失败分片无限重试**（失败就 `q.insert(0, ...)` 塞回队列）
   ⇒ 卡在 248/249、237/239 **永不结束**。实测就这样白跑了 1.6 小时。

本版的做法
----------
    · **每个分片单独落盘**成 `<dst>.parts/p<offset>`（原子：先 `.tmp` 再 `os.replace`）
    · **续传** = 已存在的分片文件直接跳过（崩溃/重启都安全）
    · **有界重试**：每个分片最多 `--piece-tries` 次；仍失败的记进 `missing`，
      **让整个文件能"结束"并如实报告缺哪几片**，而不是挂死
    · 全部分片齐了才**按偏移顺序拼接**成 `<dst>.part` → `os.replace` 成正式文件
    · 外层 `--rounds` 轮只补缺失分片

⚠️ 网络实测（2026-10-14）：单流 25 KB/s、12 路并行 169–184 KB/s。
   8 日期 × 2 时次 × 495 MB ≈ 7.9 GB ⇒ **约 12 小时**。请后台运行。

用法
    python fetch_gfs_s3.py --dates 20260925,...,20261002 --cycles 00 --hours 0,6 \
        --outdir <目录> [--conn 12] [--jobs 2] [--rounds 5]
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import requests

S3 = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
HDR = {"User-Agent": "Mozilla/5.0 (compatible; research)"}
PIECE = 2 << 20          # 2 MB


def url_of(date, cyc, fh):
    return "%s/gfs.%s/%s/atmos/gfs.t%sz.pgrb2.0p25.f%03d" % (S3, date, cyc, cyc, fh)


def size_of(url):
    r = requests.head(url, timeout=(20, 60), headers=HDR, allow_redirects=True)
    r.raise_for_status()
    return int(r.headers["Content-Length"])


def fetch_piece(url, lo, hi, tries=4):
    last = None
    for t in range(tries):
        try:
            r = requests.get(url, headers={**HDR, "Range": "bytes=%d-%d" % (lo, hi)},
                             timeout=(20, 90))
            r.raise_for_status()
            if len(r.content) != hi - lo + 1:
                raise RuntimeError("only %d/%d" % (len(r.content), hi - lo + 1))
            return r.content
        except Exception as e:                                     # noqa: BLE001
            last = e
            time.sleep(2 * (t + 1))
    raise last


def download(url, dst, conn, piece_tries):
    """分片独立落盘 + 可续传。返回 (成功, 缺失分片数)。"""
    total = size_of(url)
    pdir = dst + ".parts"
    os.makedirs(pdir, exist_ok=True)
    offsets = list(range(0, total, PIECE))
    n_piece = len(offsets)
    have0 = sum(1 for lo in offsets if os.path.exists(os.path.join(pdir, "p%09d" % lo)))

    q = [lo for lo in offsets if not os.path.exists(os.path.join(pdir, "p%09d" % lo))]
    print("      %s：共 %d 片（%.1f MB），已有 %d 片，待下 %d 片"
          % (os.path.basename(dst), n_piece, total / 1e6, have0, len(q)), flush=True)
    if not q:
        pass
    else:
        lock = threading.Lock()
        t0 = time.time()
        done = [0]

        def worker():
            while True:
                with lock:
                    if not q:
                        return
                    lo = q.pop(0)
                hi = min(lo + PIECE, total) - 1
                tmp = os.path.join(pdir, "p%09d.tmp" % lo)
                try:
                    data = fetch_piece(url, lo, hi, piece_tries)
                    with open(tmp, "wb") as fh:
                        fh.write(data)
                    os.replace(tmp, os.path.join(pdir, "p%09d" % lo))   # ★ 原子落盘
                    with lock:
                        done[0] += 1
                except Exception:                                  # noqa: BLE001
                    # ★ **不塞回队列** —— 有界重试，失败就放弃这一片，
                    #   让整个文件能"结束"并如实报告缺哪几片（第一版塞回去 ⇒ 挂死）
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass

        ths = [threading.Thread(target=worker, daemon=True) for _ in range(conn)]
        for t in ths:
            t.start()
        last = 0.0
        while any(t.is_alive() for t in ths):
            time.sleep(10)
            el = time.time() - t0
            if el - last >= 40:
                last = el
                got = have0 + done[0]
                print("      %5d/%d 片  %5.0f s  %6.0f KB/s"
                      % (got, n_piece, el, got * PIECE / 1024 / max(el, 1e-9)), flush=True)
        for t in ths:
            t.join(timeout=5)

    missing = [lo for lo in offsets if not os.path.exists(os.path.join(pdir, "p%09d" % lo))]
    if missing:
        print("      ⚠️ 缺 %d 片（前几个偏移 %s）⇒ 保留 .parts，下轮再补"
              % (len(missing), missing[:5]), flush=True)
        return False, len(missing)

    # 全部齐了 ⇒ 按偏移顺序拼接
    part = dst + ".part"
    with open(part, "wb") as out:
        for lo in offsets:
            with open(os.path.join(pdir, "p%09d" % lo), "rb") as fh:
                shutil.copyfileobj(fh, out, 1 << 20)
    if os.path.getsize(part) != total:
        print("      ❌ 拼接后 %d ≠ %d" % (os.path.getsize(part), total), flush=True)
        return False, -1
    os.replace(part, dst)
    shutil.rmtree(pdir, ignore_errors=True)
    print("      ✅ %s  %.1f MB" % (os.path.basename(dst), total / 1e6), flush=True)
    return True, 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", required=True)
    ap.add_argument("--cycles", default="00")
    ap.add_argument("--hours", default="0,6")
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--conn", type=int, default=12)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--piece-tries", type=int, default=3)
    a = ap.parse_args()

    dates = [x.strip() for x in a.dates.split(",") if x.strip()]
    jobs = []
    for D in dates:
        for c in [x.strip() for x in a.cycles.split(",")]:
            d = os.path.join(a.outdir, D)
            os.makedirs(d, exist_ok=True)
            for fh in [int(x) for x in a.hours.split(",")]:
                jobs.append((D, c, fh,
                             os.path.join(d, "gfs.t%sz.pgrb2.0p25.f%03d" % (c, fh))))
    print("总文件 %d 个" % len(jobs))

    t0 = time.time()
    for rnd in range(a.rounds):
        todo = [j for j in jobs if not (os.path.exists(j[3]) and os.path.getsize(j[3]) > 0)]
        if not todo:
            print("\n✅ 全部完成")
            break
        print("\n=== 第 %d/%d 轮：待下 %d 个 ===" % (rnd + 1, a.rounds, len(todo)), flush=True)
        with ThreadPoolExecutor(max_workers=a.jobs) as ex:
            list(ex.map(lambda j: download(url_of(j[0], j[1], j[2]), j[3], a.conn,
                                           a.piece_tries), todo))
    ok = sum(1 for j in jobs if os.path.exists(j[3]) and os.path.getsize(j[3]) > 0)
    print("\n=== 完成 %d/%d，用时 %.1f min ===" % (ok, len(jobs), (time.time() - t0) / 60))
    return 0 if ok == len(jobs) else 1


if __name__ == "__main__":
    sys.exit(main())
