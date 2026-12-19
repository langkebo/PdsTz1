package server

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"encoding/base64"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func fakeJWT(exp int64) string {
	h := base64.RawURLEncoding.EncodeToString([]byte(`{"alg":"HS256","typ":"JWT"}`))
	p, _ := json.Marshal(map[string]any{"token_type": "jwt", "username": "admin", "exp": exp})
	payload := base64.RawURLEncoding.EncodeToString(p)
	return h + "." + payload + ".sig"
}

func TestVshellStorageKey(t *testing.T) {
	if got, want := vshellStorageKey("管理平台", "2.10.1"), "管理平台__PRODUCTION__2.10.1__COMMON__LOCAL__KEY__"; got != want {
		t.Fatalf("key = %q, want %q", got, want)
	}
	if got, want := vshellStorageKey("My App", "1.0.0"), "MY_APP__PRODUCTION__1.0.0__COMMON__LOCAL__KEY__"; got != want {
		t.Fatalf("key = %q, want %q", got, want)
	}
}

func TestVshellEncryptStoragePKCS7(t *testing.T) {
	// crypto-js 解密配置 padding=Pkcs7：末字低字节必须是被填充的 PKCS7 padding 长度，
	// 否则未对齐明文会被 unpad 截断（见 vshell_proxy.go 注释）。
	key := []byte(vshellStorageAESKey)
	iv := []byte(vshellStorageAESIV)
	for _, n := range []int{0, 1, 15, 16, 17, 31, 32, 33, 463, 688, 689} {
		plain := make([]byte, n)
		for i := range plain {
			plain[i] = byte('a' + i%26)
		}
		enc, err := vshellEncryptStorage(plain)
		if err != nil {
			t.Fatalf("n=%d encrypt: %v", n, err)
		}
		raw, err := base64.StdEncoding.DecodeString(enc)
		if err != nil {
			t.Fatalf("n=%d base64: %v", n, err)
		}
		if len(raw) == 0 || len(raw)%aes.BlockSize != 0 {
			t.Fatalf("n=%d 密文长度 %d 未按 16 字节对齐", n, len(raw))
		}
		// 明文校验：解密后尾部 pad 个字节应全等于 pad。
		block, _ := aes.NewCipher(key)
		pt := make([]byte, len(raw))
		cipher.NewCTR(block, iv).XORKeyStream(pt, raw)
		pad := int(pt[len(pt)-1])
		if pad < 1 || pad > aes.BlockSize {
			t.Fatalf("n=%d 末字节 padding=%d 非 1..16", n, pad)
		}
		for i := len(pt) - pad; i < len(pt); i++ {
			if int(pt[i]) != pad {
				t.Fatalf("n=%d padding 字节不一致 at %d: %d != %d", n, i, pt[i], pad)
			}
		}
		got, err := vshellDecryptStorage(enc)
		if err != nil {
			t.Fatalf("n=%d decrypt: %v", n, err)
		}
		if !bytes.Equal(got, plain) {
			t.Fatalf("n=%d 解密结果不一致: len=%d want len=%d", n, len(got), len(plain))
		}
	}
}

func TestBuildVshellBootstrap(t *testing.T) {
	res := &vshellLoginResult{
		Token: "jwt-token-123", UserID: "1", Username: "admin", RealName: "admin", Desc: "manager",
		Roles: []vshellRole{{RoleName: "Super Admin", Value: "super"}},
	}
	now := time.UnixMilli(1797650134809)
	key, script, err := buildVshellBootstrap("管理平台", "2.10.1", res, now)
	if err != nil {
		t.Fatal(err)
	}
	if key != "管理平台__PRODUCTION__2.10.1__COMMON__LOCAL__KEY__" {
		t.Fatalf("key = %q", key)
	}
	if !strings.HasPrefix(script, "<script>") || !strings.HasSuffix(script, "</script>") {
		t.Fatalf("script 形状异常: %.80s", script)
	}
	// 从脚本里取出两个 JSON 字符串字面量（键名与密文）。
	inner := strings.TrimSuffix(strings.TrimPrefix(script, "<script>(function(){try{localStorage.setItem("), ");}catch(e){}})();</script>")
	idx := strings.LastIndex(inner, ",")
	if idx < 0 {
		t.Fatalf("无法解析脚本: %s", script)
	}
	var sk, enc string
	if err := json.Unmarshal([]byte(inner[:idx]), &sk); err != nil {
		t.Fatalf("键名解析失败: %v", err)
	}
	if err := json.Unmarshal([]byte(inner[idx+1:]), &enc); err != nil {
		t.Fatalf("密文解析失败: %v", err)
	}
	if sk != key {
		t.Fatalf("脚本键名 = %q, want %q", sk, key)
	}
	plain, err := vshellDecryptStorage(enc)
	if err != nil {
		t.Fatalf("解密失败: %v", err)
	}
	var outer struct {
		Value map[string]struct {
			Value any   `json:"value"`
			Alive int64 `json:"alive"`
			Time  int64 `json:"time"`
		} `json:"value"`
		Time   int64 `json:"time"`
		Expire int64 `json:"expire"`
	}
	if err := json.Unmarshal(plain, &outer); err != nil {
		t.Fatalf("明文 JSON 解析失败: %v (%s)", err, plain)
	}
	if outer.Time != now.UnixMilli() || outer.Expire != now.UnixMilli()+vshellCacheTTLMs {
		t.Fatalf("time/expire = %d/%d", outer.Time, outer.Expire)
	}
	if tok, _ := outer.Value["TOKEN__"].Value.(string); tok != "jwt-token-123" {
		t.Fatalf("TOKEN__ = %v", outer.Value["TOKEN__"].Value)
	}
	if outer.Value["TOKEN__"].Alive != vshellCacheTTLMs {
		t.Fatalf("alive = %d", outer.Value["TOKEN__"].Alive)
	}
	roles, _ := outer.Value["ROLES__KEY__"].Value.([]any)
	if len(roles) != 1 || roles[0] != "super" {
		t.Fatalf("ROLES__KEY__ = %v", outer.Value["ROLES__KEY__"].Value)
	}
	user, _ := outer.Value["USER__INFO__"].Value.(map[string]any)
	if user["username"] != "admin" || user["homePath"] != "/dashboard/index" || user["userId"] != "1" {
		t.Fatalf("USER__INFO__ = %v", user)
	}
}

func TestVshellProxyInjectsLogin(t *testing.T) {
	t.Setenv("PdsTz_VSHELL_PROXY_PORT", "0")
	var loginCalls int32
	jwt := fakeJWT(time.Now().Add(2 * time.Hour).Unix())
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/", "/index.html":
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			w.Header().Set("X-Frame-Options", "DENY")
			_, _ = io.WriteString(w, `<!doctype html><html><head><script src="/app.config.js?v=2.10.1-abc"></script></head><body><div id="app"></div></body></html>`)
		case "/app.config.js":
			w.Header().Set("Content-Type", "application/javascript")
			_, _ = io.WriteString(w, `window.__PRODUCTION____APP__CONF__={"VITE_GLOB_APP_TITLE":"管理面板","VITE_GLOB_API_URL":"/api"};Object.freeze(window.__PRODUCTION____APP__CONF__);`)
		case "/api/login":
			atomic.AddInt32(&loginCalls, 1)
			var req struct {
				Username string `json:"username"`
				Password string `json:"password"`
			}
			_ = json.NewDecoder(r.Body).Decode(&req)
			if req.Username != "admin" || req.Password != "pw" {
				_, _ = io.WriteString(w, `{"code":401,"message":"bad credentials"}`)
				return
			}
			w.Header().Set("Content-Type", "application/json")
			_, _ = io.WriteString(w, `{"code":0,"message":"ok","result":{"desc":"manager","realName":"admin","roles":[{"roleName":"Super Admin","value":"super"}],"token":"`+jwt+`","userId":"1","username":"admin"},"type":"success"}`)
		case "/api/client/list":
			w.Header().Set("Content-Type", "application/json")
			_, _ = io.WriteString(w, `{"code":0,"message":"ok","result":{"items":[]}}`)
		default:
			http.NotFound(w, r)
		}
	}))
	defer upstream.Close()

	p, err := newVshellProxy(upstream.URL, "admin", "pw")
	if err != nil {
		t.Fatal(err)
	}
	defer p.Close()

	resp, err := http.Get(p.URL())
	if err != nil {
		t.Fatal(err)
	}
	body, _ := io.ReadAll(resp.Body)
	_ = resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("status = %d", resp.StatusCode)
	}
	if h := resp.Header.Get("X-Frame-Options"); h != "" {
		t.Fatalf("X-Frame-Options 未剥离: %q", h)
	}
	html := string(body)
	wantKey := "管理面板__PRODUCTION__2.10.1__COMMON__LOCAL__KEY__"
	if !strings.Contains(html, "localStorage.setItem(") || !strings.Contains(html, wantKey) {
		t.Fatalf("注入脚本缺失或键名不对: %.200s", html)
	}
	// 注入必须出现在模块脚本之前（<head> 开头）。
	posScript := strings.Index(html, "localStorage.setItem(")
	posModule := strings.Index(html, "/app.config.js")
	if posScript < 0 || posModule < 0 || posScript > posModule {
		t.Fatalf("注入位置不对: script=%d module=%d", posScript, posModule)
	}
	// 解密注入内容，确认 token 是登录拿到的那份。
	start := strings.Index(html, "localStorage.setItem(") + len("localStorage.setItem(")
	rest := html[start:]
	idx := strings.Index(rest, ");}catch")
	args := rest[:idx]
	comma := strings.LastIndex(args, ",")
	var enc string
	if err := json.Unmarshal([]byte(args[comma+1:]), &enc); err != nil {
		t.Fatalf("密文解析失败: %v", err)
	}
	plain, err := vshellDecryptStorage(enc)
	if err != nil {
		t.Fatalf("解密失败: %v", err)
	}
	if !strings.Contains(string(plain), jwt) {
		t.Fatalf("注入的 localStorage 里没有登录 token: %.200s", plain)
	}
	if n := atomic.LoadInt32(&loginCalls); n != 1 {
		t.Fatalf("login 调用次数 = %d, want 1（应缓存复用）", n)
	}

	// 第二次请求复用缓存的 token，不应再次登录。
	resp2, err := http.Get(p.URL())
	if err != nil {
		t.Fatal(err)
	}
	_ = resp2.Body.Close()
	if n := atomic.LoadInt32(&loginCalls); n != 1 {
		t.Fatalf("第二次请求后 login 调用次数 = %d, want 1", n)
	}

	// 非 HTML（API）请求原样转发。
	apiResp, err := http.Get(p.URL() + "api/client/list")
	if err != nil {
		t.Fatal(err)
	}
	apiBody, _ := io.ReadAll(apiResp.Body)
	_ = apiResp.Body.Close()
	if !strings.Contains(string(apiBody), `"items"`) {
		t.Fatalf("API 透传异常: %s", apiBody)
	}
}

func TestInjectBeforeHeadClose(t *testing.T) {
	html := []byte(`<html><HEAD data-x="1"><title>x</title></HEAD><body></body></html>`)
	got := string(injectBeforeHeadClose(html, "<script>S</script>"))
	if !strings.Contains(got, `<HEAD data-x="1"><script>S</script>`) {
		t.Fatalf("未插入到 head 开头: %s", got)
	}
	noHead := string(injectBeforeHeadClose([]byte(`<body>hi</body>`), "<script>S</script>"))
	if !strings.HasPrefix(noHead, "<script>S</script>") {
		t.Fatalf("无 head 时应前置: %s", noHead)
	}
}
