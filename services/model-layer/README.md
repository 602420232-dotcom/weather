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

**2026-11-28 实测结果（路径已参数化后）：45 PASS / 1 FAIL**

| 失败项 | 原因 | 属性 |
|---|---|---|
| F2 fp16 权重存在 | 需要 `FengWu/fengwu_v2_fp16.onnx`（12 GB 卡约束） | 缺权重文件（外部产物） |

路径已改为环境变量：`FENGWU_ALL`（默认原 Windows 路径）、`WRF_PLATFORM_DIR`（默认原 `G:\...\platform`）。容器内：
`WRF_PLATFORM_DIR=/app/python FENGWU_ALL=/tmp/fengwu PYTHONPATH=... python3 tests/test_model_layer.py` → **45 PASS / 1 FAIL**。

> 两条都在"Windows 本机"上可复现通过；容器/CI 需要把路径改为环境变量或相对定位。

## 服务引用（2026-11-28 已接入）

`trae-uav-model-engine` 已提供 `GET /api/v1/model-layer/status`：
该端点懒加载 `cfo`/`scorecard`，返回 `available/dir/canonical_vars`。实测：

```json
{"available": true, "dir": "/app/model-layer",
 "cfo": "/app/model-layer/cfo.py", "scorecard": "/app/model-layer/scorecard.py"}
```

镜像构建：`FROM model-engine:latest` + `COPY services/model-layer /app/model-layer` + `COPY api/main.py`。

## 尚未完成（P2-2 剩余）

1. **scorecard 产物**：`score_one` 要求真值与预报**同形状**逐点相减；本机 WRF 数据是 3 km 曲线网格（149×129），ERA5 真值是 0.25° 全球（721×1440），而 `regrid_bilinear` 只支持规则网格、`sample_curvilinear` 需逐点采样。缺少"provider 原生 CFO（同网格）+ 对应真值"的现成产物 ⇒ **暂无真实 scorecard JSON**。
   下一步：① 用 `WrfProvider.parse_wrfout` 生成 CFO 并落到真值网格（或用 FengWu 全球输出）；② 再跑 `scorecard.build` + `write`。
2. 在线推理链路引用（目前只到 status 端点，未参与预测）。

## 溯源

- 原路径：`D:\weather\model-layer`（2026-11-28）
- 原始快照：`D:\weather\platform_snapshot`（2026-10-25，`b6de08c` / 子模块 `81921b3`）不包含本目录（当时未入仓）
- 论文相关：`docs/42_模型层落地记录`（原声称"已落地"），本次落地是把它变成**可核验的仓库资产**
