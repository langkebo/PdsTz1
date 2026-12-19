package server

import (
	"net"
	"os"
	"runtime"
	"strconv"
	"testing"
)

func TestC2BackendForEnvOverride(t *testing.T) {
	t.Setenv("PdsTz_C2_BACKEND", "vshell")
	if got := c2BackendFor().Name(); got != "vshell" {
		t.Fatalf("Name() = %q, want vshell", got)
	}
	t.Setenv("PdsTz_C2_BACKEND", "deshell")
	if got := c2BackendFor().Name(); got != "deshell" {
		t.Fatalf("Name() = %q, want deshell", got)
	}
}

func TestVshellAddrDefaults(t *testing.T) {
	t.Setenv("PdsTz_VSHELL_URL", "")
	t.Setenv("PdsTz_VSHELL_PORT", "")
	h, p := vshellAddr()
	if h != "127.0.0.1" || p != defaultDeshellPort {
		t.Fatalf("vshellAddr() = %s:%d, want 127.0.0.1:%d", h, p, defaultDeshellPort)
	}
	t.Setenv("PdsTz_VSHELL_PORT", "18095")
	if _, p := vshellAddr(); p != 18095 {
		t.Fatalf("port = %d, want 18095", p)
	}
	t.Setenv("PdsTz_VSHELL_URL", "http://10.0.0.5:19091/")
	if h, p := vshellAddr(); h != "10.0.0.5" || p != 19091 {
		t.Fatalf("vshellAddr() = %s:%d, want 10.0.0.5:19091", h, p)
	}
}

func TestVshellBackendStatusNotConfigured(t *testing.T) {
	// 取一个刚释放的本地端口，避免本机恰好监听 8095（Windows 上 DesShell 常驻）
	// 导致 vshellConfigured() 误判为已配置。
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	freePort := ln.Addr().(*net.TCPAddr).Port
	_ = ln.Close()
	t.Setenv("PdsTz_VSHELL_URL", "")
	t.Setenv("PdsTz_VSHELL_PORT", strconv.Itoa(freePort))
	t.Setenv("PdsTz_VSHELL_BIN", "")
	t.Setenv("PdsTz_C2_BACKEND", "vshell")
	b := &vshellBackend{}
	st := b.Status()
	if st.Configured {
		t.Fatalf("Configured = true, want false (no vshell present)")
	}
	if st.Running {
		t.Fatalf("Running = true, want false")
	}
	if st.SSOURL != "" {
		t.Fatalf("SSOURL = %q, want empty when not running", st.SSOURL)
	}
}

func TestVshellExeFromEnv(t *testing.T) {
	f := t.TempDir()
	exe := f + "/vshell"
	if err := os.WriteFile(exe, []byte("#!/bin/sh\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PdsTz_VSHELL_BIN", exe)
	if got := vshellExe(); got != exe {
		t.Fatalf("vshellExe() = %q, want %q", got, exe)
	}
}

func TestVshellBackendConfiguredByURL(t *testing.T) {
	t.Setenv("PdsTz_VSHELL_BIN", "")
	t.Setenv("PdsTz_VSHELL_URL", "http://127.0.0.1:18095")
	b := &vshellBackend{}
	st := b.Status()
	if !st.Configured {
		t.Fatalf("Configured = false, want true when PdsTz_VSHELL_URL set")
	}
	if st.URL != "http://127.0.0.1:18095" || st.Port != 18095 {
		t.Fatalf("URL/Port = %q/%d, want http://127.0.0.1:18095/18095", st.URL, st.Port)
	}
}

func TestC2BackendAutoLinuxPrefersVshell(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Linux-only behavior (PE not executable)")
	}
	t.Setenv("PdsTz_C2_BACKEND", "")
	t.Setenv("PdsTz_VSHELL_URL", "http://127.0.0.1:18095")
	if got := c2BackendFor().Name(); got != "vshell" {
		t.Fatalf("Name() = %q, want vshell on Linux (server_winsvc.exe is PE, not runnable)", got)
	}
}

func TestVshellLaunchArgs(t *testing.T) {
	t.Setenv("PdsTz_VSHELL_ARGS", "")
	args := vshellLaunchArgs("127.0.0.1", 8095)
	if len(args) != 2 || args[0] != "--port" || args[1] != "8095" {
		t.Fatalf("args = %v, want [--port 8095]", args)
	}
	t.Setenv("PdsTz_VSHELL_ARGS", "--port 19095 --host 0.0.0.0")
	if args := vshellLaunchArgs("127.0.0.1", 8095); len(args) != 4 {
		t.Fatalf("env override args = %v, want 4 fields", args)
	}
}
