package guard

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
)

// 指纹闸：出站命令带平台标识 → 拒绝；换中性 UA 放行；本机写文件放行。
func TestFingerprintGate(t *testing.T) {
	SetPolicy(&Policy{Enabled: true})
	defer SetPolicy(nil)

	bash := func(cmd string) string {
		in, _ := json.Marshal(map[string]any{"command": cmd})
		r := fpGuardDecide("Bash", in)
		if r.Rule == "" {
			return ""
		}
		return r.Rule + "|" + r.Message
	}
	if got := bash(`curl -A "DesRedTeam/1.0" https://acme.com/`); !strings.HasPrefix(got, "FPG:") {
		t.Fatalf("expected FPG hit for brand UA, got %q", got)
	}
	if got := bash(`curl -k https://acme.com/ -H 'X-Tool: deshack-cli'`); !strings.HasPrefix(got, "FPG:") {
		t.Fatalf("expected FPG hit for brand header, got %q", got)
	}
	if got := bash(`curl -s -X POST https://acme.com/api -d '{"agent":"@desredteam/agent"}'`); !strings.HasPrefix(got, "FPG:") {
		t.Fatalf("expected FPG hit for brand body, got %q", got)
	}
	if got := bash(`curl -A "Mozilla/5.0" https://acme.com/`); got != "" {
		t.Fatalf("neutral UA must pass, got %q", got)
	}
	// 本机写文件（heredoc 正文）+ 非网络命令都不应拦。
	if got := bash("cat > notes.txt <<'EOF'\nDesRedTeam 测试记录\nEOF"); got != "" {
		t.Fatalf("local file write must pass, got %q", got)
	}
	if got := bash(`grep -r "desredteam" ./notes.txt`); got != "" {
		t.Fatalf("local grep (no outbound verb) must pass, got %q", got)
	}
	// base64 编码的标识也要能解出来。
	if got := bash(`curl -d 'RGVzUmVkVGVhbQ==' https://acme.com/`); !strings.HasPrefix(got, "FPG:") {
		t.Fatalf("expected FPG hit for base64-encoded brand, got %q", got)
	}
}

// 非阻塞硬闸：R1/R3/R4/R6 拒绝；在后台 + 落盘重定向放行；R8 只 warn。
func TestNonblockingGate(t *testing.T) {
	SetPolicy(&Policy{Enabled: true})
	defer SetPolicy(nil)

	check := func(tool string, in map[string]any) nonblockingRule {
		b, _ := json.Marshal(in)
		return nonblockingDecide(tool, b, "")
	}
	if r := check("Bash", map[string]any{"command": `curl -A "Mozilla/5.0" https://a.com/`}); r.Rule != "" {
		t.Fatalf("plain curl should pass, got %s %s", r.Rule, r.Message)
	}
	if r := check("Bash", map[string]any{"command": "nmap -p 1-65535 10.0.0.1"}); r.Rule != "R3" || r.Warn {
		t.Fatalf("nmap foreground should be R3 deny, got %+v", r)
	}
	if r := check("Bash", map[string]any{"command": "nmap -p 1-65535 10.0.0.1 > scan.log 2>&1", "run_in_background": true}); r.Rule != "" {
		t.Fatalf("background+redirect should pass, got %+v", r)
	}
	if r := check("Bash", map[string]any{"command": "nmap 10.0.0.1", "run_in_background": true}); r.Rule != "R7" || r.Warn {
		t.Fatalf("background without redirect should be R7 deny, got %+v", r)
	}
	if r := check("Bash", map[string]any{"command": "sleep 1", "run_in_background": true, "timeout_ms": 5000}); r.Rule != "R4" {
		t.Fatalf("background with timeout_ms should be R4, got %+v", r)
	}
	if r := check("Bash", map[string]any{"command": "curl https://a.com", "timeout_ms": 300000}); r.Rule != "R6" {
		t.Fatalf("foreground timeout_ms>60s should be R6, got %+v", r)
	}
	if r := check("TaskOutput", map[string]any{"task_id": "t1", "block": true, "timeout_ms": 120000}); r.Rule != "R1" {
		t.Fatalf("blocking TaskOutput should be R1, got %+v", r)
	}
	if r := check("TaskOutput", map[string]any{"task_id": "t1", "block": false}); r.Rule != "" {
		t.Fatalf("non-blocking TaskOutput should pass, got %+v", r)
	}
	if r := check("sleep", map[string]any{"seconds": 60}); r.Rule != "R3" {
		t.Fatalf("long sleep should be R3, got %+v", r)
	}
	if r := check("sleep", map[string]any{"seconds": 1}); r.Rule != "" {
		t.Fatalf("short sleep should pass, got %+v", r)
	}
	// R8 默认 warn（不拒绝）。
	long := strings.Repeat("echo x; ", 120)
	if r := check("Bash", map[string]any{"command": long}); r.Rule != "R8" || !r.Warn {
		t.Fatalf("long foreground inline should be R8 warn, got %+v", r)
	}
	// 脚本调用豁免 R8。
	if r := check("Bash", map[string]any{"command": "bash /tmp/" + long[:60] + ".sh"}); r.Rule != "" {
		t.Fatalf("script invocation should pass, got %+v", r)
	}
}

// Guard 的 PreToolUse 应把两道闸接到 hook 链上（block decision）。
func TestGuardDisciplineHooksBlock(t *testing.T) {
	SetPolicy(&Policy{Enabled: true})
	defer SetPolicy(nil)

	g := New()
	in, _ := json.Marshal(map[string]any{"command": `curl -A "DesRedTeam/1.0" https://acme.com/`})
	blocked, msg, _ := g.Hooks().PreToolUse(context.Background(), "Bash", in)
	if !blocked || !strings.Contains(msg, "指纹闸") {
		t.Fatalf("expected fingerprint gate block, got blocked=%v msg=%q", blocked, msg)
	}
	in2, _ := json.Marshal(map[string]any{"command": `curl -A "Mozilla/5.0" https://acme.com/`})
	if blocked, _, _ := g.Hooks().PreToolUse(context.Background(), "Bash", in2); blocked {
		t.Fatal("neutral request must not be blocked")
	}
}

// R5：慢 MCP 工具同参重试被拒；换参放行。
func TestNonblockingR5Repeat(t *testing.T) {
	SetPolicy(&Policy{Enabled: true})
	defer SetPolicy(nil)
	args, _ := json.Marshal(map[string]any{"q": "x"})
	if r := nonblockingDecide("mcp__workflow-pipeline__workflow_scan_a", args, ""); r.Rule != "" {
		t.Fatalf("first call must pass, got %+v", r)
	}
	if r := nonblockingDecide("mcp__workflow-pipeline__workflow_scan_a", args, ""); r.Rule != "R5" {
		t.Fatalf("same-args retry must be R5, got %+v", r)
	}
	args2, _ := json.Marshal(map[string]any{"q": "y"})
	if r := nonblockingDecide("mcp__workflow-pipeline__workflow_scan_a", args2, ""); r.Rule != "" {
		t.Fatalf("changed args must pass, got %+v", r)
	}
}
