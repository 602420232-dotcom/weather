#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
10–15 分钟临近预报（nowcast）最小实现。

对应 19 条之条 11（「10–15 分钟提前预警」原先 0 命中）。
本脚本**纯标准库**实现，不依赖 numpy/tensorflow，避免重依赖拖垮服务：

  方法：持久性（persistence）+ 最近 N 个样本的线性趋势外推
        - 速度分量 u/v 与温度分别做一元线性最小二乘（t → value）
        - 输出 5 分钟步长的外推序列，直到 horizon_minutes（默认 15，钳制 10–15）
        - 超出风速阈值时给出预警等级与提前量（lead time）
        - 不确定度：残差标准差 + 随提前量线性增长

CLI 契约与其它脚本一致：python nowcast.py nowcast <params_json_file>
输入示例：
  {"horizon_minutes": 15,
   "series": [{"t": 0, "u": 3.0, "v": 1.0, "temp": 25.0}, ...],
   "thresholds": {"wind_speed_ms": 8.0}}
"""
import json
import math
import sys
import logging

logging.basicConfig(level=logging.INFO,
                    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

DEFAULT_HORIZON_MIN = 15.0
MIN_HORIZON_MIN = 10.0
MAX_HORIZON_MIN = 15.0
STEP_MIN = 5.0


def _load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _linfit(points):
    """一元线性最小二乘，返回 (slope, intercept, residual_std)。"""
    n = len(points)
    if n == 0:
        return 0.0, 0.0, 0.0
    if n == 1:
        return 0.0, points[0][1], 0.0
    sx = sum(p[0] for p in points)
    sy = sum(p[1] for p in points)
    sxx = sum(p[0] * p[0] for p in points)
    sxy = sum(p[0] * p[1] for p in points)
    denom = n * sxx - sx * sx
    slope = 0.0 if abs(denom) < 1e-9 else (n * sxy - sx * sy) / denom
    intercept = (sy - slope * sx) / n
    res = [p[1] - (slope * p[0] + intercept) for p in points]
    std = math.sqrt(sum(r * r for r in res) / max(1, n - 1))
    return slope, intercept, std


def nowcast(params):
    horizon = float(params.get('horizon_minutes', DEFAULT_HORIZON_MIN))
    horizon = min(MAX_HORIZON_MIN, max(MIN_HORIZON_MIN, horizon))
    series = params.get('series') or []
    if len(series) < 2:
        return {'success': False, 'error': 'series 至少需要 2 个样本（含 t/u/v，可选 temp）'}

    threshold = float((params.get('thresholds') or {}).get('wind_speed_ms', 8.0))
    window = int(params.get('window', 6))
    pts = sorted(series, key=lambda s: float(s['t']))[-max(2, window):]
    t0 = float(pts[0]['t'])
    rel = [(float(p['t']) - t0, p) for p in pts]

    u_fit = _linfit([(t, float(p['u'])) for t, p in rel])
    v_fit = _linfit([(t, float(p['v'])) for t, p in rel])
    temp_pts = [(t, float(p['temp'])) for t, p in rel if 'temp' in p]
    temp_fit = _linfit(temp_pts) if len(temp_pts) >= 2 else None

    last_t = rel[-1][0]
    last_u = float(rel[-1][1]['u'])
    last_v = float(rel[-1][1]['v'])
    last_speed = math.hypot(last_u, last_v)

    steps = []
    alert = {'level': 'NONE', 'lead_time_minutes': None, 'threshold_ms': threshold}
    lead = 0.0
    while lead <= horizon + 1e-9:
        t = last_t + lead * 60.0
        u = u_fit[0] * t + u_fit[1]
        v = v_fit[0] * t + v_fit[1]
        speed = math.hypot(u, v)
        sigma = math.hypot(u_fit[2], v_fit[2]) + 0.01 * lead
        item = {
            'lead_time_minutes': round(lead, 1),
            'u': round(u, 3),
            'v': round(v, 3),
            'wind_speed_ms': round(speed, 3),
            'persistence_wind_speed_ms': round(last_speed, 3),
            'uncertainty_ms': round(sigma, 3)
        }
        if temp_fit is not None:
            item['temp'] = round(temp_fit[0] * t + temp_fit[1], 3)
        steps.append(item)
        if alert['lead_time_minutes'] is None and speed >= threshold:
            alert['lead_time_minutes'] = round(lead, 1)
            alert['level'] = 'WARNING' if speed < threshold * 1.25 else 'SEVERE'
            alert['reason'] = f'外推风速 {speed:.2f} m/s 达到阈值 {threshold:.2f} m/s'
        lead += STEP_MIN

    return {
        'success': True,
        'method': 'persistence + linear trend (OLS) extrapolation',
        'horizon_minutes': horizon,
        'step_minutes': STEP_MIN,
        'window': len(pts),
        'thresholds': {'wind_speed_ms': threshold},
        'trend': {
            'u_slope_ms_per_min': round(u_fit[0] * 60.0, 4),
            'v_slope_ms_per_min': round(v_fit[0] * 60.0, 4),
            'u_residual_std': round(u_fit[2], 4),
            'v_residual_std': round(v_fit[2], 4)
        },
        'steps': steps,
        'alert': alert,
        'caveat': '方法为持久性+线性外推，不是对流尺度外推；仅适用于 10–15 分钟短临，强对流下请勿单独依赖'
    }


def main():
    if len(sys.argv) < 3:
        print(json.dumps({'success': False, 'error': '缺少输入数据'}, ensure_ascii=False))
        return
    try:
        params = _load(sys.argv[2])
    except Exception as exc:
        print(json.dumps({'success': False, 'error': f'读取输入失败: {exc}'}, ensure_ascii=False))
        return
    try:
        print(json.dumps(nowcast(params), ensure_ascii=False))
    except Exception as exc:
        logger.exception('nowcast 失败')
        print(json.dumps({'success': False, 'error': str(exc)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
