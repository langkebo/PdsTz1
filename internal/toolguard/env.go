package toolguard

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

// MergeEnv overlays overrides onto base, replacing existing entries with the
// same variable name instead of appending duplicates (POSIX getenv returns the
// first match, so duplicate TMPDIR entries would let host /tmp win).
func MergeEnv(base, overrides []string) []string {
	if len(overrides) == 0 {
		if len(base) == 0 {
			return nil
		}
		out := make([]string, len(base))
		copy(out, base)
		return out
	}
	normKey := func(kv string) (string, bool) {
		k, _, ok := strings.Cut(kv, "=")
		if !ok || k == "" {
			return "", false
		}
		if runtime.GOOS == "windows" {
			return strings.ToUpper(k), true
		}
		return k, true
	}
	out := make([]string, 0, len(base)+len(overrides))
	idx := make(map[string]int, len(base)+len(overrides))
	for _, kv := range base {
		k, ok := normKey(kv)
		if !ok {
			continue
		}
		if pos, exists := idx[k]; exists {
			out[pos] = kv
		} else {
			idx[k] = len(out)
			out = append(out, kv)
		}
	}
	for _, kv := range overrides {
		k, ok := normKey(kv)
		if !ok {
			continue
		}
		if pos, exists := idx[k]; exists {
			out[pos] = kv
		} else {
			idx[k] = len(out)
			out = append(out, kv)
		}
	}
	return out
}

// TempEnvForDir creates dir (best effort) and returns environment overrides
// that direct standard toolchains and runtimes to use dir as their temp root.
func TempEnvForDir(dir string) []string {
	dir = strings.TrimSpace(dir)
	if dir == "" {
		return nil
	}
	if abs, err := filepath.Abs(dir); err == nil {
		dir = abs
	}
	_ = os.MkdirAll(dir, 0o755)
	return []string{
		"TMPDIR=" + dir,
		"TEMP=" + dir,
		"TMP=" + dir,
		"GOTMPDIR=" + dir,
	}
}

// EnsureTempEnv returns extra unchanged if it already defines TMPDIR; otherwise
// when workDir is non-empty it provisions <workDir>/.tmp and appends temp env
// overrides so commands never fall back to a shared host /tmp directory.
func EnsureTempEnv(workDir string, extra []string) []string {
	for _, kv := range extra {
		k, _, ok := strings.Cut(kv, "=")
		if !ok {
			continue
		}
		if strings.EqualFold(k, "TMPDIR") {
			return extra
		}
	}
	workDir = strings.TrimSpace(workDir)
	if workDir == "" {
		return extra
	}
	tmpDir := filepath.Join(workDir, ".tmp")
	out := make([]string, 0, len(extra)+4)
	out = append(out, extra...)
	out = append(out, TempEnvForDir(tmpDir)...)
	return out
}

// controlPlaneSecretEnv are infrastructure credentials the PdsTz control plane
// holds but that no agent-launched child process (local Bash, local MCP stdio
// servers, custom command tools) ever needs. Leaking them hands an agent the
// database, the Docker API proxy or the gateway API.
var controlPlaneSecretEnv = map[string]bool{
	"pdstz_pg_dsn":             true,
	"pdstz_docker_proxy_token": true,
	"pdstz_gateway_token":      true,
	"postgres_password":        true,
	"pdstz_pg_app_password":    true,
}

// ScrubSecrets returns env without control-plane infrastructure credentials.
// Windows 环境变量名大小写不敏感（PATH vs Path），统一转小写再比对，
// 否则在 Windows 上 PdsTz_PG_DSN 等键会因大小写不匹配而漏脱敏。
func ScrubSecrets(env []string) []string {
	out := make([]string, 0, len(env))
	for _, kv := range env {
		k, _, _ := strings.Cut(kv, "=")
		if controlPlaneSecretEnv[strings.ToLower(k)] {
			continue
		}
		out = append(out, kv)
	}
	return out
}
