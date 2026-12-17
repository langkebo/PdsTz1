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
