package guard

// 纪律机制（原项目 DSH 侧的 dsh-drt-nonblocking 非阻塞硬闸 + dsh-drt-fpguard4 指纹闸）
// 在 PdsTz 的 Go 侧重实现：挂在 Guard 的 PreToolUse hook 上，由 Server 初始化时注入
// Policy（读 settings + 写判定日志）。两道闸都在"真正出站/执行"之前判定，返回 block 即拒绝。

import (
	"log"
	"os"
	"path/filepath"
	"sync"
	"time"
)

// Policy 是两道纪律闸的运行时配置。
//   - Settings: 读 settings 表（key → value），nil 时用默认值
//   - LogDir:   判定日志目录（nonblocking-decisions.jsonl / fpguard-decisions.jsonl）
//   - Enabled:  总开关（false 时两道闸全部放行）
type Policy struct {
	Settings func(key, def string) string
	LogDir   string
	Enabled  bool
}

var (
	policyMu     sync.RWMutex
	activePolicy *Policy
	policyLogMu  sync.Mutex
)

// SetPolicy installs the process-wide discipline policy. Passing nil disables both
// gates (behavior reverts to plain intercept rules only).
func SetPolicy(p *Policy) {
	policyMu.Lock()
	activePolicy = p
	policyMu.Unlock()
}

// getPolicy returns the active policy (nil = gates disabled).
func getPolicy() *Policy {
	policyMu.RLock()
	defer policyMu.RUnlock()
	return activePolicy
}

// policyString reads a setting through the policy, falling back to def.
func (p *Policy) str(key, def string) string {
	if p == nil || p.Settings == nil {
		return def
	}
	v := p.Settings(key, def)
	if v == "" {
		return def
	}
	return v
}

// policyBool reads a boolean setting ("true"/"1").
func (p *Policy) boolSetting(key string, def bool) bool {
	v := p.str(key, "")
	if v == "" {
		return def
	}
	return v == "true" || v == "1" || v == "yes" || v == "on"
}

// appendPolicyLog writes one JSONL decision line (best effort; never blocks the call).
func appendPolicyLog(file string, line []byte) {
	p := getPolicy()
	if p == nil || p.LogDir == "" {
		return
	}
	policyLogMu.Lock()
	defer policyLogMu.Unlock()
	if err := os.MkdirAll(p.LogDir, 0o755); err != nil {
		return
	}
	f, err := os.OpenFile(filepath.Join(p.LogDir, file), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
	if err != nil {
		log.Printf("[guard] 写判定日志失败: %v", err)
		return
	}
	defer f.Close()
	_, _ = f.Write(append(line, '\n'))
}

func nowMillis() int64 { return time.Now().UnixMilli() }
