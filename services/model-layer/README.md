# model-layer（模型层）——落地副本

> **来源**：`D:\weather\model-layer`（2026-11-28 复制入仓；原目录无版本管理，本目录是其受控副本）。
> **范围**：CFO / providers / obs / fusion / scorecard / regrid + 自测脚本。**不含**原目录的 `tools/`（那是文档编辑脚本，与模型层无关）。
> **状态**：已入仓可运行；**尚未被任何服务引用**（P2-2 的"服务引用"仍待做）。

## 内容

| 文件/目录 | 作用 |
|---|---|
| `cfo.py` | 统一预报对象（字段/元数据契约、配置指纹） |
| `providers/` | 数据源适配：`wrf.py`、`fengwu.py`、`cma.py`、`base.py` |
| `obs/` | 观测侧：METAR 抓取/合并、Little R 解析 |
| `fusion.py` | 融合层（无记分卡即拒绝） |
| `scorecard.py` | 记分卡（质量门） |
| `regrid.py` | 网格重映射 |
| `tests/test_model_layer.py` | **自测脚本**（不是 pytest 风格：`python3 tests/test_model_layer.py`） |
| `tests/test_vinterp.py` | 垂直插值（依赖 `build_met_em.py` 与 wrf-processor 的 `wrf_processor`） |

其余 `build_*`/`fetch_*`/`diag_*`/`sb_*` 为 WRF 预处理与诊断脚本，一并保留以便复现。

## 运行自测（在 `trae-uav-model-engine` 容器内）

```bash
docker cp services/model-layer/. trae-uav-model-engine:/tmp/ml
docker exec trae-uav-model-engine sh -c 'cd /tmp/ml && python3 tests/test_model_layer.py'
```

**2026-11-28 实测结果：44 PASS / 2 FAIL**

| 失败项 | 原因 | 属性 |
|---|---|---|
| E9 后处理复用已验证的 wrf_processor | 脚本里硬编码 Windows 路径 `G:\FILES\weather\wrf\scripts\platform\...`，Linux 容器不存在 | 环境/路径问题，非代码缺陷 |
| F2 fp16 权重存在 | 需要 `D:\Developer\FengWu_All/FengWu/fengwu_v2_fp16.onnx`（12 GB 卡约束） | 缺权重文件 |

> 两条都在"Windows 本机"上可复现通过；容器/CI 需要把路径改为环境变量或相对定位。

## 尚未完成（P2-2 剩余）

1. **服务引用**：目前没有服务 import 本目录（`model-engine` 用的是自己的 `gpr_risk/`、`active_obs/` 等）；
2. **scorecard 产物**：需要真实运行数据才能生成记分卡 JSON（docs/80 §5.2 记的"扫 1090 个 JSON 无 scorecard.json"仍未消除）；
3. 路径硬编码改造（E9/F2 类问题）。

## 溯源

- 原路径：`D:\weather\model-layer`（2026-11-28）
- 原始快照：`D:\weather\platform_snapshot`（2026-10-25，`b6de08c` / 子模块 `81921b3`）不包含本目录（当时未入仓）
- 论文相关：`docs/42_模型层落地记录`（原声称"已落地"），本次落地是把它变成**可核验的仓库资产**
