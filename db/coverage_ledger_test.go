package db

import (
	"context"
	"fmt"
	"strings"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func openLedgerTestDB(t *testing.T) *DB {
	t.Helper()
	d, err := Open(testDSN(t))
	if err != nil {
		t.Skipf("postgres unavailable (%v)", err)
	}
	t.Cleanup(func() { d.Close() })
	return d
}

func TestCoverageLedgerFlow(t *testing.T) {
	d := openLedgerTestDB(t)
	lg := d.CoverageLedger()
	proj := fmt.Sprintf("test-ledger-%d", time.Now().UnixNano())
	t.Cleanup(func() {
		_, _ = d.Exec(`DELETE FROM coverage_tests WHERE asset_id IN (SELECT id FROM coverage_assets WHERE project=$1)`, proj)
		_, _ = d.Exec(`DELETE FROM coverage_assets WHERE project=$1`, proj)
	})

	// 导入（幂等：第二次全重复）
	added, dup, err := lg.CoverageImport(proj, "unit", "业务系统", []LedgerAssetInput{
		{Value: "example.com"},
		{Value: "1.2.3.4:80"},
		{Type: "url", Value: "https://app.example.com"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if added != 3 || dup != 0 {
		t.Fatalf("import added=%d dup=%d, want 3/0", added, dup)
	}
	if a2, d2, err := lg.CoverageImport(proj, "unit", "", []LedgerAssetInput{{Value: "example.com"}}); err != nil || a2 != 0 || d2 != 1 {
		t.Fatalf("re-import added=%d dup=%d err=%v, want 0/1", a2, d2, err)
	}

	// 证据文件哈希绑定
	evPath := filepath.Join(t.TempDir(), "resp.txt")
	if err := os.WriteFile(evPath, []byte("HTTP/1.1 200 OK"), 0o644); err != nil {
		t.Fatal(err)
	}
	ev, err := HashEvidenceFile(evPath)
	if err != nil || ev.SHA256 == "" {
		t.Fatalf("hash evidence: %+v err=%v", ev, err)
	}

	// blocked 必须带 note
	if _, _, err := lg.CoverageMark(proj, []string{"example.com"}, "blocked", "", "", "", nil); err == nil {
		t.Fatal("blocked without note must be rejected")
	}
	hit, miss, err := lg.CoverageMark(proj, []string{"example.com"}, "tested", "无未授权", "curl -i 200", "", []LedgerEvidence{ev})
	if err != nil || len(hit) != 1 || len(miss) != 0 {
		t.Fatalf("mark tested: hit=%v miss=%v err=%v", hit, miss, err)
	}
	if _, _, err := lg.CoverageMark(proj, []string{"1.2.3.4:80"}, "blocked", "WAF 拦截", "", "被 WAF 挡", nil); err != nil {
		t.Fatal(err)
	}

	sum, err := lg.CoverageSummary(proj)
	if err != nil {
		t.Fatal(err)
	}
	if sum.Total != 3 || sum.Tested != 1 || sum.Blocked != 1 || sum.Untested != 1 {
		t.Fatalf("summary = %+v", sum)
	}
	if sum.WithHash != 1 || sum.Unhashed != 1 {
		t.Fatalf("evidence summary with_hash=%d unhashed=%d, want 1/1", sum.WithHash, sum.Unhashed)
	}
	if sum.ByType["domain"].Total != 1 || sum.ByGroup["业务系统"].Total != 3 {
		t.Fatalf("breakdown by_type=%+v by_group=%+v", sum.ByType, sum.ByGroup)
	}

	// coverage_next：未测 1 条；includeBlocked 时 2 条
	nxt, total, err := lg.CoverageNext(proj, "", "", false, 10)
	if err != nil || total != 1 || len(nxt) != 1 {
		t.Fatalf("next total=%d len=%d err=%v", total, len(nxt), err)
	}
	_, total, _ = lg.CoverageNext(proj, "", "", true, 10)
	if total != 2 {
		t.Fatalf("next includeBlocked total=%d, want 2", total)
	}

	// verify：ok=1
	ver, err := lg.CoverageVerify(proj)
	if err != nil || ver.OK != 1 || ver.Mismatch != 0 || ver.Missing != 0 {
		t.Fatalf("verify = %+v err=%v", ver, err)
	}

	// 篡改证据文件 → mismatch
	if err := os.WriteFile(evPath, []byte("tampered"), 0o644); err != nil {
		t.Fatal(err)
	}
	ver, _ = lg.CoverageVerify(proj)
	if ver.Mismatch != 1 {
		t.Fatalf("tamper not detected: %+v", ver)
	}

	// 报告包含未测/阻塞清单
	md, err := lg.CoverageReport(proj, true)
	if err != nil || md == "" {
		t.Fatalf("report err=%v", err)
	}
	for _, want := range []string{"资产覆盖报告", "未测清单（1）", "阻塞清单（1）", "篡改=1"} {
		if !containsStr(md, want) {
			t.Errorf("report missing %q", want)
		}
	}
}

func containsStr(s, sub string) bool { return strings.Contains(s, sub) }

// 确认 ledger store 也能从 AssetStore 取到（agent 工具的取法）。
func TestCoverageLedgerViaAssetStore(t *testing.T) {
	d := openLedgerTestDB(t)
	if d.Assets().CoverageLedger() == nil {
		t.Fatal("AssetStore.CoverageLedger() returned nil")
	}
	_ = context.Background()
}
