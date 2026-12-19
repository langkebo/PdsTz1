package server

import (
	"log"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/langkebo/PdsTz1/config"
)

// ============================================================================
// DesShell C2 控制台桥（对照原项目 legacy-frontend/deshell-bridge.js）
//
// 原项目把 DesShell（server_winsvc.exe 提供的 C2 管理面板，默认 127.0.0.1:8095）
// 用 iframe 内嵌进 DRT 前端，并靠三角色 SSO 免登录：
//   1) 直连 8095（不走平台反代——原项目实测反代会被 SPA catch-all 吞掉）；
//   2) 免登录是 hash 路由的 path 参数 `#/loginSSO/<token>`，不是 `?token=`；
//   3) token 必须与 server_winsvc.exe 启动时的 `-t` 一致，否则页面能开但 API 401。
//
// PdsTz 原样保留这套约定：前端 /function/deshell 页调 /api/deshell/status 与
// /api/deshell/port 拿「带 token 的 SSO 地址」来设 iframe.src；未启动时给引导
// （可一键拉起 server_winsvc.exe，前提是本机找得到它）。
// ============================================================================

const (
	defaultDeshellPort  = 8095
	defaultDeshellToken = "des-redteam-2026"
	// 原项目 desktop 主进程常量 DESSHELL_TOKEN 与本值一致（见 deshell-bridge.js ③）。
)

// DesShellStatus 是 DesShell 控制台桥的当前状态（返回给前端）。
type DesShellStatus struct {
	Configured bool   `json:"configured"` // 本机是否找得到 server_winsvc.exe / 运行目录
	Home       string `json:"home"`       // 运行目录（含 www/）
	Exe        string `json:"exe,omitempty"`
	URL        string `json:"url"`     // 面板根地址，如 http://127.0.0.1:8095
	SSOURL     string `json:"sso_url"` // 带 SSO token 的 hash 路由地址：#/loginSSO/<token>
	Token      string `json:"token"`
	Port       int    `json:"port"`
	Running    bool   `json:"running"` // 面板端口是否在听
	PID        int    `json:"pid,omitempty"`
	Error      string `json:"error,omitempty"`
}

// deshellBackend 管理 DesShell 面板进程探测与可选拉起（实现 c2Backend）。
type deshellBackend struct {
	mu      sync.Mutex
	cmd     *exec.Cmd
	pid     int
	lastErr string
}

func newDeshellBridge() *deshellBackend { return &deshellBackend{} }

// Name 返回 provider 名（c2Backend）。
func (b *deshellBackend) Name() string { return "deshell" }

// deshellURL 返回面板根地址（去掉尾部斜杠）：
// env PdsTz_DESHELL_URL > http://127.0.0.1:<port>
func deshellBaseURL() string {
	b := strings.TrimSpace(os.Getenv("PdsTz_DESHELL_URL"))
	if b == "" {
		return "http://127.0.0.1:" + strconv.Itoa(deshellPort())
	}
	return strings.TrimRight(b, "/")
}

func deshellPort() int {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DESHELL_PORT")); v != "" {
		if n, err := strconv.Atoi(v); err == nil && n > 0 && n < 65536 {
			return n
		}
	}
	// 从 PdsTz_DESHELL_URL 里解析端口
	if raw := strings.TrimSpace(os.Getenv("PdsTz_DESHELL_URL")); raw != "" {
		if u, err := url.Parse(raw); err == nil && u.Port() != "" {
			if n, err := strconv.Atoi(u.Port()); err == nil && n > 0 {
				return n
			}
		}
	}
	return defaultDeshellPort
}

// deshellToken 返回 SSO token：env PdsTz_DESHELL_TOKEN > 默认（与 DRT 主进程常量一致）。
func deshellToken() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_DESHELL_TOKEN")); v != "" {
		return v
	}
	return defaultDeshellToken
}

// deshellHome 查找 DesShell 运行目录（含 server_winsvc.exe 与 www/）：
//
//	env PdsTz_DESHELL_HOME > <DSH home>/c2 > <BaseDir>/c2 > <BaseDir>/deshell
func deshellHome() string {
	if v := config.DesShellHome(); v != "" {
		if fileExists(filepath.Join(v, "server_winsvc.exe")) {
			return v
		}
		// 显式配置了但目录不完整，仍尝试其它候选
	}
	var cands []string
	if dsh := strings.TrimSpace(os.Getenv("PdsTz_DSH_HOME")); dsh != "" {
		cands = append(cands, filepath.Join(dsh, "c2"))
	}
	if exe, err := os.Executable(); err == nil {
		base := filepath.Dir(exe)
		cands = append(cands,
			filepath.Join(base, "c2"),
			filepath.Join(base, "deshell"),
			filepath.Join(base, "..", "c2"),
			filepath.Join(base, "..", "pdstz", "c2"),
		)
	}
	for _, c := range cands {
		if fileExists(filepath.Join(c, "server_winsvc.exe")) {
			return c
		}
	}
	return ""
}

// deshellSSOURL 构造 SSO 直登地址：`<base>/#/loginSSO/<token>`（hash path 参数）。
// 参照 deshell-bridge.js ②：用 `?token=` 会静默停在登录页；token 必须
// encodeURIComponent，否则特殊字符会截断路由。
func deshellSSOURL(base, token string) string {
	if base == "" {
		return ""
	}
	return base + "/#/loginSSO/" + url.PathEscape(token)
}

// status 探测当前状态（不主动拉起）。
func (b *deshellBackend) Status() DesShellStatus {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.statusLocked()
}

func (b *deshellBackend) statusLocked() DesShellStatus {
	base := deshellBaseURL()
	token := deshellToken()
	port := deshellPort()
	home := deshellHome()
	st := DesShellStatus{
		Configured: home != "",
		Home:       home,
		URL:        base,
		Token:      token,
		Port:       port,
		PID:        b.pid,
		Error:      b.lastErr,
	}
	if home != "" {
		st.Exe = filepath.Join(home, "server_winsvc.exe")
	}
	host := "127.0.0.1"
	if u, err := url.Parse(base); err == nil && u.Hostname() != "" {
		host = u.Hostname()
	}
	st.Running = tcpPortOpen(host, port)
	if st.Running {
		st.SSOURL = deshellSSOURL(base, token)
	}
	return st
}

// start 拉起 DesShell 面板（若已在跑直接返回状态）。
func (b *deshellBackend) Start() DesShellStatus {
	b.mu.Lock()
	base := deshellBaseURL()
	token := deshellToken()
	port := deshellPort()
	host := "127.0.0.1"
	if u, err := url.Parse(base); err == nil && u.Hostname() != "" {
		host = u.Hostname()
	}
	if tcpPortOpen(host, port) {
		b.lastErr = ""
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	home := deshellHome()
	if home == "" {
		b.lastErr = "未找到 DesShell 运行目录（需含 server_winsvc.exe 与 www/）：可用 PdsTz_DESHELL_HOME 指定"
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	exe := filepath.Join(home, "server_winsvc.exe")
	if !fileExists(exe) {
		b.lastErr = "DesShell 可执行文件不存在: " + exe
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	args := []string{"-a", host, "-p", strconv.Itoa(port), "-ap", "8084", "-t", token}
	cmd := exec.Command(exe, args...)
	cmd.Dir = home
	cmd.Env = envWithoutElectronRunAsNode()
	if attr := childProcAttr(); attr != nil {
		cmd.SysProcAttr = attr
	}
	// 把子进程输出落到运行目录的 winsvc-server.log（bin 自己也会写同名日志；
	// 这里重定向 stdout/stderr 是为了避免子进程拿到无效控制台句柄后秒退）。
	logPath := filepath.Join(home, "winsvc-server.log")
	if lf, lerr := os.OpenFile(logPath, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644); lerr == nil {
		cmd.Stdout = lf
		cmd.Stderr = lf
		defer lf.Close()
	}
	if err := cmd.Start(); err != nil {
		b.lastErr = "启动 DesShell 失败: " + err.Error()
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	b.cmd = cmd
	b.pid = cmd.Process.Pid
	b.lastErr = ""
	log.Printf("[deshell] 已拉起 DesShell 面板 pid=%d exe=%s port=%d", b.pid, exe, port)
	b.mu.Unlock()

	// 等端口就绪（最多 20s）；进程秒退则立刻失败。
	go func() {
		exitCh := make(chan error, 1)
		go func() { exitCh <- cmd.Wait() }()
		deadline := time.After(20 * time.Second)
		ticker := time.NewTicker(400 * time.Millisecond)
		defer ticker.Stop()
		for {
			select {
			case <-exitCh:
				b.mu.Lock()
				b.pid = 0
				b.cmd = nil
				b.lastErr = "DesShell 进程启动后立即退出（端口未就绪）"
				b.mu.Unlock()
				log.Printf("[deshell] DesShell 进程启动后立即退出")
				return
			case <-ticker.C:
				if tcpPortOpen(host, port) {
					b.mu.Lock()
					if b.lastErr != "" {
						b.lastErr = ""
					}
					b.mu.Unlock()
					log.Printf("[deshell] DesShell 面板就绪: %s", base)
					return
				}
			case <-deadline:
				b.mu.Lock()
				if b.lastErr == "" {
					b.lastErr = "DesShell 启动后 20s 内端口未就绪"
				}
				b.mu.Unlock()
				return
			}
		}
	}()
	return b.Status()
}

// stop 结束由本进程拉起的 DesShell 面板（不影响外部启动的实例）。
func (b *deshellBackend) Stop() DesShellStatus {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.cmd != nil && b.cmd.Process != nil && b.pid > 0 {
		_ = b.cmd.Process.Kill()
		log.Printf("[deshell] 已停止 DesShell 面板 pid=%d", b.pid)
	}
	b.cmd = nil
	b.pid = 0
	return b.statusLocked()
}

// ---------- HTTP handlers ----------

// getDeshellStatus GET /api/deshell/status
func (s *Server) getDeshellStatus(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, 200, s.deshell.Status())
}

// getDeshellPort GET /api/deshell/port —— 返回面板地址 + 带 token 的 SSO 地址（前端 iframe 用）。
func (s *Server) getDeshellPort(w http.ResponseWriter, r *http.Request) {
	st := s.deshell.Status()
	writeJSON(w, 200, map[string]any{
		"url":     st.URL,
		"sso_url": st.SSOURL,
		"token":   st.Token,
		"port":    st.Port,
		"running": st.Running,
	})
}

// postDeshellStart POST /api/deshell/start
func (s *Server) postDeshellStart(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, 200, s.deshell.Start())
}

// postDeshellStop POST /api/deshell/stop
func (s *Server) postDeshellStop(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, 200, s.deshell.Stop())
}

// envWithoutElectronRunAsNode 返回去掉 ELECTRON_RUN_AS_NODE 的环境变量副本。
// 本后端若从 Electron 系工具链（或带该变量的 cmd）里启动，子进程（PdsTzTeam.exe /
// server_winsvc.exe）会继承 ELECTRON_RUN_AS_NODE=1/空值，导致 Electron 按 Node 行为
// 运行（无 GUI / 二次实例锁冲突）。C2 与 DSH 内核启动前统一剥离。
func envWithoutElectronRunAsNode() []string {
	env := os.Environ()
	out := make([]string, 0, len(env))
	for _, kv := range env {
		if strings.HasPrefix(strings.ToUpper(kv), "ELECTRON_RUN_AS_NODE=") {
			continue
		}
		out = append(out, kv)
	}
	return out
}
