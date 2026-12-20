package server

// ============================================================================
// 启动自检（P0，2026-12-18）
//
// 背景：DSH 0.3.0-rc.4 内核的「本地子进程」通道（pwsh / glob / 终端）依赖
// dsh-subprocess-local 的 Win32 Job runner。runner 失败（exit 5 / IPC 断开）时，
// 工具调用会直接报错但面板无感知，用户只看到「子进程起不来」。
//
// 自检做三件事（不阻塞服务启动，DSH 就绪后后台跑一轮）：
//   1. 静态检查：DSH 安装目录、app.asar 内已固化补丁的关键标记、ds-bot 0.3.0 适配；
//   2. 运行检查：通过 DSH 网关 RPC 调 terminal/create → terminal/close 走一次真实
//      的用户 shell 启动（底层即 ctx.subprocess.spawn，与 pwsh / glob 工具同一条通道），
//      验证 subprocess-local 的 runner / 降级链工作正常；
//   3. 结论写入 dataDir/selfcheck.json 并打印日志；经 /api/dsh/selfcheck 暴露给前端与
//      排障脚本。
// ============================================================================

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/langkebo/PdsTz1/config"
)

const (
	selfcheckFile       = "selfcheck.json"
	selfcheckRPCTimeout = 15 * time.Second
	selfcheckWaitDSH    = 90 * time.Second
	// Linux 分支：DSH 就绪后仍有短暂的内部初始化窗口，首次 session/list 可能超时。
	// 对 runner 探针做短间隔重试，避免「就绪后 1 秒打一枪就判 degraded」的误报。
	selfcheckProbeAttempts = 6
)

// 重试间隔与复检延迟做成包级 var：生产默认值见下，单测可置 0/极小值避免真睡。
var (
	selfcheckProbeRetryDelay = 5 * time.Second
	// runner 仍失败时安排一次延迟复检，让结果自愈（无需人工重启）。
	selfcheckRecheckDelay = 60 * time.Second
)

// SelfcheckItem 是单个检查项的结论。
type SelfcheckItem struct {
	OK       bool   `json:"ok"`
	Detail   string `json:"detail,omitempty"`
	Duration string `json:"duration,omitempty"`
}

// SelfcheckResult 是自检总结果，落盘 dataDir/selfcheck.json 并可由 /api/dsh/selfcheck 返回。
type SelfcheckResult struct {
	Overall string                   `json:"overall"` // ok | degraded | dirty | skipped
	TS      string                   `json:"ts"`
	DSH     SelfcheckItem            `json:"dsh"`
	Runner  SelfcheckItem            `json:"runner"`
	Checks  map[string]SelfcheckItem `json:"checks"` // 静态检查：安装目录 / asar 补丁 / ds-bot 适配
	Notes   []string                 `json:"notes,omitempty"`
}

// selfcheckState 保存最近一次自检结果，供 HTTP 接口读取。
type selfcheckState struct {
	mu     sync.Mutex
	done   chan struct{}
	result *SelfcheckResult
}

func newSelfcheckState() *selfcheckState {
	return &selfcheckState{done: make(chan struct{})}
}

func (st *selfcheckState) get() *SelfcheckResult {
	st.mu.Lock()
	defer st.mu.Unlock()
	return st.result
}

func (st *selfcheckState) set(r *SelfcheckResult) {
	st.mu.Lock()
	already := st.result != nil
	st.result = r
	st.mu.Unlock()
	if !already {
		close(st.done)
	}
}

// runSelfcheckAsync 启动后台自检：等 DSH 就绪（最多 selfcheckWaitDSH），失败只记日志。
func (s *Server) runSelfcheckAsync() {
	if s.selfcheck == nil {
		s.selfcheck = newSelfcheckState()
	}
	go func() {
		// Linux/Kali：DSH 内核以纯 Node 宿主运行（scripts/dsh-linux/dsh-host.mjs）。
		// 开启 dsh_auto_start 时等 DSH 就绪（最多 selfcheckWaitDSH）再跑真实自检；
		// 未开启则按当前运行状态直接自检（未运行会如实标 dirty）。
		if runtime.GOOS != "windows" {
			if config.DSHAutoStart() {
				deadline := time.Now().Add(selfcheckWaitDSH)
				for {
					if st := s.dsh.status(); st.Running && st.URL != "" {
						break
					}
					if time.Now().After(deadline) {
						break
					}
					time.Sleep(1500 * time.Millisecond)
				}
			}
			r := s.runSelfcheck()
			log.Printf("[selfcheck] overall=%s dsh=%v runner=%v", r.Overall, r.DSH.OK, r.Runner.OK)
			for k, it := range r.Checks {
				if !it.OK {
					log.Printf("[selfcheck] %s: %s", k, it.Detail)
				}
			}
			if len(r.Notes) > 0 {
				log.Printf("[selfcheck] notes: %s", strings.Join(r.Notes, "; "))
			}
			s.saveSelfcheck(r)
			// Linux：首轮 runner 失败时延迟复检一次，避免自检长期停留 degraded。
			if !r.Runner.OK {
				go func() {
					time.Sleep(selfcheckRecheckDelay)
					if st := s.dsh.status(); !st.Running || st.URL == "" {
						return
					}
					r2 := s.runSelfcheck()
					log.Printf("[selfcheck] recheck overall=%s runner=%v", r2.Overall, r2.Runner.OK)
					if len(r2.Notes) > 0 {
						log.Printf("[selfcheck] recheck notes: %s", strings.Join(r2.Notes, "; "))
					}
				}()
			}
			return
		}
		deadline := time.Now().Add(selfcheckWaitDSH)
		for {
			if st := s.dsh.status(); st.Running && st.URL != "" {
				break
			}
			if time.Now().After(deadline) {
				r := &SelfcheckResult{
					Overall: "dirty",
					TS:      time.Now().Format(time.RFC3339),
					DSH:     SelfcheckItem{OK: false, Detail: "等待 DSH 就绪超时(90s)，自检未执行"},
					Checks:  map[string]SelfcheckItem{},
				}
				s.selfcheck.set(r)
				s.saveSelfcheck(r)
				log.Printf("[selfcheck] DSH 未在 90s 内就绪，自检未执行")
				return
			}
			time.Sleep(1500 * time.Millisecond)
		}
		// 桌面主进程写完认证 cookie（dsh-auth.json）在网关端口就绪之后稍晚，
		// 且重启后旧 cookie 文件仍在（内容已过期）。所以要求 cookie 文件「新鲜」：
		// 文件不存在、或 mtime 早于本次 DSH 就绪时刻（容差 5s）都继续等，
		// 避免用上一实例的旧 cookie 发起首查 401。
		readyAt := time.Now()
		for i := 0; i < 40; i++ {
			if dshAuthCookieFresh(readyAt) {
				break
			}
			time.Sleep(500 * time.Millisecond)
		}
		r := s.runSelfcheck()
		log.Printf("[selfcheck] overall=%s dsh=%v runner=%v", r.Overall, r.DSH.OK, r.Runner.OK)
		for k, it := range r.Checks {
			if !it.OK {
				log.Printf("[selfcheck] %s: %s", k, it.Detail)
			}
		}
		// 失败时把 runner / 子进程失败原因写入统一日志（/api/logs 可见），便于前端日志页展示。
		if !r.Runner.OK {
			log.Printf("[selfcheck] runner 失败: %s", r.Runner.Detail)
		}
		if len(r.Notes) > 0 {
			log.Printf("[selfcheck] notes: %s", strings.Join(r.Notes, "; "))
		}
	}()
}

// runSelfcheck 执行一轮自检。
func (s *Server) runSelfcheck() *SelfcheckResult {
	r := &SelfcheckResult{
		TS:      time.Now().Format(time.RFC3339),
		Overall: "skipped",
		Checks:  map[string]SelfcheckItem{},
	}
	if runtime.GOOS != "windows" {
		return s.runSelfcheckLinux(r)
	}
	home := config.DSHHome()
	r.Checks["dsh_install"] = staticCheckDSHInstall(home)
	r.Checks["asar_patches"] = staticCheckAsarPatches(home)
	r.Checks["dsbot_dsh030"] = staticCheckDsbot030(home)
	// P1-7b：扩展自检覆盖（seed / 漂移 / vendor / pentest）——这些是问题 1/2/4/7/15 的「绿着复发」。
	r.Checks["seed"] = staticCheckSeed(home)
	r.Checks["seed_drift"] = staticCheckSeedDrift(home)
	r.Checks["vendor_tgz"] = staticCheckVendorTgz(home)
	r.Checks["pentest_dsh030"] = staticCheckPentest030(home)
	r.Checks["bot_model_effort"] = staticCheckBotModelEffort(home)

	st := s.dsh.status()
	if !st.Running || st.URL == "" {
		r.Overall = "dirty"
		r.DSH = SelfcheckItem{OK: false, Detail: "DSH 内核未运行，无法验证子进程通道"}
		r.Notes = append(r.Notes, "dsh not running")
		s.saveSelfcheck(r)
		return r
	}
	runner, sessionID := selfcheckViaGateway(st.URL)
	r.DSH = SelfcheckItem{OK: true, Detail: "DSH 网关 RPC 可达"}
	r.Runner = runner
	if sessionID != "" {
		r.Notes = append(r.Notes, "probe session="+sessionID)
	}
	r.Overall = "ok"
	for _, it := range r.Checks {
		if !it.OK {
			r.Overall = "degraded"
		}
	}
	if !runner.OK && r.Overall == "ok" {
		r.Overall = "degraded"
	}
	s.saveSelfcheck(r)
	return r
}

// c2SelfcheckKey 是自检里 C2 后端检查项的键名。
const c2SelfcheckKey = "c2_backend"

// runSelfcheckLinux 是 Linux(Kali) 上的真实自检：
//   - 静态项：DSH（纯 Node 宿主）安装/提取产物、运行时补丁标记、profile 依赖补齐、
//     ds-bot 适配、seed/漂移、vendor tgz、dsh-pentest 兼容；
//   - 运行项：DSH 宿主是否在跑 + 网关 RPC（session/list）可达；
//   - C2：vshell 后端可配置/运行。
//
// 任一静态项或运行项失败 → overall=degraded；DSH 未运行 → overall=dirty。
func (s *Server) runSelfcheckLinux(r *SelfcheckResult) *SelfcheckResult {
	home := config.DSHHome()
	r.Checks["dsh_install"] = staticCheckDSHLinuxInstall(home)
	r.Checks["asar_patches"] = staticCheckLinuxAsarPatches(home)
	r.Checks["profile_deps"] = staticCheckLinuxProfileDeps(home)
	r.Checks["dsbot_dsh030"] = staticCheckDsbot030(home)
	r.Checks["seed"] = staticCheckSeed(home)
	r.Checks["seed_drift"] = staticCheckSeedDrift(home)
	r.Checks["vendor_tgz"] = staticCheckVendorTgz(home)
	r.Checks["pentest_dsh030"] = staticCheckPentest030(home)
	r.Checks["bot_model_effort"] = staticCheckBotModelEffort(home)
	r.Checks[c2SelfcheckKey] = staticCheckC2Backend(s.deshell)
	r.Notes = append(r.Notes, "platform=linux")

	st := s.dsh.status()
	if !st.Running || st.URL == "" {
		r.Overall = "dirty"
		r.DSH = SelfcheckItem{OK: false, Detail: "DSH Linux Node 宿主未运行，无法验证网关 RPC"}
		r.Runner = SelfcheckItem{OK: false, Detail: "DSH 未运行，未做网关 RPC 探测"}
		r.Notes = append(r.Notes, "dsh not running")
		s.saveSelfcheck(r)
		return r
	}
	r.DSH = SelfcheckItem{OK: true, Detail: "DSH Linux Node 宿主运行中: " + st.URL}
	r.Runner = selfcheckViaGatewayLinux(st.URL)
	r.Overall = "ok"
	for _, it := range r.Checks {
		if !it.OK {
			r.Overall = "degraded"
		}
	}
	if !r.Runner.OK {
		r.Overall = "degraded"
	}
	s.saveSelfcheck(r)
	return r
}

// staticCheckDSHLinuxInstall 检查 Linux 纯 Node 宿主（dsh-linux/）是否已提取齐全。
func staticCheckDSHLinuxInstall(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "未配置 DSH 安装目录（PdsTz_DSH_HOME / dsh.dsh_home）"}
	}
	must := []string{
		filepath.Join(home, "scripts", "dsh-linux", "dsh-host.mjs"),
		filepath.Join(home, "dsh-linux", "desktop-runtime.json"),
		filepath.Join(home, "dsh-linux", "node_modules", "@deepseek-ai", "dsh-desktop-host", "lib", "index.js"),
		filepath.Join(home, "dsh-home", "profiles", "desktop"),
	}
	var missing []string
	for _, p := range must {
		if !fileExists(p) {
			rel, err := filepath.Rel(home, p)
			if err != nil {
				rel = p
			}
			missing = append(missing, rel)
		}
	}
	if len(missing) > 0 {
		return SelfcheckItem{OK: false, Detail: "DSH Linux 宿主文件缺失: " + strings.Join(missing, ", ")}
	}
	return SelfcheckItem{OK: true, Detail: "DSH Linux Node 宿主 OK: " + home}
}

// staticCheckLinuxAsarPatches 检查 Linux 提取产物里的运行时补丁标记与 profile 补丁
// （等价于 Windows 的 app.asar 补丁检查）。
func staticCheckLinuxAsarPatches(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	files := []struct {
		rel    string
		marker string
	}{
		{
			filepath.Join("dsh-linux", "node_modules", "@deepseek-ai", "dsh-host-authentication-desktop", "lib", "index.js"),
			"PDSTZ_NOAUTH_V1",
		},
		{
			filepath.Join("dsh-linux", "node_modules", "@deepseek-ai", "dsh-subprocess-local", "lib", "index.js"),
			"PDS_RUNNER_STDERR_V1",
		},
	}
	var missing []string
	for _, f := range files {
		b, err := os.ReadFile(filepath.Join(home, f.rel))
		if err != nil {
			missing = append(missing, f.rel+"(读取失败)")
			continue
		}
		if !strings.Contains(string(b), f.marker) {
			missing = append(missing, f.rel+"("+f.marker+")")
		}
	}
	patchPath := filepath.Join(home, "dsh-home", "profiles", "desktop", "cordis.patch.yml")
	if b, err := os.ReadFile(patchPath); err != nil {
		missing = append(missing, "cordis.patch.yml(读取失败)")
	} else {
		txt := string(b)
		if !strings.Contains(txt, "process.platform === 'win32'") || !strings.Contains(txt, "DSH_DESKTOP_NODE_EXECUTABLE") {
			missing = append(missing, "cordis.patch.yml(Linux profile 补丁未打)")
		}
	}
	if len(missing) > 0 {
		return SelfcheckItem{OK: false, Detail: "Linux 运行时补丁缺失: " + strings.Join(missing, "; ")}
	}
	return SelfcheckItem{OK: true, Detail: "Linux 运行时补丁与 profile 补丁齐全"}
}

// staticCheckLinuxProfileDeps 检查 profile 的关键运行时依赖是否存在（os.Stat 会跟随
// 符号链接，Windows 盘符迁移导致的断链会在此暴露）。
func staticCheckLinuxProfileDeps(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	base := filepath.Join(home, "dsh-home", "profiles", "desktop", "node_modules")
	// 注意：@deepseek-ai/dsh-agent-presets 仅 0.1.x 存在，DSH 0.3.0 已移除该包与
	// 旧 preset-transfer 插件（见 cordis.patch.yml），这里只校验仍被宿主实际依赖的 pnpm。
	deps := []string{
		filepath.Join("pnpm", "package.json"),
	}
	var missing []string
	for _, d := range deps {
		if !fileExists(filepath.Join(base, d)) {
			missing = append(missing, filepath.ToSlash(d))
		}
	}
	if len(missing) > 0 {
		return SelfcheckItem{OK: false, Detail: "profile 依赖缺失/断链: " + strings.Join(missing, ", ")}
	}
	return SelfcheckItem{OK: true, Detail: "profile 关键依赖齐全"}
}

// selfcheckViaGatewayLinux 通过 DSH Linux 网关做可达性探测（session/list）。
// Linux 当前无可用会话，无法像 Windows 那样做 terminal/create 子进程探针，
// 因此只验证网关 RPC 是否正常响应，并在 Detail 中如实说明。
func selfcheckViaGatewayLinux(baseURL string) SelfcheckItem {
	t0 := time.Now()
	fail := func(msg string) SelfcheckItem {
		return SelfcheckItem{OK: false, Detail: msg, Duration: time.Since(t0).Round(time.Millisecond).String()}
	}
	// 重试：DSH 刚就绪时首次 RPC 可能超时，短间隔重试若干次再判定失败。
	var (
		code int
		body string
		err  error
	)
	for attempt := 1; attempt <= selfcheckProbeAttempts; attempt++ {
		code, body, err = dshRPC(baseURL, "session/list", map[string]any{"_request": map[string]any{}})
		if err == nil && code == 200 {
			break
		}
		if attempt < selfcheckProbeAttempts {
			time.Sleep(selfcheckProbeRetryDelay)
		}
	}
	if err != nil {
		return fail("session/list RPC 失败(已重试 " + strconv.Itoa(selfcheckProbeAttempts) + " 次): " + err.Error())
	}
	if code != 200 {
		return fail(fmt.Sprintf("session/list http %d: %s", code, truncate(body, 200)))
	}
	var list struct {
		Result struct {
			OK    bool `json:"ok"`
			Value struct {
				Items []json.RawMessage `json:"items"`
			} `json:"value"`
		} `json:"result"`
	}
	if err := json.Unmarshal([]byte(body), &list); err != nil {
		return fail("session/list 响应解析失败: " + err.Error())
	}
	if !list.Result.OK {
		return fail("session/list 返回 ok=false: " + truncate(body, 200))
	}
	dur := time.Since(t0).Round(time.Millisecond).String()
	return SelfcheckItem{
		OK:       true,
		Detail:   fmt.Sprintf("DSH Linux 网关 RPC 可达（session/list 返回 %d 个会话；Linux 未做 terminal/create 子进程探针）", len(list.Result.Value.Items)),
		Duration: dur,
	}
}

// c2SelfcheckWait 是 C2 后端自检等待面板端口就绪的上限。vshell 由后端异步拉起，
// 实测端口就绪比自检晚（可达 ~10s 以上）；自检只在启动时跑一次，不等会把「启动中」
// 误判为 degraded 并一直挂到下次重启。
const c2SelfcheckWait = 30 * time.Second

// staticCheckC2Backend 检查 C2 后端（Linux=vshell / Windows=DesShell）是否可用。
// Configured 且进程已拉起、端口尚未监听（Error 为空）时短轮询等它就绪再判定。
func staticCheckC2Backend(b c2Backend) SelfcheckItem {
	if b == nil {
		return SelfcheckItem{OK: false, Detail: "C2 后端未初始化"}
	}
	st := b.Status()
	name := b.Name()
	if !st.Configured {
		return SelfcheckItem{OK: false, Detail: fmt.Sprintf("C2 后端 %s 未配置（找不到可执行/面板地址）", name)}
	}
	if !st.Running && st.Error == "" {
		deadline := time.Now().Add(c2SelfcheckWait)
		for !st.Running && st.Error == "" && time.Now().Before(deadline) {
			time.Sleep(500 * time.Millisecond)
			st = b.Status()
		}
	}
	if !st.Running {
		d := fmt.Sprintf("C2 后端 %s 已配置但未运行（%s）", name, st.URL)
		if st.Error != "" {
			d += "；" + st.Error
		}
		return SelfcheckItem{OK: false, Detail: d}
	}
	return SelfcheckItem{OK: true, Detail: fmt.Sprintf("C2 后端 %s 运行中: %s", name, st.URL)}
}

// saveSelfcheck 把结果写入 dataDir/selfcheck.json（失败只记日志）并更新内存状态，
// 供 /api/dsh/selfcheck 立即读到最新结果。
func (s *Server) saveSelfcheck(r *SelfcheckResult) {
	if s.selfcheck != nil && r != nil {
		s.selfcheck.set(r)
	}
	if s.dataDir == "" || r == nil {
		return
	}
	b, err := json.MarshalIndent(r, "", "  ")
	if err != nil {
		return
	}
	_ = os.WriteFile(filepath.Join(s.dataDir, selfcheckFile), b, 0o644)
}

// dshAuthCookie 读取桌面主进程持久化的 host 认证 cookie（dsh-auth.json）。
// 0.3.0 的 loopback noauth 只放行「无 Origin / 本机 Origin」请求；我们带 Origin 头
// 调网关 RPC，因此要带 cookie。文件不存在时返回空串。
func dshAuthCookie() string {
	home := config.DSHHome()
	if home == "" {
		return ""
	}
	b, err := os.ReadFile(filepath.Join(home, "dsh-home", "dsh-auth.json"))
	if err != nil {
		return ""
	}
	var m struct {
		Cookie string `json:"cookie"`
	}
	if json.Unmarshal(b, &m) != nil {
		return ""
	}
	return strings.TrimSpace(m.Cookie)
}

// dshAuthCookieFresh 判断 dsh-auth.json 是否由「本次」DSH 实例写入：
// 文件存在、内容非空、且 mtime 不早于 notBefore（容差 5s，避免时钟误差）。
func dshAuthCookieFresh(notBefore time.Time) bool {
	if dshAuthCookie() == "" {
		return false
	}
	home := config.DSHHome()
	if home == "" {
		return false
	}
	fi, err := os.Stat(filepath.Join(home, "dsh-home", "dsh-auth.json"))
	if err != nil {
		return false
	}
	return !fi.ModTime().Before(notBefore.Add(-5 * time.Second))
}

// dshRPC 调一次 DSH 网关 RPC（POST /api/<method>），返回 http 状态与 body（截断）。
func dshRPC(baseURL, method string, args map[string]any) (int, string, error) {
	if i := strings.Index(baseURL, "?"); i >= 0 {
		baseURL = baseURL[:i]
	}
	body, _ := json.Marshal(map[string]any{
		"type":    "client-request",
		"rpcId":   fmt.Sprintf("selfcheck-%d", time.Now().UnixNano()),
		"method":  method,
		"payload": map[string]any{"args": args},
	})
	ctx, cancel := context.WithTimeout(context.Background(), selfcheckRPCTimeout)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, strings.TrimRight(baseURL, "/")+"/api/"+method, bytes.NewBuffer(body))
	if err != nil {
		return 0, "", err
	}
	req.Header.Set("Content-Type", "application/json")
	if c := dshAuthCookie(); c != "" {
		req.Header.Set("Cookie", c)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return 0, "", err
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 4<<20)) // 4MB：session/list 等响应可能 >16KB
	return resp.StatusCode, string(raw), nil
}

// selfcheckViaGateway 通过 DSH 网关做一次真实子进程验证：
//  1. session/list 取一个可用会话（terminal/create 的 agentId 即 sessionId）；
//  2. terminal/create 创建一个用户 shell —— 底层走 dsh-subprocess-local 的 spawn；
//  3. terminal/close 关闭（幂等）。
//
// 返回 runner 检查项与探测用 sessionId。
func selfcheckViaGateway(baseURL string) (SelfcheckItem, string) {
	t0 := time.Now()
	fail := func(msg string) (SelfcheckItem, string) {
		return SelfcheckItem{OK: false, Detail: msg, Duration: time.Since(t0).Round(time.Millisecond).String()}, ""
	}
	code, body, err := dshRPC(baseURL, "session/list", map[string]any{"_request": map[string]any{}})
	if err != nil {
		return fail("session/list RPC 失败: " + err.Error())
	}
	if code != 200 {
		return fail(fmt.Sprintf("session/list http %d: %s", code, truncate(body, 200)))
	}
	var list struct {
		Result struct {
			Value struct {
				Items []struct {
					SessionID      string `json:"sessionId"`
					AgentAvailable bool   `json:"agentAvailable"`
				} `json:"items"`
			} `json:"value"`
		} `json:"result"`
	}
	if err := json.Unmarshal([]byte(body), &list); err != nil {
		return fail("session/list 响应解析失败: " + err.Error())
	}
	sid := ""
	for _, it := range list.Result.Value.Items {
		if it.AgentAvailable && it.SessionID != "" {
			sid = it.SessionID
			break
		}
	}
	if sid == "" {
		return fail("session/list 为空，找不到可用会话（自检需要已有会话做 terminal/create）")
	}

	termID := fmt.Sprintf("selfcheck-%d", time.Now().Unix())
	code, body, err = dshRPC(baseURL, "terminal/create", map[string]any{
		"agentId": sid,
		"request": map[string]any{"id": termID, "cols": 80, "rows": 24},
	})
	if err != nil {
		return fail("terminal/create RPC 失败: " + err.Error())
	}
	createOK := code == 200 && strings.Contains(body, `"ok":true`) && strings.Contains(body, `"state":"running"`) && !strings.Contains(body, `"ok":false`)
	// 无论成败都尝试关闭，避免残留终端
	_, _, _ = dshRPC(baseURL, "terminal/close", map[string]any{"agentId": sid, "id": termID})
	dur := time.Since(t0).Round(time.Millisecond).String()
	if !createOK {
		return SelfcheckItem{OK: false, Detail: fmt.Sprintf("terminal/create 失败 http %d: %s", code, truncate(body, 300)), Duration: dur}, sid
	}
	return SelfcheckItem{OK: true, Detail: "terminal/create 成功（子进程通道可用）", Duration: dur}, sid
}

func truncate(s string, n int) string {
	s = strings.TrimSpace(s)
	if len(s) <= n {
		return s
	}
	return s[:n] + "…"
}

func staticCheckDSHInstall(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "未配置 DSH 安装目录（PdsTz_DSH_HOME / dsh.dsh_home）"}
	}
	if !fileExists(filepath.Join(home, "PdsTzTeam.exe")) && !fileExists(filepath.Join(home, "DesRedTeam.exe")) {
		return SelfcheckItem{OK: false, Detail: "找不到 Electron 主程序（PdsTzTeam.exe）: " + home}
	}
	if !fileExists(filepath.Join(home, "resources", "app.asar")) {
		return SelfcheckItem{OK: false, Detail: "找不到 resources/app.asar: " + home}
	}
	return SelfcheckItem{OK: true, Detail: "DSH 安装目录 OK: " + home}
}

// staticCheckAsarPatches 读取 app.asar 的头，按补丁标记检查关键文件。
func staticCheckAsarPatches(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	asar := filepath.Join(home, "resources", "app.asar")
	b, err := os.ReadFile(asar)
	if err != nil {
		return SelfcheckItem{OK: false, Detail: "读取 app.asar 失败: " + err.Error()}
	}
	if len(b) < 16 {
		return SelfcheckItem{OK: false, Detail: "app.asar 过小"}
	}
	headerPickle := int(b[4]) | int(b[5])<<8 | int(b[6])<<16 | int(b[7])<<24
	jsonLen := int(b[12]) | int(b[13])<<8 | int(b[14])<<16 | int(b[15])<<24
	if len(b) < 16+jsonLen {
		return SelfcheckItem{OK: false, Detail: "app.asar 头部损坏"}
	}
	var header struct {
		Files map[string]json.RawMessage `json:"files"`
	}
	if err := json.Unmarshal(b[16:16+jsonLen], &header); err != nil {
		return SelfcheckItem{OK: false, Detail: "解析 app.asar 头部失败: " + err.Error()}
	}
	base := 8 + headerPickle
	checks := map[string]string{
		"lib/main.js": "PDS_WS_ORIGIN_V1",
		"dsh/node_modules/@deepseek-ai/dsh-host-authentication-desktop/lib/index.js": "PDSTZ_NOAUTH_V1",
		"dsh/node_modules/@deepseek-ai/dsh-subprocess-local/lib/index.js":            "PDS_RUNNER_STDERR_V1",
	}
	var missing []string
	for rel, marker := range checks {
		txt := readAsarText(b, header.Files, base, rel)
		if txt == "" || !strings.Contains(txt, marker) {
			missing = append(missing, rel+"("+marker+")")
		}
	}
	if len(missing) > 0 {
		return SelfcheckItem{OK: false, Detail: "asar 缺少补丁标记: " + strings.Join(missing, "; ")}
	}
	return SelfcheckItem{OK: true, Detail: "asar 补丁标记齐全"}
}

// readAsarText 从已读入内存的 asar 中读取一个文件文本（找不到返回空串）。
func readAsarText(b []byte, files map[string]json.RawMessage, base int, rel string) string {
	var cur any = files
	for _, seg := range strings.Split(rel, "/") {
		m, ok := cur.(map[string]json.RawMessage)
		if !ok {
			return ""
		}
		raw, ok := m[seg]
		if !ok {
			return ""
		}
		var node map[string]json.RawMessage
		if err := json.Unmarshal(raw, &node); err != nil {
			return ""
		}
		if nf, ok := node["files"]; ok {
			var mm map[string]json.RawMessage
			if err := json.Unmarshal(nf, &mm); err != nil {
				return ""
			}
			cur = mm
			continue
		}
		var leaf struct {
			Offset *string `json:"offset"`
			Size   *int    `json:"size"`
		}
		if err := json.Unmarshal(raw, &leaf); err != nil || leaf.Offset == nil || leaf.Size == nil {
			return ""
		}
		var off int
		if _, err := fmt.Sscanf(*leaf.Offset, "%d", &off); err != nil {
			return ""
		}
		if base+off+*leaf.Size > len(b) {
			return ""
		}
		return string(b[base+off : base+off+*leaf.Size])
	}
	return ""
}

// staticCheckDsbot030 检查 ds-bot 插件是否已打 0.3.0 ctx.tools 适配补丁。
func staticCheckDsbot030(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	p := filepath.Join(home, "dsh-home", "profiles", "desktop", "node_modules", "ds-bot", "src", "host", "tools.js")
	b, err := os.ReadFile(p)
	if err != nil {
		// ds-bot 可能不在（精简发行包），不判失败
		return SelfcheckItem{OK: true, Detail: "ds-bot 插件不在（跳过）"}
	}
	if !strings.Contains(string(b), "DSBOT_DSH030_TOOLS_FIX") {
		return SelfcheckItem{OK: false, Detail: "ds-bot tools.js 未适配 DSH 0.3.0（缺 DSBOT_DSH030_TOOLS_FIX 补丁）"}
	}
	return SelfcheckItem{OK: true, Detail: "ds-bot 已适配 DSH 0.3.0 ctx.tools"}
}

// staticCheckSeed 检查出厂 seed 是否存在（问题 1）。
func staticCheckSeed(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	seed := filepath.Join(home, "dsh-home-seed", "bot", "state.json")
	if !fileExists(seed) {
		return SelfcheckItem{OK: false, Detail: "缺少出厂 seed: " + seed}
	}
	return SelfcheckItem{OK: true, Detail: "出厂 seed 存在"}
}

// staticCheckBotModelEffort 检查出厂 seed 与运行态里每个 Bot 都显式配置了
// model / effort（2026-12-19 修复：信息收集、C2 缺 model+effort，pentestdb 缺 effort）。
// 缺 model 会让 ds-bot 的 desiredModel() 返回 undefined → 会话停在模型选择卡、
// Bot 不自动应答；缺 effort 让思考强度栏空白。seed 与运行态都查，避免「绿着复发」。
// 任一份缺失即判 degraded；文件不存在时跳过（seed 缺失已由 staticCheckSeed 负责）。
func staticCheckBotModelEffort(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	paths := []struct {
		label string
		file  string
	}{
		{"seed", filepath.Join(home, "dsh-home-seed", "bot", "state.json")},
		{"run", filepath.Join(home, "dsh-home", "bot", "state.json")},
	}
	checked := 0
	bad := []string{}
	for _, p := range paths {
		if !fileExists(p.file) {
			continue
		}
		checked++
		b, err := os.ReadFile(p.file)
		if err != nil {
			bad = append(bad, p.label+": 读取失败 "+err.Error())
			continue
		}
		var doc struct {
			Bots map[string]struct {
				Name   string `json:"name"`
				Model  string `json:"model"`
				Effort string `json:"effort"`
			} `json:"bots"`
		}
		if err := json.Unmarshal(b, &doc); err != nil {
			bad = append(bad, p.label+": JSON 解析失败 "+err.Error())
			continue
		}
		if len(doc.Bots) == 0 {
			bad = append(bad, p.label+": bots 为空")
			continue
		}
		for _, bot := range doc.Bots {
			name := bot.Name
			if name == "" {
				name = "未命名"
			}
			if bot.Model == "" {
				bad = append(bad, p.label+"/"+name+": 缺 model")
			}
			if bot.Effort == "" {
				bad = append(bad, p.label+"/"+name+": 缺 effort")
			}
		}
	}
	if checked == 0 {
		return SelfcheckItem{OK: true, Detail: "seed/运行态 state.json 不在（跳过）"}
	}
	if len(bad) > 0 {
		return SelfcheckItem{OK: false, Detail: "Bot 模型/强度缺失: " + strings.Join(bad, "; ")}
	}
	return SelfcheckItem{OK: true, Detail: "seed 与运行态全部 Bot 均有 model/effort"}
}

// staticCheckSeedDrift 检查 seed 与运行态是否漂移（问题 15）。
// 轻量判据：对比两者的 mainBotIds / bot 数量 / 是否含死引用（/root/、:8099、10.10.1.114）。
func staticCheckSeedDrift(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	seedPath := filepath.Join(home, "dsh-home-seed", "bot", "state.json")
	runPath := filepath.Join(home, "dsh-home", "bot", "state.json")
	if !fileExists(seedPath) {
		return SelfcheckItem{OK: false, Detail: "缺少出厂 seed，无法对比漂移"}
	}
	seedB, err := os.ReadFile(seedPath)
	if err != nil {
		return SelfcheckItem{OK: false, Detail: "读取 seed 失败: " + err.Error()}
	}
	drift := []string{}
	seedDead := countDeadRefs(string(seedB))
	if seedDead > 0 {
		drift = append(drift, fmt.Sprintf("seed 含死引用 %d 处", seedDead))
	}
	if fileExists(runPath) {
		runB, err := os.ReadFile(runPath)
		if err == nil {
			runDead := countDeadRefs(string(runB))
			if runDead > 0 {
				drift = append(drift, fmt.Sprintf("运行态含死引用 %d 处", runDead))
			}
			if seedLen, runLen := botCount(seedB), botCount(runB); seedLen > 0 && runLen > 0 && seedLen != runLen {
				drift = append(drift, fmt.Sprintf("bot 数不一致 seed=%d run=%d", seedLen, runLen))
			}
		}
	}
	if len(drift) > 0 {
		return SelfcheckItem{OK: false, Detail: strings.Join(drift, "; ")}
	}
	return SelfcheckItem{OK: true, Detail: "seed 与运行态无死引用/无漂移"}
}

// countDeadRefs 统计 state.json 文本中参考环境死引用（/root/、:8099、10.10.1.114）的次数。
func countDeadRefs(s string) int {
	n := 0
	n += strings.Count(s, "/root/")
	n += strings.Count(s, "8099")
	n += strings.Count(s, "10.10.1.114")
	return n
}

// botCount 从 state.json 文本里粗略数 bots 数量（"bots":{...} 的 key 数）。
// 用宽松 JSON 解析（仅取对象键数）以免受文档结构变化影响。
func botCount(b []byte) int {
	var doc struct {
		Bots map[string]json.RawMessage `json:"bots"`
	}
	if json.Unmarshal(b, &doc) != nil {
		return 0
	}
	return len(doc.Bots)
}

// staticCheckVendorTgz 检查 profile/package.json 引用的 vendor tgz 是否齐全（问题 2）。
func staticCheckVendorTgz(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	pkgPath := filepath.Join(home, "dsh-home", "profiles", "desktop", "package.json")
	b, err := os.ReadFile(pkgPath)
	if err != nil {
		return SelfcheckItem{OK: true, Detail: "profile/package.json 不在（跳过）"}
	}
	var pkg struct {
		Dependencies map[string]string `json:"dependencies"`
	}
	if json.Unmarshal(b, &pkg) != nil {
		return SelfcheckItem{OK: false, Detail: "profile/package.json 解析失败"}
	}
	var missing []string
	for name, ver := range pkg.Dependencies {
		if !strings.HasPrefix(ver, "file:") || !strings.Contains(ver, "/vendor/") {
			continue
		}
		// file:../../vendor/xxx.tgz → 相对 profile 目录解析
		rel := strings.TrimPrefix(ver, "file:")
		p := filepath.Clean(filepath.Join(filepath.Dir(pkgPath), rel))
		if !fileExists(p) {
			missing = append(missing, name+"("+rel+")")
		}
	}
	if len(missing) > 0 {
		return SelfcheckItem{OK: false, Detail: "vendor tgz 缺失: " + strings.Join(missing, ", ")}
	}
	return SelfcheckItem{OK: true, Detail: "vendor tgz 齐全"}
}

// staticCheckPentest030 检查 dsh-pentest 是否已做 0.3.0 兼容（engines.dsh + preset-root 补丁）。
func staticCheckPentest030(home string) SelfcheckItem {
	if home == "" {
		return SelfcheckItem{OK: false, Detail: "DSH 安装目录未知"}
	}
	dir := filepath.Join(home, "dsh-home", "profiles", "desktop", "node_modules", "@desredteam", "dsh-pentest")
	pkgPath := filepath.Join(dir, "package.json")
	b, err := os.ReadFile(pkgPath)
	if err != nil {
		return SelfcheckItem{OK: true, Detail: "dsh-pentest 不在（跳过）"}
	}
	var pkg struct {
		Engines map[string]string `json:"engines"`
	}
	if json.Unmarshal(b, &pkg) != nil {
		return SelfcheckItem{OK: false, Detail: "dsh-pentest package.json 解析失败"}
	}
	if pkg.Engines == nil || pkg.Engines["dsh"] == "" {
		return SelfcheckItem{OK: false, Detail: "dsh-pentest 缺 engines.dsh（0.3.0 兼容补丁未打）"}
	}
	return SelfcheckItem{OK: true, Detail: "dsh-pentest 已适配 DSH 0.3.0（engines.dsh=" + pkg.Engines["dsh"] + "）"}
}

// getSelfcheck GET /api/dsh/selfcheck —— 返回最近一次启动自检结果。
// 注意：不阻塞等待后台自检完成（避免请求方长时间挂起）；未完成时返回 pending。
func (s *Server) getSelfcheck(w http.ResponseWriter, r *http.Request) {
	if s.selfcheck == nil {
		writeJSON(w, 200, map[string]any{"overall": "pending", "detail": "自检未启动"})
		return
	}
	if res := s.selfcheck.get(); res != nil {
		writeJSON(w, 200, res)
		return
	}
	writeJSON(w, 200, map[string]any{"overall": "pending", "detail": "自检仍在进行"})
}
