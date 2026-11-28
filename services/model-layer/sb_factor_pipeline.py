#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0-A′：因子分解 —— 只换「风」或只换「温度」，定位 10m 风速退化来自哪个场

背景（为什么原 P0-A 作废）
--------------------------
原设计是"把风乌的**低层风**订正掉，看退化是否消失"。
**`docs/63` 已证伪其前提**：风乌的低层风**并不弱**（仅地上口径下，边界带 925 hPa
比值 0.8053 → **1.1099**）⇒ **没有可订正的偏差，设计不成立。**

新设计
------
`build_met_em.py` 对 met_em 的改动只有 8 个变量，其中真正影响动力/热力的只有两个：

    A 组：只换 `UU,VV`（风）      —— TT/GHT/RH/地面量**全部保持 GFS**
    B 组：只换 `TT`（温度）        —— 其余**全部保持 GFS**

（两者都以**风乌**为源、以 GFS 的 06Z met_em 为底。）

判据（含量级）
--------------
主判据用 `diag_wind` 的**沿风分量差**（`docs/62` 已证 wind10 不稳，不能用它）：
  · 原值（全换）：**+0.104 m/s**
  · 某组收敛到 **|Δ| < 0.03 m/s** ⇒ 判该场是主因
  · 两组都 < 0.03 ⇒ 两个场都不是主因（回到分析源差异或 WRF 内部过程）
  · 两组都 ≈ +0.104 ⇒ 退化来自任一改动，需再查 GHT/RH

用法
    python sb_factor_pipeline.py --cases 20260915,... --out-root <目录>
"""
from __future__ import annotations

import argparse
import json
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

# 因子分解的两个组
GROUPS = {
    "fwind": "UU,VV",     # A：只换风
    "ftemp": "TT",        # B：只换温度
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="20260915,20260916,20260917,20260918,"
                                      "20260920,20260921,20260922,20260923,20260924")
    ap.add_argument("--cases-root", default=r"D:\Developer\FengWu_All\fengwu_run\cases")
    ap.add_argument("--metem-root", default=r"D:\Developer\FengWu_All\wrf_case\metem_all")
    ap.add_argument("--out-root", default=r"D:\Developer\FengWu_All\wrf_case\factor")
    ap.add_argument("--log", default=r"D:\Developer\FengWu_All\wrf_case\factor.log")
    a = ap.parse_args()

    cases = [x.strip() for x in a.cases.split(",") if x.strip()]
    os.makedirs(a.out_root, exist_ok=True)
    print("个案 %d 个 × %d 组 = %d 次手术"
          % (len(cases), len(GROUPS), len(cases) * len(GROUPS)))

    ok, bad = [], []
    t0 = time.time()
    for D in cases:
        dash = "%s-%s-%s" % (D[:4], D[4:6], D[6:8])
        met06 = os.path.join(a.metem_root, D + "_00",
                             "met_em.d01.%s_06_00_00.nc" % dash)
        fwnc = os.path.join(a.cases_root, D, "fengwu_wrfdomain.nc")
        if not (os.path.exists(met06) and os.path.exists(fwnc)):
            print("  跳过 %s（缺 met_em 或风乌产物）" % D)
            bad.append((D, "缺输入"))
            continue
        d = os.path.join(a.out_root, D)
        os.makedirs(d, exist_ok=True)
        for gname, fields in GROUPS.items():
            out = os.path.join(d, "met_em_%s_06.nc" % gname)
            cmd = [PY, "-u", os.path.join(HERE, "build_met_em.py"),
                   "--met-em-in", met06, "--fengwu-nc", fwnc,
                   "--lead", "6", "--fields", fields, "--out", out]
            with open(a.log, "a", encoding="utf-8") as fh:
                fh.write("\n$ %s\n" % " ".join(cmd))
                r = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT)
            if r.returncode == 0 and os.path.exists(out):
                ok.append((D, gname, out))
                print("  %s %-6s ✅  %.1f MB" % (D, gname, os.path.getsize(out) / 1e6))
            else:
                # ★ 失败时**必须删掉脏产物**：`build_met_em.py` 是先 `shutil.copy2`
                #   再原地改的，中途崩溃会留下一份"改了一半"的文件 ——
                #   而它**看起来是个正常文件**，后面会被当成有效输入用下去。
                #   （本轮实测：`--fields` 崩在"写回原值"之前，留下了一份
                #     "8 个场全被改"的 fwind/ftemp，正是靠调用方的自证才发现。）
                if os.path.exists(out):
                    os.remove(out)
                    print("     （已删除不完整的产物）")
                bad.append((D, gname))
                print("  %s %-6s ❌（见 %s）" % (D, gname, a.log))

    print("\n=== 完成 %d/%d，用时 %.1f min ==="
          % (len(ok), len(cases) * len(GROUPS), (time.time() - t0) / 60))
    for D, g in bad:
        print("  ❌ %s / %s" % (D, g))
    man = os.path.join(a.out_root, "manifest.json")
    with open(man, "w", encoding="utf-8") as fh:
        json.dump({"groups": GROUPS,
                   "ok": [{"case": D, "group": g, "path": p} for D, g, p in ok],
                   "bad": bad}, fh, ensure_ascii=False, indent=2)
    print("→ %s" % man)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
