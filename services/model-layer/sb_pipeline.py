#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""侧边界实验 · 宿主机侧流水线（9 个个案）

★ 实验设计：初值用分析，**只把侧边界换成风乌**
------------------------------------------------
`real.exe` 的产物分工是固定的：
    `wrfinput_d01` ← **第一个** met_em（时刻最早的那个）
    `wrfbdy_d01`   ← **所有** met_em（每个时刻一份边界值 + 之间的倾向）

所以只要这样喂 met_em：
    `met_em.d01.<D>_00:00:00.nc` = **原始 GFS**      ⇒ 初值 = GFS 分析
    `met_em.d01.<D>_06:00:00.nc` = **换成风乌大气**  ⇒ 6 小时边界的倾向来自风乌
就得到"**初值用分析、侧边界用风乌**"，而且**不需要动 wrfbdy 的文件格式**。

★ 为什么 00Z 那份必须保持 GFS
    如果两份都换风乌，t=0 的边界值就是风乌而内部是 GFS ⇒ 边界处**初始时刻就打架**，
    那是初始化冲击，不是"侧边界效应"。保持 00Z 为 GFS 才能让差异**只来自
    边界的 6 小时演变**。

★ 与上一轮（`docs/43`）的区别
    上一轮：两份都换 ⇒ 初值也是风乌 ⇒ 那是"AI 预报当初始条件"，方法上不成立。
    本轮：只换 06Z ⇒ 初值仍是分析 ⇒ 这是"风乌能成立的形态"（`docs/43 §3.2`）。

用法
    python sb_pipeline.py --cases 20260915,...,20260924 --jobs 3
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

HERE = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable


def sh(cmd: list, logf: str, tag: str) -> bool:
    with open(logf, "a", encoding="utf-8") as fh:
        fh.write("\n$ %s\n" % " ".join(cmd))
        r = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT)
    if r.returncode != 0:
        print("    ❌ %s 失败（见 %s）" % (tag, logf))
        return False
    return True


def one_case(D: str, cases_root: str, metem_root: str, fw_root: str,
             logf: str) -> dict:
    """一个个案：组装风乌输入 → 跑风乌 → 建 met_em（只换 06Z）。"""
    cdir = os.path.join(cases_root, D)                 # ERA5 部件目录
    parts = os.path.join(cdir, "parts")
    if not os.path.isdir(parts):
        return {"case": D, "ok": False, "why": "缺 ERA5 部件目录"}
    from datetime import date, timedelta
    dd = date(int(D[:4]), int(D[4:6]), int(D[6:]))
    h1, h2 = (dd - timedelta(days=1)).strftime("%Y-%m-%d"), dd.strftime("%Y-%m-%d")

    # 1) 组装两帧（D−1 18Z 与 D 00Z）—— **两帧跨天，必须分别给日期**
    if not sh([PY, "-u", os.path.join(fw_root, "assemble_inputs.py"),
               "--date1", h1, "--date2", h2, "--parts", parts,
               "--h1", "18", "--h2", "0", "--outdir", cdir],
              logf, "%s 组装 input1/input2" % D):
        return {"case": D, "ok": False, "why": "组装失败"}

    # 2) 跑风乌 step 1（lead 6h = D 06Z）并重网格
    #    注意本地文件名里的冒号被 tar 换成了下划线（Windows 不允许 ':'）
    dash = "%s-%s-%s" % (D[:4], D[4:6], D[6:])
    casedir = os.path.join(metem_root, D + "_00")
    met00 = os.path.join(casedir, "met_em.d01.%s_00_00_00.nc" % dash)
    met06 = os.path.join(casedir, "met_em.d01.%s_06_00_00.nc" % dash)
    if not os.path.exists(met00):
        return {"case": D, "ok": False, "why": "缺 00Z met_em：%s" % met00}
    out_nc = os.path.join(cdir, "fengwu_wrfdomain.nc")
    if not sh([PY, "-u", os.path.join(HERE, "run_fengwu_for_wrf.py"),
               "--met-em", met00, "--model-dir", r"D:\Developer\FengWu_All\FengWu",
               "--input-dir", cdir, "--init", "%sT00:00:00" % h2,
               "--steps", "1", "--out", out_nc], logf, "%s 风乌+重网格" % D):
        return {"case": D, "ok": False, "why": "风乌失败"}

    # 3) met_em 手术：**只换 06Z**
    if not os.path.exists(met06):
        return {"case": D, "ok": False, "why": "缺 06Z met_em：%s" % met06}
    sb06 = os.path.join(cdir, "met_em_sb_06.nc")
    if not sh([PY, "-u", os.path.join(HERE, "build_met_em.py"),
               "--met-em-in", met06, "--fengwu-nc", out_nc,
               "--lead", "6", "--out", sb06], logf, "%s met_em 手术" % D):
        return {"case": D, "ok": False, "why": "手术失败"}
    return {"case": D, "ok": True, "met00": met00, "sb06": sb06, "size": os.path.getsize(sb06)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="20260915,20260916,20260917,20260918,"
                                      "20260920,20260921,20260922,20260923,20260924")
    ap.add_argument("--cases-root", default=r"D:\Developer\FengWu_All\fengwu_run\cases")
    ap.add_argument("--metem-root", default=r"D:\Developer\FengWu_All\wrf_case\metem_all")
    ap.add_argument("--fw-root", default=r"D:\Developer\FengWu_All\fengwu_run")
    ap.add_argument("--log", default=r"D:\Developer\FengWu_All\wrf_case\sb_pipeline.log")
    a = ap.parse_args()
    cases = [x.strip() for x in a.cases.split(",") if x.strip()]
    print("个案 %d 个：%s" % (len(cases), cases))

    t0 = time.time()
    res = []
    for i, D in enumerate(cases, 1):
        print("\n[%d/%d] %s ……" % (i, len(cases), D), flush=True)
        r = one_case(D, a.cases_root, a.metem_root, a.fw_root, a.log)
        res.append(r)
        print("    %s %s" % ("✅" if r["ok"] else "❌", r.get("why", "")), flush=True)

    ok = [r for r in res if r["ok"]]
    print("\n=== 完成 %d/%d，用时 %.1f min ===" % (len(ok), len(res), (time.time() - t0) / 60))
    for r in res:
        if not r["ok"]:
            print("  ❌ %s: %s" % (r["case"], r["why"]))
    # 落一份清单给下一步用
    import json
    man = os.path.join(os.path.dirname(a.log), "sb_manifest.json")
    with open(man, "w", encoding="utf-8") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=2)
    print("→ %s" % man)
    return 0 if len(ok) == len(res) else 1


if __name__ == "__main__":
    sys.exit(main())
