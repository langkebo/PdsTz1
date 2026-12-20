package server

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// TestEnvWithoutElectronRunAsNode 验证剥离 ELECTRON_RUN_AS_NODE（大小写不敏感）。
func TestEnvWithoutElectronRunAsNode(t *testing.T) {
	t.Setenv("ELECTRON_RUN_AS_NODE", "1")
	env := envWithoutElectronRunAsNode()
	for _, kv := range env {
		if strings.HasPrefix(strings.ToUpper(kv), "ELECTRON_RUN_AS_NODE=") {
			t.Fatalf("ELECTRON_RUN_AS_NODE should be stripped, got %q", kv)
		}
	}
}

// TestStaticCheckSeedAndDrift 验证 seed 存在与死引用漂移判定。
func TestStaticCheckSeedAndDrift(t *testing.T) {
	root := t.TempDir()
	// 构造 seed 与运行态
	seedDir := filepath.Join(root, "dsh-home-seed", "bot")
	if err := os.MkdirAll(seedDir, 0o755); err != nil {
		t.Fatal(err)
	}
	state := `{"bots":{"a":{},"b":{}},"mainBotIds":["a"]}`
	if err := os.WriteFile(filepath.Join(seedDir, "state.json"), []byte(state), 0o644); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckSeed(root); !it.OK {
		t.Fatalf("seed should exist: %+v", it)
	}
	// 无运行态：无死引用、无 bot 数不一致 → OK
	if it := staticCheckSeedDrift(root); !it.OK {
		t.Fatalf("expected no drift: %+v", it)
	}
	// 塞入死引用 → 应判漂移
	if err := os.WriteFile(filepath.Join(seedDir, "state.json"), []byte(`{"bots":{},"x":"http://127.0.0.1:8099/memory"}`), 0o644); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckSeedDrift(root); it.OK {
		t.Fatalf("expected drift detected: %+v", it)
	}
}

// TestStaticCheckVendorTgz 验证 vendor tgz 齐全检查。
func TestStaticCheckVendorTgz(t *testing.T) {
	root := t.TempDir()
	profDir := filepath.Join(root, "dsh-home", "profiles", "desktop")
	if err := os.MkdirAll(profDir, 0o755); err != nil {
		t.Fatal(err)
	}
	pkg := `{"dependencies":{"@desredteam/dsh-pentest":"file:../../vendor/desredteam-dsh-pentest-0.1.0-rc.24-desredteam.tgz"}}`
	if err := os.WriteFile(filepath.Join(profDir, "package.json"), []byte(pkg), 0o644); err != nil {
		t.Fatal(err)
	}
	// 先缺 tgz → 应失败
	if it := staticCheckVendorTgz(root); it.OK {
		t.Fatalf("expected missing vendor to fail: %+v", it)
	}
	// 补齐 tgz → 应通过
	vendorDir := filepath.Join(root, "dsh-home", "vendor")
	if err := os.MkdirAll(vendorDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(vendorDir, "desredteam-dsh-pentest-0.1.0-rc.24-desredteam.tgz"), []byte("x"), 0o644); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckVendorTgz(root); !it.OK {
		t.Fatalf("expected vendor ok: %+v", it)
	}
}

// TestStaticCheckPentest030 验证 dsh-pentest engines.dsh 检查。
func TestStaticCheckPentest030(t *testing.T) {
	root := t.TempDir()
	dir := filepath.Join(root, "dsh-home", "profiles", "desktop", "node_modules", "@desredteam", "dsh-pentest")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	// 缺 engines → 失败
	if err := os.WriteFile(filepath.Join(dir, "package.json"), []byte(`{"name":"@desredteam/dsh-pentest"}`), 0o644); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckPentest030(root); it.OK {
		t.Fatalf("expected missing engines to fail: %+v", it)
	}
	// 加 engines.dsh → 通过
	if err := os.WriteFile(filepath.Join(dir, "package.json"), []byte(`{"name":"@desredteam/dsh-pentest","engines":{"dsh":">=0.1.0-rc.1 <0.4.0"}}`), 0o644); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckPentest030(root); !it.OK {
		t.Fatalf("expected engines ok: %+v", it)
	}
}

// withFastSelfcheckRetries 把探针重试间隔/复检延迟临时置 0，避免单测真睡 5s/60s。
// 生产默认值（5s / 60s）不受影响，仅测试期间覆盖并在结束时恢复。
func withFastSelfcheckRetries(t *testing.T) {
	t.Helper()
	oldRetry, oldRecheck := selfcheckProbeRetryDelay, selfcheckRecheckDelay
	selfcheckProbeRetryDelay = 0
	selfcheckRecheckDelay = 0
	t.Cleanup(func() {
		selfcheckProbeRetryDelay = oldRetry
		selfcheckRecheckDelay = oldRecheck
	})
}

// TestSelfcheckViaGatewayLinuxRetryThenSuccess 覆盖：首次 RPC 失败、重试后成功 → runner OK。
func TestSelfcheckViaGatewayLinuxRetryThenSuccess(t *testing.T) {
	withFastSelfcheckRetries(t)
	var calls int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/session/list" {
			t.Errorf("unexpected path: %s", r.URL.Path)
			w.WriteHeader(http.StatusNotFound)
			return
		}
		if atomic.AddInt32(&calls, 1) == 1 {
			// 首个请求模拟「DSH 刚就绪、内部尚未初始化」的网关失败。
			w.WriteHeader(http.StatusServiceUnavailable)
			_, _ = w.Write([]byte(`{"result":{"ok":false,"error":"not ready"}}`))
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"result":{"ok":true,"value":{"items":[{"sessionId":"s1"}]}}}`))
	}))
	defer srv.Close()

	it := selfcheckViaGatewayLinux(srv.URL)
	if !it.OK {
		t.Fatalf("expected runner OK after retry, got %+v", it)
	}
	if got := atomic.LoadInt32(&calls); got != 2 {
		t.Fatalf("expected 2 attempts (1 fail + 1 success), got %d", got)
	}
	if !strings.Contains(it.Detail, "1 个会话") {
		t.Fatalf("expected session count in detail, got %q", it.Detail)
	}
}

// TestSelfcheckViaGatewayLinuxAllAttemptsFail 覆盖：6 次全部失败 → runner 失败且 detail 带重试次数。
func TestSelfcheckViaGatewayLinuxAllAttemptsFail(t *testing.T) {
	withFastSelfcheckRetries(t)
	var calls int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&calls, 1)
		// 模拟 RPC 传输层失败（连接被对端关闭，err != nil）：diff 只在 err 分支带重试次数。
		hj, ok := w.(http.Hijacker)
		if !ok {
			t.Errorf("response writer does not support hijacking")
			return
		}
		conn, _, err := hj.Hijack()
		if err != nil {
			t.Errorf("hijack failed: %v", err)
			return
		}
		_ = conn.Close()
	}))
	defer srv.Close()

	start := time.Now()
	it := selfcheckViaGatewayLinux(srv.URL)
	if it.OK {
		t.Fatalf("expected runner failure, got %+v", it)
	}
	if got := atomic.LoadInt32(&calls); got != int32(selfcheckProbeAttempts) {
		t.Fatalf("expected %d attempts, got %d", selfcheckProbeAttempts, got)
	}
	want := "已重试 " + strconv.Itoa(selfcheckProbeAttempts) + " 次"
	if !strings.Contains(it.Detail, want) {
		t.Fatalf("expected detail to contain %q, got %q", want, it.Detail)
	}
	// 重试间隔被测试置 0：6 次失败必须是快速返回，而不是真的等了 5*5s。
	if elapsed := time.Since(start); elapsed > 5*time.Second {
		t.Fatalf("retry delay not overridden: took %s", elapsed)
	}
}

func TestStaticCheckBotModelEffort(t *testing.T) {
	root := t.TempDir()
	seedDir := filepath.Join(root, "dsh-home-seed", "bot")
	runDir := filepath.Join(root, "dsh-home", "bot")
	if err := os.MkdirAll(seedDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(runDir, 0o755); err != nil {
		t.Fatal(err)
	}

	okState := `{"bots":{"a":{"name":"Au2","model":"deepseek-official/deepseek-flash","effort":"low"},"b":{"name":"C2","model":"deepseek-official/deepseek-flash","effort":"low"}}}`
	badState := `{"bots":{"a":{"name":"Au2","model":"deepseek-official/deepseek-flash","effort":"low"},"b":{"name":"C2"}}}`

	// 两份都齐全 → OK
	if err := os.WriteFile(filepath.Join(seedDir, "state.json"), []byte(okState), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(runDir, "state.json"), []byte(okState), 0o644); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckBotModelEffort(root); !it.OK {
		t.Fatalf("expected all bots configured to pass: %+v", it)
	}

	// seed 里 C2 缺 model/effort → 失败并点名 Bot
	if err := os.WriteFile(filepath.Join(seedDir, "state.json"), []byte(badState), 0o644); err != nil {
		t.Fatal(err)
	}
	it := staticCheckBotModelEffort(root)
	if it.OK {
		t.Fatalf("expected missing model/effort to fail: %+v", it)
	}
	if !strings.Contains(it.Detail, "C2") || !strings.Contains(it.Detail, "缺 model") {
		t.Fatalf("detail should name the offending bot/field: %+v", it)
	}

	// 运行态同样缺 → 也失败
	if err := os.WriteFile(filepath.Join(seedDir, "state.json"), []byte(okState), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(runDir, "state.json"), []byte(badState), 0o644); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckBotModelEffort(root); it.OK {
		t.Fatalf("expected run-state missing model/effort to fail: %+v", it)
	}

	// 只有 seed 存在且齐全 → OK（运行态可不存在）
	if err := os.Remove(filepath.Join(runDir, "state.json")); err != nil {
		t.Fatal(err)
	}
	if it := staticCheckBotModelEffort(root); !it.OK {
		t.Fatalf("expected seed-only to pass: %+v", it)
	}
}
