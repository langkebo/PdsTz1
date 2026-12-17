package db

import (
	"context"
	"fmt"
	"strings"
	"time"
)

// AuditEvent 是一条审计流水（原项目「系统设置 → 日志审计」页 f77648db）。
type AuditEvent struct {
	ID        int64     `json:"id"`
	At        time.Time `json:"at"`
	Category  string    `json:"category"`
	Action    string    `json:"action"`
	Message   string    `json:"message"`
	Result    string    `json:"result"`
	Actor     string    `json:"actor"`
	IP        string    `json:"ip"`
	Resource  string    `json:"resource"`
}

// AuditFilter 是审计流水的筛选条件（均空=不限）。
type AuditFilter struct {
	Category string // 类别精确匹配
	Action   string // 操作精确匹配
	Result   string // success | failed
	Since    time.Time
	Until    time.Time
	Search   string // 消息 / 资源 ID / 操作者 模糊匹配
}

// AuditEventInput 是写入一条审计流水的入参。
type AuditEventInput struct {
	Category string
	Action   string
	Message  string
	Result   string
	Actor    string
	IP       string
	Resource string
}

func (d *DB) InsertAuditEvent(ctx context.Context, in AuditEventInput) (int64, error) {
	if d == nil {
		return 0, nil
	}
	if in.Result == "" {
		in.Result = "success"
	}
	var id int64
	err := d.QueryRowContext(ctx, `
INSERT INTO audit_events(category, action, message, result, actor, ip, resource)
VALUES ($1,$2,$3,$4,$5,$6,$7) RETURNING id`,
		in.Category, in.Action, in.Message, in.Result, in.Actor, in.IP, in.Resource).Scan(&id)
	if err != nil {
		return 0, fmt.Errorf("insert audit event: %w", err)
	}
	return id, nil
}

// ListAuditEvents 按筛选条件分页返回审计流水（最新在前）。
func (d *DB) ListAuditEvents(f AuditFilter, limit, offset int) ([]AuditEvent, int, error) {
	if limit <= 0 || limit > 500 {
		limit = 50
	}
	if offset < 0 {
		offset = 0
	}
	var conds []string
	var args []any
	add := func(expr string, v any) {
		args = append(args, v)
		conds = append(conds, fmt.Sprintf(expr, len(args)))
	}
	if f.Category != "" {
		add("category=$%d", f.Category)
	}
	if f.Action != "" {
		add("action=$%d", f.Action)
	}
	if f.Result != "" {
		add("result=$%d", f.Result)
	}
	if !f.Since.IsZero() {
		add("at >= $%d", f.Since)
	}
	if !f.Until.IsZero() {
		add("at <= $%d", f.Until)
	}
	if s := strings.TrimSpace(f.Search); s != "" {
		args = append(args, "%"+s+"%")
		n := len(args)
		conds = append(conds, fmt.Sprintf(
			"(message ILIKE $%d OR resource ILIKE $%d OR actor ILIKE $%d OR action ILIKE $%d)", n, n, n, n))
	}
	where := ""
	if len(conds) > 0 {
		where = " WHERE " + strings.Join(conds, " AND ")
	}
	var total int
	if err := d.QueryRowContext(context.Background(), "SELECT count(*) FROM audit_events"+where, args...).Scan(&total); err != nil {
		return nil, 0, err
	}
	lim := len(args) + 1
	off := len(args) + 2
	q := "SELECT id, at, category, action, message, result, actor, ip, resource FROM audit_events" + where +
		fmt.Sprintf(" ORDER BY at DESC, id DESC LIMIT $%d OFFSET $%d", lim, off)
	rows, err := d.QueryContext(context.Background(), q, append(args, limit, offset)...)
	if err != nil {
		return nil, 0, err
	}
	defer rows.Close()
	out := []AuditEvent{}
	for rows.Next() {
		var e AuditEvent
		if err := rows.Scan(&e.ID, &e.At, &e.Category, &e.Action, &e.Message, &e.Result, &e.Actor, &e.IP, &e.Resource); err != nil {
			return nil, 0, err
		}
		out = append(out, e)
	}
	return out, total, rows.Err()
}

// AuditEventStats 是日志审计页顶部的筛选统计（当前筛选 184 / 成功 183 / 失败 1 / 近7天 143）。
type AuditEventStats struct {
	Total    int `json:"total"`
	Success  int `json:"success"`
	Failed   int `json:"failed"`
	Last7Day int `json:"last7d"`
}

func (d *DB) AuditEventStats() (AuditEventStats, error) {
	var st AuditEventStats
	err := d.QueryRowContext(context.Background(), `
SELECT count(*),
       count(*) FILTER (WHERE result='success'),
       count(*) FILTER (WHERE result='failed'),
       count(*) FILTER (WHERE at >= now() - INTERVAL '7 days')
FROM audit_events`).Scan(&st.Total, &st.Success, &st.Failed, &st.Last7Day)
	return st, err
}
