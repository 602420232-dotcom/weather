# 条 8：GPR 风险权重产物（2026-11-28）

19 条之条 8 原文：「贝叶斯+GPR | `gpr_risk/model.py`、`active_obs/bayesian_observer.py` 存在；**权重无产物**」。
本目录提供**可加载、可复现**的 GPR 权重产物。

## 产物

| 文件 | 说明 |
|---|---|
| `gpr_risk_artifact.joblib` | `{gpr, scaler_x, scaler_y, metrics}`，sklearn `GaussianProcessRegressor` |
| `gpr_risk_metrics.json` | 训练/测试指标 |
| `train_gpr_risk.py` | 复现训练（在 `trae-uav-model-engine` 容器内跑） |
| `export_residuals.py` | 从 `pathplan_truth` 导出真实残差样本（在 `trae-wrf-processor` 容器内跑） |

## 数据与方法

- 特征：`(lat, lon)`；目标：**100 m 风速残差** `|Δwind| = |hypot(u,v)_plan − hypot(u,v)_truth|`
- 来源：`D:\weather\pathplan_truth`（2026-09-15 例，lead 6 h），1500 个随机格点
- 训练/测试：500 / 100（GPR O(n³)，控制规模）
- 核：`ConstantKernel × RBF(2D) + WhiteKernel`

## 指标（留出测试集 100 点）

```
train_rmse 0.3169 m/s
test_rmse  0.7235 m/s
test_mae   0.5302 m/s
test_r2    0.7895
target mean/std: 1.98 / 1.35 m/s
```

## 复现

```bash
# 1) 在 wrf-processor 容器里导出残差（需要 pathplan_truth 已挂载/拷入 /tmp/wdata）
docker cp export_residuals.py trae-wrf-processor:/tmp/ && docker exec trae-wrf-processor python3 /tmp/export_residuals.py
# 2) 在 model-engine 容器里训练
docker cp <host>/gpr_residuals.npz trae-uav-model-engine:/tmp/
docker cp train_gpr_risk.py trae-uav-model-engine:/tmp/ && docker exec trae-uav-model-engine python3 /tmp/train_gpr_risk.py
```

## 说明与边界

- 这是 **sklearn GPR**（`meteor_forecast.py` / `bayesian_observer.py` 同一族），**不是** `gpr_risk/model.py` 的 gpytorch 版本；后者仍未被服务引用（torch/gpytorch 重依赖，未在容器内安装）。
- 训练只用了**单例、单提前量（6 h）**的残差，属"有产物、可复现"的最小交付，**不能**宣称"全工况标定"。
- 产物当前只落证据目录，未接入在线推理链路；接入需服务侧加载 joblib 并做版本管理（P2）。
