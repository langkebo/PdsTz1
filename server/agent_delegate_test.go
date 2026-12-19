package server

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/langkebo/PdsTz1/agent"
	"github.com/langkebo/PdsTz1/db"
)

func TestMatchDelegateTarget(t *testing.T) {
	agents := []*db.Agent{
		{Key: "team_dev_lead", Name: "开发主控", Role: "二开主控", Description: "二开/维护团队总控", Enabled: true},
		{Key: "team_dev_dsh", Name: "DSH 插件维护", Role: "DSH 层二开", Description: "DSH 侧二开：维护 Linux 纯 Node 宿主", Enabled: true},
		{Key: "team_dev_app", Name: "应用维护", Role: "后端+前端二开", Description: "Go 后端与 Next 前端二开", Enabled: true},
		{Key: "reporter", Name: "报告撰写", Role: "assistant", Description: "漏洞报告", Enabled: true},
		{Key: "disabled_dev", Name: "停用成员", Role: "二开", Description: "停用", Enabled: false},
		{Key: "auto", Name: "Auto", Role: "assistant", Description: "平台操作助手", Enabled: true, Builtin: true},
	}
	cases := []struct {
		raw  string
		want string
	}{
		{"team_dev_dsh", "team_dev_dsh"},
		{"DSH 插件维护", "team_dev_dsh"},
		{"DSH 层二开", "team_dev_dsh"},
		{"Dsbot二开", "team_dev_dsh"},
		{"team_dev_app", "team_dev_app"},
		{"应用维护", "team_dev_app"},
		{"Drt二开", "team_dev_app"},
		{"后端+前端二开", "team_dev_app"},
		{"reporter", "reporter"},
	}
	for _, tc := range cases {
		got, reason := matchDelegateTarget(agents, "team_dev_lead", tc.raw)
		if got == nil {
			t.Fatalf("matchDelegateTarget(%q) failed: %s", tc.raw, reason)
		}
		if got.Key != tc.want {
			t.Fatalf("matchDelegateTarget(%q) = %s, want %s", tc.raw, got.Key, tc.want)
		}
	}

	// self / builtin / disabled are never candidates.
	for _, raw := range []string{"team_dev_lead", "auto", "disabled_dev"} {
		if got, _ := matchDelegateTarget(agents, "team_dev_lead", raw); got != nil {
			t.Fatalf("matchDelegateTarget(%q) = %s, want rejected", raw, got.Key)
		}
	}
	// ambiguous substring must error instead of guessing.
	if got, reason := matchDelegateTarget(agents, "team_dev_lead", "二开"); got != nil || !strings.Contains(reason, "匹配到多个") {
		t.Fatalf("ambiguous match should fail with candidates, got target=%v reason=%q", got, reason)
	}
	// unknown target lists available candidates (not self/builtin/disabled).
	if got, reason := matchDelegateTarget(agents, "team_dev_lead", "nobody"); got != nil || !strings.Contains(reason, "可用") {
		t.Fatalf("unknown target should list candidates, got target=%v reason=%q", got, reason)
	}
}

func TestDelegateAgentToolGuards(t *testing.T) {
	s := &Server{}
	tool := s.delegateAgentTool()
	if tool.Name() != delegateAgentToolName {
		t.Fatalf("tool name = %q", tool.Name())
	}
	schema, _ := json.Marshal(tool.InputSchema())
	for _, field := range []string{`"agent"`, `"task"`, `"context"`} {
		if !strings.Contains(string(schema), field) {
			t.Fatalf("schema missing %s: %s", field, schema)
		}
	}

	t.Run("missing task", func(t *testing.T) {
		res, err := tool.Call(context.Background(), json.RawMessage(`{"agent":"team_dev_dsh","task":"  "}`), nil)
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if !res.IsError || !strings.Contains(res.Flatten(), "task 为必填") {
			t.Fatalf("want task required error, got isError=%v text=%q", res.IsError, res.Flatten())
		}
	})

	t.Run("nested delegation rejected", func(t *testing.T) {
		ctx := withDelegateDepth(context.Background(), 1)
		ctx = agent.WithRunInfo(ctx, agent.RunInfo{AgentKey: "team_dev_dsh"})
		res, err := tool.Call(ctx, json.RawMessage(`{"agent":"team_dev_app","task":"改个文件"}`), nil)
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if !res.IsError || !strings.Contains(res.Flatten(), "不能再继续分派") {
			t.Fatalf("want nested delegation error, got isError=%v text=%q", res.IsError, res.Flatten())
		}
	})

	t.Run("missing caller identity rejected", func(t *testing.T) {
		res, err := tool.Call(context.Background(), json.RawMessage(`{"agent":"team_dev_dsh","task":"改个文件"}`), nil)
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if !res.IsError || !strings.Contains(res.Flatten(), "缺少调用者身份") {
			t.Fatalf("want caller identity error, got isError=%v text=%q", res.IsError, res.Flatten())
		}
	})
}

func TestChatSessionRootForDevAgents(t *testing.T) {
	root := t.TempDir()
	data := filepath.Join(root, "data")
	if err := os.MkdirAll(data, 0o755); err != nil {
		t.Fatal(err)
	}
	s := &Server{m: &Manager{dir: data}}
	// Without go.mod in the parent dir there is no override (safe in tests/temp setups).
	if got := s.chatSessionRoot("team_dev_lead"); got != "" {
		t.Fatalf("without go.mod got %q, want empty", got)
	}
	if err := os.WriteFile(filepath.Join(root, "go.mod"), []byte("module example.com/x\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if got := s.chatSessionRoot("team_dev_lead"); got != root {
		t.Fatalf("team_dev_lead root = %q, want %q", got, root)
	}
	if got := s.chatSessionRoot("team_dev_app"); got != root {
		t.Fatalf("team_dev_app root = %q, want %q", got, root)
	}
	if got := s.chatSessionRoot("team_des"); got != "" {
		t.Fatalf("non-dev agent root = %q, want empty", got)
	}
}

func TestBuildDelegatePrompt(t *testing.T) {
	p := buildDelegatePrompt("team_dev_lead", "修 Linux 脚本", "线索：scripts/start-linux.sh")
	for _, want := range []string{"delegate_agent", "team_dev_lead", "修 Linux 脚本", "scripts/start-linux.sh", "不要继续分派"} {
		if !strings.Contains(p, want) {
			t.Fatalf("delegate prompt missing %q: %s", want, p)
		}
	}
}
