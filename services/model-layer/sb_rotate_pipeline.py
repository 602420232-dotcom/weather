#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""因果链检验：把边界风旋转固定角度，看 10m 沿风退化是否随剂量变化

要检验的假说（`docs/65 §五`）
----------------------------
「边界风向差（风乌 − GFS）→ WRF 的 10m 沿风分量退化」

★ 剂量-响应设计（三点）
    实测的系统旋转量（带符号逐层中位）：925 hPa **+8.04°**、850 **+7.44°**、700 **+6.20°**
    （注意：`docs/65 §三` 报的 13–19° 是**逐点绝对差**的中位，不是系统旋转 —— 两者含义不同）

| 变体 | `--rotate-scale` | 施加到风乌风向 | 之后「风乌−GFS」的风向差 |
|---|---|---|---|
| （已有）`fwind` | 0 | 0° | **8.04°** |
| **rotA** | **−1** | −8.04° | **0°**（去掉） |
| **rotB** | **+1** | +8.04° | **16.08°**（加倍） |

判据
----
- 若 **rotA 让沿风差收敛到 ≈0**（原 +0.0836）⇒ **风向是原因**
- 若 **rotB 让沿风差明显增大** ⇒ 剂量-响应成立，进一步支持
- 若 rotA 几乎不变 ⇒ **风向不是原因**，回到风场的**垂直结构**（切变、低层急流）

用法
    python sb_rotate_pipeline.py --cases 20260915,... --out-root <目录>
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
VARIANTS = {"rotA": -1.0, "rotB": 1.0}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="20260915,20260916,20260917,20260918,"
                                      "20260920,20260921,20260922,20260923,20260924")
    ap.add_argument("--cases-root", default=r"D:\Developer\FengWu_All\fengwu_run\cases")
    ap.add_argument("--metem-root", default=r"D:\Developer\FengWu_All\wrf_case\metem_all")
    ap.add_argument("--rot-table", default=r"D:\Developer\FengWu_All\wrf_case\rot_table.json")
    ap.add_argument("--out-root", default=r"D:\Developer\FengWu_All\wrf_case\rot")
    ap.add_argument("--log", default=r"D:\Developer\FengWu_All\wrf_case\rot.log")
    a = ap.parse_args()

    if not os.path.exists(a.rot_table):
        sys.exit("❌ 缺旋转表 %s" % a.rot_table)
    cases = [x.strip() for x in a.cases.split(",") if x.strip()]
    print("个案 %d 个 × %d 变体 = %d 次手术"
          % (len(cases), len(VARIANTS), len(cases) * len(VARIANTS)))

    ok, bad, nbad = [], [], 0
    t0 = time.time()
    for D in cases:
        dash = "%s-%s-%s" % (D[:4], D[4:6], D[6:8])
        met06 = os.path.join(a.metem_root, D + "_00",
                             "met_em.d01.%s_06_00_00.nc" % dash)
        fwnc = os.path.join(a.cases_root, D, "fengwu_wrfdomain.nc")
        if not (os.path.exists(met06) and os.path.exists(fwnc)):
            bad.append((D, "缺输入")); continue
        d = os.path.join(a.out_root, D)
        os.makedirs(d, exist_ok=True)
        for vname, sc in VARIANTS.items():
            out = os.path.join(d, "met_em_%s_06.nc" % vname)
            cmd = [PY, "-u", os.path.join(HERE, "build_met_em.py"),
                   "--met-em-in", met06, "--fengwu-nc", fwnc,
                   "--lead", "6", "--fields", "UU,VV",
                   "--rotate-table", a.rot_table, "--rotate-scale", str(sc),
                   "--out", out]
            with open(a.log, "a", encoding="utf-8") as fh:
                fh.write("\n$ %s\n" % " ".join(cmd))
                r = subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT)
            good = r.returncode == 0 and os.path.exists(out)
            if good:
                # ★ 自证：日志里不应出现 ❌（旋转符号/离散度检查）
                txt = open(a.log, encoding="utf-8", errors="replace").read()
                if "❌" in txt.split(cmd[-1])[-1]:
                    good = False
            if good:
                ok.append((D, vname, out))
                print("  %s %-5s scale=%+.0f ✅" % (D, vname, sc))
            else:
                # 失败时删掉脏产物（否则它看起来是个正常文件，会被当输入用下去）
                if os.path.exists(out):
                    os.remove(out); print("     （已删除不完整的产物）")
                bad.append((D, vname)); nbad += 1
                print("  %s %-5s ❌" % (D, vname))

    print("\n=== 完成 %d/%d，用时 %.1f min ==="
          % (len(ok), len(cases) * len(VARIANTS), (time.time() - t0) / 60))
    for D, v in bad:
        print("  ❌ %s / %s" % (D, v))
    man = os.path.join(a.out_root, "manifest.json")
    with open(man, "w", encoding="utf-8") as fh:
        json.dump({"variants": VARIANTS,
                   "ok": [{"case": D, "variant": v, "path": p} for D, v, p in ok],
                   "bad": bad}, fh, ensure_ascii=False, indent=2)
    print("→ %s" % man)
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
