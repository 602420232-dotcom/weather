# 第 7 章（原型系统）证据清单

> 目的：给学位论文第 7 章「原型系统与真实链路」提供**可核验证据**，避免"只写文字没有证据"（docs/80 §5.7 的"缺一整层证据"）。
> 证据规范：全部落 `docs/evidence/`（**不放 `target/`**，否则 `mvn clean` 即丢）；每条给"文件 + 复现命令 + 结论"。

更新时间：2026-11-28

---

## 一、证据清单

| # | 证据项 | 对应论文位置 | 状态 | 证据文件 |
|---|---|---|---|---|
| 1 | 平台栈可运行：14 服务 healthy + 基础设施 healthy | 7.x 系统实现 | ✅ | `platform_smoke_20261128/smoke_results.md`、`platform_auth_20261128/auth_evidence.md` |
| 2 | 统一入口与鉴权：网关路由 + demo 登录（200/401/503 行为） | 7.x 系统架构 | ✅ | `platform_auth_20261128/auth_evidence.{md,json}` |
| 3 | 真实 `wrfout` 数据流：`/data` 挂载 → 注册 `fileId` → 解析 | 7.x 数据流 | ✅ | 本目录 `wrf_api_chain_20261128.json`、`fileId.txt` |
| 4 | **真实统计量**（`/api/wrf/stats`，非占位） | 7.x 数值证据 | ✅ | 本目录 `wrf_stats.json`：温度 −2.93~20.45 °C、风速 0~4.8 m s⁻¹、能见度 50~13927 m、19221 格点 |
| 5 | 三个风险量（湍流/能见度/闪电）来自真实 wrfout | 7.x 风险量化 | ✅ | 本目录 `wrf_api_chain_20261128.json`（`/turbulence`、`/visibility`、`/lightning-risk`） |
| 6 | 逐层结构（`/height-layers`，12 层） | 7.x 数据接口 | ✅ | 本目录 `wrf_api_chain_20261128.json` |
| 7 | 部署路径正确性：九个坑逐条实测 | 7.x 可复现性 | ✅ | `../pitfall_audit_20261128.json`、`docs/PITFALL_AUDIT_20261128.md` |
| 8 | 一键复现脚本 | 7.x 附录 | ✅ | 本目录 `smoke_ch7.sh` |
| 9 | **C1 浏览器端到端（容器部署路径）**：登录 → 打开 `/netcdf-preview` → 分片上传真实 wrfout → 合并 → 后端解析 → 页面出真实结果 | 7.x 系统实现 | ✅ | `browser_e2e/01_preview.png`、`02_result.png`、`result.json`、`page_text.txt`（`realDataLoaded=true`，文件 demo.nc 19.68 MB） |
| 10 | 三个科学问题的系统级映射（SQ1/SQ2/SQ3 → 接口/数据） | 7.x 讨论 | 🟡 待论文侧成文 | 需与第 3–6 章口径对齐后补 |
| 11 | 模型层（`model-layer`）落地 trae | 7.x 模型接入 | ❌ 未落地 | 现在不在仓库、无版本管理、无服务引用 |
| 12 | 19 条中 8 条缺失项的处理结论 | 7.x 边界说明 | ❌ 未决 | 见 `docs/134` §6.3 / `docs/80` §5.6 |

---

## 二、一键复现

```bash
bash docs/evidence/ch7/smoke_ch7.sh
```

脚本内容：登录 → 注册 `/data` 下真实 wrfout → 依次请求 `stats/data/height-layers/turbulence/visibility/lightning-risk`，结果写 `docs/evidence/ch7/run_<时间戳>/`。

前提：平台栈已起（14/14 healthy）、`wrf-processor` 已挂 `/data`（见 `docs/DEPLOY_SERVER_20261128.md` §8）。

---

## 三、写论文时的可用/不可用

**可用（有证据）**
- 系统能跑通真实 `wrfout` → 解析 → 统计/风险量，数值与文件一一对应；
- 统一网关/鉴权/服务发现的可运行形态；
- 部署坑与修复（可复现性章节的素材）。

**不可用（没证据，不要写）**
- "预警准确率 +60%"、"UTM 对接"、"适航评估"、"PX4 原生"、"15–20% 续航冗余"（属项目申报口径）；
- 模型层"已集成/已验证"（实际不在仓库、未验证）——只能写成 design，不能写 validated（docs/80 §5.7 第 4 条）。

