package server

import (
	"log"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/langkebo/PdsTz1/config"
)

// ============================================================================
// C2 后端抽象层（跨平台：Windows→DesShell，Linux→vshell）
//
// 背景（docs/跨平台兼容与C2替换方案-2026-12-19.md Phase 1）：
//   - Windows：c2/server_winsvc.exe（DesShell，PE）提供 C2 面板（默认 :8095）。
//   - Kali/Linux：server_winsvc.exe 是 PE 起不来（exec format error），改用
//     vshell 替代（DesShell 本质上是 vshell 重新编译打包）。
//   - 两者对外的 /api/deshell/* 返回契约不变（DesShellStatus），
//     前端 /function/deshell 页零改动复用。
//
// provider 选择（见 c2BackendFor）：
//   1) env PdsTz_C2_BACKEND = deshell|vshell（显式优先）
//   2) 自动：找得到 server_winsvc.exe → deshell；否则看 vshell 在不在 → vshell
//   3) 都没有 → configured=false（前端给引导）
// ============================================================================

// c2Backend 是 C2 提供方的抽象：DesShell 与 vshell 各实现一份。
type c2Backend interface {
	// Name 返回 provider 名（"deshell" | "vshell"）。
	Name() string
	// Status 返回当前状态（不主动拉起）。
	Status() DesShellStatus
	// Start 拉起（若已在跑则直接返回状态）。
	Start() DesShellStatus
	// Stop 结束由本进程拉起的实例（不影响外部启动的实例）。
	Stop() DesShellStatus
}

// c2BackendFor 按「环境变量 → 自动探测」选定 C2 后端。
func c2BackendFor() c2Backend {
	if v := config.C2Backend(); v != "" {
		switch v {
		case "vshell":
			return &vshellBackend{}
		case "deshell":
			return &deshellBackend{}
		}
		log.Printf("[c2] 未知 PdsTz_C2_BACKEND=%q，忽略，走自动探测", v)
	}
	if deshellHome() != "" && deshellExecutable() {
		return &deshellBackend{}
	}
	if vshellConfigured() {
		return &vshellBackend{}
	}
	if deshellHome() != "" {
		// 有 server_winsvc.exe 但本机起不来（典型：Linux 上的 PE）→ 仍返回 deshell，
		// 其 Status 会说 configured=true 但 Start 会报 exec format error；由 vshell 接管更好。
		return &vshellBackend{}
	}
	return &deshellBackend{}
}

// deshellExecutable 报告本机能否执行 server_winsvc.exe：
// Windows 为 true；非 Windows 上 PE 文件不可执行（run 会 exec format error），返回 false。
func deshellExecutable() bool {
	if runtime.GOOS == "windows" {
		return true
	}
	return false
}

// vshellConfigured 判断 vshell 是否可用：配置了地址/可执行，或端口已在听。
func vshellConfigured() bool {
	if config.VshellURL() != "" {
		return true
	}
	if exe := vshellExe(); exe != "" {
		return true
	}
	host, port := vshellAddr()
	return tcpPortOpen(host, port)
}

// vshellAddr 返回 vshell 面板地址（host, port）：
//
//	env PdsTz_VSHELL_URL（可含端口）> env PdsTz_VSHELL_PORT > 默认 127.0.0.1:8095
//
// 默认端口与 DesShell 对齐（:8095）——同机只起一个 C2，二者互斥。
func vshellAddr() (string, int) {
	raw := strings.TrimSpace(config.VshellURL())
	if raw != "" {
		if u, err := url.Parse(raw); err == nil {
			h := u.Hostname()
			if h == "" {
				h = "127.0.0.1"
			}
			if p := u.Port(); p != "" {
				if n, err := strconv.Atoi(p); err == nil && n > 0 && n < 65536 {
					return h, n
				}
			}
			return h, defaultDeshellPort
		}
	}
	if v := strings.TrimSpace(os.Getenv("PdsTz_VSHELL_PORT")); v != "" {
		if n, err := strconv.Atoi(v); err == nil && n > 0 && n < 65536 {
			return "127.0.0.1", n
		}
	}
	return "127.0.0.1", defaultDeshellPort
}

// vshellBaseURL 返回 vshell 面板根地址（去掉尾部斜杠）。
func vshellBaseURL() string {
	if raw := strings.TrimRight(strings.TrimSpace(config.VshellURL()), "/"); raw != "" {
		return raw
	}
	host, port := vshellAddr()
	return "http://" + host + ":" + strconv.Itoa(port)
}

// vshellExe 找 vshell 可执行文件（可选拉起用）：
//
//	env PdsTz_VSHELL_BIN > <BaseDir>/c2-vshell/vshell(.exe) >
//	<BaseDir>/vshell/vshell(.exe) > PATH 里的 vshell
func vshellExe() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_VSHELL_BIN")); v != "" {
		if fileExists(v) {
			return v
		}
	}
	var cands []string
	if exe, err := os.Executable(); err == nil {
		base := filepath.Dir(exe)
		cands = append(cands,
			filepath.Join(base, "c2-vshell", "vshell"),
			filepath.Join(base, "c2-vshell", "vshell.exe"),
			filepath.Join(base, "vshell", "vshell"),
			filepath.Join(base, "vshell", "vshell.exe"),
		)
	}
	for _, c := range cands {
		if fileExists(c) {
			return c
		}
	}
	if p, err := exec.LookPath("vshell"); err == nil {
		return p
	}
	return ""
}

// vshellBackend 是 vshell 的 C2 后端实现（与 deshellBackend 并列，不互相嵌入）。
type vshellBackend struct {
	mu      sync.Mutex
	cmd     *exec.Cmd
	pid     int
	lastErr string

	// 免登录反向代理（Phase 4；见 vshell_proxy.go）。
	proxyMu       sync.Mutex
	proxy         *vshellProxy
	proxyStarting bool
	proxyTried    bool
}

func (b *vshellBackend) Name() string { return "vshell" }

// statusLocked 组装 vshell 的状态（调用方持锁）。
func (b *vshellBackend) statusLocked() DesShellStatus {
	base := vshellBaseURL()
	token := deshellToken()
	host, port := vshellAddr()
	exe := vshellExe()
	st := DesShellStatus{
		// 配置了 vshell 地址（PdsTz_VSHELL_URL）也算「已配置」——服务可能稍后启动。
		Configured: exe != "" || tcpPortOpen(host, port) || config.VshellURL() != "",
		URL:        base,
		Token:      token,
		Port:       port,
		PID:        b.pid,
		Error:      b.lastErr,
		Exe:        exe,
	}
	st.Running = tcpPortOpen(host, port)
	if st.Running {
		// 免登录入口：配了账号密码时用本机反代注入 localStorage（vshell_proxy.go）；
		// 否则退回面板根地址（前端 iframe 落在 vshell 登录页）。
		if u := b.proxyURL(); u != "" {
			st.SSOURL = u
		} else {
			st.SSOURL = base + "/"
		}
	}
	return st
}

// proxyURL 返回免登录代理地址（未启用/未启动时为空）。
func (b *vshellBackend) proxyURL() string {
	b.proxyMu.Lock()
	defer b.proxyMu.Unlock()
	if b.proxy != nil {
		return b.proxy.URL()
	}
	return ""
}

// ensureProxy 启动 vshell 免登录代理（幂等；配置了账号密码才启动）。
func (b *vshellBackend) ensureProxy() {
	if strings.TrimSpace(os.Getenv("PdsTz_VSHELL_NO_PROXY")) == "1" {
		return
	}
	b.proxyMu.Lock()
	if b.proxy != nil || b.proxyStarting || b.proxyTried {
		b.proxyMu.Unlock()
		return
	}
	user, pass := config.VshellUser(), config.VshellPass()
	if user == "" || pass == "" {
		b.proxyMu.Unlock()
		return
	}
	b.proxyStarting = true
	b.proxyTried = true
	b.proxyMu.Unlock()

	p, err := newVshellProxy(vshellBaseURL(), user, pass)

	b.proxyMu.Lock()
	b.proxyStarting = false
	if err != nil {
		b.proxyMu.Unlock()
		log.Printf("[c2/vshell] 免登录代理启动失败（回退登录页）: %v", err)
		return
	}
	b.proxy = p
	b.proxyMu.Unlock()
	log.Printf("[c2/vshell] 免登录代理已启动: %s → %s", p.URL(), vshellBaseURL())
}

// closeProxy 关闭免登录代理（下次 Start 可重新拉起）。
func (b *vshellBackend) closeProxy() {
	b.proxyMu.Lock()
	p := b.proxy
	b.proxy = nil
	b.proxyTried = false
	b.proxyMu.Unlock()
	if p != nil {
		p.Close()
	}
}

// Status 见 c2Backend。
func (b *vshellBackend) Status() DesShellStatus {
	b.mu.Lock()
	st := b.statusLocked()
	b.mu.Unlock()
	// 外部已启动 vshell（非本进程拉起）时也能懒启动免登录代理。
	if st.Running && b.proxyURL() == "" {
		go b.ensureProxy()
	}
	return st
}

// Start 拉起 vshell（若已在跑则直接返回状态）。
//
// 实测 vshell 4.9.x 不接受 `--port` 之类的命令行参数：端口/账号都从
// 运行目录的 `conf/setting.conf` 读取（web_port/web_username/web_password），
// 所以这里默认无参数启动，cwd 设为可执行文件所在目录（即 c2-vshell/）。
func (b *vshellBackend) Start() DesShellStatus {
	b.ensureProxy()
	b.mu.Lock()
	host, port := vshellAddr()
	if tcpPortOpen(host, port) {
		b.lastErr = ""
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	// 已由本进程拉起且仍在运行：避免并发/重复调用再起第二个进程。
	if b.cmd != nil && b.pid > 0 && processAlive(b.pid) {
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	exe := vshellExe()
	if exe == "" {
		b.lastErr = "未找到 vshell 可执行文件（可用 PdsTz_VSHELL_BIN 指定）"
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	args := vshellLaunchArgs(host, port)
	cmd := exec.Command(exe, args...)
	cmd.Dir = filepath.Dir(exe)
	cmd.Env = envWithoutElectronRunAsNode()
	if attr := childProcAttr(); attr != nil {
		cmd.SysProcAttr = attr
	}
	if err := cmd.Start(); err != nil {
		b.lastErr = "启动 vshell 失败: " + err.Error()
		st := b.statusLocked()
		b.mu.Unlock()
		return st
	}
	b.cmd = cmd
	b.pid = cmd.Process.Pid
	b.lastErr = ""
	pid := b.pid
	log.Printf("[c2] 已拉起 vshell pid=%d exe=%s port=%d", pid, exe, port)
	// 锁外等待进程退出，避免 cmd.Wait 回调再取 b.mu 造成自死锁。
	exited := make(chan struct{})
	go func() {
		_ = cmd.Wait()
		b.mu.Lock()
		if b.cmd == cmd {
			b.pid = 0
			b.cmd = nil
		}
		b.mu.Unlock()
		close(exited)
	}()
	b.mu.Unlock()

	// vshell 起得慢（实测 1~15s+，DB 迁移/许可证校验，VirtualBox 下曾超 15s），轮询等端口就绪（最多 30s）。
	// 注意：等待期间不能持有 b.mu，否则 Status/Stop 会被阻塞 30s。
	deadline := time.Now().Add(30 * time.Second)
	for time.Now().Before(deadline) {
		if tcpPortOpen(host, port) {
			log.Printf("[c2] vshell 面板就绪: %s", vshellBaseURL())
			return b.Status()
		}
		select {
		case <-exited:
			b.mu.Lock()
			if b.cmd == cmd {
				b.lastErr = "vshell 进程启动后立即退出（检查 conf/setting.conf 的 web_port/许可证）"
			}
			st := b.statusLocked()
			b.mu.Unlock()
			return st
		case <-time.After(250 * time.Millisecond):
		}
	}
	b.mu.Lock()
	if b.cmd == cmd {
		b.lastErr = "vshell 启动后 30s 内端口未就绪"
	}
	st := b.statusLocked()
	b.mu.Unlock()
	return st
}

// Stop 结束由本进程拉起的 vshell（不影响外部启动的实例）。
func (b *vshellBackend) Stop() DesShellStatus {
	b.mu.Lock()
	cmd := b.cmd
	pid := b.pid
	b.mu.Unlock()

	if cmd != nil && cmd.Process != nil && pid > 0 {
		terminateChildProcess(cmd, pid)
		log.Printf("[c2] 已停止 vshell pid=%d", pid)
		// 等端口真正释放（≤3s），否则紧接着读状态仍会看到 running=true。
		host, port := vshellAddr()
		deadline := time.Now().Add(3 * time.Second)
		for time.Now().Before(deadline) && tcpPortOpen(host, port) {
			time.Sleep(100 * time.Millisecond)
		}
	}
	b.mu.Lock()
	if b.cmd == cmd {
		b.cmd = nil
		b.pid = 0
	}
	b.mu.Unlock()
	b.closeProxy()
	b.mu.Lock()
	st := b.statusLocked()
	b.mu.Unlock()
	return st
}

// vshellLaunchArgs 返回拉起 vshell 的参数。
//
// 实测 vshell 4.9.3 无命令行参数：端口/账号在运行目录 `conf/setting.conf`
// （web_port/web_username/web_password），因此默认空参数；需要额外参数时用
// env PdsTz_VSHELL_ARGS（空格分隔）覆盖。
func vshellLaunchArgs(host string, port int) []string {
	if raw := strings.TrimSpace(os.Getenv("PdsTz_VSHELL_ARGS")); raw != "" {
		return strings.Fields(raw)
	}
	return nil
}
