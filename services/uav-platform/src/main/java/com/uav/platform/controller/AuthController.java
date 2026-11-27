package com.uav.platform.controller;

import com.uav.common.security.JwtTokenProvider;
import com.uav.platform.dto.LoginRequest;
import jakarta.annotation.PostConstruct;
import jakarta.validation.Valid;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.ResponseEntity;
import org.springframework.util.StringUtils;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 本地演示用登录端点。
 *
 * <p>路径必须位于 <code>/api/auth/**</code>：{@code JwtAuthenticationFilter.isPublicPath()}
 * 只放行 <code>/api/auth/</code> 前缀，登录本身不能要求携带 Token。</p>
 *
 * <p>凭据复用 Spring Security 的 <code>spring.security.user.*</code>：
 * 用户名默认 <code>admin</code>，密码取环境变量 <code>SECURITY_USER_PASSWORD</code>。
 * 未配置密码时显式返回 503，**绝不**回退到默认口令。</p>
 */
@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private static final Logger log = LoggerFactory.getLogger(AuthController.class);

    private final JwtTokenProvider jwtTokenProvider;

    @Value("${spring.security.user.name:admin}")
    private String demoUser;

    @Value("${spring.security.user.password:}")
    private String demoPassword;

    @Value("${uav.jwt.expiration-ms:7200000}")
    private long expirationMs;

    public AuthController(JwtTokenProvider jwtTokenProvider) {
        this.jwtTokenProvider = jwtTokenProvider;
    }

    @PostConstruct
    public void init() {
        log.info("AuthController initialized: POST /api/auth/login");
    }

    @GetMapping("/ping")
    public Map<String, Object> ping() {
        return Map.of("ok", true);
    }

    @PostMapping("/login")
    public ResponseEntity<Map<String, Object>> login(@Valid @RequestBody LoginRequest request) {
        if (!StringUtils.hasText(demoPassword)) {
            return ResponseEntity.status(503).body(Map.of(
                    "code", 503,
                    "message", "Demo login disabled: SECURITY_USER_PASSWORD is not configured"
            ));
        }

        boolean usernameOk = demoUser != null && demoUser.equals(request.getUsername());
        boolean passwordOk = request.getPassword() != null && MessageDigest.isEqual(
                demoPassword.getBytes(StandardCharsets.UTF_8),
                request.getPassword().getBytes(StandardCharsets.UTF_8)
        );
        if (!usernameOk || !passwordOk) {
            return ResponseEntity.status(401).body(Map.of(
                    "code", 401,
                    "message", "Invalid username or password"
            ));
        }

        String token = jwtTokenProvider.generateToken(demoUser, List.of("ADMIN", "ROLE_ADMIN"), "default");

        Map<String, Object> body = new LinkedHashMap<>();
        body.put("code", 200);
        body.put("message", "login success");
        body.put("token", token);
        body.put("token_type", "Bearer");
        body.put("expires_in", expirationMs / 1000);
        body.put("username", demoUser);
        body.put("roles", List.of("ADMIN"));
        return ResponseEntity.ok(body);
    }
}
