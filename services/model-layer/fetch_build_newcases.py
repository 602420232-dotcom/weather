#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""任务③ 剩余 7 个新个案：**逐案串行**传 GFS → VM 侧 WPS 建案

为什么必须逐案串行（`docs/60 §十四` 的磁盘风险）
------------------------------------------------
VM 的 `/home` 只剩 ~9 GB，而 7 个新个案若一次性传完需要 **7 × 0.99 GB ≈ 6.9 GB**，
再叠加 WPS 与运行产物会撞盘。
`build_new_cases.sh` 在 metgrid 之后会**自动删掉 GRIB 中间件**，
所以只要**一次只传一个案**，峰值就保持在单个个案的量级（~1 GB）✅

★ 幂等：VM 上 met_em 已齐的个案直接跳过。

用法
    python fetch_build_newcases.py --dates 20260926,...,20261002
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


def sh(cmd, **kw):
    # ★ 必须显式 `encoding="utf-8"` —— Windows 默认用 gbk 解码子进程输出，
    #   而 VM 的脚本会打印中文（✅/❌）⇒ `UnicodeDecodeError`，
    #   而且 `stdout` 会变成 `None`，报的却是后面那句
    #   `TypeError: unsupported operand type(s) for +: 'NoneType' and 'str'`。
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def vm(cmd):
    return sh(["ssh", "-i", KEY, "-o", "BatchMode=yes",
               "-o", "StrictHostKeyChecking=no", "dithiothreitol@" + VM, cmd])


def one(D):
    src = os.path.join(GFS_ROOT, D)
    files = [f for f in sorted(os.listdir(src))
             if f.startswith("gfs.") and not f.endswith(".part")]
    if len(files) != 2:
        return D, False, "GFS 不齐（%d 个）" % len(files)
    # 幂等：VM 上已有 met_em 就跳过
    r = vm("ls ~/osse_cases/%s_00/wps/met_em.d01.* 2>/dev/null | wc -l" % D)
    if r.stdout.strip() == "2":
        return D, True, "met_em 已存在，跳过"
    vm("mkdir -p ~/gfs_new/%s" % D)
    for f in files:
        t0 = time.time()
        r = sh(["scp", "-i", KEY, "-o", "BatchMode=yes",
                "-o", "StrictHostKeyChecking=no",
                os.path.join(src, f), "dithiothreitol@%s:~/gfs_new/%s/" % (VM, D)])
        if r.returncode != 0:
            return D, False, "scp 失败：%s" % r.stderr.strip()[-80:]
    # VM 侧建案（ungrib + metgrid + 结构自证 + 删 GRIB）
    r = vm("cd ~ && bash ~/wrf_scripts/build_new_cases.sh %s 2>&1 | tail -12" % D)
    out = r.stdout + r.stderr
    ok = ("metgrid 出 2 个 met_em" in out)
    tail = [x.strip() for x in out.splitlines() if "✅" in x or "❌" in x]
    return D, ok, " | ".join(tail[-3:])[:150]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dates", required=True)
    a = ap.parse_args()
    dates = [x.strip() for x in a.dates.split(",") if x.strip()]
    print("新个案 %d 个（**逐案串行**，峰值 ~1 GB）" % len(dates))
    t0 = time.time()
    ok = 0
    for D in dates:
        r = one(D)
        ok += r[1]
        print("  %s %s  %s" % (r[0], "✅" if r[1] else "❌", r[2]), flush=True)
    print("\n=== 完成 %d/%d，用时 %.1f min ===" % (ok, len(dates), (time.time() - t0) / 60))
    print(vm("df -h /home | tail -1").stdout.strip())
    return 0 if ok == len(dates) else 1


if __name__ == "__main__":
    sys.exit(main())
