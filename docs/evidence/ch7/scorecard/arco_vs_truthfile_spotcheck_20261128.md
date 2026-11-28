# 抽查：ARCO chunk 与 truth 文件差异（2026-09-15 06Z）

- 对象：`truth_surf.npz` 的 `t2m_06` / `u10_06` vs ARCO `2m_temperature` / `10m_u_component_of_wind` 索引 1110678（2026-09-15 06:00 UTC）。
- 方法：GCS 直取 chunk（zarr v2 key `2m_temperature/1110678.0.0`），blosc 解压 → reshape (721,1440)，与 truth 全网格逐点比较；再取 WRF 域 bbox 内 500 格点比较。

| 量 | 全球均值差 (ARCO−truth) | 全球相关 | 最大绝对差 | 域内偏差 (truth−ARCO) |
|---|---|---|---|---|
| t2m | **−0.66 K** | **0.9717** | 31.0 K | **+4.82 K**（RMSE 6.00） |
| u10 | +0.71 m/s | **0.4564** | 33.2 m/s | +1.00 m/s（RMSE 1.64） |

进一步交叉检查：
- u10 与 ARCO u10 在 05/06/07 三个时次相关都只有 0.4557/0.4564/0.4569；与 ARCO v10 相关 ≈ −0.07；v10 同理（0.34）。
- 对 ARCO 经度做 45°/90°/180°/270° 平移、纬度翻转，u10 相关最高仍只有 0.456（roll 0）。
⇒ truth 文件的 **t2m 与 ARCO 同刻接近但域内偏暖约 5 K**，**u10/v10 不是 ARCO 风场**（来源/口径不明）。

结论：`truth_surf.npz` 不能用作绝对精度真值；记分卡改用 ARCO chunk 直取。
