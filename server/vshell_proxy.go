package server

// vshell 免登录入口（Phase 4）：本机反向代理 + 自动登录注入。
//
// 背景：vshell 面板（4.9.x，Web 2.10.1）不像 DesShell 有 `#/loginSSO/<token>` 路由；
// 前端的登录态存在 localStorage 里（AES-128-CTR 加密的 Vuex 缓存，键名
// `<TITLE>__PRODUCTION__<VER>__COMMON__LOCAL__KEY__`）。本代理监听一个本机端口，
// 把所有请求原样转发给 vshell(:8095)，仅对 HTML 响应注入一段引导脚本：
//   1) 用配置的 vshell 账号密码调 `/api/login` 拿到 JWT（按 exp 缓存续期）；
//   2) 按 vshell 前端的存储格式（{value:{TOKEN__/ROLES__KEY__/USER__INFO__}, time, expire}
//      → JSON → AES-128-CTR → Base64）构造 localStorage 值；
//   3) 在 `<head>` 开头注入 `<script>localStorage.setItem(key, value)</script>`，
//      前端加载时直接读到已登录 token → 免登录进入面板。
// 同源（代理端口）保证 localStorage 对 vshell 的 SPA/API 全部生效；去掉
// X-Frame-Options / CSP，便于 PdsTz 前端 iframe 嵌入。
//
// 开关：配置了 vshell 账号密码（config.VshellUser/VshellPass）才启动；
// 端口：env PdsTz_VSHELL_PROXY_PORT（默认 8096，被占则自动挑空闲端口）；
// 禁用：env PdsTz_VSHELL_NO_PROXY=1。

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httputil"
	"net/url"
	"os"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	// 与 vshell 前端 bundle 内的 AES 常量一致（crypto-js: key/iv 各 16 字节）。
	vshellStorageAESKey = "_11111000001111@"
	vshellStorageAESIV  = "@11111000001111_"
	// 前端本地缓存 TTL：t2 = 60*60*24*7 秒。
	vshellCacheTTLMs = int64(7 * 24 * 3600 * 1000)
	// 默认免登录代理端口。
	defaultVshellProxyPort = 8096
)

// vshellRole 是 /api/login 返回的角色项。
type vshellRole struct {
	RoleName string `json:"roleName"`
	Value    string `json:"value"`
}

// vshellLoginResult 是 /api/login 返回的 result。
type vshellLoginResult struct {
	Token    string       `json:"token"`
	UserID   string       `json:"userId"`
	Username string       `json:"username"`
	RealName string       `json:"realName"`
	Desc     string       `json:"desc"`
	Roles    []vshellRole `json:"roles"`
}

// vshellStorageKey 复刻 vshell 前端 $9/getKey：
// `${APP_TITLE.replace(/\s/g,"_")}__production__${version}__` + 业务键，整体大写。
func vshellStorageKey(appTitle, version string) string {
	t := regexp.MustCompile(`\s`).ReplaceAllString(appTitle, "_")
	return strings.ToUpper(t + "__PRODUCTION__" + version + "__COMMON__LOCAL__KEY__")
}

// vshellEncryptStorage 按 vshell 前端（crypto-js AES-CTR + Pkcs7 + Base64）加密明文。
// 注意：前端 decode 选项是 {mode: CTR, padding: Pkcs7}，crypto-js 的 Pkcs7.unpad
// 会把最后一个 32 位字的低字节当作 padding 长度——只有明文按 PKCS7 补齐到 16 字节
// 整数倍，末尾才是合法的填充字节；否则未对齐时低位落在密文块尾部，会被误读成
// 很大的 padding 数而把明文截断（实测 689 字节明文被截成 463 字节导致 JSON.parse 失败）。
func vshellEncryptStorage(plain []byte) (string, error) {
	pad := aes.BlockSize - len(plain)%aes.BlockSize
	buf := make([]byte, len(plain)+pad)
	copy(buf, plain)
	for i := len(plain); i < len(buf); i++ {
		buf[i] = byte(pad)
	}
	block, err := aes.NewCipher([]byte(vshellStorageAESKey))
	if err != nil {
		return "", err
	}
	cipher.NewCTR(block, []byte(vshellStorageAESIV)).XORKeyStream(buf, buf)
	return base64.StdEncoding.EncodeToString(buf), nil
}

// vshellDecryptStorage 解密 vshell localStorage 值（剥离 PKCS7 填充；测试/排查用）。
func vshellDecryptStorage(b64 string) ([]byte, error) {
	raw, err := base64.StdEncoding.DecodeString(strings.TrimSpace(b64))
	if err != nil {
		return nil, err
	}
	block, err := aes.NewCipher([]byte(vshellStorageAESKey))
	if err != nil {
		return nil, err
	}
	out := make([]byte, len(raw))
	cipher.NewCTR(block, []byte(vshellStorageAESIV)).XORKeyStream(out, raw)
	if n := len(out); n > 0 {
		if p := int(out[n-1]); p > 0 && p <= aes.BlockSize && p <= n {
			out = out[:n-p]
		}
	}
	return out, nil
}

// jsStringLiteral 把字符串编码为可安全嵌入 <script> 的 JS 字符串字面量
// （encoding/json 默认转义 <、>、&，不会出现 `</script>` 截断）。
func jsStringLiteral(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}

// buildVshellBootstrap 构造注入脚本：localStorage 里写入前端可识别的登录缓存。
// 返回 localStorage 键名与 <script> 片段。
func buildVshellBootstrap(appTitle, version string, res *vshellLoginResult, now time.Time) (string, string, error) {
	key := vshellStorageKey(appTitle, version)
	expireAt := now.UnixMilli() + vshellCacheTTLMs

	roles := make([]string, 0, len(res.Roles))
	for _, r := range res.Roles {
		roles = append(roles, r.Value)
	}
	userInfo := map[string]any{
		"avatar":   "",
		"desc":     res.Desc,
		"homePath": "/dashboard/index",
		"realName": res.RealName,
		"roles":    res.Roles,
		"token":    "",
		"userId":   res.UserID,
		"username": res.Username,
	}
	entry := func(v any, timeoutID int) map[string]any {
		return map[string]any{
			"value":     v,
			"alive":     vshellCacheTTLMs,
			"time":      expireAt,
			"timeoutId": timeoutID,
		}
	}
	cache := map[string]any{
		"TOKEN__":      entry(res.Token, 1),
		"ROLES__KEY__": entry(roles, 2),
		"USER__INFO__": entry(userInfo, 3),
	}
	outer := map[string]any{
		"value":  cache,
		"time":   now.UnixMilli(),
		"expire": expireAt,
	}
	plain, err := json.Marshal(outer)
	if err != nil {
		return "", "", err
	}
	enc, err := vshellEncryptStorage(plain)
	if err != nil {
		return "", "", err
	}
	script := fmt.Sprintf(
		`<script>(function(){try{localStorage.setItem(%s,%s);}catch(e){}})();</script>`,
		jsStringLiteral(key), jsStringLiteral(enc),
	)
	return key, script, nil
}

// vshellProxy 是 vshell 面板的本机免登录反向代理。
type vshellProxy struct {
	upstream *url.URL
	ln       net.Listener
	srv      *http.Server
	port     int

	user string
	pass string

	mu      sync.Mutex
	token   string
	exp     time.Time
	login   *vshellLoginResult
	key     string
	version string
	title   string
}

// newVshellProxy 启动代理并把请求转发到 upstreamBase（如 http://127.0.0.1:8095）。
func newVshellProxy(upstreamBase, user, pass string) (*vshellProxy, error) {
	u, err := url.Parse(strings.TrimRight(upstreamBase, "/"))
	if err != nil || u.Host == "" {
		return nil, fmt.Errorf("vshell upstream 地址无效: %q", upstreamBase)
	}
	port := defaultVshellProxyPort
	if v := strings.TrimSpace(os.Getenv("PdsTz_VSHELL_PROXY_PORT")); v != "" {
		if n, e := strconv.Atoi(v); e == nil && n >= 0 && n < 65536 {
			port = n
		}
	}
	ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		// 端口被占：退回随机空闲端口。
		ln, err = net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			return nil, fmt.Errorf("监听免登录代理端口失败: %w", err)
		}
	}
	p := &vshellProxy{
		upstream: u,
		ln:       ln,
		port:     ln.Addr().(*net.TCPAddr).Port,
		user:     user,
		pass:     pass,
	}

	rp := &httputil.ReverseProxy{
		Director: func(req *http.Request) {
			req.URL.Scheme = p.upstream.Scheme
			req.URL.Host = p.upstream.Host
			req.Host = p.upstream.Host
			// 不请求压缩，保证 ModifyResponse 能改 HTML 正文。
			req.Header.Del("Accept-Encoding")
		},
		ModifyResponse: func(resp *http.Response) error {
			// 允许被 PdsTz(不同源 iframe) 嵌入。
			resp.Header.Del("X-Frame-Options")
			resp.Header.Del("Content-Security-Policy")
			ct := strings.ToLower(resp.Header.Get("Content-Type"))
			if !strings.Contains(ct, "text/html") {
				return nil
			}
			body, err := io.ReadAll(resp.Body)
			_ = resp.Body.Close()
			if err != nil {
				return err
			}
			script := p.bootstrapScript()
			if script != "" {
				body = injectBeforeHeadClose(body, script)
			}
			resp.Body = io.NopCloser(bytes.NewReader(body))
			resp.ContentLength = int64(len(body))
			resp.Header.Set("Content-Length", strconv.Itoa(len(body)))
			resp.Header.Del("Content-Encoding")
			resp.Header.Del("ETag")
			return nil
		},
		ErrorHandler: func(w http.ResponseWriter, r *http.Request, err error) {
			w.Header().Set("Content-Type", "text/plain; charset=utf-8")
			w.WriteHeader(http.StatusBadGateway)
			_, _ = fmt.Fprintf(w, "vshell 免登录代理转发失败: %v\n", err)
		},
	}
	p.srv = &http.Server{Handler: rp, ReadHeaderTimeout: 15 * time.Second}
	go func() {
		if err := p.srv.Serve(ln); err != nil && err != http.ErrServerClosed {
			log.Printf("[c2/vshell] 免登录代理退出: %v", err)
		}
	}()
	return p, nil
}

// URL 返回代理访问地址（iframe 用）。
func (p *vshellProxy) URL() string {
	return fmt.Sprintf("http://127.0.0.1:%d/", p.port)
}

// Close 关闭代理监听。
func (p *vshellProxy) Close() {
	_ = p.srv.Close()
}

// injectBeforeHeadClose 把脚本插到 `<head>` 开头（找不到就插到最前）；
// 必须在前端模块脚本执行之前。
func injectBeforeHeadClose(html []byte, script string) []byte {
	re := regexp.MustCompile(`(?i)<head[^>]*>`)
	if loc := re.FindIndex(html); loc != nil {
		out := make([]byte, 0, len(html)+len(script))
		out = append(out, html[:loc[1]]...)
		out = append(out, []byte(script)...)
		out = append(out, html[loc[1]:]...)
		return out
	}
	out := make([]byte, 0, len(html)+len(script))
	out = append(out, []byte(script)...)
	out = append(out, html...)
	return out
}

// ensureMeta 探测 vshell 前端标题与版本（存储键的一部分）：
// 标题取自 /app.config.js 的 VITE_GLOB_APP_TITLE（vshell 的 web_title）；
// 版本取自 index.html 引用的 /app.config.js?v=<ver>-<hash>。
func (p *vshellProxy) ensureMeta() {
	p.mu.Lock()
	ready := p.key != ""
	p.mu.Unlock()
	if ready {
		return
	}
	title, version := "管理平台", "2.10.1"
	client := &http.Client{Timeout: 5 * time.Second}
	if resp, err := client.Get(p.upstream.String() + "/index.html"); err == nil {
		b, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		_ = resp.Body.Close()
		if m := regexp.MustCompile(`app\.config\.js\?v=([0-9]+\.[0-9]+\.[0-9]+)`).FindSubmatch(b); len(m) == 2 {
			version = string(m[1])
		}
	}
	if resp, err := client.Get(p.upstream.String() + "/app.config.js"); err == nil {
		b, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		_ = resp.Body.Close()
		if m := regexp.MustCompile(`VITE_GLOB_APP_TITLE"\s*:\s*"([^"]*)"`).FindSubmatch(b); len(m) == 2 && len(m[1]) > 0 {
			title = string(m[1])
		}
	}
	p.mu.Lock()
	p.title, p.version = title, version
	p.key = vshellStorageKey(title, version)
	p.mu.Unlock()
	log.Printf("[c2/vshell] 免登录存储键: %s (title=%q version=%s)", vshellStorageKey(title, version), title, version)
}

// login 调 vshell /api/login 换 JWT（按 exp 缓存，剩余 <60s 时续期）。
func (p *vshellProxy) fetchLogin() (*vshellLoginResult, error) {
	p.mu.Lock()
	if p.login != nil && time.Now().Before(p.exp.Add(-60*time.Second)) {
		r := p.login
		p.mu.Unlock()
		return r, nil
	}
	p.mu.Unlock()

	payload, _ := json.Marshal(map[string]string{"username": p.user, "password": p.pass})
	client := &http.Client{Timeout: 8 * time.Second}
	resp, err := client.Post(p.upstream.String()+"/api/login", "application/json", bytes.NewReader(payload))
	if err != nil {
		return nil, fmt.Errorf("vshell 登录请求失败: %w", err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	var env struct {
		Code    int               `json:"code"`
		Message string            `json:"message"`
		Result  vshellLoginResult `json:"result"`
	}
	if err := json.Unmarshal(body, &env); err != nil {
		return nil, fmt.Errorf("vshell 登录响应解析失败: %w", err)
	}
	if env.Code != 0 || env.Result.Token == "" {
		return nil, fmt.Errorf("vshell 登录失败: code=%d message=%s", env.Code, env.Message)
	}
	exp := time.Now().Add(11 * time.Hour)
	if e, ok := jwtExpiry(env.Result.Token); ok {
		exp = e
	}
	p.mu.Lock()
	p.login = &env.Result
	p.exp = exp
	p.token = env.Result.Token
	p.mu.Unlock()
	log.Printf("[c2/vshell] 免登录凭据已获取: user=%s exp=%s", env.Result.Username, exp.Format(time.RFC3339))
	return &env.Result, nil
}

// jwtExpiry 解析 JWT payload 的 exp（秒）。
func jwtExpiry(tok string) (time.Time, bool) {
	parts := strings.Split(tok, ".")
	if len(parts) < 2 {
		return time.Time{}, false
	}
	raw, err := base64.RawURLEncoding.DecodeString(strings.TrimRight(parts[1], "="))
	if err != nil {
		return time.Time{}, false
	}
	var claims struct {
		Exp int64 `json:"exp"`
	}
	if json.Unmarshal(raw, &claims) != nil || claims.Exp <= 0 {
		return time.Time{}, false
	}
	return time.Unix(claims.Exp, 0), true
}

// bootstrapScript 返回本次请求要注入的脚本（登录失败/未配置时返回空串）。
func (p *vshellProxy) bootstrapScript() string {
	if p.user == "" || p.pass == "" {
		return ""
	}
	p.ensureMeta()
	res, err := p.fetchLogin()
	if err != nil {
		log.Printf("[c2/vshell] 免登录注入跳过: %v", err)
		return ""
	}
	p.mu.Lock()
	title, version := p.title, p.version
	p.mu.Unlock()
	_, script, err := buildVshellBootstrap(title, version, res, time.Now())
	if err != nil {
		log.Printf("[c2/vshell] 构造免登录脚本失败: %v", err)
		return ""
	}
	return script
}
