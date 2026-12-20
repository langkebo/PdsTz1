package server

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
)

// TestGetDevStatus 验证 /api/dev/status 的只读汇总（临时项目根含 go.mod + docs 产物）。
func TestGetDevStatus(t *testing.T) {
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "go.mod"), []byte("module test\n\ngo 1.21\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	docs := filepath.Join(root, "docs")
	if err := os.MkdirAll(filepath.Join(docs, "dev-loop-patches"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(docs, "dev-loop-pr"), 0o755); err != nil {
		t.Fatal(err)
	}
	records := `{"genid":1,"task":"a","valid_parent":true,"eval":{"dev_eval":"12/12","score":1,"gate":true}}
{"genid":2,"task":"b","valid_parent":false,"review_required":true,"eval":{"dev_eval":"10/12","score":0.9}}
`
	if err := os.WriteFile(filepath.Join(docs, "dev-archive.jsonl"), []byte(records), 0o644); err != nil {
		t.Fatal(err)
	}
	backlog := `{"version":1,"items":[{"id":"bl-001","source":"selfcheck","title":"修 c2","severity":"P1","status":"open"},{"id":"bl-002","source":"manual","title":"已关闭","severity":"P2","status":"done"}]}`
	if err := os.WriteFile(filepath.Join(docs, "dev-backlog.json"), []byte(backlog), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(docs, "dev-loop-patches", "gen2.patch"), []byte("diff"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(docs, "dev-loop-pr", "gen2.md"), []byte("# pr"), 0o644); err != nil {
		t.Fatal(err)
	}
	dataDir := filepath.Join(root, "data")
	if err := os.MkdirAll(dataDir, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dataDir, "selfcheck.json"), []byte(`{"overall":"ok"}`), 0o644); err != nil {
		t.Fatal(err)
	}

	s := &Server{m: &Manager{dir: dataDir}}
	req := httptest.NewRequest(http.MethodGet, "/api/dev/status", nil)
	w := httptest.NewRecorder()
	s.getDevStatus(w, req)
	if w.Code != http.StatusOK {
		t.Fatalf("status = %d, want 200", w.Code)
	}
	var body struct {
		OK  bool `json:"ok"`
		Dev struct {
			Total     int                `json:"total"`
			Pending   []devBacklogItem   `json:"pending"`
			Recent    []devArchiveRecord `json:"recent"`
			Patches   []string           `json:"patches"`
			PRDrafts  []string           `json:"pr_drafts"`
			Selfcheck string             `json:"selfcheck"`
			Sandbox   map[string]any     `json:"sandbox"`
		} `json:"dev"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &body); err != nil {
		t.Fatalf("decode: %v body=%s", err, w.Body.String())
	}
	if !body.OK {
		t.Fatalf("ok = false, body=%s", w.Body.String())
	}
	d := body.Dev
	if d.Total != 2 {
		t.Fatalf("total = %d, want 2", d.Total)
	}
	if len(d.Pending) != 1 || d.Pending[0].ID != "bl-001" {
		t.Fatalf("pending = %+v, want bl-001 open", d.Pending)
	}
	if len(d.Recent) != 2 || d.Recent[0].GenID != 2 || d.Recent[0].ValidParent {
		t.Fatalf("recent = %+v, want gen2 first with valid_parent=false", d.Recent)
	}
	if len(d.Patches) != 1 || len(d.PRDrafts) != 1 {
		t.Fatalf("patches=%v pr=%v", d.Patches, d.PRDrafts)
	}
	if d.Selfcheck != "ok" {
		t.Fatalf("selfcheck = %q, want ok", d.Selfcheck)
	}
	if d.Sandbox == nil || d.Sandbox["image"] != "pdstz-dev-sandbox:latest" {
		t.Fatalf("sandbox = %v", d.Sandbox)
	}
}
