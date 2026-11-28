#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""24 h 积分 · 第 2 步：造 06/12/18/24 四份风乌侧边界 met_em（00 保持 GFS）

设计（与 6 h 版一致，只是时刻多了）
----------------------------------
    风乌 init 在 D 00Z，`output[k] = init + 6(k+1) h`
    ⇒ **step 1/2/3/4 = D 06/12/18Z 与 D+1 00Z** ✅ 正好是 24 h 积分需要的四个边界时刻
    ⇒ **不需要任何新的 ERA5 下载**（输入帧仍是 D−1 18Z 与 D 00Z）

    `met_em.d01.<D>_00:00:00.nc` = **原始 GFS**      ⇒ 初值 = GFS 分析
    `met_em.d01.<D>_06/12/18:00:00.nc` 与 `..._D+1_00` = **换成风乌** ⇒ 边界来自风乌

★ 幂等：每份 met_em 已存在且非空就跳过（长任务中断后可直接重跑）

用法
    python sb_pipeline_24h.py --cases 20260915,... --jobs 3
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
LEADS = [6, 12, 18, 24]


def sh(cmd, logf):
    with open(logf, "a", encoding="utf-8") as fh:
        fh.write("\n$ %s\n" % " ".join(cmd))
        return subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT).returncode == 0


def one(D, cases_root, metem24_root, out_root, logf):
    from datetime import date, timedelta
    dd = date(int(D[:4]), int(D[4:6]), int(D[6:]))
    h1 = (dd - timedelta(days=1)).strftime("%Y-%m-%d")
    h2 = dd.strftime("%Y-%m-%d")
    cdir = os.path.join(cases_root, D)
    dash = "%s-%s-%s" % (D[:4], D[4:6], D[6:])
    d1 = (dd + timedelta(days=1)).strftime("%Y-%m-%d")

    # ★ 宿主机上 met_em 的文件名用**下划线**而不是冒号 —— Windows 不允许文件名含 `:`
    #   （tar 从 VM 取回时自动替换）。第一版按冒号找 ⇒ 9 个案全报"缺 00Z met_em"，
    #   而文件明明就在那儿。传回 VM 时再 `os.replace` 改回冒号。
    def nm(dstr, hh):
        return "met_em.d01.%s_%02d_00_00.nc" % (dstr, hh)

    # 1) 风乌 step 1..4 → 重网格（一次给出 lead 6/12/18/24）
    fw = os.path.join(cdir, "fengwu_wrfdomain_24h.nc")
    if not os.path.exists(fw):
        met00 = os.path.join(metem24_root, D + "_00", nm(dash, 0))
        if not os.path.exists(met00):
            return D, False, "缺 00Z met_em：%s" % met00
        if not sh([PY, "-u", os.path.join(HERE, "run_fengwu_for_wrf.py"),
                   "--met-em", met00, "--model-dir", r"D:\Developer\FengWu_All\FengWu",
                   "--input-dir", cdir, "--init", "%sT00:00:00" % h2,
                   "--steps", "1,2,3,4", "--out", fw], logf):
            return D, False, "风乌+重网格失败"

    # 2) 逐时刻手术（00 不动）
    outd = os.path.join(out_root, D)
    os.makedirs(outd, exist_ok=True)
    for lead in LEADS:
        ds = d1 if lead == 24 else dash
        hh = 0 if lead == 24 else lead
        src = os.path.join(metem24_root, D + "_00", nm(ds, hh))
        dst = os.path.join(outd, nm(ds, hh))
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            continue
        if not os.path.exists(src):
            return D, False, "缺源 met_em（lead %d）：%s" % (lead, src)
        if not sh([PY, "-u", os.path.join(HERE, "build_met_em.py"),
                   "--met-em-in", src, "--fengwu-nc", fw, "--lead", str(lead),
                   "--out", dst], logf):
            if os.path.exists(dst):
                os.remove(dst)
            return D, False, "手术失败（lead %d）" % lead
    return D, True, "4 份边界 + 1 份 GFS 初值"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="20260915,20260916,20260917,20260918,"
                                      "20260920,20260921,20260922,20260923,20260924")
    ap.add_argument("--cases-root", default=r"D:\Developer\FengWu_All\fengwu_run\cases")
    ap.add_argument("--metem24-root", default=r"D:\Developer\FengWu_All\wrf_case\metem24")
    ap.add_argument("--out-root", default=r"D:\Developer\FengWu_All\wrf_case\sb24")
    ap.add_argument("--log", default=r"D:\Developer\FengWu_All\wrf_case\sb24.log")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    cases = [x.strip() for x in a.cases.split(",") if x.strip()]
    print("个案 %d 个；风乌需 4 步（lead 6/12/18/24）" % len(cases))

    t0 = time.time()
    res = []
    with ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for r in ex.map(lambda D: one(D, a.cases_root, a.metem24_root, a.out_root, a.log),
                        cases):
            res.append(r)
            print("  %s %s  %s" % (r[0], "✅" if r[1] else "❌", r[2]), flush=True)
    ok = sum(1 for r in res if r[1])
    print("\n=== 完成 %d/%d，用时 %.1f min ===" % (ok, len(res), (time.time() - t0) / 60))
    return 0 if ok == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())
