package server

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

// devApprovalAudit 是审批动作的审计记录（追加写 docs/dev-approval-audit.jsonl）。
type devApprovalAudit struct {
	TS     string `json:"ts"`
	Action string `json:"action"` // approve | reject | cleanup
	GenID  int    `json:"genid"`
	OK     bool   `json:"ok"`
	Detail string `json:"detail,omitempty"`
	Root   string `json:"root,omitempty"`
}

func appendDevApprovalAudit(root string, rec devApprovalAudit) {
	p := filepath.Join(root, "docs", "dev-approval-audit.jsonl")
	_ = os.MkdirAll(filepath.Dir(p), 0o755)
	b, _ := json.Marshal(rec)
	f, err := os.OpenFile(p, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
	if err != nil {
		return
	}
	defer f.Close()
	_, _ = f.Write(append(b, '\n'))
}

// devApprovalRequest 是 POST /api/dev/approve、/api/dev/reject、/api/dev/cleanup 的请求体。
type devApprovalRequest struct {
	GenID       int    `json:"genid"`
	Note        string `json:"note,omitempty"`
	AllowUnsafe bool   `json:"allow_unsafe,omitempty"` // 允许合并带 review_required 的候选（仍需显式传）
	SkipCleanup bool   `json:"skip_cleanup,omitempty"` // approve 后不自动清理 worktree
}

// devLoopGenState 读取 data/dev-loop/genN.json 或 meta/genN.json 的状态。
func (s *Server) devLoopGenState(root string, genid int) (string, map[string]any, error) {
	candidates := []string{
		filepath.Join(root, "data", "dev-loop", fmt.Sprintf("gen%d.json", genid)),
		filepath.Join(root, "data", "dev-loop", "meta", fmt.Sprintf("gen%d.json", genid)),
	}
	for _, p := range candidates {
		raw, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		var st map[string]any
		if json.Unmarshal(raw, &st) != nil {
			return "", nil, fmt.Errorf("状态文件损坏: %s", p)
		}
		return p, st, nil
	}
	return "", nil, fmt.Errorf("找不到 gen%d 的状态文件（是否已 cleanup 或未 prepare？）", genid)
}

// devLoopLogPath 返回用于审批审计的候选日志路径（按 genid 区分）。
func devLoopArchiveRecord(root string, genid int) *devArchiveRecord {
	for _, r := range readDevArchive(root) {
		if r.GenID == genid {
			rr := r
			return &rr
		}
	}
	return nil
}

// devLoopApprove POST /api/dev/approve —— 人工复核后的「合并」动作：
//   - 校验候选状态（pending/collected）与 review_required；
//   - 校验补丁文件 sha256 与档案一致（防补丁被替换）；
//   - 用补丁（git apply）合并到主工作区（工作区须已跟踪文件干净，避免误覆盖）；
//   - 记录审计（docs/dev-approval-audit.jsonl）；
//   - 若未传 skip_cleanup，则调用 dev-loop cleanup 清理 worktree 与分支。
//
// 这是「人工触发」动作：Web 点击即视为维护者确认；不会自动执行。
func (s *Server) devLoopApprove(w http.ResponseWriter, r *http.Request) {
	root := s.devLoopRoot()
	if root == "" {
		writeErr(w, 500, "未找到项目根")
		return
	}
	var req devApprovalRequest
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if req.GenID <= 0 {
		writeErr(w, 400, "genid 必填")
		return
	}
	statePath, st, err := s.devLoopGenState(root, req.GenID)
	if err != nil {
		writeErr(w, 404, err.Error())
		return
	}
	rec := devLoopArchiveRecord(root, req.GenID)
	if rec == nil {
		writeErr(w, 404, fmt.Sprintf("档案里没有 gen%d（先 collect）", req.GenID))
		return
	}
	// 门禁 gate：eval.gate 优先，缺省退回 valid_parent；meta 记录（kind=meta）不走候选门禁。
	if rec.Kind != "meta" {
		gate := rec.ValidParent
		if rec.Eval != nil && rec.Eval.Gate != nil {
			gate = *rec.Eval.Gate
		}
		if !gate {
			writeErr(w, 409, "该候选未通过门禁（gate=false），不可合并；请先修复或 cleanup")
			return
		}
	}
	if rec.ReviewRequired && !req.AllowUnsafe {
		writeErr(w, 409, "该候选标记 review_required，需人工复核后显式传 allow_unsafe=true 才可合并")
		return
	}
	if rec.Patch == nil || rec.Patch.Path == "" {
		writeErr(w, 409, "该候选没有补丁（dev-loop-patches 为空），无法合并")
		return
	}
	patchAbs := filepath.Join(root, rec.Patch.Path)
	pb, err := os.ReadFile(patchAbs)
	if err != nil {
		writeErr(w, 409, "读取补丁失败: "+err.Error())
		return
	}
	sum := sha256.Sum256(pb)
	if rec.Patch.SHA256 != "" && hex.EncodeToString(sum[:]) != rec.Patch.SHA256 {
		writeErr(w, 409, "补丁 sha256 与档案不一致（补丁可能被改动），拒绝合并")
		return
	}
	// 主工作区须已跟踪文件干净（忽略未跟踪文件），避免把未提交改动一并卷入合并冲突
	if out, err := exec.Command("git", "-C", root, "status", "--porcelain", "--untracked-files=no").Output(); err == nil && strings.TrimSpace(string(out)) != "" {
		writeErr(w, 409, "主工作区有未提交的已跟踪改动，请先提交基线再合并：\n"+strings.TrimSpace(string(out)))
		return
	}
	// 应用补丁（git apply --check 先验证）
	if err := exec.Command("git", "-C", root, "apply", "--check", patchAbs).Run(); err != nil {
		out, _ := exec.Command("git", "-C", root, "apply", "--check", patchAbs).CombinedOutput()
		appendDevApprovalAudit(root, devApprovalAudit{TS: time.Now().Format(time.RFC3339), Action: "approve", GenID: req.GenID, OK: false, Detail: "apply --check 失败: " + truncate(string(out), 300), Root: root})
		writeErr(w, 409, "补丁无法干净应用到主工作区（可能基线已变），请人工处理："+truncate(string(out), 300))
		return
	}
	if err := exec.Command("git", "-C", root, "apply", patchAbs).Run(); err != nil {
		out, _ := exec.Command("git", "-C", root, "apply", patchAbs).CombinedOutput()
		appendDevApprovalAudit(root, devApprovalAudit{TS: time.Now().Format(time.RFC3339), Action: "approve", GenID: req.GenID, OK: false, Detail: "apply 失败: " + truncate(string(out), 300), Root: root})
		writeErr(w, 409, "应用补丁失败: "+truncate(string(out), 300))
		return
	}
	// 记录审计 + 状态标记
	detail := "已合并补丁 " + rec.Patch.Path
	if req.Note != "" {
		detail += "；备注: " + req.Note
	}
	appendDevApprovalAudit(root, devApprovalAudit{TS: time.Now().Format(time.RFC3339), Action: "approve", GenID: req.GenID, OK: true, Detail: detail, Root: root})
	st["approved"] = true
	st["approvedAt"] = time.Now().Format(time.RFC3339)
	b, _ := json.MarshalIndent(st, "", "  ")
	_ = os.WriteFile(statePath, append(b, '\n'), 0o644)

	cleanupInfo := ""
	if !req.SkipCleanup {
		if out, err := exec.Command("node", filepath.Join(root, "scripts", "dev-loop.mjs"), "cleanup", "--gen", fmt.Sprint(req.GenID), "--root", root, "--json").CombinedOutput(); err != nil {
			cleanupInfo = "cleanup 失败（合并已成功，可手动执行 dev-loop cleanup）: " + truncate(string(out), 200)
		} else {
			cleanupInfo = "已清理 worktree/分支"
		}
	}
	writeJSON(w, 200, map[string]any{
		"ok":        true,
		"genid":     req.GenID,
		"merged":    rec.Patch.Path,
		"cleanup":   cleanupInfo,
		"next":      "在主工作区 git diff 复核后提交基线（git commit）；如需推送再 git push",
		"auditFile": filepath.ToSlash(filepath.Join("docs", "dev-approval-audit.jsonl")),
	})
}

// devLoopReject POST /api/dev/reject —— 拒绝候选：只记录审计，不合并；可选清理 worktree。
func (s *Server) devLoopReject(w http.ResponseWriter, r *http.Request) {
	root := s.devLoopRoot()
	if root == "" {
		writeErr(w, 500, "未找到项目根")
		return
	}
	var req devApprovalRequest
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if req.GenID <= 0 {
		writeErr(w, 400, "genid 必填")
		return
	}
	detail := "人工拒绝"
	if req.Note != "" {
		detail += "；备注: " + req.Note
	}
	appendDevApprovalAudit(root, devApprovalAudit{TS: time.Now().Format(time.RFC3339), Action: "reject", GenID: req.GenID, OK: true, Detail: detail, Root: root})
	cleanupInfo := ""
	if !req.SkipCleanup {
		if out, err := exec.Command("node", filepath.Join(root, "scripts", "dev-loop.mjs"), "cleanup", "--gen", fmt.Sprint(req.GenID), "--root", root, "--json").CombinedOutput(); err != nil {
			cleanupInfo = "cleanup 失败: " + truncate(string(out), 200)
		} else {
			cleanupInfo = "已清理 worktree/分支"
		}
	}
	writeJSON(w, 200, map[string]any{"ok": true, "genid": req.GenID, "rejected": true, "cleanup": cleanupInfo})
}

// devLoopCleanup POST /api/dev/cleanup —— 仅清理 worktree 与分支（不合并）。
func (s *Server) devLoopCleanup(w http.ResponseWriter, r *http.Request) {
	root := s.devLoopRoot()
	if root == "" {
		writeErr(w, 500, "未找到项目根")
		return
	}
	var req devApprovalRequest
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if req.GenID <= 0 {
		writeErr(w, 400, "genid 必填")
		return
	}
	out, err := exec.Command("node", filepath.Join(root, "scripts", "dev-loop.mjs"), "cleanup", "--gen", fmt.Sprint(req.GenID), "--root", root, "--json").CombinedOutput()
	if err != nil {
		appendDevApprovalAudit(root, devApprovalAudit{TS: time.Now().Format(time.RFC3339), Action: "cleanup", GenID: req.GenID, OK: false, Detail: truncate(string(out), 300), Root: root})
		writeErr(w, 409, "cleanup 失败: "+truncate(string(out), 300))
		return
	}
	appendDevApprovalAudit(root, devApprovalAudit{TS: time.Now().Format(time.RFC3339), Action: "cleanup", GenID: req.GenID, OK: true, Root: root})
	writeJSON(w, 200, map[string]any{"ok": true, "genid": req.GenID, "cleanup": strings.TrimSpace(string(out))})
}
