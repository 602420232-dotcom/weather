# 凭据轮换 Runbook（P7-3）

> 适用范围：V2 平台管理员密码、JWT 签名密钥。
> 红线：任何轮换都**不能恢复默认凭据**；不得把新密码/新 JWT secret 写入文档、日志或聊天记录。
> 密钥库：`G:\FILES\weather\.secrets`（Windows DPAPI，仅当前用户可解密）。

## 1. 管理员密码轮换

### 1.1 演练/执行脚本

```powershell
# 只校验当前配置，不改动
pwsh -File .\scripts\p7-credential-rotation.ps1 -Mode validate

# 真实轮换（会立即改动 admin 密码；需显式确认）
pwsh -File .\scripts\p7-credential-rotation.ps1 -Mode admin -Confirm
```

脚本行为：
1. 用当前 admin 密码登录（默认从 DPAPI 读取）；
2. 调用 `/api/v1/users/1/reset-password` 设置新随机密码；
3. 新密码写入 `admin_rotated_<timestamp>.dpapi.txt`（不落明文、不打印）；
4. 验证旧密码失败、新密码可登录；
5. 输出新密钥文件路径。

### 1.2 回滚约束

- **不允许**把密码改回 `admin123` 或任何默认值；
- 轮换失败但密码已改时，用新 DPAPI 文件登录；不要删除它；
- 若新密码文件丢失：只能由另一个 SUPER_ADMIN 重置，或按数据库应急流程处理（需用户确认，禁止写入文档）；
- 旧密码失效后，旧会话 token 在过期前仍有效；需要立即失效时轮换 JWT secret（见下节）。

## 2. JWT 密钥轮换

> 影响：所有已签发 token 立即失效；必须安排维护窗口，并同步重建 gateway/服务/console。

### 2.1 步骤

1. 备份 `.env`（含 secret，确保文件权限；不要提交 git）；
2. 生成新 secret：`openssl rand -base64 48`（必须 Base64 且解码 ≥32 字节）；
3. 更新 `.env` 的 `JWT_SECRET`；
4. 重建服务：
   ```powershell
   docker compose -p uav-platform-v2 -f docker-compose.yml up -d --force-recreate
   docker compose -p uav-platform-v2 -f docker-compose.yml up -d --no-deps --force-recreate console
   ```
5. 验证：
   - 旧 token 请求返回 401/403；
   - admin 用新密码重新登录成功；
   - Prometheus targets 仍 up（10/10）、console 登录/业务页正常。

### 2.2 回滚

- 恢复 `.env` 备份中的旧 `JWT_SECRET`，重复第 4 步重建；
- 旧 token 在回滚后重新有效（安全影响需评估）；
- 若已对外发布/生产，回滚前记录时间窗口并通知使用方。

## 3. 脚本/JWT 计划

`p7-credential-rotation.ps1 -Mode jwt-plan` 只打印计划与校验，不修改 `.env`；JWT 实际应用按上节人工执行（避免误触发全栈重建）。

## 4. 演练记录

- 2026-11-29：临时 OPERATOR 用户重置密码演练通过（旧密码拒绝、新密码可登录），测试用户已清理；见 `trae/docs/evidence/ch7/p7_3_security_automation_20261129.md`。
- admin/JWT 真实轮换尚未在本次执行；执行前需用户确认维护窗口。
