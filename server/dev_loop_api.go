package server

import (
	"encoding/json"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

// devLoopRoot 返回二开自改进闭环的项目根（data 的上级且含 go.mod）。
func (s *Server) devLoopRoot() string {
	if s == nil || s.m == nil {
		return ""
	}
	root := filepath.Dir(s.m.dir)
	if st, err := os.Stat(filepath.Join(root, "go.mod")); err == nil && !st.IsDir() {
		return root
	}
	return ""
}

// devArchiveRecord 是 docs/dev-archive.jsonl 的一行（仅取审计 UI 需要的字段）。
type devArchiveRecord struct {
	GenID          int      `json:"genid"`
	TS             string   `json:"ts"`
	Task           string   `json:"task"`
	Parent         int      `json:"parent"`
	Kind           string   `json:"kind,omitempty"`
	Agent          string   `json:"agent,omitempty"`
	Files          []string `json:"files"`
	ValidParent    bool     `json:"valid_parent"`
	ReviewRequired bool     `json:"review_required"`
	Notes          string   `json:"notes"`
	Patch          *struct {
		Path   string `json:"path"`
		Bytes  int    `json:"bytes"`
		SHA256 string `json:"sha256"`
	} `json:"patch"`
	Eval *struct {
		DevEval string  `json:"dev_eval"`
		Score   float64 `json:"score"`
		Gate    *bool   `json:"gate"`
	} `json:"eval"`
	Guard *struct {
		OK        bool     `json:"ok"`
		Sensitive []string `json:"sensitive"`
	} `json:"guard"`
	Sandbox *struct {
		Degraded bool   `json:"degraded"`
		Image    string `json:"image"`
		Network  string `json:"network"`
	} `json:"sandbox,omitempty"`
}

// devBacklogItem 是 docs/dev-backlog.json 的一项。
type devBacklogItem struct {
	ID       string `json:"id"`
	Source   string `json:"source"`
	Title    string `json:"title"`
	Severity string `json:"severity"`
	Status   string `json:"status"`
	GenID    *int   `json:"genid,omitempty"`
	Note     string `json:"note,omitempty"`
}

// devLoopStatus 是 GET /api/dev/status 的返回。
type devLoopStatus struct {
	Root         string             `json:"root"`
	Generated    string             `json:"generated"`
	Archive      []devArchiveRecord `json:"archive"`
	Total        int                `json:"total"`
	Pending      []devBacklogItem   `json:"pending"`
	Recent       []devArchiveRecord `json:"recent"`
	PRDrafts     []string           `json:"pr_drafts"`
	Patches      []string           `json:"patches"`
	Selfcheck    string             `json:"selfcheck"`
	Worktrees    []map[string]any   `json:"worktrees,omitempty"`
	Sandbox      map[string]any     `json:"sandbox,omitempty"`
	SelfcheckRaw map[string]any     `json:"-"`
}

func readDevArchive(root string) []devArchiveRecord {
	raw, err := os.ReadFile(filepath.Join(root, "docs", "dev-archive.jsonl"))
	if err != nil {
		return nil
	}
	out := make([]devArchiveRecord, 0, 32)
	for _, line := range strings.Split(string(raw), "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		var r devArchiveRecord
		if json.Unmarshal([]byte(line), &r) != nil {
			continue
		}
		out = append(out, r)
	}
	sort.SliceStable(out, func(i, j int) bool { return out[i].GenID < out[j].GenID })
	return out
}

func readDevBacklog(root string) []devBacklogItem {
	raw, err := os.ReadFile(filepath.Join(root, "docs", "dev-backlog.json"))
	if err != nil {
		return nil
	}
	var doc struct {
		Items []devBacklogItem `json:"items"`
	}
	if json.Unmarshal(raw, &doc) != nil {
		return nil
	}
	return doc.Items
}

// listRelFiles 列出目录下的文件名（非递归）。
func listRelFiles(dir string, ext string) []string {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return []string{}
	}
	out := make([]string, 0, len(entries))
	for _, e := range entries {
		if e.IsDir() || !strings.HasSuffix(e.Name(), ext) {
			continue
		}
		out = append(out, e.Name())
	}
	sort.Strings(out)
	return out
}

// collectWorktrees 读取 data/dev-loop 下候选/元层状态里仍未收口的条目。
func collectWorktrees(root string) []map[string]any {
	out := []map[string]any{}
	dirs := []string{filepath.Join(root, "data", "dev-loop"), filepath.Join(root, "data", "dev-loop", "meta")}
	for _, d := range dirs {
		entries, err := os.ReadDir(d)
		if err != nil {
			continue
		}
		for _, e := range entries {
			if e.IsDir() || !strings.HasPrefix(e.Name(), "gen") || !strings.HasSuffix(e.Name(), ".json") {
				continue
			}
			raw, err := os.ReadFile(filepath.Join(d, e.Name()))
			if err != nil {
				continue
			}
			var st map[string]any
			if json.Unmarshal(raw, &st) != nil {
				continue
			}
			if status, _ := st["status"].(string); status == "pending" {
				out = append(out, map[string]any{
					"genid":    st["genid"],
					"kind":     st["kind"],
					"agent":    st["agent"],
					"task":     st["task"],
					"worktree": st["worktree"],
					"status":   status,
				})
			}
		}
	}
	return out
}

// getDevStatus GET /api/dev/status —— 二开自改进闭环的审批/审计视图数据。
// 只读：汇总 docs/dev-archive.jsonl、docs/dev-backlog.json、补丁/PR 草稿、待收口 worktree、
// 沙箱可用性与最近自检结果（沙箱检测仅读取本地 docker 镜像状态，不执行容器）。
func (s *Server) getDevStatus(w http.ResponseWriter, r *http.Request) {
	root := s.devLoopRoot()
	if root == "" {
		writeJSON(w, http.StatusOK, map[string]any{"ok": false, "error": "未找到项目根（data 上级需含 go.mod）"})
		return
	}
	archive := readDevArchive(root)
	backlog := readDevBacklog(root)
	pending := []devBacklogItem{}
	for _, it := range backlog {
		if it.Status == "open" || it.Status == "in_progress" {
			pending = append(pending, it)
		}
	}
	// 最近 20 条，倒序（最新在前）
	recent := make([]devArchiveRecord, 0, 20)
	for i := len(archive) - 1; i >= 0 && len(recent) < 20; i-- {
		recent = append(recent, archive[i])
	}

	st := devLoopStatus{
		Root:      root,
		Generated: time.Now().Format(time.RFC3339),
		Archive:   archive,
		Total:     len(archive),
		Pending:   pending,
		Recent:    recent,
		PRDrafts:  listRelFiles(filepath.Join(root, "docs", "dev-loop-pr"), ".md"),
		Patches:   listRelFiles(filepath.Join(root, "docs", "dev-loop-patches"), ".patch"),
		Worktrees: collectWorktrees(root),
	}
	// 最近自检 overall
	if raw, err := os.ReadFile(filepath.Join(s.m.dir, "selfcheck.json")); err == nil {
		var sc struct {
			Overall string `json:"overall"`
		}
		if json.Unmarshal(raw, &sc) == nil {
			st.Selfcheck = sc.Overall
		}
	}
	// 沙箱状态（只读：docker version + 镜像存在性；不执行容器）
	sb := map[string]any{"image": "pdstz-dev-sandbox:latest"}
	if _, err := exec.LookPath("docker"); err == nil {
		sb["docker"] = true
		if out, err := exec.Command("docker", "image", "inspect", "pdstz-dev-sandbox:latest").Output(); err == nil && len(out) > 0 {
			sb["imagePresent"] = true
		} else {
			sb["imagePresent"] = false
		}
	} else {
		sb["docker"] = false
		sb["imagePresent"] = false
	}
	st.Sandbox = sb
	writeJSON(w, http.StatusOK, map[string]any{"ok": true, "dev": st})
}
