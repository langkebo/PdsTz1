package server

// 漏洞观察（漏洞统计）——对照原项目截图 9dddc24c：
//   「全部项目/单个项目」下拉 + 漏洞总数 + 按等级占比条（严重/高危/中危/低危/信息）
//   + 状态分布 + 最近 30 天趋势 + 漏洞类型 Top N。
// 数据源：findings 表（含 DRT 兼容层双写进来的 project_id）；按 project_id 可选过滤。
//
// 路由：GET /api/exploration/findings/insights?project_id=<id>&days=30

import (
	"net/http"
	"strconv"
	"strings"
)

type findingInsightBucket struct {
	Key   string `json:"key"`
	Label string `json:"label"`
	Count int    `json:"count"`
	Pct   int    `json:"pct"` // 0-100，四舍五入
}

type findingInsightProject struct {
	ProjectID int64  `json:"project_id"`
	Name      string `json:"name"`
	Count     int    `json:"count"`
}

type findingInsightDay struct {
	Date  string `json:"date"`
	Count int    `json:"count"`
	High  int    `json:"high"` // high+critical
}

type findingInsightClass struct {
	Class string `json:"class"`
	Count int    `json:"count"`
}

// findingInsights GET /api/exploration/findings/insights
func (s *Server) findingInsights(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	q := r.URL.Query()
	projectID, _ := strconv.ParseInt(strings.TrimSpace(q.Get("project_id")), 10, 64)
	days, _ := strconv.Atoi(q.Get("days"))
	if days <= 0 || days > 365 {
		days = 30
	}

	// 筛选条件：project_id > 0 时只看该项目；否则全部。
	where := ""
	args := []any{}
	if projectID > 0 {
		args = append(args, projectID)
		where = " WHERE f.project_id = $1"
	}

	var total, critical, high, medium, low int
	if err := pg.QueryRow(`
SELECT COUNT(*),
       COUNT(*) FILTER (WHERE severity='critical'),
       COUNT(*) FILTER (WHERE severity='high'),
       COUNT(*) FILTER (WHERE severity='medium'),
       COUNT(*) FILTER (WHERE severity='low')
FROM findings f`+where, args...).Scan(&total, &critical, &high, &medium, &low); err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	// info（信息）级别：PdsTz 的 findings.severity 只收 critical/high/medium/low（见
	// dsh_compat.go normalizeFindingSeverity），DRT 的 info 归到 low；这里恒 0 保持与原
	// 项目 5 档展示一致，不虚构数据。
	info := 0
	pct := func(n int) int {
		if total <= 0 {
			return 0
		}
		return int(float64(n)*100/float64(total) + 0.5)
	}
	bySeverity := []findingInsightBucket{
		{Key: "critical", Label: "严重", Count: critical, Pct: pct(critical)},
		{Key: "high", Label: "高危", Count: high, Pct: pct(high)},
		{Key: "medium", Label: "中危", Count: medium, Pct: pct(medium)},
		{Key: "low", Label: "低危", Count: low, Pct: pct(low)},
		{Key: "info", Label: "信息", Count: info, Pct: pct(info)},
	}

	// 状态分布（pending / in_progress / confirmed / resolved / fixed / false_positive / ignored ...）
	byStatus := []findingInsightBucket{}
	if rows, err := pg.Query(`SELECT COALESCE(NULLIF(f.status,''),'pending') AS st, COUNT(*) FROM findings f`+where+` GROUP BY st ORDER BY COUNT(*) DESC`, args...); err == nil {
		for rows.Next() {
			var b findingInsightBucket
			if err := rows.Scan(&b.Key, &b.Count); err == nil {
				b.Label = b.Key
				b.Pct = pct(b.Count)
				byStatus = append(byStatus, b)
			}
		}
		rows.Close()
	}

	// 最近 N 天趋势（按创建日期）
	dayWhere := where
	dayArgs := append([]any{}, args...)
	if where == "" {
		dayWhere = " WHERE f.created_at >= now() - ($1 || ' days')::interval"
	} else {
		dayWhere = where + " AND f.created_at >= now() - ($2 || ' days')::interval"
	}
	dayArgs = append(dayArgs, strconv.Itoa(days))
	trend := []findingInsightDay{}
	if rows, err := pg.Query(`
SELECT to_char(f.created_at::date, 'YYYY-MM-DD') AS d,
       COUNT(*),
       COUNT(*) FILTER (WHERE f.severity IN ('critical','high'))
FROM findings f`+dayWhere+` GROUP BY d ORDER BY d ASC`, dayArgs...); err == nil {
		for rows.Next() {
			var d findingInsightDay
			if err := rows.Scan(&d.Date, &d.Count, &d.High); err == nil {
				trend = append(trend, d)
			}
		}
		rows.Close()
	}

	// 漏洞类型 Top N（vulnclass 为空时用 name 兜底）
	topClasses := []findingInsightClass{}
	if rows, err := pg.Query(`
SELECT COALESCE(NULLIF(f.vulnclass,''), NULLIF(f.name,''), '未分类') AS cls, COUNT(*) AS c
FROM findings f`+where+` GROUP BY cls ORDER BY c DESC LIMIT 10`, args...); err == nil {
		for rows.Next() {
			var c findingInsightClass
			if err := rows.Scan(&c.Class, &c.Count); err == nil {
				topClasses = append(topClasses, c)
			}
		}
		rows.Close()
	}

	// 项目覆盖：每个项目的漏洞数（仅统计 dsh_projects 下存在的项目），以及总项目数。
	projects := []findingInsightProject{}
	if rows, err := pg.Query(`
SELECT p.id, p.name, COUNT(f.id)
FROM dsh_projects p
LEFT JOIN findings f ON f.project_id = p.id
GROUP BY p.id, p.name
ORDER BY p.id DESC`); err == nil {
		for rows.Next() {
			var p findingInsightProject
			if err := rows.Scan(&p.ProjectID, &p.Name, &p.Count); err == nil {
				projects = append(projects, p)
			}
		}
		rows.Close()
	}
	coveredProjects := 0
	for _, p := range projects {
		if p.Count > 0 {
			coveredProjects++
		}
	}
	// 未归属项目的漏洞（project_id 为空或指向不存在的项目）
	unassigned := 0
	if projectID == 0 {
		_ = pg.QueryRow(`SELECT COUNT(*) FROM findings f WHERE f.project_id IS NULL OR NOT EXISTS (SELECT 1 FROM dsh_projects p WHERE p.id = f.project_id)`).Scan(&unassigned)
	}

	writeJSON(w, 200, map[string]any{
		"total":            total,
		"projects_total":   len(projects),
		"projects_covered": coveredProjects,
		"unassigned":       unassigned,
		"by_severity":      bySeverity,
		"by_status":        byStatus,
		"trend":            trend,
		"trend_days":       days,
		"top_classes":      topClasses,
		"projects":         projects,
		"project_id":       projectID,
	})
}
