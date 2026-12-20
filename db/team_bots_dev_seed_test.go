package db

import (
	"strings"
	"testing"
)

// TestTeamDevBotSeedsShape 验证 3 个二开 Bot 种子定义齐全、key 正确（离线可跑，不依赖 PG）。
func TestTeamDevBotSeedsShape(t *testing.T) {
	want := map[string]string{
		"team_dev_lead": "开发主控",
		"team_dev_dsh":  "DSH 插件维护",
		"team_dev_app":  "应用维护",
	}
	if len(teamDevBotSeeds) != len(want) {
		t.Fatalf("want %d dev bot seeds, got %d", len(want), len(teamDevBotSeeds))
	}
	for _, b := range teamDevBotSeeds {
		name, ok := want[b.Key]
		if !ok {
			t.Fatalf("unexpected dev bot key %q", b.Key)
		}
		if b.Name != name {
			t.Fatalf("%s name = %q, want %q", b.Key, b.Name, name)
		}
		if b.Prompt == "" {
			t.Fatalf("%s has empty prompt", b.Key)
		}
		if b.Desc == "" {
			t.Fatalf("%s has empty description", b.Key)
		}
		// Kali/Linux 适配：提示词应包含 Linux 环境说明，且不能残留 Windows 专属执行链标记
		for _, need := range []string{"Kali", "Linux"} {
			if !strings.Contains(b.Prompt, need) {
				t.Fatalf("%s prompt missing Linux/Kali marker %q", b.Key, need)
			}
		}
		for _, bad := range []string{"pdstz.exe", "PdsTzTeam.exe", "go.exe", "start-all.bat", "D:/PdsTz"} {
			if strings.Contains(b.Prompt, bad) {
				t.Fatalf("%s prompt still contains Windows-only marker %q", b.Key, bad)
			}
		}
		// 二开协作：提示词必须告诉主控/成员实际可用的分派工具，避免再声称缺少 spawn_task。
		if !strings.Contains(b.Prompt, "delegate_agent") {
			t.Fatalf("%s prompt missing delegate_agent collaboration guide", b.Key)
		}
		if strings.Contains(b.Prompt, "spawn_task 起子任务") {
			t.Fatalf("%s prompt still suggests spawn_task for dev delegation", b.Key)
		}
		// 自改进闭环：提示词必须出现隔离 worktree / 守门 / 门禁 / 入档的关键命令与红线。
		for _, need := range []string{"dev-loop.mjs", "dev-guard.mjs", "dev-eval.mjs", "dev-policy.json", "worktree", "dev-archive.jsonl", "dev-backlog.mjs", "dev-lock.mjs", "dev-meta.mjs", "dev-sandbox.mjs"} {
			if !strings.Contains(b.Prompt, need) {
				t.Fatalf("%s prompt missing self-improvement loop marker %q", b.Key, need)
			}
		}
	}
}

// TestSeedTeamDevBotsIdempotent 验证二开 Bot 种子落库幂等（需 PG，不可用则跳过）。
func TestSeedTeamDevBotsIdempotent(t *testing.T) {
	d, err := Open(testDSN(t))
	if err != nil {
		t.Skipf("postgres unavailable (%v) — skipping", err)
	}
	defer d.Close()

	if err := d.seedTeamDevBots(); err != nil {
		t.Fatal(err)
	}
	// 二次调用幂等（flag team_bots_dev_v1 已 done）
	if err := d.seedTeamDevBots(); err != nil {
		t.Fatal(err)
	}
	for _, b := range teamDevBotSeeds {
		var n int
		if err := d.QueryRow(`SELECT count(*) FROM agents WHERE key = $1`, b.Key).Scan(&n); err != nil {
			t.Fatal(err)
		}
		if n != 1 {
			t.Fatalf("dev bot %q rows = %d, want 1", b.Key, n)
		}
	}
}
