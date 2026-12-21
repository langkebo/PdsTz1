package server

import (
	"net"
	"os"
	"path/filepath"
	"strconv"
	"testing"
)

// DSH 自己发布的 dsh-port.json（带随机高位端口 + launch token）应被桥发现。
func TestDSHPortFileDiscovery(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	port := ln.Addr().(*net.TCPAddr).Port

	dir := t.TempDir()
	home := filepath.Join(dir, "dsh")
	static := filepath.Join(home, "resources", "drt-runtime", "web", "static")
	if err := os.MkdirAll(static, 0o755); err != nil {
		t.Fatal(err)
	}
	url := "http://127.0.0.1:" + strconv.Itoa(port) + "/?token=abc123"
	pf := filepath.Join(static, "dsh-port.json")
	if err := os.WriteFile(pf, []byte(`{"port":"`+strconv.Itoa(port)+`","src":"desktop-runtime","url":"`+url+`"}`), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PdsTz_DSH_HOME", home)
	t.Setenv("PdsTz_DSH_PORTFILE", pf)

	u, tok, p, ok := discoverPortFile()
	if !ok || u != url || tok != "abc123" || p != port {
		t.Fatalf("discoverPortFile = %q %q %d %v", u, tok, p, ok)
	}

	b := newDSHBridge(filepath.Join(dir, "data"))
	st := b.status()
	if !st.Running {
		t.Fatalf("expected running (port %d listening)", port)
	}
	if st.Port != port || st.Token != "abc123" {
		t.Fatalf("status port=%d token=%q (want %d/abc123)", st.Port, st.Token, port)
	}
	// 镜像到 dataDir 桥文件，供 /static/dsh-port.json 与 /api/dsh/port 读。
	if _, err := os.Stat(filepath.Join(dir, "data", "dsh-port.json")); err != nil {
		t.Fatalf("mirror bridge file missing: %v", err)
	}
}

// TestDSHStatusElectronHostNoLinuxState 覆盖 P0-1：Electron 版宿主先于后端启动时
// dsh-linux.json 不存在，但桥文件 + 端口在听 → status 应判运行中（否则 dsh-guard
// 会再拉 node 宿主造成 18813 双宿主冲突）。
func TestDSHStatusElectronHostNoLinuxState(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	port := ln.Addr().(*net.TCPAddr).Port

	dir := t.TempDir()
	home := filepath.Join(dir, "dsh")
	// 造出 dsh-linux launcher 存在（让 statusLocked 走 Linux 分支）。
	if err := os.MkdirAll(filepath.Join(home, "scripts", "dsh-linux"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(home, "scripts", "dsh-linux", "dsh-host.mjs"), []byte("// stub\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	static := filepath.Join(home, "resources", "drt-runtime", "web", "static")
	if err := os.MkdirAll(static, 0o755); err != nil {
		t.Fatal(err)
	}
	url := "http://127.0.0.1:" + strconv.Itoa(port) + "/?token=tok-e"
	pf := filepath.Join(static, "dsh-port.json")
	if err := os.WriteFile(pf, []byte(`{"port":"`+strconv.Itoa(port)+`","src":"desktop-runtime","url":"`+url+`"}`), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PdsTz_DSH_HOME", home)
	t.Setenv("PdsTz_DSH_PORTFILE", pf)

	b := newDSHBridge(filepath.Join(dir, "data"))
	if st := b.status(); !st.Running || st.Port != port {
		t.Fatalf("expected running via bridge file, got running=%v port=%d", st.Running, st.Port)
	}
}
