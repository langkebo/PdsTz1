package server

import (
	"os"
	"path/filepath"
	"testing"
)

// TestEnsureDSHSeedFirstRun 验证首次自举：seed 存在、state.json 不存在 → 复制并写标记。
func TestEnsureDSHSeedFirstRun(t *testing.T) {
	root := t.TempDir()
	// 造 seed 结构：dsh-home-seed/bot/state.json
	seedDir := filepath.Join(root, "dsh-home-seed", "bot")
	if err := os.MkdirAll(seedDir, 0o755); err != nil {
		t.Fatal(err)
	}
	seedState := filepath.Join(seedDir, "state.json")
	if err := os.WriteFile(seedState, []byte(`{"version":1}`), 0o644); err != nil {
		t.Fatal(err)
	}

	if !ensureDSHSeed(root) {
		t.Fatalf("expected first run to seed")
	}
	if !fileExists(filepath.Join(root, "dsh-home", "bot", "state.json")) {
		t.Fatalf("state.json not copied")
	}
	if !fileExists(filepath.Join(root, "dsh-home", seedMarkerFile)) {
		t.Fatalf("marker not written")
	}
}

// TestEnsureDSHSeedNoOverwrite 验证已有团队时绝不覆盖。
func TestEnsureDSHSeedNoOverwrite(t *testing.T) {
	root := t.TempDir()
	seedDir := filepath.Join(root, "dsh-home-seed", "bot")
	if err := os.MkdirAll(seedDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(seedDir, "state.json"), []byte(`{"seed":true}`), 0o644); err != nil {
		t.Fatal(err)
	}
	// 运行态已有 state.json（用户团队）
	botDir := filepath.Join(root, "dsh-home", "bot")
	if err := os.MkdirAll(botDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(botDir, "state.json"), []byte(`{"user":true}`), 0o644); err != nil {
		t.Fatal(err)
	}

	if ensureDSHSeed(root) {
		t.Fatalf("expected no seed when team already exists")
	}
	b, _ := os.ReadFile(filepath.Join(botDir, "state.json"))
	if string(b) != `{"user":true}` {
		t.Fatalf("existing state.json was overwritten: %s", b)
	}
}

// TestEnsureDSHSeedIdempotent 验证标记存在后重复调用不再复制。
func TestEnsureDSHSeedIdempotent(t *testing.T) {
	root := t.TempDir()
	seedDir := filepath.Join(root, "dsh-home-seed", "bot")
	if err := os.MkdirAll(seedDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(seedDir, "state.json"), []byte(`{"v":1}`), 0o644); err != nil {
		t.Fatal(err)
	}
	if !ensureDSHSeed(root) {
		t.Fatal("first call should seed")
	}
	if ensureDSHSeed(root) {
		t.Fatal("second call should be skipped")
	}
}
