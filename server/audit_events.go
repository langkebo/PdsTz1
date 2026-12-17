package server

import (
	"context"
	"encoding/csv"
	"fmt"
	"net"
	"net/http"
	"strconv"
	"strings"
	"time"

	"github.com/langkebo/PdsTz1/db"
)

// 审计流水 API（原项目「系统设置 → 日志审计」页 f77648db）：
//   - GET /api/audit-events?category=&action=&result=&from=&to=&q=&page=&size=
//   - GET /api/audit-events/stats
//   - GET /api/audit-events/export?…（CSV 下载，UTF-8 BOM）
// 写入点：登录成功/失败、修改密码、审批允许/拒绝、任务创建等（auditEvent）。

// auditEvent 写一条审计流水（异步、失败只记日志，绝不影响主流程）。
func (s *Server) auditEvent(ctx context.Context, in db.AuditEventInput) {
	if s == nil || s.m == nil || s.m.pg == nil {
		return
	}
	if in.Actor == "" {
		in.Actor = "PdsTz"
	}
	if _, err := s.m.pg.InsertAuditEvent(ctx, in); err != nil {
		s.logAuditErr(err)
	}
}

func (s *Server) logAuditErr(err error) {
	// 与 logSink 解耦：这里只走标准库，不影响主请求响应。
	if err != nil {
		fmt.Printf("[audit] 写入审计流水失败: %v\n", err)
	}
}

// clientIP 取请求来源 IP（仅用于审计展示；X-Forwarded-For 只在可信代理场景有意义，
// 这里保留直连地址 + X-Forwarded-For 首跳，作为检索参考）。
func clientIP(r *http.Request) string {
	if r == nil {
		return ""
	}
	if xff := strings.TrimSpace(r.Header.Get("X-Forwarded-For")); xff != "" {
		if i := strings.IndexByte(xff, ','); i > 0 {
			xff = strings.TrimSpace(xff[:i])
		}
		if xff != "" {
			return xff
		}
	}
	host, _, err := net.SplitHostPort(strings.TrimSpace(r.RemoteAddr))
	if err == nil {
		return host
	}
	return strings.TrimSpace(r.RemoteAddr)
}

func auditFilterFromQuery(r *http.Request) db.AuditFilter {
	q := r.URL.Query()
	f := db.AuditFilter{
		Category: strings.TrimSpace(q.Get("category")),
		Action:   strings.TrimSpace(q.Get("action")),
		Result:   strings.TrimSpace(q.Get("result")),
		Search:   strings.TrimSpace(q.Get("q")),
	}
	if v := strings.TrimSpace(q.Get("from")); v != "" {
		if t, err := time.Parse(time.RFC3339, v); err == nil {
			f.Since = t
		} else if t, err := time.ParseInLocation("2006-01-02", v, time.Local); err == nil {
			f.Since = t
		}
	}
	if v := strings.TrimSpace(q.Get("to")); v != "" {
		if t, err := time.Parse(time.RFC3339, v); err == nil {
			f.Until = t
		} else if t, err := time.ParseInLocation("2006-01-02", v, time.Local); err == nil {
			f.Until = t.Add(24*time.Hour - time.Nanosecond)
		}
	}
	return f
}

func (s *Server) listAuditEvents(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	f := auditFilterFromQuery(r)
	page := atoiDefault(r.URL.Query().Get("page"), 1)
	if page < 1 {
		page = 1
	}
	size := atoiDefault(r.URL.Query().Get("size"), 50)
	if size < 1 || size > 500 {
		size = 50
	}
	items, total, err := pg.ListAuditEvents(f, size, (page-1)*size)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"items": items, "total": total, "page": page, "size": size})
}

func (s *Server) auditEventStats(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	st, err := pg.AuditEventStats()
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, st)
}

// auditEventsExport 以 CSV（UTF-8 BOM，Excel 可直接打开）导出筛选结果。
func (s *Server) auditEventsExport(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	f := auditFilterFromQuery(r)
	items, _, err := pg.ListAuditEvents(f, 500, 0)
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	w.Header().Set("Content-Type", "text/csv; charset=utf-8")
	w.Header().Set("Content-Disposition", `attachment; filename="audit-events-`+time.Now().Format("20060102-150405")+`.csv"`)
	_, _ = w.Write([]byte("\uFEFF"))
	cw := csv.NewWriter(w)
	_ = cw.Write([]string{"时间", "说明", "类别", "操作", "结果", "操作者", "IP", "资源 ID"})
	for _, e := range items {
		_ = cw.Write([]string{
			e.At.Format("2006-01-02 15:04:05-07:00"),
			e.Message, e.Category, e.Action, e.Result, e.Actor, e.IP, e.Resource,
		})
	}
	cw.Flush()
}

var _ = strconv.Itoa
