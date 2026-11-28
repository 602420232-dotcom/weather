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
