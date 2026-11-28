#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""任务③ · 新个案第 2 步：ERA5 部件 → 风乌 → 重网格 → 侧边界 met_em（宿主机侧）

与既有 9 案的**唯一区别是日期**，流程完全一致（这是能合并统计的前提）：
    1) `assemble_inputs.py`：把 `parts/` 的 1104 个部件拼成
       `input1.npy`（D−1 18Z）与 `input2.npy`（D 00Z）—— 风乌的两个输入帧
    2) `run_fengwu_for_wrf.py`：跑风乌 step 1（lead 6h）+ 重网格到 WRF 域
    3) `build_met_em.py`：只把 **06Z** 那份 met_em 的 8 个变量换成风乌
       （**00Z 保持 GFS** ⇒ 初值仍是分析，只有侧边界来自风乌）

★ 幂等：每步的产物存在且非空就跳过。
★ **风乌必须串行**（显存峰值吃满整卡；并发会回落 CPU，实测慢 60 倍）。

用法
    python sb_newcases_pipeline.py --cases 20260925,...,20261002
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from datetime import date, timedelta

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
ASSEMBLE = r"D:\Developer\FengWu_All\fengwu_run\assemble_inputs.py"


def nm(dstr, hh):
    """宿主机上 met_em 用**下划线**（Windows 不允许文件名含 `:`）。"""
    return "met_em.d01.%s_%02d_00_00.nc" % (dstr, hh)


def run(cmd, logf):
    with open(logf, "a", encoding="utf-8") as fh:
        fh.write("\n$ %s\n" % " ".join(cmd))
        return subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT).returncode == 0


def one(D, metem_root, cases_root, out_root, log):
    dd = date(int(D[:4]), int(D[4:6]), int(D[6:]))
    d1 = (dd - timedelta(days=1)).strftime("%Y-%m-%d")
    d2 = dd.strftime("%Y-%m-%d")
    cdir = os.path.join(cases_root, D)
    pdir = os.path.join(cdir, "parts")
    met00 = os.path.join(metem_root, D + "_00", nm(d2, 0))
    if not os.path.exists(met00):
        return D, False, "缺 00Z met_em（先跑 build_new_cases.sh）：%s" % met00
    npart = len([f for f in os.listdir(pdir) if f.endswith(".npy")]) if os.path.isdir(pdir) else 0
    if npart < 138:
        return D, False, "ERA5 部件只有 %d/138" % npart

    # 1) 拼输入帧
    if not (os.path.exists(os.path.join(cdir, "input1.npy"))
            and os.path.exists(os.path.join(cdir, "input2.npy"))):
        if not run([PY, "-u", ASSEMBLE, "--date1", d1, "--date2", d2,
                    "--h1", "18", "--h2", "0", "--parts", pdir,
                    "--outdir", cdir], log):
            return D, False, "assemble_inputs 失败"

    # 2) 风乌 step 1 + 重网格
    fw = os.path.join(cdir, "fengwu_wrfdomain.nc")
    if not os.path.exists(fw):
        if not run([PY, "-u", os.path.join(HERE, "run_fengwu_for_wrf.py"),
                    "--met-em", met00, "--model-dir", r"D:\Developer\FengWu_All\FengWu",
                    "--input-dir", cdir, "--init", "%sT00:00:00" % d2,
                    "--steps", "1", "--out", fw], log):
            return D, False, "风乌+重网格失败"

    # 3) 只改 06Z 的 met_em
    src = os.path.join(metem_root, D + "_00", nm(d2, 6))
    dst = os.path.join(out_root, D, "met_em_sb_06.nc")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if not (os.path.exists(dst) and os.path.getsize(dst) > 0):
        if not os.path.exists(src):
            return D, False, "缺 06Z met_em：%s" % src
        if not run([PY, "-u", os.path.join(HERE, "build_met_em.py"),
                    "--met-em-in", src, "--fengwu-nc", fw, "--lead", "6",
                    "--out", dst], log):
            if os.path.exists(dst):
                os.remove(dst)
            return D, False, "met_em 手术失败"
    return D, True, "input1/2 + 风乌 + met_em_sb_06"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", required=True)
    ap.add_argument("--cases-root", default=r"D:\Developer\FengWu_All\fengwu_run\cases")
    ap.add_argument("--metem-root", default=r"D:\Developer\FengWu_All\wrf_case\metem_new")
    ap.add_argument("--out-root", default=r"D:\Developer\FengWu_All\wrf_case\sb_new")
    ap.add_argument("--log", default=r"D:\Developer\FengWu_All\wrf_case\sb_new.log")
    a = ap.parse_args()
    cases = [x.strip() for x in a.cases.split(",") if x.strip()]
    print("新个案 %d 个（**串行**：风乌显存吃满整卡，并发会慢 60 倍）" % len(cases))
    t0 = time.time()
    ok = 0
    for D in cases:                       # ★ 串行
        r = one(D, a.metem_root, a.cases_root, a.out_root, a.log)
        ok += r[1]
        print("  %s %s  %s" % (r[0], "✅" if r[1] else "❌", r[2]), flush=True)
    print("\n=== 完成 %d/%d，用时 %.1f min ===" % (ok, len(cases), (time.time() - t0) / 60))
    return 0 if ok == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
