// Command pdstz runs the PdsTz backend: the dual SQLite graph stores,
// the event-driven exploration engine, and the JSON HTTP API consumed by the
// shadcn/ui frontend.
package main

import (
	"context"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"

	"github.com/langkebo/PdsTz1/agent"
	"github.com/langkebo/PdsTz1/config"
	"github.com/langkebo/PdsTz1/internal/dockerproxy"
	"github.com/langkebo/PdsTz1/internal/toolguard"
	"github.com/langkebo/PdsTz1/selfupdate"
	"github.com/langkebo/PdsTz1/server"
)

// version is the build version, injected at release time via
// -ldflags "-X main.version=<tag>". Defaults to "dev" for local builds.
var version = "dev"

const banner = `
    _    ____ _____ _______  __
   / \  |  _ \_   _| ____\ \/ /
  / _ \ | |_) || | |  _|  \  /
 / ___ \|  _ < | | | |___ /  \
/_/   \_\_| \_\|_| |_____/_/\_\
`

// printBanner writes the startup banner + version/runtime info to stdout.
func printBanner(addr string) {
	fmt.Print(banner)
	fmt.Println("  AI 自主渗透测试系统")
	fmt.Printf("  版本 %s  ·  %s/%s  ·  %s  ·  监听 %s\n\n",
		version, runtime.GOOS, runtime.GOARCH, runtime.Version(), addr)
}

// main only maps run's result onto the process exit code. The exit code is part
// of the update protocol — the supervising start script reads it to decide
// whether to relaunch us (see selfupdate.ExitRestart) — so the body has to live
// in a function that can *return* rather than os.Exit past its own defers.
func main() {
	if code, handled := toolguard.BackgroundHelper(os.Args[1:]); handled {
		os.Exit(code)
	}
	if code, handled := dockerproxy.HandleCLI(os.Args[1:]); handled {
		os.Exit(code)
	}
	os.Exit(run())
}

func run() int {
	var (
		// 2026-12-20：默认端口改用 18810 段（18810 后端 / 18811 流量代理 / 18812 代理池 /
		// 18813 DSH），避开定制武器库里的 ARTEX(8787)、破军(8788) 等其它项目端口。
		addr    = flag.String("addr", ":18810", "HTTP listen address")
		dataDir = flag.String("data", filepath.Join(config.BaseDir(), "data"), "data directory for SQLite stores (default: data/ next to the executable)")
		proxy   = flag.String("proxy", "127.0.0.1:18811", "traffic recording proxy address (empty to disable)")
	)
	flag.Parse()

	// PdsTz_PORT：把监听端口暴露给进程环境，供 MCP 种子（pentrack 双写目标地址）
	// 等组件引用（db.selfPort()）。端口取自 -addr，默认 8787。
	// 仅在未显式设置时写入，尊重用户/运维的外部覆盖。
	if os.Getenv("PdsTz_PORT") == "" {
		if p := portFromAddr(*addr); p != "" {
			_ = os.Setenv("PdsTz_PORT", p)
		}
	}

	// hand the build version to the server package so GET /api/health can report it
	// to the frontend top bar.
	server.BuildVersion = version

	printBanner(*addr)

	// capture backend logs into the in-memory sink (still to stderr) so the /logs
	// page can show a live log stream. Do this first, to catch startup logs too.
	server.StartLogCapture()

	// Self-update bootstrap: swap in a staged binary, or count a post-swap boot
	// attempt and roll back if the new build keeps dying. Must run before we open
	// the stores or bind a port — this may end with "exit and let the start script
	// relaunch me", and there is no point paying for either first.
	action, upState := selfupdate.Bootstrap()
	server.SetBootUpdateState(upState)
	if action == selfupdate.Restart {
		return selfupdate.ExitRestart
	}

	// surface which config file the binary reads (absolute, so `go run`'s relative
	// "config.json" — resolved against the CWD — is unambiguous).
	cfgPath := config.Path()
	if abs, e := filepath.Abs(cfgPath); e == nil {
		cfgPath = abs
	}
	if _, e := os.Stat(cfgPath); e == nil {
		log.Printf("[config] 配置文件: %s", cfgPath)
	} else {
		log.Printf("[config] 配置文件: %s (不存在 — 将仅尝试环境变量 PdsTz_PG_DSN)", cfgPath)
	}

	// 页面「恢复备份」暂存的数据必须在任何组件打开数据目录与数据库之前装好。
	skillDir := config.SkillDir()
	if abs, err := filepath.Abs(skillDir); err == nil {
		skillDir = abs
	}
	restoreResult, err := server.ApplyPendingRestore(*dataDir, skillDir)
	if err != nil {
		log.Printf("[backup] 恢复文件替换未完成，终止本次启动等待重试：%v", err)
		return 1
	}
	server.SetBootRestoreResult(restoreResult)

	sigCtx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	ctx, shutdown := shutdownContext(sigCtx)
	defer shutdown(agent.AbortShutdown)

	mgr, err := server.NewManager(*dataDir, *proxy)
	if err != nil {
		log.Fatalf("open stores: %v", err)
	}
	defer mgr.Close()

	// Surviving this long means a freshly swapped-in build actually works, so drop
	// the upgrade marker and stop counting attempts. Until it fires, every boot
	// increments the count and a build that keeps dying gets rolled back.
	settle := time.AfterFunc(selfupdate.SettleDelay, selfupdate.Settle)
	defer settle.Stop()

	log.Printf("[config] skill 目录: %s", skillDir)
	log.Printf("[config] 工具资源限制: %s", toolguard.FromEnv().Summary())
	srv := server.New(ctx, mgr, skillDir, *dataDir, config.BaseDir())
	defer srv.Close()
	httpSrv := &http.Server{
		Addr:              *addr,
		Handler:           srv.Handler(),
		ReadHeaderTimeout: 10 * time.Second,
	}

	go func() {
		log.Printf("PdsTz %s backend listening on %s (data=%s, workers=%d)", version, *addr, *dataDir, mgr.Workers())
		if err := httpSrv.ListenAndServe(); err != nil && err != http.ErrServerClosed {
			log.Fatalf("serve: %v", err)
		}
	}()

	// DSH 双写兼容监听（:8080）：DSH 内核 asar 里把 MCP 的 DSH_DRT_URL 写死成
	// http://127.0.0.1:8080（见 lib/main.js 的 hostEnvironment），DSH 会话里拉起的
	// pentrack / platform-vuln 双写都会打 8080。为了不改 asar（会破坏其完整性校验），
	// 这里在 8080 空闲时额外监听一个同 handler 的兼容端口；被占用则跳过并记日志。
	// 可用 PdsTz_COMPAT_8080=0 关闭。
	compatSrv := startDSHCompatListener(srv.Handler())

	// Two ways out: a signal (normal stop → exit 0, the start script stops looping)
	// or a staged update / rollback (→ exit 75, the script relaunches us and the
	// bootstrap above installs the new build).
	code := 0
	select {
	case <-ctx.Done():
	case <-server.RestartRequested():
		code = selfupdate.ExitRestart
		shutdown(agent.AbortShutdown)
	}

	log.Println("shutting down...")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	_ = httpSrv.Shutdown(shutdownCtx)
	if compatSrv != nil {
		_ = compatSrv.Shutdown(shutdownCtx)
	}
	return code
}

// startDSHCompatListener 在 127.0.0.1:8080 启动一个与主服务同 handler 的兼容监听，
// 供 DSH 内核写死 DSH_DRT_URL=:8080 的 MCP 双写回连。端口被占用或显式关闭时返回 nil。
func startDSHCompatListener(h http.Handler) *http.Server {
	if v := strings.TrimSpace(os.Getenv("PdsTz_COMPAT_8080")); v == "0" || strings.EqualFold(v, "false") {
		return nil
	}
	ln, err := net.Listen("tcp", "127.0.0.1:8080")
	if err != nil {
		log.Printf("[compat] 127.0.0.1:8080 已被占用，跳过 DSH 双写兼容监听（%v）", err)
		return nil
	}
	srv := &http.Server{Handler: h, ReadHeaderTimeout: 10 * time.Second}
	go func() {
		log.Printf("[compat] DSH 双写兼容监听已启动: http://127.0.0.1:8080（同主服务 handler）")
		if err := srv.Serve(ln); err != nil && err != http.ErrServerClosed {
			log.Printf("[compat] 兼容监听退出: %v", err)
		}
	}()
	return srv
}

// shutdownContext deliberately does not derive from signalCtx. If it did, the
// parent's plain context.Canceled could win the race before AbortShutdown was
// attached to the child, losing the diagnostic cause in every running Agent.
func shutdownContext(signalCtx context.Context) (context.Context, context.CancelCauseFunc) {
	ctx, shutdown := context.WithCancelCause(context.Background())
	go func() {
		select {
		case <-signalCtx.Done():
			shutdown(agent.AbortShutdown)
		case <-ctx.Done():
		}
	}()
	return ctx, shutdown
}

// portFromAddr 从 -addr 值（如 ":8787"、"127.0.0.1:8787"）提取端口号；
// 解析失败返回空串（调用方跳过，不写 PdsTz_PORT）。
func portFromAddr(addr string) string {
	i := strings.LastIndex(addr, ":")
	if i < 0 || i+1 >= len(addr) {
		return ""
	}
	p := addr[i+1:]
	for _, c := range p {
		if c < '0' || c > '9' {
			return ""
		}
	}
	return p
}
