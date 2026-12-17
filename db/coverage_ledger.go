package db

// 覆盖台账（coverage ledger）——对照 DSH 插件 dsh-drt-coverage（原项目 v0.1.0）：
//   - 资产清单是「分母」，测试记录是「分子」；导入资产 → 逐个标记 → 查未测 → 出报告。
//   - 落 PostgreSQL（coverage_assets / coverage_tests），工具面同名：
//       coverage_import / coverage_mark / coverage_status / coverage_next / coverage_report
//   - 证据哈希：evidence_file 落库时算 sha256，供事后校验；没有哈希的记录如实计为 unhashed。
//
// 状态机：untested → tested | blocked | skipped；blocked/skipped 必须带 note。
// 覆盖度只是参考：status 同时给出 by_type / by_group 分解，避免「域名 100%」掩盖「端点没测」。

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"
)

// CoverageLedgerStore 是覆盖台账的数据访问层（挂在 DB 上）。
type CoverageLedgerStore struct{ db *DB }

// CoverageLedger returns the coverage ledger store.
func (d *DB) CoverageLedger() *CoverageLedgerStore { return &CoverageLedgerStore{db: d} }

// CoverageLedger returns the coverage ledger store via AssetStore (agents hold *AssetStore).
func (s *AssetStore) CoverageLedger() *CoverageLedgerStore { return &CoverageLedgerStore{db: s.db} }

// LedgerAssetInput 是 coverage_import 的一条输入（裸字符串或 {type,value,group,note}）。
type LedgerAssetInput struct {
	Type  string `json:"type"`
	Value string `json:"value"`
	Group string `json:"group"`
	Note  string `json:"note"`
}

// LedgerEvidence 是一条证据附件的哈希绑定。
type LedgerEvidence struct {
	Path     string `json:"path"`
	Algo     string `json:"algo"`
	SHA256   string `json:"sha256,omitempty"`
	Bytes    int64  `json:"bytes"`
	MtimeMs  int64  `json:"mtime_ms"`
	HashedAt int64  `json:"hashed_at"`
	Skipped  string `json:"skipped,omitempty"`
}

// LedgerAsset 是台账里的一条资产（含测试次数）。
type LedgerAsset struct {
	ID        int64     `json:"id"`
	Project   string    `json:"project"`
	Type      string    `json:"type"`
	Value     string    `json:"value"`
	Group     string    `json:"group"`
	Note      string    `json:"note"`
	Source    string    `json:"source,omitempty"`
	Status    string    `json:"status"`
	Tests     int       `json:"tests"`
	CreatedAt time.Time `json:"created_at"`
	UpdatedAt time.Time `json:"updated_at"`
}

// LedgerTest 是一次测试记录（追加，不覆盖历史）。
type LedgerTest struct {
	ID        int64              `json:"id"`
	AssetID   int64              `json:"asset_id"`
	Status    string             `json:"status"`
	Result    string             `json:"result"`
	Evidence  string             `json:"evidence"`
	Note      string             `json:"note"`
	Evidences []LedgerEvidence `json:"evidences,omitempty"`
	At        time.Time          `json:"at"`
}

// LedgerBreakdown 是按类型/分组的计数与覆盖率。
type LedgerBreakdown struct {
	Total      int     `json:"total"`
	Tested     int     `json:"tested"`
	Blocked    int     `json:"blocked"`
	Skipped    int     `json:"skipped"`
	Untested   int     `json:"untested"`
	TestedRate float64 `json:"tested_rate"`
}

// LedgerSummary 是 coverage_status 的聚合结果。
type LedgerSummary struct {
	Project        string                       `json:"project"`
	Total          int                          `json:"total"`
	Tested         int                          `json:"tested"`
	Untested       int                          `json:"untested"`
	Blocked        int                          `json:"blocked"`
	Skipped        int                          `json:"skipped"`
	TestedRate     float64                      `json:"tested_rate"`
	ByType         map[string]LedgerBreakdown `json:"by_type"`
	ByGroup        map[string]LedgerBreakdown `json:"by_group"`
	Tests          int                          `json:"tests"`
	WithHash       int                          `json:"with_hash"`
	Unhashed       int                          `json:"unhashed"`
	Attachments    int                          `json:"attachments"`
	TooLarge       int                          `json:"too_large"`
	VerifiableRate float64                      `json:"verifiable_rate"`
}

// LedgerProjectOverview 是「列所有项目」时的一行。
type LedgerProjectOverview struct {
	Project    string  `json:"project"`
	Total      int     `json:"total"`
	Tested     int     `json:"tested"`
	Untested   int     `json:"untested"`
	Blocked    int     `json:"blocked"`
	Skipped    int     `json:"skipped"`
	TestedRate float64 `json:"tested_rate"`
	Tests      int     `json:"tests"`
	WithHash   int     `json:"with_hash"`
}

// LedgerVerifyBad 是证据校验异常的一条。
type LedgerVerifyBad struct {
	Asset    string `json:"asset"`
	State    string `json:"state"` // mismatch | missing
	Path     string `json:"path"`
	Expected string `json:"expected,omitempty"`
	Actual   string `json:"actual,omitempty"`
}

// LedgerVerifyResult 是 verify=true 时的重算结果。
type LedgerVerifyResult struct {
	OK       int                 `json:"ok"`
	Mismatch int                 `json:"mismatch"`
	Missing  int                 `json:"missing"`
	Unhashed int                 `json:"unhashed"`
	Bad      []LedgerVerifyBad `json:"bad,omitempty"`
}

var (
	reURL      = regexp.MustCompile(`(?i)^https?://`)
	reIPP      = regexp.MustCompile(`^\d{1,3}(\.\d{1,3}){3}:\d+$`)
	reIP       = regexp.MustCompile(`^\d{1,3}(\.\d{1,3}){3}$`)
	reDomain   = regexp.MustCompile(`(?i)^[a-z0-9._-]+\.[a-z]{2,}$`)
	reHostPort = regexp.MustCompile(`(?i)^[a-z0-9_.-]+:\d+$`)
)

// InferAssetType 按值形态推断资产类型（对应 DSH 插件 inferType）。
func InferAssetType(value string) string {
	v := strings.TrimSpace(value)
	switch {
	case v == "":
		return "unknown"
	case reURL.MatchString(v):
		return "url"
	case reIPP.MatchString(v):
		return "ip:port"
	case reIP.MatchString(v):
		return "ip"
	case reDomain.MatchString(v):
		return "domain"
	case strings.HasPrefix(v, "/"):
		return "endpoint"
	case reHostPort.MatchString(v):
		return "host:port"
	}
	return "other"
}

// NormalizeCoverageAsset 把裸字符串/对象规整成一条输入。
func NormalizeCoverageAsset(in LedgerAssetInput) LedgerAssetInput {
	out := LedgerAssetInput{
		Type:  strings.TrimSpace(in.Type),
		Value: strings.TrimSpace(in.Value),
		Group: strings.TrimSpace(in.Group),
		Note:  strings.TrimSpace(in.Note),
	}
	if out.Type == "" {
		out.Type = InferAssetType(out.Value)
	}
	return out
}

func coverageKey(typ, value string) string { return typ + ":" + value }

func rateOf(total, tested int) float64 {
	if total == 0 {
		return 0
	}
	return float64(int(float64(tested)/float64(total)*1000+0.5)) / 10
}

// CoverageImport 批量导入资产（幂等：按 project+type+value 去重，不覆盖已有测试记录）。
func (s *CoverageLedgerStore) CoverageImport(project, source, group string, items []LedgerAssetInput) (added, dup int, err error) {
	project = strings.TrimSpace(project)
	if project == "" {
		return 0, 0, fmt.Errorf("project 必填")
	}
	tx, err := s.db.Begin()
	if err != nil {
		return 0, 0, err
	}
	defer tx.Rollback()
	for _, raw := range items {
		a := NormalizeCoverageAsset(raw)
		if a.Value == "" {
			continue
		}
		if a.Group == "" {
			a.Group = strings.TrimSpace(group)
		}
		res, err := tx.Exec(`
INSERT INTO coverage_assets(project, type, value, group_name, note, source, status)
VALUES ($1,$2,$3,$4,$5,$6,'untested')
ON CONFLICT (project, type, value) DO NOTHING`, project, a.Type, a.Value, a.Group, a.Note, strings.TrimSpace(source))
		if err != nil {
			return 0, 0, err
		}
		if n, _ := res.RowsAffected(); n > 0 {
			added++
		} else {
			dup++
		}
	}
	if err := tx.Commit(); err != nil {
		return 0, 0, err
	}
	return added, dup, nil
}

// CoverageMark 标记若干资产的状态（追加一条测试记录）。返回命中/未找到的资产值。
func (s *CoverageLedgerStore) CoverageMark(project string, targets []string, status, result, evidence, note string, evidences []LedgerEvidence) (hit, miss []string, err error) {
	project = strings.TrimSpace(project)
	if project == "" {
		return nil, nil, fmt.Errorf("project 必填")
	}
	if status != "tested" && status != "blocked" && status != "skipped" {
		return nil, nil, fmt.Errorf("status 必须是 tested/blocked/skipped（收到 %s）", status)
	}
	if (status == "blocked" || status == "skipped") && strings.TrimSpace(note) == "" {
		return nil, nil, fmt.Errorf("status=%s 必须提供 note（为什么被挡/跳过）——否则等于没测", status)
	}
	evJSON, _ := json.Marshal(evidences)
	if evidences == nil {
		evJSON = []byte("[]")
	}
	tx, err := s.db.Begin()
	if err != nil {
		return nil, nil, err
	}
	defer tx.Rollback()
	for _, raw := range targets {
		val := strings.TrimSpace(raw)
		if val == "" {
			continue
		}
		// 先精确匹配（type:value 或 value）；没有再退回后缀模糊（如 example.com 命中 https://app.example.com）。
		findIDs := func(query string) ([]int64, error) {
			rows, err := tx.Query(query, project, val)
			if err != nil {
				return nil, err
			}
			defer rows.Close()
			var ids []int64
			for rows.Next() {
				var id int64
				if err := rows.Scan(&id); err == nil {
					ids = append(ids, id)
				}
			}
			return ids, rows.Err()
		}
		ids, err := findIDs(`
SELECT id FROM coverage_assets WHERE project=$1 AND (type||':'||value = $2 OR value = $2) ORDER BY id`)
		if err != nil {
			return nil, nil, err
		}
		if len(ids) == 0 {
			ids, err = findIDs(`
SELECT id FROM coverage_assets WHERE project=$1 AND (value LIKE '%/'||$2 OR value LIKE '%'||$2) ORDER BY id`)
			if err != nil {
				return nil, nil, err
			}
		}
		if len(ids) == 0 {
			miss = append(miss, val)
			continue
		}
		for _, id := range ids {
			if _, err := tx.Exec(`UPDATE coverage_assets SET status=$2, updated_at=now() WHERE id=$1`, id, status); err != nil {
				return nil, nil, err
			}
			if _, err := tx.Exec(`
INSERT INTO coverage_tests(asset_id, status, result, evidence, note, evidences)
VALUES ($1,$2,$3,$4,$5,$6::jsonb)`, id, status, result, evidence, note, string(evJSON)); err != nil {
				return nil, nil, err
			}
			var value string
			_ = tx.QueryRow(`SELECT value FROM coverage_assets WHERE id=$1`, id).Scan(&value)
			hit = append(hit, value)
		}
	}
	if err := tx.Commit(); err != nil {
		return nil, nil, err
	}
	return hit, miss, nil
}

// CoverageAssets 列出项目下资产（可选状态/类型/分组过滤）。
func (s *CoverageLedgerStore) CoverageAssets(project, status, typ, group string, limit, offset int) ([]LedgerAsset, int, error) {
	project = strings.TrimSpace(project)
	where := []string{"a.project = $1"}
	args := []any{project}
	if status != "" {
		args = append(args, status)
		where = append(where, fmt.Sprintf("a.status = $%d", len(args)))
	}
	if typ != "" {
		args = append(args, typ)
		where = append(where, fmt.Sprintf("a.type = $%d", len(args)))
	}
	if group != "" {
		args = append(args, group)
		where = append(where, fmt.Sprintf("a.group_name = $%d", len(args)))
	}
	cond := strings.Join(where, " AND ")
	var total int
	if err := s.db.QueryRow(`SELECT count(*) FROM coverage_assets a WHERE `+cond, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	if limit <= 0 {
		limit = 200
	}
	if offset < 0 {
		offset = 0
	}
	q := `SELECT a.id, a.project, a.type, a.value, a.group_name, a.note, a.source, a.status,
       (SELECT count(*) FROM coverage_tests t WHERE t.asset_id = a.id), a.created_at, a.updated_at
FROM coverage_assets a WHERE ` + cond + ` ORDER BY a.type, a.value LIMIT $` + fmt.Sprint(len(args)+1) + ` OFFSET $` + fmt.Sprint(len(args)+2)
	args = append(args, limit, offset)
	rows, err := s.db.Query(q, args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	out := make([]LedgerAsset, 0)
	for rows.Next() {
		var a LedgerAsset
		if err := rows.Scan(&a.ID, &a.Project, &a.Type, &a.Value, &a.Group, &a.Note, &a.Source, &a.Status, &a.Tests, &a.CreatedAt, &a.UpdatedAt); err != nil {
			return nil, 0, err
		}
		out = append(out, a)
	}
	return out, total, rows.Err()
}

// CoverageProjects 列出所有项目概览。
func (s *CoverageLedgerStore) CoverageProjects() ([]LedgerProjectOverview, error) {
	rows, err := s.db.Query(`
SELECT a.project, count(*),
       count(*) FILTER (WHERE a.status='tested'),
       count(*) FILTER (WHERE a.status='untested'),
       count(*) FILTER (WHERE a.status='blocked'),
       count(*) FILTER (WHERE a.status='skipped')
FROM coverage_assets a GROUP BY a.project ORDER BY a.project`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]LedgerProjectOverview, 0)
	for rows.Next() {
		var p LedgerProjectOverview
		if err := rows.Scan(&p.Project, &p.Total, &p.Tested, &p.Untested, &p.Blocked, &p.Skipped); err != nil {
			return nil, err
		}
		p.TestedRate = rateOf(p.Total, p.Tested)
		// tests / with_hash
		_ = s.db.QueryRow(`
SELECT count(*), count(*) FILTER (WHERE jsonb_array_length(COALESCE(t.evidences,'[]'::jsonb)) > 0)
FROM coverage_tests t JOIN coverage_assets a ON a.id = t.asset_id WHERE a.project=$1`, p.Project).Scan(&p.Tests, &p.WithHash)
		out = append(out, p)
	}
	return out, rows.Err()
}

// LedgerSummary 聚合某项目的覆盖度（by_type / by_group / 证据可校验率）。
func (s *CoverageLedgerStore) CoverageSummary(project string) (*LedgerSummary, error) {
	project = strings.TrimSpace(project)
	sum := &LedgerSummary{Project: project, ByType: map[string]LedgerBreakdown{}, ByGroup: map[string]LedgerBreakdown{}}
	assets, _, err := s.CoverageAssets(project, "", "", "", 100000, 0)
	if err != nil {
		return nil, err
	}
	if len(assets) == 0 {
		return sum, nil
	}
	add := func(m map[string]LedgerBreakdown, key string, st string) {
		if key == "" {
			key = "(未分组)"
		}
		b := m[key]
		b.Total++
		switch st {
		case "tested":
			b.Tested++
		case "blocked":
			b.Blocked++
		case "skipped":
			b.Skipped++
		default:
			b.Untested++
		}
		m[key] = b
	}
	for _, a := range assets {
		sum.Total++
		switch a.Status {
		case "tested":
			sum.Tested++
		case "blocked":
			sum.Blocked++
		case "skipped":
			sum.Skipped++
		default:
			sum.Untested++
		}
		add(sum.ByType, a.Type, a.Status)
		add(sum.ByGroup, a.Group, a.Status)
	}
	for k, b := range sum.ByType {
		b.TestedRate = rateOf(b.Total, b.Tested)
		sum.ByType[k] = b
	}
	for k, b := range sum.ByGroup {
		b.TestedRate = rateOf(b.Total, b.Tested)
		sum.ByGroup[k] = b
	}
	sum.TestedRate = rateOf(sum.Total, sum.Tested)

	// 证据统计：遍历测试记录的 evidences。
	rows, err := s.db.Query(`
SELECT t.evidences FROM coverage_tests t JOIN coverage_assets a ON a.id=t.asset_id WHERE a.project=$1`, project)
	if err == nil {
		for rows.Next() {
			var raw []byte
			if err := rows.Scan(&raw); err != nil {
				continue
			}
			var evs []LedgerEvidence
			_ = json.Unmarshal(raw, &evs)
			sum.Tests++
			hasHash := false
			for _, e := range evs {
				sum.Attachments++
				if e.SHA256 != "" {
					hasHash = true
				}
				if e.Skipped == "too_large" {
					sum.TooLarge++
				}
			}
			if hasHash {
				sum.WithHash++
			} else {
				sum.Unhashed++
			}
		}
		rows.Close()
	}
	if sum.Tests > 0 {
		sum.VerifiableRate = rateOf(sum.Tests, sum.WithHash)
	}
	return sum, nil
}

// CoverageNext 返回未测资产清单（includeBlocked=true 时把 blocked 也列出）。
func (s *CoverageLedgerStore) CoverageNext(project, typ, group string, includeBlocked bool, limit int) ([]LedgerAsset, int, error) {
	project = strings.TrimSpace(project)
	if limit <= 0 {
		limit = 20
	}
	if limit > 200 {
		limit = 200
	}
	statuses := []string{"untested"}
	if includeBlocked {
		statuses = append(statuses, "blocked")
	}
	where := []string{"a.project = $1", "a.status = ANY($2)"}
	args := []any{project, statuses}
	if typ != "" {
		args = append(args, typ)
		where = append(where, fmt.Sprintf("a.type = $%d", len(args)))
	}
	if group != "" {
		args = append(args, group)
		where = append(where, fmt.Sprintf("a.group_name = $%d", len(args)))
	}
	cond := strings.Join(where, " AND ")
	var total int
	if err := s.db.QueryRow(`SELECT count(*) FROM coverage_assets a WHERE `+cond, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	args = append(args, limit)
	q := `SELECT a.id, a.project, a.type, a.value, a.group_name, a.note, a.source, a.status,
       (SELECT count(*) FROM coverage_tests t WHERE t.asset_id = a.id), a.created_at, a.updated_at
FROM coverage_assets a WHERE ` + cond + ` ORDER BY a.type, a.value LIMIT $` + fmt.Sprint(len(args))
	rows, err := s.db.Query(q, args...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	out := make([]LedgerAsset, 0)
	for rows.Next() {
		var a LedgerAsset
		if err := rows.Scan(&a.ID, &a.Project, &a.Type, &a.Value, &a.Group, &a.Note, &a.Source, &a.Status, &a.Tests, &a.CreatedAt, &a.UpdatedAt); err != nil {
			return nil, 0, err
		}
		out = append(out, a)
	}
	return out, total, rows.Err()
}

// CoverageLastTests 返回每个资产最后一次测试记录（报告用）。
func (s *CoverageLedgerStore) CoverageLastTests(project string) (map[int64]LedgerTest, error) {
	rows, err := s.db.Query(`
SELECT DISTINCT ON (t.asset_id) t.id, t.asset_id, t.status, t.result, t.evidence, t.note, t.evidences, t.created_at
FROM coverage_tests t JOIN coverage_assets a ON a.id=t.asset_id WHERE a.project=$1
ORDER BY t.asset_id, t.created_at DESC, t.id DESC`, project)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[int64]LedgerTest{}
	for rows.Next() {
		var t LedgerTest
		var raw []byte
		if err := rows.Scan(&t.ID, &t.AssetID, &t.Status, &t.Result, &t.Evidence, &t.Note, &raw, &t.At); err != nil {
			return nil, err
		}
		_ = json.Unmarshal(raw, &t.Evidences)
		out[t.AssetID] = t
	}
	return out, rows.Err()
}

// CoverageVerify 逐条重算证据文件 sha256，找被改（mismatch）/丢失（missing）。
func (s *CoverageLedgerStore) CoverageVerify(project string) (*LedgerVerifyResult, error) {
	res := &LedgerVerifyResult{}
	assets, _, err := s.CoverageAssets(project, "", "", "", 100000, 0)
	if err != nil {
		return nil, err
	}
	byID := map[int64]LedgerAsset{}
	for _, a := range assets {
		byID[a.ID] = a
	}
	rows, err := s.db.Query(`
SELECT t.evidences, a.value FROM coverage_tests t JOIN coverage_assets a ON a.id=t.asset_id WHERE a.project=$1`, project)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	for rows.Next() {
		var raw []byte
		var assetLabel string
		var evs []LedgerEvidence
		if err := rows.Scan(&raw, &assetLabel); err != nil {
			continue
		}
		_ = json.Unmarshal(raw, &evs)
		for _, e := range evs {
			if e.SHA256 == "" {
				res.Unhashed++
				continue
			}
			actual, err := hashCoverageFile(e.Path)
			if err != nil {
				res.Missing++
				res.Bad = append(res.Bad, LedgerVerifyBad{Asset: assetLabel, State: "missing", Path: e.Path, Expected: e.SHA256})
				continue
			}
			if actual != e.SHA256 {
				res.Mismatch++
				res.Bad = append(res.Bad, LedgerVerifyBad{Asset: assetLabel, State: "mismatch", Path: e.Path, Expected: e.SHA256, Actual: actual})
				continue
			}
			res.OK++
		}
	}
	return res, rows.Err()
}

// CoverageTestEvidence 是一次证据文件的哈希绑定（供工具层在 mark 时调用）。
type LedgerEvidenceInput struct {
	Path string
}

var coverageEvidenceMaxBytes int64 = 64 * 1024 * 1024

func hashCoverageFile(p string) (string, error) {
	f, err := os.Open(p)
	if err != nil {
		return "", err
	}
	defer f.Close()
	h := sha256.New()
	if _, err := io.Copy(h, f); err != nil {
		return "", err
	}
	return hex.EncodeToString(h.Sum(nil)), nil
}

// HashEvidenceFile 对一个证据文件算 sha256 绑定（不存在返回错误，由调用方记 errors 不阻断）。
func HashEvidenceFile(p string) (LedgerEvidence, error) {
	abs, err := filepath.Abs(p)
	if err != nil {
		abs = p
	}
	st, err := os.Stat(abs)
	if err != nil {
		return LedgerEvidence{}, err
	}
	if st.IsDir() {
		return LedgerEvidence{}, fmt.Errorf("not_a_file")
	}
	ev := LedgerEvidence{
		Path:     abs,
		Algo:     "sha256",
		Bytes:    st.Size(),
		MtimeMs:  st.ModTime().UnixMilli(),
		HashedAt: time.Now().UnixMilli(),
	}
	if st.Size() > coverageEvidenceMaxBytes {
		ev.Skipped = "too_large"
		return ev, nil
	}
	sum, err := hashCoverageFile(abs)
	if err != nil {
		return LedgerEvidence{}, err
	}
	ev.SHA256 = sum
	return ev, nil
}

// CoverageReport 生成 Markdown 报告（对应 coverage_report 工具）。
func (s *CoverageLedgerStore) CoverageReport(project string, verify bool) (string, error) {
	sum, err := s.CoverageSummary(project)
	if err != nil {
		return "", err
	}
	if sum.Total == 0 {
		return "", fmt.Errorf("项目 %s 不存在（先 coverage_import 导入资产）", project)
	}
	assets, _, err := s.CoverageAssets(project, "", "", "", 100000, 0)
	if err != nil {
		return "", err
	}
	last, _ := s.CoverageLastTests(project)
	sort.Slice(assets, func(i, j int) bool {
		if assets[i].Type != assets[j].Type {
			return assets[i].Type < assets[j].Type
		}
		return assets[i].Value < assets[j].Value
	})
	var b strings.Builder
	fmt.Fprintf(&b, "# 资产覆盖报告：%s\n\n", project)
	fmt.Fprintf(&b, "- 总资产：**%d**\n- 已测：**%d**\n- 未测：**%d**\n- 阻塞：%d / 跳过：%d\n- 覆盖率：**%.1f%%**\n\n",
		sum.Total, sum.Tested, sum.Untested, sum.Blocked, sum.Skipped, sum.TestedRate)
	fmt.Fprintf(&b, "## 证据可校验性\n\n- 可校验率：**%.1f%%**（%d/%d 条测试带 sha256 绑定）\n- 附件数：%d（超大未哈希 %d）\n- unhashed：%d 条\n",
		sum.VerifiableRate, sum.WithHash, sum.Tests, sum.Attachments, sum.TooLarge, sum.Unhashed)
	var ver *LedgerVerifyResult
	if verify {
		ver, _ = s.CoverageVerify(project)
		if ver != nil {
			fmt.Fprintf(&b, "- 本次重算：ok=%d / 篡改=%d / 丢失=%d / 无哈希=%d\n", ver.OK, ver.Mismatch, ver.Missing, ver.Unhashed)
			if len(ver.Bad) > 0 {
				b.WriteString("\n### 校验异常\n\n")
				for _, bad := range ver.Bad {
					fmt.Fprintf(&b, "- `%s` [%s] `%s`\n", bad.Asset, bad.State, bad.Path)
				}
			}
		}
	}
	b.WriteString("\n## 明细\n\n| 类型 | 资产 | 分组 | 状态 | 测试次数 | 最新结论 |\n|---|---|---|---|---|---|\n")
	untested := make([]string, 0)
	blocked := make([]string, 0)
	for _, a := range assets {
		concl := "—"
		if t, ok := last[a.ID]; ok {
			concl = t.Result
			if concl == "" {
				concl = t.Note
			}
		} else if a.Status != "untested" {
			concl = ""
		}
		concl = strings.ReplaceAll(concl, "|", "/")
		if len([]rune(concl)) > 80 {
			concl = string([]rune(concl)[:80])
		}
		fmt.Fprintf(&b, "| %s | %s | %s | %s | %d | %s |\n", a.Type, a.Value, dashIfEmpty(a.Group), a.Status, a.Tests, concl)
		if a.Status == "untested" {
			untested = append(untested, fmt.Sprintf("- [%s] %s", a.Type, a.Value))
		}
		if a.Status == "blocked" {
			t := last[a.ID]
			blocked = append(blocked, fmt.Sprintf("- %s：%s", a.Value, t.Note))
		}
	}
	fmt.Fprintf(&b, "\n## 未测清单（%d）\n\n%s\n\n", len(untested), joinOr(untested, "(无)"))
	fmt.Fprintf(&b, "## 阻塞清单（%d）\n\n%s\n", len(blocked), joinOr(blocked, "(无)"))
	return b.String(), nil
}

func dashIfEmpty(s string) string {
	if s == "" {
		return "—"
	}
	return s
}
func joinOr(ss []string, def string) string {
	if len(ss) == 0 {
		return def
	}
	return strings.Join(ss, "\n")
}

// CoverageDeleteProject 删除某项目的全部台账数据（资产 + 测试记录）。
func (s *CoverageLedgerStore) CoverageDeleteProject(project string) (int64, error) {
	project = strings.TrimSpace(project)
	if project == "" {
		return 0, fmt.Errorf("project is required")
	}
	tx, err := s.db.Begin()
	if err != nil {
		return 0, err
	}
	defer tx.Rollback()
	if _, err := tx.Exec(`DELETE FROM coverage_tests WHERE asset_id IN (SELECT id FROM coverage_assets WHERE project=$1)`, project); err != nil {
		return 0, err
	}
	res, err := tx.Exec(`DELETE FROM coverage_assets WHERE project=$1`, project)
	if err != nil {
		return 0, err
	}
	n, _ := res.RowsAffected()
	if err := tx.Commit(); err != nil {
		return 0, err
	}
	return n, nil
}
