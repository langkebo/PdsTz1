package server

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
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
