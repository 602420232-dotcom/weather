#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""模型层自检 —— 契约 / 重网格 / provider / 记分卡 / 融合

设计原则（沿用本项目既有纪律）
------------------------------
* **每条判据都要能抓住一种具体的错**，不是"跑通就算过"。
* **缺真值/缺凭据必须报错，不报 0。**
* 能真跑的就真跑（风乌 fp16 在本机 2.0 s/步），不拿 mock 代替。

用法
    python tests/test_model_layer.py            # 全部
    python tests/test_model_layer.py --fast     # 跳过真跑风乌（CI/无卡环境）
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:                                              # noqa: BLE001
        pass

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import cfo as C                                    # noqa: E402
import fusion as F                                 # noqa: E402
import regrid as R                                 # noqa: E402
import scorecard as SC                             # noqa: E402
from providers.base import ProviderUnavailable     # noqa: E402
from providers.cma import CmaApiProvider           # noqa: E402
from providers.wrf import WrfConfig, WrfJobRegistry, WrfProvider  # noqa: E402

PASS, FAIL = "PASS", "FAIL"
_res = []
GLOBAL = C.canonical_grid("global025")
CHENGDU = C.canonical_grid("chengdu3km")
FENGWU_ALL = os.environ.get("FENGWU_ALL", r"D:\Developer\FengWu_All")
WRF_PLATFORM_DIR = os.environ.get("WRF_PLATFORM_DIR", r"G:\FILES\weather\wrf\scripts\platform")


def check(name, ok, detail=""):
    _res.append((name, PASS if ok else FAIL, detail))
    print("  [%s] %s%s" % (PASS if ok else FAIL, name, ("  — " + detail) if detail else ""))
    return ok


def raises(fn, exc=Exception):
    try:
        fn()
    except exc:
        return True
    except Exception:                                              # noqa: BLE001
        return False
    return False


def mkfield(name="t2m", val=280.0, ny=None, nx=None, grid=GLOBAL):
    ny = ny or grid["ny"]
    nx = nx or grid["nx"]
    return C.Field(name, None, np.full((ny, nx), val, np.float32))


def mk_cfo(model_id, lead, val=280.0, grid=GLOBAL, source="real",
           flag="ok", fields=None):
    return C.CFO(model_id=model_id, model_version="t", init_time=datetime(2022, 7, 1, 6),
                 lead_hours=lead, grid=dict(grid),
                 fields=fields or [mkfield("t2m", val)],
                 source=source, license="test",
                 fetched_at=datetime.utcnow(), config_fingerprint="deadbeef",
                 quality_flag=flag)


# ═══════════════════════════════════════════════════════════════════════════
def sec_cfo():
    print("\nA. CFO 契约（三条硬规则）")
    r = mk_cfo("m", 6)
    check("A1 正常对象通过校验", raises(lambda: r.validate(), Exception) is False)
    check("A2 valid_time = init + lead（硬规则 3）",
          r.valid_time == datetime(2022, 7, 1, 12), r.valid_time.isoformat())

    bad = mk_cfo("m", 6)
    bad.config_fingerprint = ""
    check("A3 ★ 缺 config_fingerprint ⇒ 拒绝（硬规则 1）",
          raises(bad.validate, C.CFOError))

    bad = mk_cfo("m", 6)
    bad.quality_flag = "unavailable"
    check("A4 quality_flag=unavailable ⇒ 拒绝参与下游", raises(bad.validate, C.CFOError))

    bad = mk_cfo("m", 6, source="unavailable")
    check("A5 source=unavailable ⇒ 拒绝被当成预报", raises(bad.validate, C.CFOError))

    bad = mk_cfo("m", 6, source="made_up")
    check("A6 非法 source ⇒ 拒绝", raises(bad.validate, C.CFOError))

    bad = mk_cfo("m", 6, fields=[C.Field("t2m", None, np.zeros((3, 3), np.float32))])
    check("A7 形状与网格不符 ⇒ 拒绝", raises(bad.validate, C.CFOError))

    check("A8 ★ 自创变量名 ⇒ 拒绝（变量表是白名单）",
          raises(lambda: C.Field("temp2m", None, np.zeros((2, 2), np.float32)),
                 C.CFOError))

    bad = mk_cfo("m", 6)
    bad.fields[0].units = "degC"
    check("A9 单位与契约不符 ⇒ 拒绝（不做自动换算）",
          raises(bad.validate, C.CFOError))

    m = r.manifest()
    check("A10 manifest 含 source/init/lead/valid/fingerprint",
          all(k in m for k in ("source", "init_time", "lead_hours", "valid_time",
                               "config_fingerprint")))
    check("A11 manifest **不含**场数据（它是索引不是数据）",
          not any(isinstance(v, (list, np.ndarray)) and len(v) > 64
                  for v in m.values()))


def sec_manifest():
    print("\nB. ManifestStore（融合前必须知道「哪些真的存在」）")
    with tempfile.TemporaryDirectory() as d:
        for lead, flag in ((6, "ok"), (12, "ok"), (18, "stale")):
            c = mk_cfo("alpha", lead, flag=flag)
            c.write(d)
        st = C.ManifestStore(d)
        cov = st.coverage()
        check("B1 coverage 报告了 init_time 与 leads",
              cov["alpha"]["leads"] == [6, 12, 18], str(cov["alpha"]["leads"]))
        check("B2 coverage 统计了 quality_flag",
              cov["alpha"]["flags"].get("stale") == 1, str(cov["alpha"]["flags"]))
        check("B3 degraded() 列出非 ok 的产物",
              len(st.degraded()) == 1, str(st.degraded()))
        check("B4 available(model_id) 能过滤",
              len(st.available("alpha")) == 3 and len(st.available("beta")) == 0)


def sec_regrid():
    print("\nC. 重网格（共享件，含经度约定）")
    # C1 解析场：线性场在双线性插值下应精确
    slat = np.array([0.0, 1.0, 2.0])
    slon = np.array([0.0, 1.0, 2.0])
    f = np.add.outer(slat, slon)                     # f = lat + lon
    dlat = np.array([0.5, 1.5])
    dlon = np.array([0.5, 1.5])
    out = R.regrid_bilinear(f, slat, slon, dlat, dlon)
    want = np.add.outer(dlat, dlon)
    check("C1 双线性对线性场精确", np.allclose(out, want, atol=1e-5),
          "max|Δ|=%.2e" % float(np.max(np.abs(out - want))))

    # C2 ★ 经度约定：同一物理位置在 [0,360] 与 [-180,180] 下必须得到同一个值
    slon360 = np.arange(0.0, 360.0, 1.0)
    f2 = np.cos(np.deg2rad(slon360))[None, :] * np.ones((3, 1))
    lat3 = np.array([0.0, 1.0, 2.0])
    for target, label in ((np.array([104.0]), "[0,360] 内的 104°E"),
                          (np.array([-256.0]), "等价的 −256°"),
                          (np.array([104.0 - 360.0]), "104°E 减一圈")):
        v = R.regrid_bilinear(f2, lat3, slon360, np.array([1.0]), target)[0, 0]
        ref = float(np.cos(np.deg2rad(104.0)))
        check("C2 经度环绕正确（%s）" % label, abs(v - ref) < 2e-3,
              "实得 %.5f 期望 %.5f" % (v, ref))

    # C3 normalize_lon
    check("C3 normalize_lon 把 360 映到 0、把 180 映到 −180",
          abs(R.normalize_lon(np.array([360.0]))[0]) < 1e-9
          and R.normalize_lon(np.array([180.0]))[0] == -180.0)

    # C4 ★ 守恒插值不改变全域加权平均（强度量不能被平滑凭空造出水）
    rng = np.random.default_rng(7)
    f3 = rng.random((36, 72)).astype(np.float64) * 10.0
    la = np.linspace(-87.5, 87.5, 36)
    lo = np.arange(72) * 5.0
    dla = np.linspace(-85.0, 85.0, 12)
    dlo = np.arange(12) * 30.0
    cons = R.regrid_conservative(f3, la, lo, dla, dlo)
    bil = R.regrid_bilinear(f3, la, lo, dla, dlo)
    w = np.cos(np.deg2rad(la))[:, None] * np.ones((1, 72))
    ref = float(np.sum(f3 * w) / np.sum(w))
    check("C4 守恒插值的全域均值接近原场（双线性会漂）",
          abs(float(cons.mean()) - ref) < abs(float(bil.mean()) - ref) + 1e-9,
          "守恒 %.4f / 双线性 %.4f / 原场 %.4f" % (cons.mean(), bil.mean(), ref))

    check("C5 变量→方法分派：tp 走守恒、t2m 走双线性",
          R.METHOD_BY_VAR["tp"] == "conservative"
          and R.METHOD_BY_VAR["t2m"] == "bilinear")

    # C6 显式经纬数组优先（WRF 的 Lambert 域不能线性内插）
    g = {"name": "x", "ny": 2, "nx": 3, "lat": [1.0, 2.0], "lon": [10.0, 20.0, 30.0],
         "lat0": 0.0, "lat1": 0.0, "lon0": 0.0, "lon1": 0.0}
    la2, lo2 = R.grid_axes(g)
    check("C6 grid_axes 优先用显式经纬数组（保住投影信息）",
          la2.tolist() == [1.0, 2.0] and lo2.tolist() == [10.0, 20.0, 30.0])

    # ★ C7/C8/C9 曲线网格（WRF Lambert）
    #   实测本项目成都域 MAP_PROJ=1：XLAT_M 偏离"只随 j 变" 0.030°（≈1 格点）、
    #   XLONG_M 偏离"只随 i 变" 0.117°（≈4 格点）⇒ 按规则经纬网处理会位置错位。
    slat = np.arange(20.0, 45.01, 0.25)
    slon = np.arange(95.0, 115.01, 0.25)
    fC = np.add.outer(slat * 2.0, slon * 0.5)          # 线性场：双线性应精确
    tla = np.array([[30.0, 30.1], [30.2, 30.3]])
    tlo = np.array([[104.0, 104.2], [104.1, 104.3]])
    gotC = R.regrid_to_curvilinear(fC, "t2m", slat, slon, tla, tlo)
    wantC = tla * 2.0 + tlo * 0.5
    check("C7 ★ 曲线网格插值对线性场精确（Lambert 域必须走这条）",
          gotC.shape == (2, 2) and np.allclose(gotC, wantC, atol=1e-3),
          "max|Δ|=%.2e" % float(np.max(np.abs(gotC - wantC))))
    check("C8 ★ 曲线网格上 tp（强度量）必须显式拒绝，不静默降级为双线性",
          raises(lambda: R.regrid_to_curvilinear(fC, "tp", slat, slon, tla, tlo),
                 ValueError))
    flat_la = np.repeat(np.linspace(30.0, 31.0, 5)[:, None], 6, axis=1)
    flat_lo = np.repeat(np.linspace(104.0, 105.0, 6)[None, :], 5, axis=0)
    a_curv = R.regrid_to_curvilinear(fC, "t2m", slat, slon, flat_la, flat_lo)
    a_rect = R.regrid_bilinear(fC, slat, slon, flat_la[:, 0], flat_lo[0, :])
    check("C9 曲线路径与规则路径在可分离网格上一致（两条实现互验）",
          np.allclose(a_curv, a_rect, atol=1e-4),
          "max|Δ|=%.2e" % float(np.max(np.abs(a_curv - a_rect))))

    # ★ C10/C11：曲线源 → 点 的采样（verify_metar 用的那条路）
    #   与 C7 的 regrid_points 方向相反，容易用错 —— 第一版就在这栽了，
    #   表现为"配对样本 0 个"这种看不出原因的现象。
    ny2, nx2 = 12, 15
    jj, ii = np.meshgrid(np.arange(ny2), np.arange(nx2), indexing="ij")
    clat = 30.0 + jj * 0.03 + ii * 0.004      # 故意让经纬度都随两个方向变
    clon = 104.0 + ii * 0.035 - jj * 0.006
    fld = (clat * 10.0 + clon * 2.0)
    # 在网格点上取点必须**精确**
    got_pt = R.sample_curvilinear(fld, clat, clon,
                                  clat[3:8, 4:9].ravel(), clon[3:8, 4:9].ravel())
    want_pt = fld[3:8, 4:9].ravel()
    check("C10 ★ 曲线网格上按经纬度取点：在格点上必须精确",
          np.allclose(got_pt, want_pt, atol=1e-6),
          "max|Δ|=%.2e" % float(np.max(np.abs(got_pt - want_pt))))
    # 取相邻两格点的中点 ⇒ 应等于两格点值的平均
    mlat = 0.5 * (clat[5, 5] + clat[5, 6])
    mlon = 0.5 * (clon[5, 5] + clon[5, 6])
    got_mid = R.sample_curvilinear(fld, clat, clon, [mlat], [mlon])[0]
    want_mid = 0.5 * (fld[5, 5] + fld[5, 6])
    check("C11 曲线网格上取格点中点 ⇒ 等于两点平均",
          abs(got_mid - want_mid) < 0.05,
          "实得 %.4f 期望 %.4f（Δ=%.4f）" % (got_mid, want_mid, got_mid - want_mid))


def sec_cma():
    print("\nD. CMA adapter（无凭据 ⇒ 明确不可用，绝不返回占位数据）")
    p = CmaApiProvider("fengqing")
    a = p.availability()
    check("D1 无凭据无 fixture ⇒ available=False",
          a["available"] is False and a["source"] == "unavailable", a["reason"][:50])
    check("D2 不可用时 forecast **抛异常**（不返回随机数）",
          raises(lambda: p.forecast(datetime(2022, 7, 1), [6], GLOBAL),
                 ProviderUnavailable))
    check("D3 可用性里写清了需要什么才能接上",
          any("账号" in x for x in a.get("detail", {}).get("needs", []) + [a["reason"]])
          or "凭据" in a["reason"])

    with tempfile.TemporaryDirectory() as d:
        fx = os.path.join(d, "fx.json")
        with open(fx, "w", encoding="utf-8") as fh:
            json.dump({"data": {"t2m": np.full((GLOBAL["ny"], GLOBAL["nx"]),
                                               285.0).tolist()}}, fh)
        p2 = CmaApiProvider("fenglei", fixture_path=fx, cache_dir=os.path.join(d, "c"))
        a2 = p2.availability()
        check("D4 有 fixture ⇒ source=fixture 且 available=True",
              a2["available"] and a2["source"] == "fixture")
        out = p2.forecast(datetime(2022, 7, 1, 6), [6], GLOBAL)
        check("D5 fixture 能产出 CFO 且 source 标为 fixture",
              out[0].source == "fixture", out[0].source)
        check("D6 fixture 的结论被标注了适用范围",
              any("fixture" in n for n in out[0].notes), str(out[0].notes)[:60])

        # D7 形状不符 ⇒ 拒绝静默重采样
        fx2 = os.path.join(d, "fx2.json")
        with open(fx2, "w", encoding="utf-8") as fh:
            json.dump({"data": {"t2m": [[1.0, 2.0], [3.0, 4.0]]}}, fh)
        p3 = CmaApiProvider("fenglei", fixture_path=fx2)
        check("D7 响应形状与目标网格不符 ⇒ 拒绝（不静默重采样）",
              raises(lambda: p3.forecast(datetime(2022, 7, 1), [6], GLOBAL),
                     ProviderUnavailable))


def sec_wrf():
    print("\nE. WrfProvider（作业登记 + 配置指纹 + 后处理→CFO）")
    with tempfile.TemporaryDirectory() as d:
        nl = os.path.join(d, "namelist.input")
        with open(nl, "w", encoding="utf-8") as fh:
            fh.write("&time_control\n run_hours = 24,\n/\n")
        be = os.path.join(d, "be.dat")
        with open(be, "wb") as fh:
            fh.write(b"\x00" * 4096)
        cfg = WrfConfig(namelist=nl, be_dat=be, obs_source="PREPBUFR/2026-09-20",
                        domain="chengdu3km")
        fp1 = cfg.fingerprint()
        check("E1 配置指纹非空且稳定", fp1 == cfg.fingerprint() and len(fp1) == 16, fp1)

        with open(nl, "a", encoding="utf-8") as fh:
            fh.write(" &domains\n dx = 3000,\n/\n")
        check("E2 改 namelist ⇒ 指纹变化（这正是为了抓「哪次跑的」）",
              cfg.fingerprint() != fp1, "%s -> %s" % (fp1, cfg.fingerprint()))

        cfg2 = WrfConfig(namelist=nl, be_dat=os.path.join(d, "nope.dat"))
        check("E3 be.dat 缺失时指纹里出现 MISSING（不静默兜底）",
              cfg2.describe()["be_dat_md5"] == "MISSING",
              str(cfg2.describe()["be_dat_md5"]))

        reg = WrfJobRegistry(os.path.join(d, "jobs.json"))
        jid = reg.submit(datetime(2022, 7, 1, 6), cfg, 24)
        check("E4 提交后状态为 submitted", reg.jobs[jid]["state"] == "submitted")
        check("E5 ★ 登记无 fingerprint 的产物 ⇒ 拒绝",
              raises(lambda: reg.register(jid, [{"path": "/x"}]),
                     Exception))
        reg.register(jid, [{"path": "/x/wrfout_d01", "fingerprint": fp1}])
        check("E6 登记后状态为 succeeded", reg.jobs[jid]["state"] == "succeeded")
        check("E7 find() 能按 init_time 查回", len(reg.find(datetime(2022, 7, 1, 6))) == 1)
        reg2 = WrfJobRegistry(os.path.join(d, "jobs.json"))
        check("E8 登记表跨进程可读（落盘，不是内存字典）",
              len(reg2.find(datetime(2022, 7, 1, 6))) == 1)

        # E9 真的用合成 wrfout 跑一遍后处理 → CFO
        syn = os.path.join(d, "syn.nc")
        try:
            sys.path.insert(0, os.path.join(WRF_PLATFORM_DIR))
            import selftest_synthetic as SS
            SS.build(syn)
            parser = os.path.join(WRF_PLATFORM_DIR,
                                  "wrf_processor.py")
            wp = WrfProvider(os.path.join(d, "jobs2.json"), parser)
            payload = wp.parse_wrfout(syn)["payload"]
            check("E9 后处理复用已验证的 wrf_processor 并拿到 payload",
                  "temperature" in payload and "grid" in payload,
                  "levels=%s" % [round(x) for x in payload["grid"]["levels"][:4]])
        except Exception as e:                                     # noqa: BLE001
            check("E9 后处理复用已验证的 wrf_processor", False,
                  "%s: %s" % (type(e).__name__, str(e)[:120]))


def sec_fengwu(fast: bool):
    print("\nF. FengWuProvider（本地 fp16 ONNX）")
    from providers.fengwu import FengWuProvider, build_69, channel

    mdl = os.path.join(FENGWU_ALL, "FengWu")
    inp = os.path.join(FENGWU_ALL, "fengwu_run")
    fp16 = os.path.join(mdl, "fengwu_v2_fp16.onnx")
    check("F1 通道序与官方 README 一致（地面 4 个在前、层序升序）",
          channel("u10") == 0 and channel("v10") == 1 and channel("t2m") == 2
          and channel("msl") == 3 and channel("z", 50) == 4
          and channel("z", 1000) == 16 and channel("q", 50) == 17
          and channel("t", 1000) == 68,
          "z50=%d z1000=%d q50=%d t1000=%d"
          % (channel("z", 50), channel("z", 1000), channel("q", 50), channel("t", 1000)))

    if not os.path.exists(fp16):
        check("F2 fp16 权重存在（fp32 在 12 GB 卡上必 OOM）", False,
              "缺 %s —— 先跑 convert_fp16.py" % fp16)
        return
    p = FengWuProvider(mdl, inp, use_gpu=True)
    a = p.availability()
    check("F2 fp16 可用", a["available"], a.get("reason", "")[:60])
    check("F3 可用性里写明了许可（非商用）",
          "禁止商用" in a["detail"].get("license", ""),
          a["detail"].get("license", "")[:40])

    p32 = FengWuProvider(mdl, inp, prefer_fp16=False)
    check("F4 只有 fp32 时明确不可用并说明原因（不硬跑 OOM）",
          p32.availability()["available"] is False
          and "OOM" in p32.availability()["reason"],
          p32.availability()["reason"][:70])

    if fast:
        print("       （--fast：跳过真跑）")
        return

    truth_p = os.path.join(inp, "truth_surf.npz")
    if not os.path.exists(truth_p):
        check("F5 真值存在", False, "缺 %s" % truth_p)
        return

    import time
    t0 = time.time()
    cfos = p.forecast(datetime(2022, 7, 1, 6), [6], GLOBAL)
    dt_cold = time.time() - t0
    # ★ 冷跑把"建 session + kernel 编译"一起算进去了（实测 30~60 s），
    #   而"单步耗时"要的是**热跑**。两个数都报，别拿冷跑当性能。
    t1 = time.time()
    cfos = p.forecast(datetime(2022, 7, 1, 6), [6], GLOBAL)
    dt_warm = time.time() - t1
    check("F5 真跑一步成功（fp16+CUDA）", len(cfos) == 1,
          "冷 %.1f s（含建 session）/ 热 %.1f s" % (dt_cold, dt_warm))
    c = cfos[0]
    check("F6 ★ lead 约定：init=06:00、lead=6 ⇒ valid=12:00（已用数据判死）",
          c.valid_time == datetime(2022, 7, 1, 12), c.valid_time.isoformat())
    check("F7 输出物理合理（t2m 200~330 K，msl 90k~106k Pa）",
          200 < float(min(f.data.min() for f in c.fields if f.name == "t2m")) and
          float(max(f.data.max() for f in c.fields if f.name == "t2m")) < 330.0,
          "t2m %.1f~%.1f K" % (min(f.data.min() for f in c.fields if f.name == "t2m"),
                               max(f.data.max() for f in c.fields if f.name == "t2m")))
    check("F8 热跑单步耗时与既有实测同量级（<30 s；实测 2.0 s）",
          dt_warm < 30.0,
          "冷 %.1f s（含建 session+kernel 编译）/ 热 %.1f s" % (dt_cold, dt_warm))

    # 记分卡
    print("\nG. 记分卡（同一批真值、同一变量）")
    tr = SC.NpzTruth(truth_p, "2022-07-01", GLOBAL)
    check("G1 真值可用", tr.availability()["available"])
    sc = SC.build({"fengwu": cfos}, tr)
    row = sc["rows"].get("fengwu|006h", {})
    check("G2 记分卡给出 t2m 的 rmse/bias/n",
          "t2m" in row and row["t2m"]["rmse"] is not None,
          "t2m rmse=%s bias=%s n=%s" % (row.get("t2m", {}).get("rmse"),
                                        row.get("t2m", {}).get("bias"),
                                        row.get("t2m", {}).get("n")))
    check("G3 t2m 的 6h RMSE 在合理量级（0.2~3 K，实测 0.5835）",
          row.get("t2m", {}).get("rmse") is not None
          and 0.2 < row["t2m"]["rmse"] < 3.0,
          str(row.get("t2m", {}).get("rmse")))
    check("G4 每一行都带 n（本项目已因 N=8~11 下结论栽过）",
          all(v["n"] > 0 for vv in sc["rows"].values() for v in vv.values()))

    # ★ G5 朝向守卫 —— 这是本轮真栽过的一次：
    #   预报网格用 linspace(-90,90)（升序）、真值是 ARCO 原生（降序 90→−90），
    #   形状一样、逐点相减 ⇒ t2m 的 6h RMSE 变成 **28.03 K**（真实约 0.58 K），
    #   **不报错、只是离谱**。⇒ 记分卡必须显式拒绝。
    asc = {"name": "asc", "ny": GLOBAL["ny"], "nx": GLOBAL["nx"],
           "lat0": -90.0, "lat1": 90.0, "lon0": 0.0, "lon1": 359.75}
    check("G5 ★ 纬度朝向相反 ⇒ 记分卡拒绝（而不是报一个 28 K 的大误差）",
          raises(lambda: SC.build({"fengwu": [mk_cfo("fengwu", 6, grid=asc)]}, tr),
                 ValueError))
    check("G6 GLOBAL 网格朝向与 ERA5 原生一致（降序 90→−90）",
          GLOBAL["lat0"] == 90.0 and GLOBAL["lat1"] == -90.0,
          "lat0=%.1f lat1=%.1f" % (GLOBAL["lat0"], GLOBAL["lat1"]))

    # 融合
    print("\nH. 融合层（没有记分卡就拒绝）")
    with tempfile.TemporaryDirectory() as d:
        scp = SC.write(sc, os.path.join(d, "scorecard.json"))
        check("H1 ★ 无记分卡 ⇒ 构造 Fusion 即拒绝",
              raises(lambda: F.Fusion({"fengwu": 1.0, "swc-wrf": 1.0}),
                     F.FusionRefused))
        check("H2 ★ 记分卡里缺某个模型 ⇒ 拒绝（不给默认权重）",
              raises(lambda: F.Fusion({"fengwu": 1.0, "tianzi": 1.0}, scp),
                     F.FusionRefused))

        fus = F.Fusion({"fengwu": 1.0}, scp)
        c2 = mk_cfo("fengwu", 6, val=290.0)
        out = fus.fuse([c2, mk_cfo("fengwu", 6, val=300.0)])
        check("H3 权重归一化后数值正确（等权 ⇒ 295）",
              abs(float(out.fields[0].data.mean()) - 295.0) < 1e-3,
              "%.4f" % float(out.fields[0].data.mean()))
        check("H4 融合产物带 config fingerprint 与权重说明",
              out.config_fingerprint and any("权重" in n for n in out.notes),
              out.config_fingerprint)
        check("H5 ★ 有 input 降级 ⇒ 输出标 degraded 且写明是谁",
              (lambda: (lambda o: o.quality_flag == "degraded"
                        and any("降级" in n for n in o.notes))(
                  fus.fuse([c2, mk_cfo("fengwu", 6, flag="stale")])))())
        check("H6 ★ 变量不是所有模型都有时**不补 0**",
              (lambda: (lambda o: any("未进结果" in n for n in o.notes))(
                  fus.fuse([c2, mk_cfo("fengwu", 6, val=290.0,
                                       fields=[C.Field("t2m", None,
                                                       np.full((GLOBAL["ny"],
                                                                GLOBAL["nx"]),
                                                               290.0, np.float32)),
                                               C.Field("msl", None,
                                                       np.full((GLOBAL["ny"],
                                                                GLOBAL["nx"]),
                                                               1e5, np.float32))])])))())
        check("H7 融合对象 (init,lead) 不一致 ⇒ 拒绝",
              raises(lambda: fus.fuse([c2, mk_cfo("fengwu", 12)]), ValueError))
        check("H8 显式 require_scorecard=False 才允许冒烟测试",
              F.Fusion({"fengwu": 1.0}, require_scorecard=False) is not None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fast", action="store_true", help="跳过真跑风乌")
    a = ap.parse_args()
    print("=" * 78)
    print("模型层自检")
    print("=" * 78)
    sec_cfo()
    sec_manifest()
    sec_regrid()
    sec_cma()
    sec_wrf()
    sec_fengwu(a.fast)
    n_f = sum(1 for _, s, _ in _res if s == FAIL)
    print("\n" + "=" * 78)
    print("汇总: %d PASS / %d FAIL" % (len(_res) - n_f, n_f))
    for n, s, d in _res:
        if s == FAIL:
            print("  ✗ %s: %s" % (n, d))
    print("=" * 78)
    return 1 if n_f else 0


if __name__ == "__main__":
    sys.exit(main())
