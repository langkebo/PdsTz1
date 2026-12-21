package server

import (
	"crypto/rand"
	"encoding/json"
	"log"
	"net"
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
	mu          sync.Mutex
	dataDir     string
	cmd         *exec.Cmd
	pid         int
	token       string
	url         string
	lastErr     string
	starting    bool // 正在拉起中，防重入（守护/并发 API 不会重复起第二个宿主）
	userStopped bool // 用户主动停止，退出回调不再记为错误，守护也不自动拉起
	managed     bool // 曾由本进程拉起过（崩溃后允许守护重拉；用户 Stop 后清除）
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

// dshLinuxLauncher 返回启动 DSH host 的 Node 启动器脚本（Linux/Kali 与 Windows 通用）。
// <home>/scripts/dsh-linux/dsh-host.mjs 存在时启用（Phase 4）：
// Electron 主进程的替代品（IPC 握手 + 状态文件），用 node 跑抽出的运行时。
// 2026-12-20：Windows 本机也改为走 dsh-host.mjs（与 Kali 一致），不再依赖
// PdsTzTeam.exe（Electron）；仅当 dsh-linux 运行时不齐全时回退 Electron。
func dshLinuxLauncher(home string) string {
	if home == "" {
		return ""
	}
	p := filepath.Join(home, "scripts", "dsh-linux", "dsh-host.mjs")
	if fileExists(p) {
		return p
	}
	return ""
}

// linuxStatePath 是 dsh-host.mjs 写的运行态文件（<dataDir>/dsh-linux.json）。
func (b *dshBridge) linuxStatePath() string {
	return filepath.Join(b.dataDir, "dsh-linux.json")
}

// readDSHLinuxState 解析 dsh-linux.json，返回 url / port / launcher pid。
func readDSHLinuxState(p string) (u string, port, pid int, ok bool) {
	raw, err := os.ReadFile(p)
	if err != nil {
		return "", 0, 0, false
	}
	var m map[string]any
	if err := json.Unmarshal(raw, &m); err != nil {
		return "", 0, 0, false
	}
	u, _ = m["url"].(string)
	u = strings.TrimSpace(u)
	if u == "" {
		return "", 0, 0, false
	}
	switch v := m["port"].(type) {
	case float64:
		port = int(v)
	case string:
		port, _ = strconv.Atoi(strings.TrimSpace(v))
	}
	if v, okp := m["pid"].(float64); okp {
		pid = int(v)
	}
	if port <= 0 {
		if parsed, err := url.Parse(u); err == nil {
			if s := parsed.Port(); s != "" {
				port, _ = strconv.Atoi(s)
			}
		}
	}
	if port <= 0 {
		return "", 0, 0, false
	}
	return u, port, pid, true
}

// status 读取当前 DSH 状态（不主动拉起）。
func (b *dshBridge) status() DSHStatus {
	b.mu.Lock()
	defer b.mu.Unlock()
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
	if home == "" {
		return st
	}
	if exe := dshExePath(home); fileExists(exe) {
		st.Exe = exe
	}
	// Linux(Kali)：DSH host 由 scripts/dsh-linux/dsh-host.mjs 用系统 node 拉起
	// （Phase 4 迁移，替代 Electron 主进程），运行态写在 data/dsh-linux.json。
	if launcher := dshLinuxLauncher(home); launcher != "" {
		st.Exe = launcher
		st.Configured = fileExists(launcher) &&
			fileExists(filepath.Join(home, "dsh-linux", "node_modules", "@deepseek-ai", "dsh-desktop-host", "lib", "index.js")) &&
			fileExists(filepath.Join(home, "dsh-home", "profiles", "desktop"))
		// Linux 以运行态文件为权威：没有 dsh-linux.json 时不得拿默认端口 43110 误判运行中。
		u, p, pid, ok := readDSHLinuxState(b.linuxStatePath())
		st.Running = false
		st.URL, st.Token = "", ""
		if ok {
			st.Port, st.URL = p, u
			if pid > 0 {
				st.PID = pid
			}
			if st.PID == 0 && b.pid > 0 {
				st.PID = b.pid
			}
			if p > 0 && tcpPortOpen("127.0.0.1", p) {
				st.Running = true
				b.url, b.token = st.URL, ""
			}
			return st
		}
		// P0-1（2026-12-21）：Electron 版 DSH 宿主（PdsTzTeam.exe）先于后端启动时，
		// dsh-linux.json 不存在但 18813 已被它占用。此时若误判未运行，dsh-guard 会再拉
		// node 宿主 → 双宿主抢 18813（EADDRINUSE 崩溃）。改用桥文件 + 端口在听判活。
		if pu, pt, pp, pok := discoverPortFile(); pok && pp > 0 && tcpPortOpen("127.0.0.1", pp) {
			st.Port, st.URL, st.Token = pp, pu, pt
			st.Running = true
			b.url, b.token = pu, pt
			return st
		}
		if b.pid > 0 {
			st.PID = b.pid
		}
		return st
	}
	// 端口/地址：DSH 自己发布的桥文件最权威（DSH 的 Electron 主进程 publishHarnessPort
	// 会写 <DSH_HOME>/resources/drt-runtime/web/static/dsh-port.json 与
	// <userData>/drt-runtime/web/static/dsh-port.json，url 带真实 launch token；
	// 端口是随机高位端口，不能写死 43110）。
	if u, t, p, ok := discoverPortFile(); ok {
		st.Port = p
		st.URL, st.Token = u, t
	}
	// 判活以「端口在听」为权威：Windows 上 os.FindProcess 对任意 pid 都成功，
	// 不能用来判断 Electron 子进程是否真在跑（自拉起后秒退会误报运行中）。
	st.Running = tcpPortOpen("127.0.0.1", st.Port)
	if !st.Running {
		st.URL, st.Token = "", ""
		return st
	}
	if st.URL != "" {
		// 把 DSH 发布的地址镜像到 dataDir 桥文件（/static/dsh-port.json 与 /api/dsh/port 同源）。
		b.url, b.token = st.URL, st.Token
		b.writePortFile(st.URL, st.Port)
		return st
	}
	if b.url != "" {
		st.URL, st.Token = b.url, b.token
		return st
	}
	if u, t := readPortFile(b.portFilePath()); u != "" {
		st.URL, st.Token = u, t
		return st
	}
	st.URL, st.Token = b.ensurePortFileLocked(st.Port)
	return st
}

// dshPortFileCandidates 返回 DSH 内核自己发布的 dsh-port.json 候选路径。
func dshPortFileCandidates() []string {
	var out []string
	if p := strings.TrimSpace(os.Getenv("PdsTz_DSH_PORTFILE")); p != "" {
		out = append(out, p)
	}
	if home := config.DSHHome(); home != "" {
		out = append(out, filepath.Join(home, "resources", "drt-runtime", "web", "static", "dsh-port.json"))
	}
	if appdata := os.Getenv("APPDATA"); appdata != "" {
		for _, name := range []string{
			filepath.Join("@deepseek-ai", "dsh-desktop"),
			"dsh-desktop", "pdstz-desktop", "PdsTzTeam", "DesRedTeam",
		} {
			out = append(out, filepath.Join(appdata, name, "drt-runtime", "web", "static", "dsh-port.json"))
		}
	}
	return out
}

// readDSHPortFile 解析一份桥文件，返回 url / token / port。
func readDSHPortFile(p string) (u, token string, port int, ok bool) {
	b, err := os.ReadFile(p)
	if err != nil {
		return "", "", 0, false
	}
	var m map[string]any
	if err := json.Unmarshal(b, &m); err != nil {
		return "", "", 0, false
	}
	u, _ = m["url"].(string)
	u = strings.TrimSpace(u)
	if u == "" {
		return "", "", 0, false
	}
	if pv, okp := m["port"]; okp {
		switch v := pv.(type) {
		case string:
			port, _ = strconv.Atoi(strings.TrimSpace(v))
		case float64:
			port = int(v)
		}
	}
	if parsed, err := url.Parse(u); err == nil {
		if pp := parsed.Port(); pp != "" {
			if n, e := strconv.Atoi(pp); e == nil && n > 0 {
				port = n
			}
		}
		if token == "" {
			token = parsed.Query().Get("token")
		}
	}
	if i := strings.Index(u, "token="); i >= 0 {
		t := u[i+len("token="):]
		if j := strings.IndexAny(t, "&#"); j >= 0 {
			t = t[:j]
		}
		token = t
	}
	if port <= 0 {
		return "", "", 0, false
	}
	return u, token, port, true
}

// discoverPortFile 在所有候选里找最新的有效桥文件（DSH 自己发布的那份优先）。
func discoverPortFile() (u, token string, port int, ok bool) {
	var bestMod time.Time
	for _, p := range dshPortFileCandidates() {
		fi, err := os.Stat(p)
		if err != nil || fi.IsDir() {
			continue
		}
		uu, tt, pp, good := readDSHPortFile(p)
		if !good {
			continue
		}
		if !ok || fi.ModTime().After(bestMod) {
			u, token, port, ok = uu, tt, pp, true
			bestMod = fi.ModTime()
		}
	}
	return
}

// start 拉起 DSH 内核进程（若已在跑则直接返回状态）。
// 说明：DSH 是 Electron 桌面程序，正常应由用户手动启动；这里提供「可选自动拉起」，
// 供 API/脚本按需使用。启动后等待端口就绪并写 dsh-port.json。
func (b *dshBridge) start() DSHStatus {
	// P0-1：DSH 拉起前先做出厂种子自举（幂等；已有团队绝不覆盖）。
	// 保证换目录/新机器首次启动时 7 Bot + 1 群团队预设在位。
	// 注意：必须在 Linux 分支之前执行，否则纯 Node 宿主会跳过种子自举。
	if home := config.DSHHome(); home != "" {
		ensureDSHSeed(home)
	}
	// Linux(Kali)：走 node 启动器（Phase 4），不走 Electron 可执行文件。
	if home := config.DSHHome(); home != "" {
		if launcher := dshLinuxLauncher(home); launcher != "" {
			return b.startLinux(home, launcher)
		}
	}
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
	// 已由外部启动（DSH 自己发布的 dsh-port.json 里带真实端口）：直接复用。
	if _, _, p, ok := discoverPortFile(); ok && tcpPortOpen("127.0.0.1", p) {
		b.lastErr = ""
		b.pid = 0
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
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
	if attr := hiddenWindowAttr(); attr != nil {
		cmd.SysProcAttr = attr
	}
	filtered := envWithoutElectronRunAsNode()
	filtered = append(filtered, "DSH_HOME="+filepath.Join(home, "dsh-home"))
	// 让 DSH 侧拉起的 MCP 子进程能回连 PdsTz（pentrack 双写 / platform-vuln）。
	// 注：DSH 主进程内部会把 DSH_DRT_URL 显式写成 8080；PdsTz 的兼容监听（:8080）
	// 与本进程同源处理，因此这里额外注入端口也无害。
	filtered = append(filtered, "DSH_DRT_URL=http://127.0.0.1:"+strconv.Itoa(config.SelfPort()))
	cmd.Env = filtered
	if err := cmd.Start(); err != nil {
		b.lastErr = "启动 DSH 失败: " + err.Error()
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	b.cmd = cmd
	b.pid = cmd.Process.Pid
	b.starting = true
	b.userStopped = false
	b.managed = true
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
				if b.cmd == cmd {
					b.pid = 0
					b.cmd = nil
					b.starting = false
					if !b.userStopped {
						b.lastErr = "DSH 进程启动后立即退出（端口未就绪）"
					}
				}
				b.mu.Unlock()
				log.Printf("[dsh] DSH 进程启动后立即退出")
				return
			case <-ticker.C:
				if _, _, p, ok := discoverPortFile(); ok && tcpPortOpen("127.0.0.1", p) {
					b.mu.Lock()
					if b.cmd == cmd {
						b.ensurePortFileLocked(p)
						b.starting = false
						b.lastErr = ""
					}
					b.mu.Unlock()
					log.Printf("[dsh] DSH Web 就绪: http://127.0.0.1:%d", p)
					return
				}
				if tcpPortOpen("127.0.0.1", port) {
					b.mu.Lock()
					if b.cmd == cmd {
						b.ensurePortFileLocked(port)
						b.starting = false
						b.lastErr = ""
					}
					b.mu.Unlock()
					log.Printf("[dsh] DSH Web 就绪: http://127.0.0.1:%d", port)
					return
				}
			case <-deadline:
				b.mu.Lock()
				if b.cmd == cmd {
					b.starting = false
					if b.lastErr == "" {
						b.lastErr = "DSH 启动后 30s 内端口未就绪"
					}
				}
				b.mu.Unlock()
				return
			}
		}
	}()

	return b.status()
}

// startLinux 在 Linux 上用系统 node 拉起 scripts/dsh-linux/dsh-host.mjs。
// 启动器负责 IPC 握手（desktop-auth secret / ready）、写 data/dsh-linux.json + data/dsh-port.json。
func (b *dshBridge) startLinux(home, launcher string) DSHStatus {
	b.mu.Lock()
	// 正在拉起中：直接返回当前状态，避免敲两次 API / 守护并发拉起多个 node 宿主。
	if b.starting {
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	if u, p, _, ok := readDSHLinuxState(b.linuxStatePath()); ok && tcpPortOpen("127.0.0.1", p) {
		b.lastErr = ""
		b.url, b.token = u, ""
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	// P0-1：Electron 版宿主已在跑（桥文件 + 端口在听）时不再拉 node 宿主，直接复用。
	if pu, pt, pp, pok := discoverPortFile(); pok && pp > 0 && tcpPortOpen("127.0.0.1", pp) {
		b.lastErr = ""
		b.url, b.token = pu, pt
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	if b.pid > 0 && b.cmd != nil && processAlive(b.pid) && readStateAlive(b.linuxStatePath()) {
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	// Windows 用随包 node.exe（patchCheckNodePath）；Linux/macOS 用 PATH 里的系统 node。
	node := patchCheckNodePath(home)
	if node == "" {
		if p, err := exec.LookPath("node"); err == nil {
			node = p
		}
	}
	if node == "" {
		b.lastErr = "未找到 node（DSH Node 宿主需要 Node >= 22；请安装后在 PATH 中可用）"
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	cmd := exec.Command(node, launcher)
	cmd.Dir = home
	env := envWithoutElectronRunAsNode()
	env = append(env,
		"DSH_HOME="+filepath.Join(home, "dsh-home"),
		"DSH_DRT_URL=http://127.0.0.1:"+strconv.Itoa(config.SelfPort()),
		"PdsTz_DATA_DIR="+b.dataDir,
	)
	cmd.Env = env
	if attr := childProcAttr(); attr != nil {
		cmd.SysProcAttr = attr
	}
	if err := cmd.Start(); err != nil {
		b.lastErr = "启动 DSH(Linux) 失败: " + err.Error()
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	b.cmd = cmd
	b.pid = cmd.Process.Pid
	b.starting = true
	b.userStopped = false
	b.managed = true
	b.lastErr = ""
	pid := b.pid
	log.Printf("[dsh] 已拉起 DSH(Linux node) pid=%d launcher=%s", pid, launcher)
	st := b.statusLocked()
	b.mu.Unlock()

	// 异步等运行态文件 + 端口就绪（最多 90s；同时监听启动器退出）。
	go func() {
		exitCh := make(chan error, 1)
		go func() { exitCh <- cmd.Wait() }()
		deadline := time.After(90 * time.Second)
		ticker := time.NewTicker(500 * time.Millisecond)
		defer ticker.Stop()
		for {
			select {
			case <-exitCh:
				b.mu.Lock()
				if b.cmd == cmd {
					b.pid = 0
					b.cmd = nil
					b.starting = false
					if !b.userStopped {
						b.lastErr = "DSH(Linux) 进程启动后立即退出（见 data/dsh-host.log）"
					}
				}
				b.mu.Unlock()
				log.Printf("[dsh] DSH(Linux) 启动器已退出 pid=%d", pid)
				return
			case <-ticker.C:
				if u, p, _, ok := readDSHLinuxState(b.linuxStatePath()); ok && tcpPortOpen("127.0.0.1", p) {
					b.mu.Lock()
					if b.cmd == cmd {
						b.url, b.token = u, ""
						b.starting = false
						b.lastErr = ""
					}
					b.mu.Unlock()
					log.Printf("[dsh] DSH Web 就绪(Linux): %s port=%d", u, p)
					return
				}
			case <-deadline:
				b.mu.Lock()
				if b.cmd == cmd {
					b.starting = false
					if b.lastErr == "" {
						b.lastErr = "DSH(Linux) 启动后 90s 内端口未就绪（见 data/dsh-host.log）"
					}
				}
				b.mu.Unlock()
				return
			}
		}
	}()
	return st
}

// readStateAlive 判断 dsh-linux.json 里记录的端口是否仍在监听。
func readStateAlive(statePath string) bool {
	if _, p, _, ok := readDSHLinuxState(statePath); ok {
		return tcpPortOpen("127.0.0.1", p)
	}
	return false
}

// stop 结束由本进程拉起的 DSH 内核（不影响外部启动的 DSH）。
func (b *dshBridge) stop() DSHStatus {
	b.mu.Lock()
	cmd := b.cmd
	pid := b.pid
	home := config.DSHHome()
	linux := home != "" && dshLinuxLauncher(home) != ""
	// 标记用户主动停止：退出回调不记错误，守护也不再自动拉起。
	b.userStopped = true
	b.managed = false
	b.starting = false
	b.mu.Unlock()

	if cmd != nil && cmd.Process != nil && pid > 0 && processAlive(pid) {
		if linux {
			// 先发中断 → 启动器向 host 发 shutdown 并等端口释放，最多 8s，再整组强杀。
			_ = cmd.Process.Signal(os.Interrupt)
			for i := 0; i < 80; i++ {
				time.Sleep(100 * time.Millisecond)
				if !readStateAlive(b.linuxStatePath()) {
					break
				}
			}
		}
		terminateChildProcess(cmd, pid)
		// 等进程真正退出（≤2s），让状态/端口尽早收敛。
		deadline := time.Now().Add(2 * time.Second)
		for time.Now().Before(deadline) && processAlive(pid) {
			time.Sleep(50 * time.Millisecond)
		}
		log.Printf("[dsh] 已停止 DSH 内核 pid=%d", pid)
	}
	if linux {
		_ = os.Remove(b.linuxStatePath())
	}
	b.mu.Lock()
	if b.cmd == cmd {
		b.cmd = nil
		b.pid = 0
	}
	b.starting = false
	b.url = ""
	b.token = ""
	st := b.statusLocked()
	b.mu.Unlock()
	return st
}

// ensurePortFileLocked 生成/刷新 dsh-port.json（带 token 的 URL），并记录到 b。
// 优先级：DSH 自己发布的桥文件（真实 launch token）> dataDir 已有桥文件 > 生成随机 token。
func (b *dshBridge) ensurePortFileLocked(port int) (url, token string) {
	if u, t, p, ok := discoverPortFile(); ok {
		b.url, b.token = u, t
		b.writePortFile(u, p)
		return u, t
	}
	if u, t := readPortFile(b.portFilePath()); u != "" {
		b.url, b.token = u, t
		return u, t
	}
	token = newDSHToken()
	url = "http://127.0.0.1:" + strconv.Itoa(port) + "/?token=" + token
	b.writePortFile(url, port)
	b.url, b.token = url, token
	return url, token
}

// writePortFile 把桥文件写入 dataDir（/static/dsh-port.json 与 /api/dsh/port 的数据源）。
func (b *dshBridge) writePortFile(u string, port int) {
	payload := map[string]any{
		"port": strconv.Itoa(port),
		"src":  "pdstz-backend",
		"ts":   time.Now().UnixMilli(),
		"url":  u,
	}
	data, _ := json.Marshal(payload)
	if err := os.MkdirAll(b.dataDir, 0o755); err == nil {
		p := b.portFilePath()
		// 桥文件里含 DSH launch token：仅属主可读写。
		if err := os.WriteFile(p, data, 0o600); err == nil {
			_ = os.Chmod(p, 0o600)
		}
	}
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
	// 类 Unix 用信号 0 判活；Windows 用「端口是否在听」兜底（见 statusLocked）。
	return signalProcessAlive(pid)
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
