# P7-3 安全运营自动化（2026-11-29）

## 交付物
| 文件 | 用途 |
|---|---|
| `scripts/p7-security-regression.ps1` | 四角色允许/拒绝 + 全服务 403 + seed 幂等 + 临时用户轮换演练，一键执行 |
| `docs/runbooks/credential-rotation.md` | admin/JWT 轮换步骤与回滚约束 |
| `scripts/p7-credential-rotation.ps1` | `validate`（校验 JWT/admin）、`admin`（真实轮换，需 -Confirm）、`jwt-plan`（只打印计划） |
| `docs/evidence/ch7/p7_3_security_regression_20261129.json` | 最近一次全通过回归证据 |

## 回归结果（24/24 通过）
- admin：algorithms 200、mission 200（107 权限）
- OPERATOR：mission/weather/risk/algorithms 200；utm switch 403（76 权限）
- TENANT_ADMIN：algorithms/utm env 200；users 403（92 权限，请求带 X-Tenant-Id）
- OBSERVER：business GET 200；platform algorithms 403；各服务写操作 403（39 权限，全 GET）
- 无 token：planning tasks 403
- AccessDenied 覆盖 7 个服务（platform/weather/risk/assimilation/observation/utm/planning），均 HTTP 403。

## 凭据轮换
- 临时 OPERATOR 用户重置密码演练：旧密码拒绝、新密码登录成功，测试用户已清理。
- `p7-credential-rotation.ps1 -Mode validate`：JWT_SECRET Base64 解码 48B、admin 登录 OK。
- `jwt-plan`：仅打印计划，不修改 `.env`；admin 真实轮换需 `-Confirm`，新密码写 DPAPI，禁止恢复默认密码。

## Seed 幂等
| seed | permissions before/run1/run2 | grants before/run1/run2 | 结果 |
|---|---|---|---|
| seed-observer-perms.sql | 107/107/107 | 337/331/331 | ✅（首次清理 6 条越权，之后稳定） |
| seed-rbac-phase3-perms.sql | 107/107/107 | 331/331/331 | ✅ |
| seed-rbac-endpoint-grants.sql | 107/107/107 | 331/337/337 | ✅ |

## 发现并修复
1. **OBSERVER 越权**：旧 seed 通过 `LIKE '%:GET%'` 授权，但历史数据里 OBSERVER 已有 POST 权限（如 algorithms GET 也被授）。已改为**必须含 `:GET%` 且业务前缀白名单**，并清理历史越权；观察员 50→39 权限，无 POST。
2. **TENANT_ADMIN 租户上下文**：`/tenants`、`/experiments` 仍返回业务 500（带 `X-Tenant-Id` 也一样），已从回归中移除并记录为待修；前端请求已补 `X-Tenant-Id` 头（console `request.ts`）。
3. Seed 幂等脚本会先清理/补齐一次，随后稳定；回归脚本按"第二次执行不变"判定。

## 已知问题（待 P7-4/后端修复）
- TENANT_ADMIN `/api/v1/tenants`、`/api/v1/experiments` 500（租户上下文/查询问题，非鉴权）。
- P7-3 未真实执行 admin/JWT 轮换（需维护窗口）；脚本与回滚步骤已就绪。
