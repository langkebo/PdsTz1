package db

import "testing"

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
