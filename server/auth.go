package server

import (
	"crypto/rand"
	"fmt"
	"log"
	"math/big"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"github.com/golang-jwt/jwt/v5"
	"github.com/langkebo/PdsTz1/db"
	"golang.org/x/crypto/bcrypt"
)

const (
	jwtKeyFilename  = "jwt.key"
	authPassKey     = "auth.password_hash"
	authPwdVerKey   = "auth.password_version" // 改密后自增，旧 JWT 随之失效（P2-9）
	serviceTokenKey = "service"               // 内部双写用的短时服务 token scope
	jwtTTL          = 7 * 24 * time.Hour
	serviceTokenTTL = 24 * time.Hour
	keyChars        = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"

	// 登录失败限流：同一 IP 10 分钟内连续失败 5 次后锁定 15 分钟（P2-9）。
	loginFailWindow = 10 * time.Minute
	loginMaxFails   = 5
	loginLockTTL    = 15 * time.Minute

	// 下限与 setup 页的前端校验一致——校验只放在前端等于没放，直接打 API 就能
	// 绕过。上限是 bcrypt 的硬限制：超过 72 字节 GenerateFromPassword 会返回
	// ErrPasswordTooLong，提前挡掉好过让用户收到一句含义不明的「密码加密失败」。
	minPasswordRunes = 8
	maxPasswordBytes = 72
)

// errDataSourceUnavailable 是密码相关读操作失败时统一的回复。这些 handler 绝不能
// 把"读不到"当成"没有设置"：authInit 曾因此在数据库报错时放行，让未认证请求覆盖
// 掉已有的管理员密码。
const errDataSourceUnavailable = "数据源暂时不可用，请稍后重试"

// validatePassword 返回空串表示通过，否则返回可直接展示给用户的中文原因。
func validatePassword(pw string) string {
	if utf8.RuneCountInString(pw) < minPasswordRunes {
		return fmt.Sprintf("密码长度至少 %d 位", minPasswordRunes)
	}
	if len(pw) > maxPasswordBytes {
		return fmt.Sprintf("密码长度不能超过 %d 字节", maxPasswordBytes)
	}
	return ""
}

// loadOrCreateJWTKey reads the 32-byte signing key from keyDir/jwt.key. keyDir is
// the project base dir (next to the executable), NOT the browsable workspace root
// (dataDir) — the signing key must never be listable/downloadable via the file
// manager. Legacy installs kept it at dataDir/jwt.key; if present there and not yet
// at the new location, it is migrated (key preserved, so sessions stay valid) and
// the old file removed so it disappears from the workspace. On first run a random
// key is generated and persisted.
func loadOrCreateJWTKey(keyDir, dataDir string) ([]byte, error) {
	path := filepath.Join(keyDir, jwtKeyFilename)
	// one-time migration out of the old in-workspace location.
	if legacy := filepath.Join(dataDir, jwtKeyFilename); legacy != path {
		if _, err := os.Stat(path); os.IsNotExist(err) {
			if data, rerr := os.ReadFile(legacy); rerr == nil {
				if werr := os.WriteFile(path, data, 0o600); werr == nil {
					_ = os.Remove(legacy)
					log.Printf("[auth] JWT key 已从 %s 迁移到 %s（移出可浏览工作区）", legacy, path)
				}
			}
		}
	}
	if data, err := os.ReadFile(path); err == nil && len(strings.TrimSpace(string(data))) >= 32 {
		return []byte(strings.TrimSpace(string(data))), nil
	}
	buf := make([]byte, 32)
	for i := range buf {
		n, err := rand.Int(rand.Reader, big.NewInt(int64(len(keyChars))))
		if err != nil {
			return nil, fmt.Errorf("generate jwt key: %w", err)
		}
		buf[i] = keyChars[n.Int64()]
	}
	if err := os.WriteFile(path, buf, 0600); err != nil {
		return nil, fmt.Errorf("write jwt key: %w", err)
	}
	log.Printf("[auth] 新 JWT key 已写入 %s", path)
	return buf, nil
}

// authClaims 在标准 JWT 之上携带口令版本与会话类型（P2-9）。
type authClaims struct {
	PwdVer int64  `json:"pwd_ver,omitempty"`
	Scope  string `json:"scope,omitempty"`
	jwt.RegisteredClaims
}

// signJWT issues a 7-day HS256 token for user PdsTz.
func signJWT(key []byte) (string, error) {
	return signJWTWithTTL(key, jwtTTL)
}

// signJWTWithTTL issues an HS256 token for user PdsTz valid for ttl.
func signJWTWithTTL(key []byte, ttl time.Duration) (string, error) {
	return signAuthJWT(key, 0, "", ttl)
}

func signAuthJWT(key []byte, pwdVer int64, scope string, ttl time.Duration) (string, error) {
	return jwt.NewWithClaims(jwt.SigningMethodHS256, authClaims{
		PwdVer: pwdVer,
		Scope:  scope,
		RegisteredClaims: jwt.RegisteredClaims{
			Subject:   "PdsTz",
			ExpiresAt: jwt.NewNumericDate(time.Now().Add(ttl)),
			IssuedAt:  jwt.NewNumericDate(time.Now()),
		},
	}).SignedString(key)
}

func parseAuthClaims(tokenStr string, key []byte) (*authClaims, bool) {
	claims := &authClaims{}
	t, err := jwt.ParseWithClaims(tokenStr, claims, func(t *jwt.Token) (any, error) {
		if _, ok := t.Method.(*jwt.SigningMethodHMAC); !ok {
			return nil, fmt.Errorf("unexpected signing method")
		}
		return key, nil
	})
	if err != nil || !t.Valid {
		return nil, false
	}
	return claims, true
}

// verifyJWT returns true when tokenStr is a valid, non-expired HS256 token.
// 仅校验签名与有效期；是否随改密失效由 verifyAuthToken 结合 pwd_ver 判断。
func verifyJWT(tokenStr string, key []byte) bool {
	_, ok := parseAuthClaims(tokenStr, key)
	return ok
}

// authPasswordVersion 读取当前口令版本；未设置时为 0，兼容升级前已签发的旧 token。
func (s *Server) authPasswordVersion() (int64, error) {
	if s == nil || s.m == nil || s.m.pg == nil {
		return 0, nil
	}
	v, ok, err := s.m.pg.GetSetting(authPwdVerKey)
	if err != nil {
		return 0, err
	}
	if !ok || strings.TrimSpace(v) == "" {
		return 0, nil
	}
	n, perr := strconv.ParseInt(strings.TrimSpace(v), 10, 64)
	if perr != nil {
		return 0, nil
	}
	return n, nil
}

// bumpAuthPasswordVersion 将口令版本加一并落库，使所有旧 JWT 立即失效。
func (s *Server) bumpAuthPasswordVersion(pg *db.DB) (int64, error) {
	cur := int64(0)
	if v, ok, err := pg.GetSetting(authPwdVerKey); err != nil {
		return 0, err
	} else if ok {
		if n, e := strconv.ParseInt(strings.TrimSpace(v), 10, 64); e == nil {
			cur = n
		}
	}
	next := cur + 1
	if err := pg.SetSetting(authPwdVerKey, strconv.FormatInt(next, 10)); err != nil {
		return 0, err
	}
	return next, nil
}

// verifyAuthToken 在签名/有效期之外校验 pwd_ver：改密后旧 token 一律拒绝。
func (s *Server) verifyAuthToken(tokenStr string) bool {
	claims, ok := parseAuthClaims(tokenStr, s.jwtKey)
	if !ok {
		return false
	}
	ver, err := s.authPasswordVersion()
	if err != nil {
		return false
	}
	return claims.PwdVer == ver
}

type loginFailState struct {
	fails       int
	first       time.Time
	lockedUntil time.Time
}

func (s *Server) authClock() time.Time {
	if s.authNow != nil {
		return s.authNow()
	}
	return time.Now()
}

// loginLockRemaining 返回该 key 剩余锁定时间；0 表示未锁定。
func (s *Server) loginLockRemaining(key string) time.Duration {
	now := s.authClock()
	s.authLimitMu.Lock()
	defer s.authLimitMu.Unlock()
	st := s.authFails[key]
	if st == nil {
		return 0
	}
	if now.Before(st.lockedUntil) {
		return st.lockedUntil.Sub(now)
	}
	if !st.first.IsZero() && now.Sub(st.first) > loginFailWindow {
		delete(s.authFails, key)
	}
	return 0
}

// recordLoginFailure 记录一次失败；窗口内达到上限则锁定 loginLockTTL。
func (s *Server) recordLoginFailure(key string) {
	now := s.authClock()
	s.authLimitMu.Lock()
	defer s.authLimitMu.Unlock()
	if s.authFails == nil {
		s.authFails = map[string]*loginFailState{}
	}
	// 防止异常流量把 map 撑大：超过阈值时顺手清理已过期条目。
	if len(s.authFails) > 256 {
		for k, v := range s.authFails {
			if now.After(v.lockedUntil) && now.Sub(v.first) > loginFailWindow {
				delete(s.authFails, k)
			}
		}
	}
	st := s.authFails[key]
	if st == nil || (!st.first.IsZero() && now.Sub(st.first) > loginFailWindow) {
		st = &loginFailState{}
		s.authFails[key] = st
	}
	if st.first.IsZero() {
		st.first = now
	}
	st.fails++
	if st.fails >= loginMaxFails {
		st.lockedUntil = now.Add(loginLockTTL)
		st.fails = 0
		st.first = now
	}
}

func (s *Server) clearLoginFailures(key string) {
	s.authLimitMu.Lock()
	defer s.authLimitMu.Unlock()
	delete(s.authFails, key)
}

// extractToken reads the JWT from Authorization: Bearer header,
// pdstz_token cookie, or ?token= query param (for SSE connections).
func extractToken(r *http.Request) string {
	if h := r.Header.Get("Authorization"); strings.HasPrefix(h, "Bearer ") {
		return strings.TrimPrefix(h, "Bearer ")
	}
	if c, err := r.Cookie("pdstz_token"); err == nil && c.Value != "" {
		return c.Value
	}
	return r.URL.Query().Get("token")
}

// requireAuth wraps h with JWT validation.
// /api/auth/*, /api/health and the Basic Auth gate check are exempt.
func (s *Server) requireAuth(h http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		p := r.URL.Path
		if strings.HasPrefix(p, "/api/auth/") || strings.HasPrefix(p, "/api/internal/gateway/") || p == "/api/health" || p == "/api/basic-auth/check" {
			h.ServeHTTP(w, r)
			return
		}
		tok := extractToken(r)
		if tok == "" {
			writeProductError(w, 401, "unauthorized", "未授权", nil)
			return
		}
		if !s.verifyAuthToken(tok) {
			writeProductError(w, 401, "token_expired", "token 无效或已过期", nil)
			return
		}
		h.ServeHTTP(w, r)
	})
}

// GET /api/auth/status — reports whether the admin password has been initialised.
// 读失败必须回 503 而不是 initialized:false：前端在 initialized:false 时会把用户
// 送到 /setup 去设置密码（login/page.tsx），把数据库故障包装成 200 等于把用户往
// 覆盖已有密码的路上推。
func (s *Server) authStatus(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	hash, _, err := pg.GetSetting(authPassKey)
	if err != nil {
		writeProductError(w, 503, "data_unavailable", errDataSourceUnavailable, nil)
		return
	}
	writeJSON(w, 200, map[string]any{"initialized": hash != ""})
}

// POST /api/auth/init — sets the password for the first time; rejected if already set.
func (s *Server) authInit(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	existing, _, err := pg.GetSetting(authPassKey)
	if err != nil {
		writeProductError(w, 503, "data_unavailable", errDataSourceUnavailable, nil)
		return
	}
	if existing != "" {
		writeProductError(w, 403, "password_already_set", "密码已设置", nil)
		return
	}
	var req struct {
		Password string `json:"password"`
	}
	if err := decode(r, &req); err != nil || req.Password == "" {
		writeProductError(w, 400, "password_required", "密码不能为空", nil)
		return
	}
	if msg := validatePassword(req.Password); msg != "" {
		code, params := passwordValidationCode(req.Password)
		writeProductError(w, 400, code, msg, params)
		return
	}
	hash, err := bcrypt.GenerateFromPassword([]byte(req.Password), bcrypt.DefaultCost)
	if err != nil {
		writeProductError(w, 500, "password_hash_failed", "密码加密失败", nil)
		return
	}
	// 用 INSERT ... ON CONFLICT DO NOTHING 而不是 upsert：上面那次 GetSetting 只是
	// 快速失败路径，真正"仅首次可设"的保证落在主键约束上。bcrypt 要跑几十毫秒，
	// 这期间别的请求完全可能先把密码设好，而读检查本身也可能因故障而失效。
	inserted, err := pg.InsertSettingIfAbsent(authPassKey, string(hash))
	if err != nil {
		writeProductError(w, 500, "save_failed", "保存失败: "+err.Error(), nil)
		return
	}
	if !inserted {
		writeProductError(w, 403, "password_already_set", "密码已设置", nil)
		return
	}
	s.auditEvent(r.Context(), db.AuditEventInput{Category: "认证", Action: "初始化密码", Message: "首次设置登录密码", Result: "success", Actor: "PdsTz", IP: clientIP(r)})
	if err := pg.SetSetting(authPwdVerKey, "1"); err != nil {
		log.Printf("[auth] 初始化口令版本失败: %v", err)
	}
	// 首次设密成功：把双写服务 token 写到 pentrack 的 .drt_config.json，让 MCP 双写立即可用。
	s.syncDualWriteConfig()
	ver, _ := s.authPasswordVersion()
	tok, err := signAuthJWT(s.jwtKey, ver, "session", jwtTTL)
	if err != nil {
		writeProductError(w, 500, "token_failed", "token 生成失败", nil)
		return
	}
	writeJSON(w, 200, map[string]any{"token": tok})
}

// POST /api/auth/change-password — changes the admin password. Requires a valid
// token (this route is under /api/auth/* which requireAuth exempts, so the token
// is validated here) AND the current password.
func (s *Server) authChangePassword(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	if !s.verifyAuthToken(extractToken(r)) {
		writeProductError(w, 401, "unauthorized", "未授权", nil)
		return
	}
	var req struct {
		OldPassword string `json:"old_password"`
		NewPassword string `json:"new_password"`
	}
	if err := decode(r, &req); err != nil {
		writeProductError(w, 400, "invalid_request", "请求格式错误", nil)
		return
	}
	if req.NewPassword == "" {
		writeProductError(w, 400, "new_password_required", "新密码不能为空", nil)
		return
	}
	if msg := validatePassword(req.NewPassword); msg != "" {
		code, params := passwordValidationCode(req.NewPassword)
		writeProductError(w, 400, code, msg, params)
		return
	}
	hash, ok, err := pg.GetSetting(authPassKey)
	if err != nil {
		writeProductError(w, 503, "data_unavailable", errDataSourceUnavailable, nil)
		return
	}
	if !ok || hash == "" {
		writeProductError(w, 403, "password_not_initialized", "密码未初始化，请先设置密码", nil)
		return
	}
	if err := bcrypt.CompareHashAndPassword([]byte(hash), []byte(req.OldPassword)); err != nil {
		writeProductError(w, 401, "current_password_incorrect", "当前密码错误", nil)
		return
	}
	newHash, err := bcrypt.GenerateFromPassword([]byte(req.NewPassword), bcrypt.DefaultCost)
	if err != nil {
		writeProductError(w, 500, "password_hash_failed", "密码加密失败", nil)
		return
	}
	if err := pg.SetSetting(authPassKey, string(newHash)); err != nil {
		writeProductError(w, 500, "save_failed", "保存失败: "+err.Error(), nil)
		return
	}
	// 口令版本 +1：之前签发的所有 JWT 立即失效（必须重新登录）。
	ver, verr := s.bumpAuthPasswordVersion(pg)
	if verr != nil {
		log.Printf("[auth] 更新口令版本失败: %v", verr)
		writeProductError(w, 500, "save_failed", "保存失败: "+verr.Error(), nil)
		return
	}
	s.auditEvent(r.Context(), db.AuditEventInput{Category: "认证", Action: "修改密码", Message: "修改登录密码", Result: "success", Actor: "PdsTz", IP: clientIP(r)})
	// 改密成功：重签短时服务 token 同步到双写配置。
	s.syncDualWriteConfig()
	// 为当前会话返回新 token；旧 token 因 pwd_ver 不匹配已失效。
	newTok, err := signAuthJWT(s.jwtKey, ver, "session", jwtTTL)
	if err != nil {
		writeProductError(w, 500, "token_failed", "token 生成失败", nil)
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true, "token": newTok})
}

// POST /api/auth/login — validates username/password and returns a JWT.
func (s *Server) authLogin(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	limitKey := "ip:" + clientIP(r)
	if d := s.loginLockRemaining(limitKey); d > 0 {
		sec := int(d.Seconds())
		if sec < 1 {
			sec = 1
		}
		w.Header().Set("Retry-After", strconv.Itoa(sec))
		writeProductError(w, 429, "too_many_attempts", "登录失败次数过多，请稍后再试", nil)
		return
	}
	var req struct {
		Username string `json:"username"`
		Password string `json:"password"`
	}
	if err := decode(r, &req); err != nil {
		writeProductError(w, 400, "invalid_request", "请求格式错误", nil)
		return
	}
	if req.Username != "PdsTz" {
		s.recordLoginFailure(limitKey)
		s.auditEvent(r.Context(), db.AuditEventInput{Category: "认证", Action: "登录", Message: "登录失败：用户名不存在", Result: "failed", Actor: req.Username, IP: clientIP(r)})
		writeProductError(w, 401, "invalid_credentials", "用户名或密码错误", nil)
		return
	}
	hash, ok, err := pg.GetSetting(authPassKey)
	if err != nil {
		writeProductError(w, 503, "data_unavailable", errDataSourceUnavailable, nil)
		return
	}
	if !ok || hash == "" {
		writeProductError(w, 403, "password_not_initialized", "密码未初始化，请先设置密码", nil)
		return
	}
	if err := bcrypt.CompareHashAndPassword([]byte(hash), []byte(req.Password)); err != nil {
		s.recordLoginFailure(limitKey)
		s.auditEvent(r.Context(), db.AuditEventInput{Category: "认证", Action: "登录", Message: "登录失败：密码错误", Result: "failed", Actor: req.Username, IP: clientIP(r)})
		writeProductError(w, 401, "invalid_credentials", "用户名或密码错误", nil)
		return
	}
	s.clearLoginFailures(limitKey)
	s.auditEvent(r.Context(), db.AuditEventInput{Category: "认证", Action: "登录", Message: "登录成功", Result: "success", Actor: req.Username, IP: clientIP(r)})
	// 登录成功：顺带同步双写配置（覆盖「设置密码早于本功能」的老库）。
	s.syncDualWriteConfig()
	ver, _ := s.authPasswordVersion()
	tok, err := signAuthJWT(s.jwtKey, ver, "session", jwtTTL)
	if err != nil {
		writeProductError(w, 500, "token_failed", "token 生成失败", nil)
		return
	}
	writeJSON(w, 200, map[string]any{"token": tok})
}

func passwordValidationCode(password string) (string, map[string]any) {
	if utf8.RuneCountInString(password) < minPasswordRunes {
		return "password_too_short", map[string]any{"min": minPasswordRunes}
	}
	return "password_too_long", map[string]any{"max": maxPasswordBytes}
}
