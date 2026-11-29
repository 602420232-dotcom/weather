# P9-1 多租户隔离全覆盖审计（2026-11-29）

## 范围与修复
| 域 | 修复 |
|---|---|
| planning | 创建写当前 tenant；列表按 tenant 过滤；detail/result/mission 做 tenant 校验；cancel 查租户 |
| observation | create 写 tenant；mock/real 列表过滤；get/status 做 tenant 校验 |
| assimilation | submit 覆盖请求 tenantId；列表过滤；get/result/cancel 做 tenant 校验 |
| risk | assess 写当前 tenant；history 用上下文覆盖 tenantId 参数 |
| api-keys | 生成时覆盖 tenantId；list/get/enable/disable/delete 校验租户（跨租户 403/404） |
| experiments/tenants | P8 已完成（写入/列表/详情隔离） |

## 验证（A/B 双租户）
- planning：A 仅见 89，B 仅见 90；A 访问 B 的 90 detail/mission → `任务不存在`（code 3000）。
- observation：A 仅见 1，B 仅见 2；A 访问/更新 B 的 2 → `任务不存在`。
- assimilation：A 仅见 1，B 仅见 2；A 访问 B 的 2 → 404。
- risk：A history 仅 tenant=3，B 仅 tenant=4。
- api-keys：A 列出 B 租户 → code 403；A 读取/删除 B key → code 404；生成时请求体伪造 tenantId 被上下文覆盖。
- 测试数据已清理（tenants/users/planning/observation/assimilation 均归零）。
- 证据：`p9_1_isolation_20261129.json`、`p9_1_cross_after_fix_20261129.json`、`p9_1_apikey_isolation_20261129.json`。

## 边界
- 天气接口为公共只读，无 tenant_id；UTM 空域/飞行计划为全局资源，未纳入租户隔离。
- 平台业务错误沿用 HTTP 200 + code 403/404 约定；前端按 code 处理。
- `/api/v1/users` 对 TENANT_ADMIN 仍 403（设计如此）。

## 结论
P9-1 核心租户域（planning/observation/assimilation/risk/experiments/tenants/api-keys）隔离完成并通过 A/B 交叉验证。
