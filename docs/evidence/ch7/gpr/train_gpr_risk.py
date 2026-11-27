import json, numpy as np, joblib
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import RBF, WhiteKernel, ConstantKernel
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import mean_squared_error, mean_absolute_error, r2_score

d = np.load("/tmp/gpr_residuals.npz", allow_pickle=True)
lat, lon, y = d["lat"], d["lon"], d["residual"]
X = np.column_stack([lat, lon])
rng = np.random.default_rng(20261128)
# 控制规模：GPR O(n^3)，取 500 训练 / 100 测试
idx = rng.permutation(len(y))
n_train = min(500, len(y) - 100)
tr, te = idx[:n_train], idx[n_train:n_train + 100]
sx = StandardScaler().fit(X[tr]); sy = StandardScaler().fit(y[tr].reshape(-1, 1))
Xtr, Xte = sx.transform(X[tr]), sx.transform(X[te])
ytr, yte = sy.transform(y[tr].reshape(-1, 1)).ravel(), y[te]
kernel = ConstantKernel(1.0, (1e-3, 1e3)) * RBF(length_scale=np.ones(2), length_scale_bounds=(1e-2, 1e3)) + WhiteKernel(1e-2, (1e-6, 1e1))
gpr = GaussianProcessRegressor(kernel=kernel, normalize_y=False, n_restarts_optimizer=2, random_state=0)
gpr.fit(Xtr, ytr)
pred_tr = sy.inverse_transform(gpr.predict(Xtr).reshape(-1, 1)).ravel()
pred_te = sy.inverse_transform(gpr.predict(Xte).reshape(-1, 1)).ravel()
metrics = {
    "n_train": int(len(tr)), "n_test": int(len(te)),
    "train_rmse": round(float(np.sqrt(mean_squared_error(y[tr], pred_tr))), 4),
    "test_rmse": round(float(np.sqrt(mean_squared_error(yte, pred_te))), 4),
    "test_mae": round(float(mean_absolute_error(yte, pred_te)), 4),
    "test_r2": round(float(r2_score(yte, pred_te)), 4),
    "kernel": str(gpr.kernel_),
    "log_marginal_likelihood": round(float(gpr.log_marginal_likelihood_value_), 2),
    "target_stats": {"mean": round(float(y.mean()), 4), "std": round(float(y.std()), 4)},
    "feature": "lat/lon -> |delta wind| at 100 m (case 20260915, lead 6 h)",
}
joblib.dump({"gpr": gpr, "scaler_x": sx, "scaler_y": sy, "metrics": metrics}, "/tmp/gpr_risk_artifact.joblib")
json.dump(metrics, open("/tmp/gpr_risk_metrics.json", "w"), indent=2, ensure_ascii=False)
print(json.dumps(metrics, ensure_ascii=False, indent=2))
