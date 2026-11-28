import numpy as np
from netCDF4 import Dataset
p = Dataset("/tmp/wdata/pathplan_20260915.nc")
times = p.variables["TimesUTC"][:]
print("times:", list(times))
i = 6  # 06Z
out = {
    "lat2d": np.asarray(p.variables["XLAT"][:], float),
    "lon2d": np.asarray(p.variables["XLONG"][:], float),
    "t2m": np.asarray(p.variables["T2"][i], float),
    "u10": np.asarray(p.variables["U10"][i], float),
    "v10": np.asarray(p.variables["V10"][i], float),
}
p.close()
np.savez_compressed("/tmp/wrf06_fields.npz", **out)
print("saved", {k: (v.shape, float(np.nanmin(v)), float(np.nanmax(v))) for k, v in out.items() if k != "lat2d" and k != "lon2d"})
print("lat range", float(out["lat2d"].min()), float(out["lat2d"].max()), "lon range", float(out["lon2d"].min()), float(out["lon2d"].max()))
