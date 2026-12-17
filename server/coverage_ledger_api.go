package server

// 覆盖台账 HTTP 接口（对照 DSH 插件 dsh-drt-coverage 的工具面）：
//   GET  /api/coverage/overview          所有项目概览
//   GET  /api/coverage/status?project=   某项目覆盖度（by_type/by_group/证据可校验率），?verify=1 重算
//   GET  /api/coverage/report?project=   某项目 Markdown 报告
//   POST /api/coverage/import            {project,source,group,assets:[...]}
//   POST /api/coverage/mark              {project,targets,status,result,evidence,note,evidence_file}
// 数据落 coverage_assets / coverage_tests 表（见 db/coverage_ledger.go）。

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"

	"github.com/langkebo/PdsTz1/db"
)

func (s *Server) coverageLedgerStore(w http.ResponseWriter) *db.CoverageLedgerStore {
	as := s.assetStore()
	if as == nil {
		writeErr(w, 503, "database unavailable")
		return nil
	}
	return as.CoverageLedger()
}

func (s *Server) coverageOverview(w http.ResponseWriter, r *http.Request) {
	lg := s.coverageLedgerStore(w)
	if lg == nil {
		return
	}
	ps, err := lg.CoverageProjects()
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"projects": ps})
}

func (s *Server) coverageStatus(w http.ResponseWriter, r *http.Request) {
	lg := s.coverageLedgerStore(w)
	if lg == nil {
		return
	}
	q := r.URL.Query()
	project := strings.TrimSpace(q.Get("project"))
	if project == "" {
		s.coverageOverview(w, r)
		return
	}
	sum, err := lg.CoverageSummary(project)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	out := map[string]any{"summary": sum}
	if v := strings.TrimSpace(q.Get("verify")); v == "1" || strings.EqualFold(v, "true") {
		if ver, err := lg.CoverageVerify(project); err == nil {
			out["verify"] = ver
		}
	}
	writeJSON(w, 200, out)
}

func (s *Server) coverageReport(w http.ResponseWriter, r *http.Request) {
	lg := s.coverageLedgerStore(w)
	if lg == nil {
		return
	}
	q := r.URL.Query()
	project := strings.TrimSpace(q.Get("project"))
	if project == "" {
		writeErr(w, 400, "project is required")
		return
	}
	verify := strings.TrimSpace(q.Get("verify"))
	md, err := lg.CoverageReport(project, verify == "1" || strings.EqualFold(verify, "true"))
	if err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"project": project, "markdown": md})
}

func (s *Server) coverageImport(w http.ResponseWriter, r *http.Request) {
	lg := s.coverageLedgerStore(w)
	if lg == nil {
		return
	}
	var req struct {
		Project string            `json:"project"`
		Source  string            `json:"source"`
		Group   string            `json:"group"`
		Assets  []json.RawMessage `json:"assets"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if strings.TrimSpace(req.Project) == "" {
		writeErr(w, 400, "project is required")
		return
	}
	items := make([]db.LedgerAssetInput, 0, len(req.Assets))
	for _, raw := range req.Assets {
		var str string
		if err := json.Unmarshal(raw, &str); err == nil {
			items = append(items, db.LedgerAssetInput{Value: str})
			continue
		}
		var it db.LedgerAssetInput
		if err := json.Unmarshal(raw, &it); err == nil {
			items = append(items, it)
		}
	}
	added, dup, err := lg.CoverageImport(req.Project, req.Source, req.Group, items)
	if err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	sum, _ := lg.CoverageSummary(req.Project)
	writeJSON(w, 200, map[string]any{"added": added, "dup": dup, "summary": sum})
}

func (s *Server) coverageMark(w http.ResponseWriter, r *http.Request) {
	lg := s.coverageLedgerStore(w)
	if lg == nil {
		return
	}
	var req struct {
		Project      string              `json:"project"`
		Targets      []string            `json:"targets"`
		Status       string              `json:"status"`
		Result       string              `json:"result"`
		Evidence     string              `json:"evidence"`
		EvidenceFile []string            `json:"evidence_file"`
		Note         string              `json:"note"`
		Evidences    []db.LedgerEvidence `json:"-"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if strings.TrimSpace(req.Project) == "" {
		writeErr(w, 400, "project is required")
		return
	}
	var evs []db.LedgerEvidence
	var errs []string
	for _, f := range req.EvidenceFile {
		ev, err := db.HashEvidenceFile(f)
		if err != nil {
			errs = append(errs, f+": "+err.Error())
			continue
		}
		evs = append(evs, ev)
	}
	hit, miss, err := lg.CoverageMark(req.Project, req.Targets, req.Status, req.Result, req.Evidence, req.Note, evs)
	if err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	sum, _ := lg.CoverageSummary(req.Project)
	writeJSON(w, 200, map[string]any{"hit": hit, "miss": miss, "evidence_errors": errs, "summary": sum})
}

// coverageDeleteProject DELETE /api/coverage/projects/{project}
func (s *Server) coverageDeleteProject(w http.ResponseWriter, r *http.Request) {
	lg := s.coverageLedgerStore(w)
	if lg == nil {
		return
	}
	project := strings.TrimSpace(r.PathValue("project"))
	if project == "" {
		writeErr(w, 400, "project is required")
		return
	}
	n, err := lg.CoverageDeleteProject(project)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"deleted": n, "project": project})
}

// coverageNext GET /api/coverage/next?project=&limit=&type=&group=&include_blocked=1
func (s *Server) coverageNext(w http.ResponseWriter, r *http.Request) {
	lg := s.coverageLedgerStore(w)
	if lg == nil {
		return
	}
	q := r.URL.Query()
	project := strings.TrimSpace(q.Get("project"))
	if project == "" {
		writeErr(w, 400, "project is required")
		return
	}
	limit := 50
	if v, err := strconv.Atoi(q.Get("limit")); err == nil && v > 0 {
		limit = v
	}
	inc := q.Get("include_blocked") == "1" || strings.EqualFold(q.Get("include_blocked"), "true")
	assets, total, err := lg.CoverageNext(project, strings.TrimSpace(q.Get("type")), strings.TrimSpace(q.Get("group")), inc, limit)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"assets": assets, "total": total})
}
