package server

// 纪律机制（指纹闸 + 非阻塞硬闸）HTTP 接口：
//   GET  /api/discipline/config    读两道闸的开关与阈值（settings 表）
//   PUT  /api/discipline/config    保存
//   GET  /api/discipline/logs?kind=fpguard|nonblocking&limit=100  读判定日志（JSONL 末尾）

import (
	"bufio"
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"github.com/langkebo/PdsTz1/config"
)

func disciplineLogDir(dataDir string) string {
	if home := config.DSHHome(); home != "" {
		return filepath.Join(home, "dsh-home", "logs")
	}
	return filepath.Join(dataDir, "logs")
}

type disciplineConfig struct {
	FpguardEnabled  bool   `json:"fpguard_enabled"`
	FpguardMode     string `json:"fpguard_mode"`
	NonblockEnabled bool   `json:"nonblocking_enabled"`
	MaxJobWaitMS    int    `json:"max_job_wait_ms"`
	ForegroundMS    int    `json:"foreground_wall_ms"`
	MaxInline       int    `json:"max_inline_chars"`
	MinSleepS       int    `json:"min_sleep_seconds"`
	RepeatMS        int    `json:"repeat_window_ms"`
	WarnRules       string `json:"nonblocking_warn_rules"`
}

func (s *Server) loadDisciplineConfig() disciplineConfig {
	c := disciplineConfig{
		FpguardEnabled:  true,
		FpguardMode:     "deny",
		NonblockEnabled: true,
		MaxJobWaitMS:    30000,
		ForegroundMS:    60000,
		MaxInline:       800,
		MinSleepS:       3,
		RepeatMS:        120000,
		WarnRules:       "R8",
	}
	pg := s.m.pg
	if pg == nil {
		return c
	}
	gs := func(key, def string) string {
		if v, ok, err := pg.GetSetting(key); err == nil && ok && strings.TrimSpace(v) != "" {
			return strings.TrimSpace(v)
		}
		return def
	}
	gi := func(key string, def int) int {
		if v, err := strconv.Atoi(gs(key, "")); err == nil && v >= 0 {
			return v
		}
		return def
	}
	gb := func(key string, def bool) bool {
		v := strings.ToLower(gs(key, ""))
		if v == "" {
			return def
		}
		return v == "true" || v == "1" || v == "yes" || v == "on"
	}
	c.FpguardEnabled = gb("discipline_fpguard_enabled", true)
	if m := gs("discipline_fpguard_mode", "deny"); m == "warn" || m == "deny" {
		c.FpguardMode = m
	}
	c.NonblockEnabled = gb("discipline_nonblocking_enabled", true)
	c.MaxJobWaitMS = gi("discipline_nonblocking_max_wait_ms", 30000)
	c.ForegroundMS = gi("discipline_nonblocking_foreground_ms", 60000)
	c.MaxInline = gi("discipline_nonblocking_max_inline", 800)
	c.MinSleepS = gi("discipline_nonblocking_sleep_s", 3)
	c.RepeatMS = gi("discipline_nonblocking_repeat_ms", 120000)
	c.WarnRules = gs("discipline_nonblocking_warn_rules", "R8")
	return c
}

func (s *Server) getDisciplineConfig(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, 200, s.loadDisciplineConfig())
}

func (s *Server) putDisciplineConfig(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	var req disciplineConfig
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if req.FpguardMode != "warn" {
		req.FpguardMode = "deny"
	}
	vals := map[string]string{
		"discipline_fpguard_enabled":           boolStr(req.FpguardEnabled),
		"discipline_fpguard_mode":              req.FpguardMode,
		"discipline_nonblocking_enabled":       boolStr(req.NonblockEnabled),
		"discipline_nonblocking_max_wait_ms":   strconv.Itoa(req.MaxJobWaitMS),
		"discipline_nonblocking_foreground_ms": strconv.Itoa(req.ForegroundMS),
		"discipline_nonblocking_max_inline":    strconv.Itoa(req.MaxInline),
		"discipline_nonblocking_sleep_s":       strconv.Itoa(req.MinSleepS),
		"discipline_nonblocking_repeat_ms":     strconv.Itoa(req.RepeatMS),
		"discipline_nonblocking_warn_rules":    strings.TrimSpace(req.WarnRules),
	}
	for k, v := range vals {
		if err := pg.SetSetting(k, v); err != nil {
			writeErr(w, 500, err.Error())
			return
		}
	}
	writeJSON(w, 200, s.loadDisciplineConfig())
}

func boolStr(b bool) string {
	if b {
		return "true"
	}
	return "false"
}

func (s *Server) getDisciplineLogs(w http.ResponseWriter, r *http.Request) {
	kind := strings.TrimSpace(r.URL.Query().Get("kind"))
	file := "fpguard-decisions.jsonl"
	if kind == "nonblocking" {
		file = "nonblocking-decisions.jsonl"
	}
	limit := 100
	if v, err := strconv.Atoi(r.URL.Query().Get("limit")); err == nil && v > 0 && v <= 500 {
		limit = v
	}
	p := filepath.Join(disciplineLogDir(s.dataDir), file)
	f, err := os.Open(p)
	if err != nil {
		writeJSON(w, 200, map[string]any{"lines": []any{}})
		return
	}
	defer f.Close()
	all := make([]json.RawMessage, 0, 256)
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 0, 64*1024), 1024*1024)
	for sc.Scan() {
		line := strings.TrimSpace(sc.Text())
		if line == "" {
			continue
		}
		all = append(all, json.RawMessage(line))
	}
	if len(all) > limit {
		all = all[len(all)-limit:]
	}
	// 倒序（最新在前）
	out := make([]json.RawMessage, 0, len(all))
	for i := len(all) - 1; i >= 0; i-- {
		out = append(out, all[i])
	}
	writeJSON(w, 200, map[string]any{"lines": out, "file": p})
}
