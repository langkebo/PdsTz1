package server

import (
	"crypto/rand"
	"encoding/json"
	"log"
	"net"
	"net/http"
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
// DSH 内核桥（「ARTEX 后端 + DSH 内核」整合的结合点 1：界面互嵌 + 状态桥）
//
// 原项目（DesBot）里 DRT 后端与 DSH 内核是**两个独立进程**：
//   - DRT 后端 :8080（业务平台 / 账本）
//   - DSH 内核 :43110（Electron + Node，AI 决策 / 工具执行 / 会话）
// 两者松耦合：DRT 前端用 iframe 嵌 DSH，靠 `dsh-port.json`（带 token 的 URL）
// 找地址；启动器（Electron 主进程）负责拉起两者并写桥接文件。
//
// 本文件把这套「桥」搬进 PdsTz 的 Go 后端：
//   1) 读配置（PdsTz_DSH_HOME / dsh_port / dsh_exe）发现 DSH 运行目录；
//   2) 拉起/停止 DSH 进程（可选，默认不自动拉起，避免抢资源）；
//   3) 把 DSH 的带 token 地址写到 dataDir 的 dsh-port.json，供前端 iframe 读；
//   4) 提供 /api/dsh/status、/api/dsh/start、/api/dsh/stop、/api/dsh/port 接口。
// ============================================================================

// DSHStatus 是 DSH 内核的当前状态（返回给前端）。
type DSHStatus struct {
	Configured bool   `json:"configured"` // 是否配置了 dsh_home
	Home       string `json:"home"`       // DSH 运行目录
	Exe        string `json:"exe"`        // 可执行文件名
	Port       int    `json:"port"`       // DSH Web 端口
	Running    bool   `json:"running"`    // 进程是否在跑
	URL        string `json:"url"`        // 带 token 的访问地址（若已就绪）
	Token      string `json:"token"`      // 一次性 token
	PID        int    `json:"pid"`        // 进程号
	PortFile   string `json:"port_file"`  // dsh-port.json 的路径
	Error      string `json:"error,omitempty"`
}

// dshBridge 管理 DSH 内核进程与桥接文件。
type dshBridge struct {
	mu      sync.Mutex
	dataDir string
	cmd     *exec.Cmd
	pid     int
	token   string
	url     string
	lastErr string
}

func newDSHBridge(dataDir string) *dshBridge {
	return &dshBridge{dataDir: dataDir}
}

// portFilePath 返回 dsh-port.json 的写入位置：<dataDir>/dsh-port.json。
// 前端通过 /api/dsh/port 或直接静态文件读取（两种都支持）。
func (b *dshBridge) portFilePath() string {
	return filepath.Join(b.dataDir, "dsh-port.json")
}

// dshExePath 返回 DSH 可执行文件的实际路径（相对 home）。
// 优先配置/默认（PdsTzTeam.exe）；若不存在则回退旧版运行目录的 DesRedTeam.exe，
// 便于把新版后端指向旧版 DSH 包（反之亦然）。
func dshExePath(home string) string {
	if home == "" {
		return ""
	}
	name := config.DSHExe()
	p := filepath.Join(home, name)
	if fileExists(p) {
		return p
	}
	if strings.EqualFold(name, "PdsTzTeam.exe") {
		if legacy := filepath.Join(home, "DesRedTeam.exe"); fileExists(legacy) {
			return legacy
		}
	}
	return p
}

// status 读取当前 DSH 状态（不主动拉起）。
func (b *dshBridge) status() DSHStatus {
	b.mu.Lock()
	defer b.mu.Unlock()
	home := config.DSHHome()
	st := DSHStatus{
		Configured: home != "",
		Home:       home,
		Exe:        config.DSHExe(),
		Port:       config.DSHPort(),
		PID:        b.pid,
		PortFile:   b.portFilePath(),
		Error:      b.lastErr,
	}
	if home == "" {
		return st
	}
	if exe := dshExePath(home); fileExists(exe) {
		st.Exe = exe
	}
	// 判活以「端口在听」为权威：Windows 上 os.FindProcess 对任意 pid 都成功，
	// 不能用来判断 Electron 子进程是否真在跑（自拉起后秒退会误报运行中）。
	st.Running = tcpPortOpen("127.0.0.1", st.Port)
	if !st.Running {
		st.URL, st.Token = "", ""
		return st
	}
	if b.url != "" {
		st.URL, st.Token = b.url, b.token
	} else if u, t := readPortFile(b.portFilePath()); u != "" {
		// 已运行但还没记录 URL：从桥文件里读（可能由外部启动器写入）
		st.URL, st.Token = u, t
	}
	return st
}

// start 拉起 DSH 内核进程（若已在跑则直接返回状态）。
// 说明：DSH 是 Electron 桌面程序，正常应由用户手动启动；这里提供「可选自动拉起」，
// 供 API/脚本按需使用。启动后等待端口就绪并写 dsh-port.json。
func (b *dshBridge) start() DSHStatus {
	b.mu.Lock()
	home := config.DSHHome()
	if home == "" {
		b.lastErr = "未配置 DSH 内核目录（PdsTz_DSH_HOME 或 config.json 的 dsh.dsh_home）"
		st := DSHStatus{Configured: false, Port: config.DSHPort(), Error: b.lastErr, PortFile: b.portFilePath()}
		b.mu.Unlock()
		return st
	}
	if b.pid > 0 && processAlive(b.pid) {
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	exe := dshExePath(home)
	if !fileExists(exe) {
		b.lastErr = "DSH 可执行文件不存在: " + exe
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	port := config.DSHPort()
	// 端口已被占用：视为 DSH 已由外部启动，只补写桥文件
	if tcpPortOpen("127.0.0.1", port) {
		b.lastErr = ""
		b.pid = 0
		b.ensurePortFileLocked(port)
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	// 启动 DSH：清掉 ELECTRON_RUN_AS_NODE（否则 Electron 会当普通 Node 静默退出）
	cmd := exec.Command(exe)
	cmd.Dir = home
	env := os.Environ()
	filtered := make([]string, 0, len(env))
	for _, kv := range env {
		if strings.HasPrefix(strings.ToUpper(kv), "ELECTRON_RUN_AS_NODE=") {
			continue
		}
		filtered = append(filtered, kv)
	}
	filtered = append(filtered, "DSH_HOME="+filepath.Join(home, "dsh-home"))
	cmd.Env = filtered
	if err := cmd.Start(); err != nil {
		b.lastErr = "启动 DSH 失败: " + err.Error()
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	b.cmd = cmd
	b.pid = cmd.Process.Pid
	b.lastErr = ""
	log.Printf("[dsh] 已拉起 DSH 内核 pid=%d exe=%s", b.pid, exe)
	b.mu.Unlock()

	// 等端口就绪（最多 30s），写桥接文件；同时监听进程退出（秒退时立刻失败）。
	go func() {
		exitCh := make(chan error, 1)
		go func() { exitCh <- cmd.Wait() }()
		deadline := time.After(30 * time.Second)
		ticker := time.NewTicker(500 * time.Millisecond)
		defer ticker.Stop()
		for {
			select {
			case <-exitCh:
				b.mu.Lock()
				b.pid = 0
				b.cmd = nil
				b.lastErr = "DSH 进程启动后立即退出（端口未就绪）"
				b.mu.Unlock()
				log.Printf("[dsh] DSH 进程启动后立即退出")
				return
			case <-ticker.C:
				if tcpPortOpen("127.0.0.1", port) {
					b.mu.Lock()
					b.ensurePortFileLocked(port)
					if b.lastErr != "" {
						b.lastErr = ""
					}
					b.mu.Unlock()
					log.Printf("[dsh] DSH Web 就绪: http://127.0.0.1:%d", port)
					return
				}
			case <-deadline:
				b.mu.Lock()
				if b.lastErr == "" {
					b.lastErr = "DSH 启动后 30s 内端口未就绪"
				}
				b.mu.Unlock()
				return
			}
		}
	}()

	return b.status()
}

// stop 结束由本进程拉起的 DSH 内核（不影响外部启动的 DSH）。
func (b *dshBridge) stop() DSHStatus {
	b.mu.Lock()
	defer b.mu.Unlock()
	if b.cmd != nil && b.cmd.Process != nil && b.pid > 0 && processAlive(b.pid) {
		_ = b.cmd.Process.Kill()
		log.Printf("[dsh] 已停止 DSH 内核 pid=%d", b.pid)
	}
	b.cmd = nil
	b.pid = 0
	b.url = ""
	b.token = ""
	return b.statusLocked()
}

// statusLocked 返回当前状态（调用方需持锁）。
func (b *dshBridge) statusLocked() DSHStatus {
	home := config.DSHHome()
	st := DSHStatus{
		Configured: home != "",
		Home:       home,
		Exe:        config.DSHExe(),
		Port:       config.DSHPort(),
		PID:        b.pid,
		PortFile:   b.portFilePath(),
		Error:      b.lastErr,
	}
	// 判活以端口为准（见 status() 的说明）
	st.Running = tcpPortOpen("127.0.0.1", st.Port)
	if !st.Running {
		st.URL, st.Token = "", ""
		return st
	}
	if b.url != "" {
		st.URL, st.Token = b.url, b.token
	} else if u, t := readPortFile(b.portFilePath()); u != "" {
		st.URL, st.Token = u, t
	} else {
		u, t := b.ensurePortFileLocked(st.Port)
		st.URL, st.Token = u, t
	}
	return st
}

// ensurePortFileLocked 生成/刷新 dsh-port.json（带 token 的 URL），并记录到 b。
// 若已有桥文件且 URL 有效则沿用其 token，避免每次刷新换 token 导致 iframe 重载。
func (b *dshBridge) ensurePortFileLocked(port int) (url, token string) {
	if u, t := readPortFile(b.portFilePath()); u != "" {
		b.url, b.token = u, t
		return u, t
	}
	token = newDSHToken()
	url = "http://127.0.0.1:" + strconv.Itoa(port) + "/?token=" + token
	payload := map[string]any{
		"port": strconv.Itoa(port),
		"src":  "pdstz-backend",
		"ts":   time.Now().UnixMilli(),
		"url":  url,
	}
	data, _ := json.Marshal(payload)
	if err := os.MkdirAll(b.dataDir, 0o755); err == nil {
		_ = os.WriteFile(b.portFilePath(), data, 0o644)
	}
	b.url, b.token = url, token
	return url, token
}

// ---------- HTTP handlers ----------

// getDSHStatus GET /api/dsh/status
func (s *Server) getDSHStatus(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, 200, s.dsh.status())
}

// postDSHStart POST /api/dsh/start
func (s *Server) postDSHStart(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, 200, s.dsh.start())
}

// postDSHStop POST /api/dsh/stop
func (s *Server) postDSHStop(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, 200, s.dsh.stop())
}

// getDSHPort GET /api/dsh/port —— 返回带 token 的 DSH 地址（前端 iframe 用）。
// 与静态 dsh-port.json 等价，但走 API 可带鉴权。
func (s *Server) getDSHPort(w http.ResponseWriter, r *http.Request) {
	st := s.dsh.status()
	if st.URL == "" && st.Running {
		// 运行中但无桥文件：补写一份
		s.dsh.mu.Lock()
		u, t := s.dsh.ensurePortFileLocked(st.Port)
		s.dsh.mu.Unlock()
		st.URL, st.Token = u, t
	}
	writeJSON(w, 200, map[string]any{
		"url":     st.URL,
		"token":   st.Token,
		"port":    st.Port,
		"running": st.Running,
		"file":    st.PortFile,
	})
}

// ---------- 小工具 ----------

func fileExists(p string) bool {
	_, err := os.Stat(p)
	return err == nil
}

func readPortFile(p string) (url, token string) {
	b, err := os.ReadFile(p)
	if err != nil {
		return "", ""
	}
	var m map[string]any
	if err := json.Unmarshal(b, &m); err != nil {
		return "", ""
	}
	u, _ := m["url"].(string)
	if u == "" {
		return "", ""
	}
	if i := strings.Index(u, "token="); i >= 0 {
		token = u[i+len("token="):]
		if j := strings.IndexAny(token, "&#"); j >= 0 {
			token = token[:j]
		}
	}
	return u, token
}

func processAlive(pid int) bool {
	if pid <= 0 {
		return false
	}
	p, err := os.FindProcess(pid)
	if err != nil {
		return false
	}
	// Windows: os.FindProcess 总能成功；用 Signal(0) 在类 Unix 判活，Windows 用
	// OpenProcess 不可跨平台，这里用「端口是否在听」兜底（见 statusLocked）。
	_ = p
	return true
}

func tcpPortOpen(host string, port int) bool {
	addr := host + ":" + strconv.Itoa(port)
	conn, err := net.DialTimeout("tcp", addr, 800*time.Millisecond)
	if err != nil {
		return false
	}
	_ = conn.Close()
	return true
}

// newDSHToken 生成一次性 token（随机 hex）。
func newDSHToken() string {
	const hex = "0123456789abcdef"
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		return "pdstz-dsh-token"
	}
	for i, b := range buf {
		buf[i] = hex[b&0x0f]
	}
	return string(buf)
}

// serveDSHPortFile GET /static/dsh-port.json —— 供前端 iframe 桥读取。
// 文件不存在时返回 404（前端 dsh-bridge.js 会 fallback 探测固定端口）。
func (s *Server) serveDSHPortFile(w http.ResponseWriter, r *http.Request) {
	p := s.dsh.portFilePath()
	b, err := os.ReadFile(p)
	if err != nil {
		http.Error(w, "dsh-port.json not found", http.StatusNotFound)
		return
	}
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	_, _ = w.Write(b)
}
