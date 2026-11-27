import numpy as np
from netCDF4 import Dataset
d = "20260915"
t = Dataset(f"/tmp/wdata/truth_{d}.nc"); p = Dataset(f"/tmp/wdata/pathplan_{d}.nc")
tu = np.asarray(t.variables["U_100m"][:], float); tv = np.asarray(t.variables["V_100m"][:], float)
pu = np.asarray(p.variables["U_100m"][-1], float); pv = np.asarray(p.variables["V_100m"][-1], float)
lat = np.asarray(t.variables["XLAT"][:], float); lon = np.asarray(t.variables["XLONG"][:], float)
t.close(); p.close()
res = np.hypot(pu - tu, pv - tv)          # |Δwind| m/s
mask = np.isfinite(res)
lat, lon, res = lat[mask], lon[mask], res[mask]
rng = np.random.default_rng(20261128)
idx = rng.choice(res.size, size=min(1500, res.size), replace=False)
np.savez_compressed("/tmp/gpr_residuals.npz",
                    lat=lat[idx], lon=lon[idx], residual=res[idx],
                    meta=np.array([d, res.mean(), res.std()], dtype=object))
print("saved", idx.size, "samples; residual mean/std =", round(float(res.mean()),3), round(float(res.std()),3))
