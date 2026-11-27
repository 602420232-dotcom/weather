#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""条 14 多机仿真：5/10/20 架，交叉冲突 + V 编队。

在 trae-path-planning 容器内运行（依赖同容器 /app/python/conflict_detector.py）：
  python3 /tmp/multi_uav_sim.py > /tmp/multi_uav_result.json
"""
import json
import math
import random
import sys
import time

sys.path.insert(0, '/app/python')
from conflict_detector import ConflictDetector  # noqa: E402

MIN_SEP = 20.0
TIME_STEP = 1.0
SPEED = 10.0


def crossing_paths(n, seed=42, radius=600.0, steps=60):
    """n 架从圆周向中心汇聚（必然交叉），每秒一个点。"""
    rng = random.Random(seed)
    paths = {}
    for i in range(n):
        ang = 2 * math.pi * i / n + rng.uniform(-0.05, 0.05)
        x0, y0 = radius * math.cos(ang), radius * math.sin(ang)
        pts = []
        for t in range(steps):
            f = t / (steps - 1)
            pts.append((x0 * (1 - f), y0 * (1 - f)))
        paths[f'D{i+1}'] = pts
    return paths


def formation_paths(n, spacing=30.0, steps=40):
    """V 字编队向北飞：长机在前，其余左右交替后撤。"""
    paths = {}
    for i in range(n):
        side = -1 if i % 2 == 0 else 1
        rank = (i + 1) // 2
        x = side * rank * spacing
        y = -rank * spacing * 0.8
        pts = [(x, y + t * SPEED) for t in range(steps)]
        paths[f'F{i+1}'] = pts
    return paths


def run():
    det = ConflictDetector(min_separation=MIN_SEP, time_step=TIME_STEP)
    out = {'min_separation_m': MIN_SEP, 'time_step_s': TIME_STEP, 'scenarios': []}

    for n in (5, 10, 20):
        paths = crossing_paths(n)
        t0 = time.time()
        conflicts = det.detect_conflicts(paths)
        dt_ms = (time.time() - t0) * 1000.0
        suggestions = list(det.resolve_conflicts(
            conflicts, {f'D{i+1}': i for i in range(n)}))
        out['scenarios'].append({
            'name': 'crossing',
            'drones': n,
            'path_points_per_drone': len(next(iter(paths.values()))),
            'conflicts': len(conflicts),
            'min_conflict_separation_m': round(min(
                (c.separation for c in conflicts), default=MIN_SEP), 2),
            'suggestions': len(suggestions),
            'detect_ms': round(dt_ms, 3),
            'resolved_all_pairs': len(suggestions) <= len(conflicts),
        })

    for n in (5, 10, 20):
        paths = formation_paths(n)
        analysis = det.analyze_formation(paths)
        out['scenarios'].append({
            'name': 'formation_v',
            'drones': n,
            'average_separation_m': round(analysis.get('average_separation', 0), 2),
            'min_separation_m': round(analysis.get('min_separation', 0), 2),
            'max_separation_m': round(analysis.get('max_separation', 0), 2),
            'separation_stability_std': round(analysis.get('separation_stability', 0), 3),
            'duration_s': analysis.get('analysis_duration', 0),
        })

    out['note'] = ('多机仿真为几何/时空层面（conflict_detector.py 纯几何检测，'
                   '不含飞行动力学）；目标是验证 5–20 架规模下的冲突检测与编队分析可用性与耗时。')
    return out


if __name__ == '__main__':
    print(json.dumps(run(), ensure_ascii=False, indent=2))
