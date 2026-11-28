#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1-4 · 24 h 扩展第 1 步：为 8 个新案建 wps24（met_em at 00/06/12/18/24）

为什么必须**逐案串行 + 建完即删**
--------------------------------
新案的 GFS 是**全球场**（495 MB/文件），ungrib 产出的 `FILE:` 中间件是
**818 MB/时刻**（既有 9 案用的是 NOMADS 区域子集，只有 8 MB）。
⇒ 5 个时刻 = **4 GB FILE:** + **2.4 GB GRIB** ⇒ **峰值 6.4 GB/案**。
8 案一次性做需要 51 GB ⇒ **VM 装不下**（可用 ~12 GB）。
⇒ 逐案：传 → 建 → **立刻删 FILE:/GRIB** ⇒ 回落到 0.1 GB/案（只剩 met_em）。

★ 幂等：wps24 里已有 5 个 met_em 就跳过。
★ `wps_extend_24h.sh` 用**符号链接**引用 `wps/` 的静态件，所以只需把 GFS 放进 `wps/`。

用法
    python build_wps24_newcases.py --dates 20260927,...,20261002
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

VM = "192.168.85.129"
KEY = os.path.join(os.environ["USERPROFILE"], ".ssh", "wrf_deploy")
GFS_ROOT = r"E:\gfs_osse"
HOURS = ["f000", "f006", "f012", "f018", "f024"]


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def vm(cmd):
    return sh(["ssh", "-i", KEY, "-o", "BatchMode=yes",
               "-o", "StrictHostKeyChecking=no", "dithiothreitol@" + VM, cmd])


def one(D):
    w = "~/osse_cases/%s_00" % D
    # 幂等
    r = vm("ls %s/wps24/met_em.d01.* 2>/dev/null | wc -l" % w)
    if r.stdout.strip() == "5":
        return D, True, "wps24 已存在（5 个 met_em），跳过"
    src = os.path.join(GFS_ROOT, D)
    files = ["gfs.t00z.pgrb2.0p25.%s" % h for h in HOURS]
    miss = [f for f in files if not os.path.exists(os.path.join(src, f))]
    if miss:
        return D, False, "缺 GFS：%s" % ",".join(miss)
    vm("mkdir -p %s/wps" % w)
    for f in files:
        r = sh(["scp", "-i", KEY, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=no",
                os.path.join(src, f), "dithiothreitol@%s:%s/wps/" % (VM, w)])
        if r.returncode != 0:
            return D, False, "scp 失败：%s" % r.stderr.strip()[-70:]
    r = vm("cd ~ && bash ~/wrf_scripts/wps_extend_24h.sh %s 2>&1 | tail -8" % D)
    out = r.stdout + (r.stderr or "")
    ok = "metgrid 出 5 个 met_em" in out
    # ★★ 建完**立刻删中间件**（否则 4 GB/案 会把盘撑满）
    vm("rm -f %s/wps/FILE:* %s/wps/GRIBFILE.* %s/wps/gfs.t00z.pgrb2* "
       "%s/wps24/FILE:* %s/wps24/GRIBFILE.* %s/wps24/gfs.t00z.pgrb2*" % (w, w, w, w, w, w))
    tail = [x.strip() for x in out.splitlines() if "✅" in x or "❌" in x]
    return D, ok, (" | ".join(tail[-2:])[:110] + " ｜ 已删中间件")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", required=True)
    a = ap.parse_args()
    dates = [x.strip() for x in a.dates.split(",") if x.strip()]
    print("wps24 建案 %d 个（**逐案串行**，峰值 6.4 GB/案）" % len(dates))
    t0 = time.time()
    ok = 0
    for D in dates:
        r = one(D)
        ok += r[1]
        print("  %s %s  %s" % (r[0], "✅" if r[1] else "❌", r[2]), flush=True)
        print("     " + vm("df -h /home | tail -1").stdout.strip())
    print("\n=== 完成 %d/%d，用时 %.1f min ===" % (ok, len(dates), (time.time() - t0) / 60))
    return 0 if ok == len(dates) else 1


if __name__ == "__main__":
    sys.exit(main())
