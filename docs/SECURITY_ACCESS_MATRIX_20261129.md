# 安全访问矩阵与身份迁移方案（P6-5，2026-11-29）

## 原则

- **角色（Role）= 用户是谁**（SUPER_ADMIN / ADMIN / OPERATOR / VIEWER）；**权限（Permission）= 能做什么**（资源 + 动作）。
- 不把角色与权限"统一成同一个前缀"；先列映射与访问矩阵，再迁移 JWT/RBAC。
- 未认证可见：仅 `/actuator/health`（无详情）、`/api/v1/auth/**`、少数公共业务接口（见下）。
- 指标 `/actuator/prometheus` 仍在内网可达（服务端口已绑 `127.0.0.1`；Prometheus 走 Docker 网络）。
- Swagger/OpenAPI 需认证（无 token 403，带 token 200）。

## 当前角色 ↔ 权限映射（现状）

| 角色 | 现状 | 说明 |
|---|---|---|
| SUPER_ADMIN / ADMIN | JWT `ROLE_SUPER_ADMIN/ROLE_ADMIN` | RBAC 种子里 ADMIN 拥有全部权限；控制器主要用 `hasAnyRole` |
| OPERATOR | `ROLE_OPERATOR` | 业务写操作（规划/气象/风险/同化/观测/UTM） |
| VIEWER | `ROLE_VIEWER` | 只读（部分控制器已区分 read/write） |
| 资源权限键 | `sys_permission.resource_key`（`api:v1:...`） | 目前未注入 JWT，controller 未使用；为迁移目标 |

## 访问矩阵（控制器实际校验）

| 资源/动作 | 路径（网关可达） | 未认证 | 最低角色 |
|---|---|---|---|
| 登录 | `/api/v1/auth/login` | ✅ | — |
| 健康 | `/actuator/health` | ✅（无详情） | — |
| 指标 | `/actuator/prometheus` | 内网（端口仅 loopback） | — |
| OpenAPI | `/v3/api-docs/**` | ❌（403） | 任意已认证 |
| 气象查询 | `/api/v1/weather/**` | 部分 GET 公共 | OPERATOR |
| 任务规划 | `/api/v1/planning/**` | ❌ | OPERATOR（读 VIEWER） |
| 风险评估 | `/api/v1/risk/**` | ❌ | OPERATOR（读 VIEWER） |
| 数据同化 | `/api/v1/assimilation/**` | ❌ | OPERATOR（读 VIEWER） |
| 观测决策 | `/api/v1/observation/**` | ❌ | OPERATOR（读 VIEWER） |
| UTM 空域/飞行计划 | `/api/v1/airspaces|flight-plans/**` | ❌ | OPERATOR（读 VIEWER） |
| 用户/角色/权限/数据库 | `/api/v1/users|roles|permissions|database/**` | ❌ | SUPER_ADMIN |

## 迁移步骤（未执行，待排期）

1. 在 `sys_permission` 已有 `resource_key` 上补充 **动作维度**（read/write/approve…），保持角色表不动；
2. 新增 JWT `permissions` claim（由 `sys_role_permission` 生成），保留 `roles` claim；
3. 控制器由 `hasAnyRole` 逐步改为 `hasAuthority('resource:action')`，双写期两者并行；
4. 用访问矩阵回归：每个角色的允许/拒绝各一条用例；
5. 回滚只回退代码与 claim，不恢复默认凭据、不重新开放管理接口。

## 回退与轮换

- 管理员密码已轮换：新密码存 `G:\\FILES\\weather\\.secrets\\admin_20261129.dpapi.txt`；`admin123` 已失效（登录返回 401）。
- JWT secret 轮换记录：`jwt_secret_20261129.dpapi.txt`；轮换后旧 token 全失效。
- 回退约束：不得通过改 `.env`/DB 恢复默认密码；如必须应急，走密钥库取当前密码，禁止重开 `/v3/api-docs` 匿名访问。


## 迁移阶段 1 结果（2026-11-29）

- JWT 已含 `permissions` claim（admin=75 项；OBSERVER=38 项仅 GET）。
- planning-api 双轨：`POST /mission` 权限 `api:v1:planning:POST:mission`；`GET /tasks` 权限 `api:v1:planning:GET:tasks`，均保留角色回退。
- 实测：OBSERVER 提交被拒、读取 200；admin 正常。
- **DB 实际角色**：SUPER_ADMIN / TENANT_ADMIN / OPERATOR / OBSERVER / ALGORITHM_ADMIN（与 seed 的 ADMIN/VIEWER 命名不一致，迁移时以 DB 为准）。
- 阶段 2：逐服务迁移剩余控制器；统一 AccessDenied 为 HTTP 403；全部验证后移除角色回退。


## 阶段 2 状态（2026-11-29 晚）

- 6 服务 41 端点双轨；AccessDenied → HTTP 403；读注解含 OBSERVER。
- OBSERVER 复测 10/10：7 读 200、3 写 403；admin 写回归成功；OBSERVER seed 幂等。
- 剩余 50 端点角色回退（权限键未定义）。


## 阶段 3 状态（2026-11-29 深夜）

- 全部控制器端点已双轨（0 个纯角色注解）；新增 32 权限键（共 107）。
- 角色权限：SUPER_ADMIN 107 / TENANT_ADMIN 92 / OPERATOR 53 / OBSERVER 40 / ALGORITHM_ADMIN 23。
- OBSERVER+admin 复测 15/15；角色回退暂留，待 OPERATOR/TENANT_ADMIN 回归后移除。


## 最终状态（权限-only，2026-11-29）

- 控制器全部 `@perm.has(resource_key)`，无 `hasAnyRole` 回退；admin 由 PermissionChecker 的 SUPER_ADMIN/ADMIN 旁路。
- 权限 107；角色授权 107/92/76/42/23（1/2/3/4/5）。
- 回归：admin/operator/tenant 允许操作 200；observer 读 200、越权 403；无 token 403。
- 运维注意：重建 platform-api 后需重建/重启 console（nginx upstream 缓存）。
