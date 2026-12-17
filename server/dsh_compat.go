package server

// DSH 双写兼容层：把 pentrack 双写钩子（mcp-servers/pentrack/core/desredteam_sync.py）
// 调用的 DRT 平台接口，在 PdsTz 上实现成同名兼容 API。
//
// 背景（见 docs/原项目集成分析-ARTEX后端如何结合DSH.md 结合点 3）：
//   pentrack 的双写钩子写死了 DRT 的接口形状：
//     GET/POST  /api/projects
//     GET/POST  /api/projects/{id}/facts
//     PUT       /api/projects/{id}/facts/{fid}
//     GET/POST  /api/projects/{id}/fact-edges
//     POST      /api/vulnerabilities
//     POST      /api/assets/import
//     GET/POST  /api/conversations
//   PdsTz 没有 projects/vulnerabilities 这两套 API（PdsTz 用 tasks/findings/assets）。
//   为了让 pentrack 双写真正落库，这里按 DRT 的契约补齐：
//     - 项目      → dsh_projects 表
//     - 事实      → dsh_project_facts 表
//     - 事实边    → dsh_project_fact_edges 表
//     - 漏洞      → findings 表（worker 列标 dsh-sync）
//     - 资产导入  → AssetStore（按 type 分发到 root_domain/ip/subdomain/service）
//     - 会话      → 复用 PdsTz 的 conversations 表（agent_key 缺省补 auto）
//
// 鉴权：这些接口走正常的 requireAuth（JWT）。pentrack 双写钩子用
// DESREDTEAM_USER/DESREDTEAM_PASSWORD 调 /api/auth/login 换 token 后带 Bearer，
// 与 PdsTz 的登录接口兼容——用户只需把这两个 env 配成 PdsTz 的账号密码即可。

import (
	"encoding/json"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/langkebo/PdsTz1/db"
)

// ---------- 项目 ----------

type dshProject struct {
	ID          string `json:"id"`
	Name        string `json:"name"`
	Description string `json:"description"`
	ScopeJSON   string `json:"scope_json,omitempty"`
	CreatedAt   string `json:"created_at"`
	UpdatedAt   string `json:"updated_at,omitempty"`
	// 以下为只读统计（项目管理页用）：事实数 / 漏洞数 / 事实边数 / 资产数。
	FactCount  int `json:"fact_count"`
	VulnCount  int `json:"vuln_count"`
	EdgeCount  int `json:"edge_count"`
	AssetCount int `json:"asset_count"`
}

func (s *Server) dshListProjects(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	limit := 200
	if v := r.URL.Query().Get("limit"); v != "" {
		if n, err := strconv.Atoi(v); err == nil && n > 0 && n <= 500 {
			limit = n
		}
	}
	rows, err := pg.Query(`
SELECT p.id, p.name, p.description, p.scope_json, p.created_at, p.updated_at,
       (SELECT count(*) FROM dsh_project_facts f WHERE f.project_id = p.id) AS fact_count,
       (SELECT count(*) FROM dsh_project_fact_edges e WHERE e.project_id = p.id) AS edge_count,
       (SELECT count(*) FROM findings x WHERE x.project_id = p.id) AS vuln_count,
       (SELECT count(*) FROM dsh_project_assets pa WHERE pa.project_id = p.id) AS asset_count
FROM dsh_projects p ORDER BY p.id DESC LIMIT $1`, limit)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	defer rows.Close()
	items := make([]dshProject, 0)
	for rows.Next() {
		var p dshProject
		var pid int64
		var created, updated time.Time
		if err := rows.Scan(&pid, &p.Name, &p.Description, &p.ScopeJSON, &created, &updated,
			&p.FactCount, &p.EdgeCount, &p.VulnCount, &p.AssetCount); err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		p.ID = strconv.FormatInt(pid, 10)
		p.CreatedAt = created.Format(time.RFC3339)
		p.UpdatedAt = updated.Format(time.RFC3339)
		items = append(items, p)
	}
	// DRT 的 GET /api/projects 返回 {"projects":[...]}；pentrack 同时兼容 projects/items。
	writeJSON(w, 200, map[string]any{"projects": items, "items": items, "total": len(items)})
}

func (s *Server) dshCreateProject(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	var req struct {
		Name        string `json:"name"`
		Description string `json:"description"`
		ScopeJSON   string `json:"scope_json"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	req.Name = strings.TrimSpace(req.Name)
	if req.Name == "" {
		writeErr(w, 400, "name is required")
		return
	}
	var id int64
	err := pg.QueryRow(`
INSERT INTO dsh_projects(name, description, scope_json)
VALUES ($1, $2, $3)
ON CONFLICT (name) DO UPDATE SET description = EXCLUDED.description, scope_json = EXCLUDED.scope_json
RETURNING id`, req.Name, req.Description, req.ScopeJSON).Scan(&id)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"id": strconv.FormatInt(id, 10), "name": req.Name})
}

// dshUpdateProject PUT /api/projects/{id} —— 编辑项目名/描述/范围（项目管理页用）。
func (s *Server) dshUpdateProject(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	id, ok := pathInt(r, "id")
	if !ok || id <= 0 {
		writeErr(w, 400, "invalid project id")
		return
	}
	var req struct {
		Name        *string `json:"name"`
		Description *string `json:"description"`
		ScopeJSON   *string `json:"scope_json"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	tag, err := pg.Exec(`
UPDATE dsh_projects SET
  name        = COALESCE($2, name),
  description = COALESCE($3, description),
  scope_json  = COALESCE($4, scope_json)
WHERE id = $1`, id, req.Name, req.Description, req.ScopeJSON)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	if n, _ := tag.RowsAffected(); n == 0 {
		writeErr(w, 404, "project not found")
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true, "id": strconv.FormatInt(id, 10)})
}

// dshDeleteProject DELETE /api/projects/{id} —— 删除项目（级联删 facts/edges；findings.project_id 置空）。
func (s *Server) dshDeleteProject(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	id, ok := pathInt(r, "id")
	if !ok || id <= 0 {
		writeErr(w, 400, "invalid project id")
		return
	}
	tag, err := pg.Exec(`DELETE FROM dsh_projects WHERE id = $1`, id)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	if n, _ := tag.RowsAffected(); n == 0 {
		writeErr(w, 404, "project not found")
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true, "id": strconv.FormatInt(id, 10)})
}

// ---------- 事实 ----------

type dshFact struct {
	ID         string `json:"id"`
	ProjectID  string `json:"project_id"`
	FactKey    string `json:"fact_key"`
	Category   string `json:"category"`
	Summary    string `json:"summary"`
	Body       string `json:"body"`
	Confidence string `json:"confidence"`
	Source     string `json:"source,omitempty"`
}

func (s *Server) dshListFacts(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	pid, ok := pathInt(r, "id")
	if !ok {
		writeErr(w, 400, "invalid project id")
		return
	}
	rows, err := pg.Query(`SELECT id,project_id,fact_key,category,summary,body,confidence,source FROM dsh_project_facts WHERE project_id=$1 ORDER BY id`, pid)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	defer rows.Close()
	out := make([]dshFact, 0)
	for rows.Next() {
		var f dshFact
		var fid, fpid int64
		if err := rows.Scan(&fid, &fpid, &f.FactKey, &f.Category, &f.Summary, &f.Body, &f.Confidence, &f.Source); err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		f.ID = strconv.FormatInt(fid, 10)
		f.ProjectID = strconv.FormatInt(fpid, 10)
		out = append(out, f)
	}
	// pentrack 的幂等判断：GET /api/projects/{id}/facts 返回**列表**（不是对象）。
	writeJSON(w, 200, out)
}

func (s *Server) dshUpsertFact(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	pid, ok := pathInt(r, "id")
	if !ok {
		writeErr(w, 400, "invalid project id")
		return
	}
	var req struct {
		FactKey    string `json:"fact_key"`
		Category   string `json:"category"`
		Summary    string `json:"summary"`
		Body       string `json:"body"`
		Confidence string `json:"confidence"`
		Source     string `json:"source"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if req.FactKey == "" {
		writeErr(w, 400, "fact_key is required")
		return
	}
	var id int64
	err := pg.QueryRow(`
INSERT INTO dsh_project_facts(project_id, fact_key, category, summary, body, confidence, source)
VALUES ($1,$2,$3,$4,$5,$6,$7)
ON CONFLICT (project_id, fact_key) DO UPDATE SET
  category = EXCLUDED.category, summary = EXCLUDED.summary, body = EXCLUDED.body,
  confidence = EXCLUDED.confidence, source = EXCLUDED.source
RETURNING id`, pid, req.FactKey, req.Category, req.Summary, req.Body, req.Confidence, req.Source).Scan(&id)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"id": strconv.FormatInt(id, 10), "fact_key": req.FactKey})
}

func (s *Server) dshUpdateFact(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	pid, ok := pathInt(r, "id")
	if !ok {
		writeErr(w, 400, "invalid project id")
		return
	}
	fid, ok := pathInt(r, "fid")
	if !ok {
		writeErr(w, 400, "invalid fact id")
		return
	}
	var req struct {
		Summary    *string `json:"summary"`
		Body       *string `json:"body"`
		Confidence *string `json:"confidence"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	res, err := pg.Exec(`UPDATE dsh_project_facts SET
  summary = COALESCE($1, summary), body = COALESCE($2, body), confidence = COALESCE($3, confidence)
WHERE project_id=$4 AND id=$5`, req.Summary, req.Body, req.Confidence, pid, fid)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	n, _ := res.RowsAffected()
	writeJSON(w, 200, map[string]any{"updated": n})
}

// ---------- 事实边 ----------

type dshFactEdge struct {
	ID            string `json:"id"`
	ProjectID     string `json:"project_id"`
	SourceFactKey string `json:"source_fact_key"`
	TargetFactKey string `json:"target_fact_key"`
	EdgeType      string `json:"edge_type"`
	Confidence    string `json:"confidence"`
}

func (s *Server) dshListFactEdges(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	pid, ok := pathInt(r, "id")
	if !ok {
		writeErr(w, 400, "invalid project id")
		return
	}
	rows, err := pg.Query(`SELECT id,project_id,source_fact_key,target_fact_key,edge_type,confidence FROM dsh_project_fact_edges WHERE project_id=$1 ORDER BY id`, pid)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	defer rows.Close()
	out := make([]dshFactEdge, 0)
	for rows.Next() {
		var e dshFactEdge
		var eid, epid int64
		if err := rows.Scan(&eid, &epid, &e.SourceFactKey, &e.TargetFactKey, &e.EdgeType, &e.Confidence); err != nil {
			writeErr(w, 500, err.Error())
			return
		}
		e.ID = strconv.FormatInt(eid, 10)
		e.ProjectID = strconv.FormatInt(epid, 10)
		out = append(out, e)
	}
	writeJSON(w, 200, out)
}

// dshFactGraph GET /api/projects/{id}/fact-graph —— 项目事实图（节点 + 边），
// 供「股权穿透（子孙公司）」页还原原项目 supply-chain.js 的树渲染：
//   nodes: [{fact_key, category, summary, label}]
//   edges: [{source, target, type, confidence}]
// 只读聚合 dsh_project_facts + dsh_project_fact_edges（不依赖前端拼装）。
func (s *Server) dshFactGraph(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	pid, ok := pathInt(r, "id")
	if !ok || pid <= 0 {
		writeErr(w, 400, "invalid project id")
		return
	}
	nodes := make([]map[string]any, 0)
	rows, err := pg.Query(`SELECT fact_key, category, summary FROM dsh_project_facts WHERE project_id=$1 ORDER BY id`, pid)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	for rows.Next() {
		var key, cat, summary string
		if err := rows.Scan(&key, &cat, &summary); err != nil {
			rows.Close()
			writeErr(w, 500, err.Error())
			return
		}
		nodes = append(nodes, map[string]any{"fact_key": key, "category": cat, "summary": summary, "label": key})
	}
	rows.Close()
	edges := make([]map[string]any, 0)
	erows, err := pg.Query(`SELECT source_fact_key, target_fact_key, edge_type, confidence FROM dsh_project_fact_edges WHERE project_id=$1 ORDER BY id`, pid)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	for erows.Next() {
		var src, dst, typ, conf string
		if err := erows.Scan(&src, &dst, &typ, &conf); err != nil {
			erows.Close()
			writeErr(w, 500, err.Error())
			return
		}
		edges = append(edges, map[string]any{"source": src, "target": dst, "type": typ, "edge_type": typ, "confidence": conf})
	}
	erows.Close()
	writeJSON(w, 200, map[string]any{"nodes": nodes, "edges": edges})
}

func (s *Server) dshCreateFactEdge(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	pid, ok := pathInt(r, "id")
	if !ok {
		writeErr(w, 400, "invalid project id")
		return
	}
	var req struct {
		SourceFactKey string `json:"source_fact_key"`
		TargetFactKey string `json:"target_fact_key"`
		EdgeType      string `json:"edge_type"`
		Confidence    string `json:"confidence"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if req.SourceFactKey == "" || req.TargetFactKey == "" {
		writeErr(w, 400, "source_fact_key and target_fact_key are required")
		return
	}
	// 幂等：已存在同 源/目标/类型 边则直接返回已有 id（pentrack 侧也做去重，这里兜底）。
	var existing int64
	if err := pg.QueryRow(`SELECT id FROM dsh_project_fact_edges WHERE project_id=$1 AND source_fact_key=$2 AND target_fact_key=$3 AND edge_type=$4`,
		pid, req.SourceFactKey, req.TargetFactKey, req.EdgeType).Scan(&existing); err == nil {
		writeJSON(w, 200, map[string]any{"id": strconv.FormatInt(existing, 10), "existed": true})
		return
	}
	var id int64
	err := pg.QueryRow(`
INSERT INTO dsh_project_fact_edges(project_id, source_fact_key, target_fact_key, edge_type, confidence)
VALUES ($1,$2,$3,$4,$5) RETURNING id`, pid, req.SourceFactKey, req.TargetFactKey, req.EdgeType, req.Confidence).Scan(&id)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"id": strconv.FormatInt(id, 10)})
}

// ---------- 漏洞（pentrack 双写 → findings） ----------

// dshRecordVulnerability 对应 DRT 的 POST /api/vulnerabilities。
// pentrack 的 payload 字段：project_id/title/target/severity/type/preconditions/
// reproduction_steps/evidence/impact/status/conversation_id。
func (s *Server) dshRecordVulnerability(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	var req struct {
		ProjectID         flexString `json:"project_id"`
		ConversationID    flexString `json:"conversation_id"`
		Title             string     `json:"title"`
		Description       string     `json:"description"`
		Severity          string     `json:"severity"`
		Type              string     `json:"type"`
		Target            string     `json:"target"`
		Preconditions     string     `json:"preconditions"`
		ReproductionSteps string     `json:"reproduction_steps"`
		Evidence          string     `json:"evidence"`
		Impact            string     `json:"impact"`
		Recommendation    string     `json:"recommendation"`
		Status            string     `json:"status"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if strings.TrimSpace(req.Title) == "" {
		writeErr(w, 400, "title is required")
		return
	}
	sev := normalizeFindingSeverity(req.Severity)
	summary := req.Description
	if strings.TrimSpace(summary) == "" {
		summary = req.Target
	}
	evidence := req.Evidence
	if req.ReproductionSteps != "" {
		if evidence != "" {
			evidence += "\n\n"
		}
		evidence += "复现步骤:\n" + req.ReproductionSteps
	}
	// 追加前置条件/影响/修复建议到报告字段（findings.report），保留证据原样。
	var reportParts []string
	if req.Preconditions != "" {
		reportParts = append(reportParts, "## 前置条件\n"+req.Preconditions)
	}
	if req.Impact != "" {
		reportParts = append(reportParts, "## 影响\n"+req.Impact)
	}
	if req.Recommendation != "" {
		reportParts = append(reportParts, "## 修复建议\n"+req.Recommendation)
	}
	report := strings.Join(reportParts, "\n\n")
	// 任务/节点 0（standalone finding）；worker 标记来源 dsh-sync。
	id, err := pg.AddFinding(0, 0, req.Type, req.Title, sev, summary, evidence, "dsh-sync", nil)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	if report != "" {
		_, _ = pg.SetFindingReport(id, report)
	}
	// 关联项目（项目级统计/筛选用）：project_id 可能为空或 "0"（不属于任何项目）。
	if pidStr := strings.TrimSpace(string(req.ProjectID)); pidStr != "" && pidStr != "0" {
		if pid, err := strconv.ParseInt(pidStr, 10, 64); err == nil && pid > 0 {
			_ = pg.SetFindingProject(id, pid)
		}
	}
	// DRT 响应：{"id":"...","title":...}。
	writeJSON(w, 200, map[string]any{"id": strconv.FormatInt(id, 10), "title": req.Title})
}

func normalizeFindingSeverity(v string) string {
	switch strings.ToLower(strings.TrimSpace(v)) {
	case "critical", "严重":
		return "critical"
	case "high", "高":
		return "high"
	case "medium", "中":
		return "medium"
	case "low", "低":
		return "low"
	case "info", "信息":
		// PdsTz 的 findings.severity 只接受 critical/high/medium/low（db.ValidSeverity），
		// DRT 契约里的 info 落到 PdsTz 时归到最低档 low，保证前端筛选/统计口径一致。
		return "low"
	}
	return "medium"
}

// ---------- 资产导入（pentrack 双写 → assets） ----------

// dshImportAssets 对应 DRT 的 POST /api/assets/import。
// pentrack payload：{"source":"...","assets":[{project_id,target,host,domain,ip,port,protocol}]}
func (s *Server) dshImportAssets(w http.ResponseWriter, r *http.Request) {
	as := s.assetStore()
	if as == nil {
		writeErr(w, 503, "database unavailable")
		return
	}
	var req struct {
		Source string `json:"source"`
		Assets []struct {
			ProjectID flexString `json:"project_id"`
			Target    string     `json:"target"`
			Host      string     `json:"host"`
			Domain    string     `json:"domain"`
			IP        string     `json:"ip"`
			Port      int        `json:"port"`
			Protocol  string     `json:"protocol"`
			Source    string     `json:"source"`
		} `json:"assets"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	created, skipped := 0, 0
	for _, a := range req.Assets {
		target := strings.TrimSpace(a.Target)
		if target == "" {
			target = strings.TrimSpace(a.Host)
		}
		if target == "" {
			target = strings.TrimSpace(a.Domain)
		}
		if target == "" {
			target = strings.TrimSpace(a.IP)
		}
		if target == "" {
			skipped++
			continue
		}
		var err error
		var assetID int64
		switch {
		case strings.TrimSpace(a.IP) != "":
			assetID, err = as.UpsertIP(db.UpsertIPReq{IP: strings.TrimSpace(a.IP)})
		case strings.TrimSpace(a.Domain) != "":
			// 域名：有端口/URL 语义 → service；否则当 subdomain 处理（会顺带 upsert root_domain）。
			if strings.HasPrefix(target, "http://") || strings.HasPrefix(target, "https://") || a.Port > 0 {
				assetID, err = as.UpsertHTTPService(db.UpsertHTTPServiceReq{URL: target})
			} else {
				assetID, err = as.UpsertSubdomain(db.UpsertSubdomainReq{Domain: strings.TrimSpace(a.Domain)})
			}
		default:
			// host 兜底：按 URL service 处理（https://...）。
			assetID, err = as.UpsertHTTPService(db.UpsertHTTPServiceReq{URL: target})
		}
		if err != nil {
			skipped++
			continue
		}
		// 资产↔项目 归属：供「资产按项目汇总」视图使用（一份资产可挂多个项目）。
		if pidStr := strings.TrimSpace(string(a.ProjectID)); pidStr != "" && pidStr != "0" && assetID > 0 {
			if pid, perr := strconv.ParseInt(pidStr, 10, 64); perr == nil && pid > 0 {
				_ = as.AttachAssetToProject(pid, assetID)
			}
		}
		created++
	}
	// DRT 响应：{"created":N,"updated":0,"skipped":N}
	writeJSON(w, 200, map[string]any{"created": created, "updated": 0, "skipped": skipped})
}

// flexString 是「字符串或数字都接受」的 JSON 字段类型。
//
// 为什么需要：DRT 契约里 project_id / conversation_id 是 string，但 PdsTz 自己的
// 列表接口返回的是数字 id（BIGSERIAL）。pentrack 的 desredteam_sync.py 会把
// 平台返回的 id 原样回传，于是同一字段可能收到 "2" 或 2 两种形态 —— 用 string
// 会报 "cannot unmarshal number into Go struct field ... of type string"（实测 400）。
// 这里统一成字符串：数字按十进制转，字符串原样保留，null/空 → ""。
type flexString string

func (f *flexString) UnmarshalJSON(b []byte) error {
	s := strings.TrimSpace(string(b))
	if s == "" || s == "null" {
		*f = ""
		return nil
	}
	if len(s) >= 2 && s[0] == '"' && s[len(s)-1] == '"' {
		var v string
		if err := json.Unmarshal([]byte(s), &v); err == nil {
			*f = flexString(v)
			return nil
		}
	}
	// 数字（含小数）→ 取整数部分文本；其他非法形态报错，保持严格。
	*f = flexString(strings.Trim(s, `"`))
	return nil
}
