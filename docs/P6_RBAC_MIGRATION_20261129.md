# JWT/RBAC 身份迁移（阶段 1，2026-11-29）

## 目标与原则
角色 = 用户是谁；权限 = 能做什么。**保留 roles claim**，新增 `permissions` claim（`sys_permission.resource_key`），控制器双轨校验（权限 OR 角色回退），避免一刀切导致现有用户失权。

## 已实现
1. `JwtService`：新增 `permissions` claim 与 `generateToken(username, roles, permissions)`；`extractPermissions`。
2. `JwtAuthenticationFilter`：roles → `ROLE_*` 之外，把 permissions 原样加入 authorities（如 `api:v1:planning:POST:mission`）。
3. `AuthController.login`：按用户角色查 `sys_role_permission → sys_permission.resource_key`；SUPER_ADMIN 取全量。实测 admin 75 项权限、observer 38 项（仅 GET）。
4. `PermissionChecker`（`@Component("perm")`）：ADMIN/SUPER_ADMIN 放行，其他按 authority 精确匹配。
5. `planning-api` 双轨迁移：
   - `POST /mission`：`@perm.has('api:v1:planning:POST:mission') or hasAnyRole('ADMIN','OPERATOR')`
   - `GET /tasks`：`@perm.has('api:v1:planning:GET:tasks') or hasAnyRole('ADMIN','OPERATOR','VIEWER','OBSERVER')`

## 实测（三面）
| 场景 | 结果 |
|---|---|
| admin 登录 | roles 保留（SUPER_ADMIN/ADMIN/OPERATOR/USER），permissions=75 |
| admin 提交 mission | 成功 |
| OBSERVER 用户登录 | roles=OBSERVER，permissions=38（GET） |
| OBSERVER POST mission | 被拒（`success=false`，AccessDenied 被全局异常包装为业务 2000） |
| OBSERVER GET tasks | 200 成功 |
| 无 token | 401/403 |

## 已知问题与阶段 2
- OBSERVER 角色原本无 `sys_role_permission` 数据（seed 与 DB 角色命名不一致：DB 实际为 SUPER_ADMIN/TENANT_ADMIN/OPERATOR/OBSERVER/ALGORITHM_ADMIN）；已补 GET 权限，但需要把角色-权限矩阵固化进迁移脚本。
- 其他服务仍用 `hasAnyRole`（角色回退），阶段 2 按同一模式逐服务迁移，全部验证后再移除角色回退。
- AccessDenied 目前被全局异常处理包装为 HTTP 200 + `code=2000`；建议阶段 2 改为 HTTP 403 + 明确错误码（不改变授权结果）。
- 回退：只回滚代码/claim；不得恢复默认密码或重开匿名 Swagger。


## 阶段 2（2026-11-29 晚）

- 迁移 6 服务（weather/risk/assimilation/observation/utm/platform）共 41 个 `@PreAuthorize` 双轨：`@perm.has(resource_key) or hasAnyRole(...)`。
- `GlobalExceptionHandler` 新增 AccessDenied/AuthorizationDenied 分支 → **HTTP 403** `{"code":403,"message":"无权限访问该资源"}`（不再 200/code=2000）。
- 读注解补 OBSERVER；OBSERVER 实际为 DB 角色（非 VIEWER）。
- 新增 `scripts/seed-observer-perms.sql`（按 resource_key 授 GET+MENU，幂等；挂入 MySQL init + deploy.sh），重复执行 38→38。
- 复测（OBSERVER token）：weather/risk/assimilation/observation/utm/planning 7 个读接口全 200；planning mission（合法体）/weather point/risk assess 写接口 403；**10/10 通过**；admin 写回归成功。
- 剩余：约 50 个端点仍角色回退（缺对应 resource_key）；阶段 3 补齐权限数据后迁移并移除回退。
- 注意：参数校验先于方法级鉴权，畸形请求体可能先返回业务 1000；拒绝语义用合法请求验证。


## 阶段 3（2026-11-29 深夜）

- 改进注解解析（支持无参 `@PostMapping`/`@GetMapping`），迁移**剩余 50 个**端点；全仓控制器 `@PreAuthorize("hasAnyRole...")` 计数 **0**，全部进入 `@perm.has(key) or hasAnyRole(...)` 双轨。
- 新增 **32 个权限键**（utm/conflict-alerts、environment、algorithms、experiments、system config、auth reset、assimilation gpr 等），`sys_permission` 75→107。
- 新增 `scripts/seed-rbac-phase3-perms.sql`（权限键 + 按原注解角色授权，幂等），挂入 MySQL init + deploy.sh；重复执行 107→107。
- 角色权限基数：SUPER_ADMIN 107、TENANT_ADMIN 92、OPERATOR 53、OBSERVER 40、ALGORITHM_ADMIN 23。
- 复测（OBSERVER + admin）：15/15 通过——9 个读接口 200（含 gpr uncertainty、observation decisions、utm conflict-alerts）；observer 访问 algorithms 403、写 mission 403；admin algorithms/experiments/tenants/utm-env 200。
- **角色回退仍保留**（安全网）：待 OPERATOR/TENANT_ADMIN 全量回归后再移除，当前不宣称"已完全去角色化"。


## 阶段 4（2026-11-29 深夜，权限-only）

- 移除全部 91 处 `or hasAnyRole(...)` 回退，控制器仅保留 `@perm.has(resource_key)`；全仓 `hasAnyRole` 计数 0。
- 新增 `scripts/seed-rbac-endpoint-grants.sql`：按控制器注解角色为 85 个权限键补全 223 条授权（幂等，340→340）；挂入 init + deploy.sh。
- 角色权限基数：SUPER_ADMIN 107、TENANT_ADMIN 92、OPERATOR 76、OBSERVER 42、ALGORITHM_ADMIN 23。
- 复测（权限-only）：
  - admin：mission、algorithms 200；
  - OPERATOR：mission、weather 写、risk 写、algorithms 200；utm environment switch 403（按设计）；
  - TENANT_ADMIN：tenants、experiments、utm-env、algorithms 200；
  - OBSERVER：5 个读接口 200；algorithms 403；mission 403；
  - 无 token：403。
- **重要运维**：重建 platform-api 后 console nginx 会缓存旧 upstream（登录返回空），必须 `--force-recreate console`；deploy.sh 已自动做，手工重建服务时需注意。
