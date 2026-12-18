package server

import (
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
