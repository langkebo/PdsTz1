package server

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// setupDevApprovalRepo 构造临时 git 仓库：可 clean 的补丁（改 README）。
func setupDevApprovalRepo(t *testing.T, reviewRequired bool) (root string, s *Server) {
	t.Helper()
	root = t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "go.mod"), []byte("module test\n\ngo 1.21\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "README.md"), []byte("hello\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	docs := filepath.Join(root, "docs")
	if err := os.MkdirAll(filepath.Join(docs, "dev-loop-patches"), 0o755); err != nil {
		t.Fatal(err)
	}
	// 补丁：把 README.md hello → hello world
	patch := "diff --git a/README.md b/README.md\n" +
		"--- a/README.md\n" +
		"+++ b/README.md\n" +
		"@@ -1 +1 @@\n" +
		"-hello\n" +
		"+hello world\n"
	if err := os.WriteFile(filepath.Join(docs, "dev-loop-patches", "gen2.patch"), []byte(patch), 0o644); err != nil {
		t.Fatal(err)
	}
	// 用 git 生成真实补丁以确保可 apply
	for _, args := range [][]string{
		{"init", "-q"},
		{"config", "user.email", "t@e.com"},
		{"config", "user.name", "tester"},
		{"config", "core.autocrlf", "false"},
		{"add", "-A"},
		{"commit", "-qm", "init"},
	} {
		if out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
	}
	// 在临时 worktree 改 README 生成真实补丁
	wt := filepath.Join(t.TempDir(), "gen2")
	if out, err := exec.Command("git", "-C", root, "worktree", "add", "-f", "-b", "dev/gen2", wt).CombinedOutput(); err != nil {
		t.Fatalf("worktree add: %v\n%s", err, out)
	}
	if err := os.WriteFile(filepath.Join(wt, "README.md"), []byte("hello world\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	diffOut, err := exec.Command("git", "-C", wt, "diff", "--binary").Output()
	if err != nil {
		t.Fatalf("diff: %v", err)
	}
	if err := os.WriteFile(filepath.Join(docs, "dev-loop-patches", "gen2.patch"), diffOut, 0o644); err != nil {
		t.Fatal(err)
	}
	sum := sha256Hex(diffOut)
	// 把补丁与档案一起提交为基线（真实流程：collect 后人工提交基线，再审批）
	for _, args := range [][]string{
		{"add", "-A"},
		{"commit", "-qm", "archive gen2"},
	} {
		if out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput(); err != nil {
			t.Fatalf("git %v: %v\n%s", args, err, out)
		}
	}
	rec := map[string]any{
		"genid": 2, "task": "approve test", "valid_parent": true,
		"review_required": reviewRequired,
		"eval":            map[string]any{"dev_eval": "12/12", "score": 1, "gate": true},
		"patch":           map[string]any{"path": "docs/dev-loop-patches/gen2.patch", "bytes": len(diffOut), "sha256": sum},
	}
	rb, _ := json.Marshal(rec)
	f, err := os.OpenFile(filepath.Join(docs, "dev-archive.jsonl"), os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o644)
	if err != nil {
		t.Fatal(err)
	}
	_, _ = f.Write(append(rb, '\n'))
	_ = f.Close()
	if err := os.MkdirAll(filepath.Join(root, "data", "dev-loop"), 0o755); err != nil {
		t.Fatal(err)
	}
	st := map[string]any{"genid": 2, "status": "collected", "worktree": wt, "branch": "dev/gen2"}
	sb, _ := json.Marshal(st)
	if err := os.WriteFile(filepath.Join(root, "data", "dev-loop", "gen2.json"), sb, 0o644); err != nil {
		t.Fatal(err)
	}
	dataDir := filepath.Join(root, "data")
	return root, &Server{m: &Manager{dir: dataDir}}
}

func sha256Hex(b []byte) string {
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:])
}

func TestDevLoopApproveMergesPatch(t *testing.T) {
	root, s := setupDevApprovalRepo(t, false)
	body := bytes.NewBufferString(`{"genid":2,"skip_cleanup":true}`)
	req := httptest.NewRequest(http.MethodPost, "/api/dev/approve", body)
	w := httptest.NewRecorder()
	s.devLoopApprove(w, req)
	if w.Code != 200 {
		t.Fatalf("status = %d body=%s", w.Code, w.Body.String())
	}
	got, err := os.ReadFile(filepath.Join(root, "README.md"))
	if err != nil {
		t.Fatal(err)
	}
	if strings.TrimSpace(string(got)) != "hello world" {
		t.Fatalf("README.md = %q, want merged 'hello world'", string(got))
	}
	// 审计文件写入
	audit, err := os.ReadFile(filepath.Join(root, "docs", "dev-approval-audit.jsonl"))
	if err != nil || !strings.Contains(string(audit), `"action":"approve"`) {
		t.Fatalf("audit = %q err=%v", string(audit), err)
	}
}

func TestDevLoopApproveRejectsReviewRequired(t *testing.T) {
	_, s := setupDevApprovalRepo(t, true)
	body := bytes.NewBufferString(`{"genid":2}`)
	req := httptest.NewRequest(http.MethodPost, "/api/dev/approve", body)
	w := httptest.NewRecorder()
	s.devLoopApprove(w, req)
	if w.Code != 409 {
		t.Fatalf("status = %d, want 409 for review_required without allow_unsafe", w.Code)
	}
	if !strings.Contains(w.Body.String(), "review_required") {
		t.Fatalf("body = %s", w.Body.String())
	}
}

func TestDevLoopApproveRejectsPatchTamper(t *testing.T) {
	root, s := setupDevApprovalRepo(t, false)
	// 篡改补丁内容，使 sha256 与档案不一致
	patchPath := filepath.Join(root, "docs", "dev-loop-patches", "gen2.patch")
	b, _ := os.ReadFile(patchPath)
	if err := os.WriteFile(patchPath, append(b, []byte("\n# tamper\n")...), 0o644); err != nil {
		t.Fatal(err)
	}
	body := bytes.NewBufferString(`{"genid":2}`)
	req := httptest.NewRequest(http.MethodPost, "/api/dev/approve", body)
	w := httptest.NewRecorder()
	s.devLoopApprove(w, req)
	if w.Code != 409 || !strings.Contains(w.Body.String(), "sha256") {
		t.Fatalf("status = %d body=%s, want 409 sha256 mismatch", w.Code, w.Body.String())
	}
}

func TestDevLoopRejectAndCleanup(t *testing.T) {
	root, s := setupDevApprovalRepo(t, false)
	body := bytes.NewBufferString(`{"genid":2,"skip_cleanup":true}`)
	req := httptest.NewRequest(http.MethodPost, "/api/dev/reject", body)
	w := httptest.NewRecorder()
	s.devLoopReject(w, req)
	if w.Code != 200 {
		t.Fatalf("reject status = %d body=%s", w.Code, w.Body.String())
	}
	audit, _ := os.ReadFile(filepath.Join(root, "docs", "dev-approval-audit.jsonl"))
	if !strings.Contains(string(audit), `"action":"reject"`) {
		t.Fatalf("audit missing reject: %s", string(audit))
	}
	// README 未被合并
	got, _ := os.ReadFile(filepath.Join(root, "README.md"))
	if strings.TrimSpace(string(got)) != "hello" {
		t.Fatalf("reject should not merge, README=%q", string(got))
	}
}
