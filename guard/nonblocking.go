package guard

// 非阻塞硬闸（nonblocking）——移植自 DSH 插件 dsh-drt-nonblocking v0.4.0 的规则 R1–R8：
//
//	R1  阻塞等后台输出（TaskOutput block=true 且 timeout_ms > maxJobWaitMs）→ 拒绝
//	R2  子 agent 内阻塞等待 → 一律拒绝
//	R3  前台命令命中长任务特征（扫描器/脚本/原地等待）且未后台化 → 拒绝（教 run_in_background）
//	R4  后台执行却还传 timeout_ms → 拒绝（后台不该挂前台墙钟）
//	R5  慢 MCP/探测工具同参数原样重试（窗口内）→ 拒绝（指数退避算式在提示里）
//	R6  前台显式 timeout_ms 超过 foregroundWallMs（60s）→ 拒绝
//	R7  后台命令无落盘重定向 → 只记 warn（默认 warnRules=R8；R7 默认拒绝，可按 settings 降级）
//	R8  前台单行 > 800 字符且不是脚本调用 → 只记 warn（warnRules 默认 R8）
//
// 设置项（settings 表，均带默认值）：
//
//	discipline_nonblocking_enabled       默认 true
//	discipline_nonblocking_warn_rules    默认 "R8"（逗号分隔；列入的只记 warn 不拒）
//	discipline_nonblocking_max_wait_ms   默认 30000
//	discipline_nonblocking_foreground_ms 默认 60000
//	discipline_nonblocking_max_inline    默认 800
//	discipline_nonblocking_sleep_s       默认 3
//	discipline_nonblocking_repeat_ms     默认 120000（R5 窗口；0=停用）

import (
	"encoding/json"
	"fmt"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

type nbConfig struct {
	enabled       bool
	maxJobWaitMs  int
	foregroundMs  int
	maxInline     int
	minSleepS     int
	repeatMs      int
	requireLogRed bool
	warnRules     map[string]bool
}

func loadNBConfig() nbConfig {
	p := getPolicy()
	c := nbConfig{
		enabled:       true,
		maxJobWaitMs:  30000,
		foregroundMs:  60000,
		maxInline:     800,
		minSleepS:     3,
		repeatMs:      120000,
		requireLogRed: true,
		warnRules:     map[string]bool{"R8": true},
	}
	if p == nil {
		return c
	}
	c.enabled = p.boolSetting("discipline_nonblocking_enabled", true)
	if v, err := strconv.Atoi(p.str("discipline_nonblocking_max_wait_ms", "")); err == nil && v > 0 {
		c.maxJobWaitMs = v
	}
	if v, err := strconv.Atoi(p.str("discipline_nonblocking_foreground_ms", "")); err == nil && v > 0 {
		c.foregroundMs = v
	}
	if v, err := strconv.Atoi(p.str("discipline_nonblocking_max_inline", "")); err == nil && v > 0 {
		c.maxInline = v
	}
	if v, err := strconv.Atoi(p.str("discipline_nonblocking_sleep_s", "")); err == nil && v >= 0 {
		c.minSleepS = v
	}
	if v, err := strconv.Atoi(p.str("discipline_nonblocking_repeat_ms", "")); err == nil && v >= 0 {
		c.repeatMs = v
	}
	if v := p.str("discipline_nonblocking_warn_rules", ""); v != "" {
		c.warnRules = map[string]bool{}
		for _, part := range strings.Split(v, ",") {
			if s := strings.ToUpper(strings.TrimSpace(part)); s != "" {
				c.warnRules[s] = true
			}
		}
	}
	return c
}

// nonblockingRule 是闸的判定结果；Rule 为空表示放行。
type nonblockingRule struct {
	Rule    string
	Message string
	Warn    bool
}

var (
	reNBLongTask = []*regexp.Regexp{
		regexp.MustCompile(`(?i)\b(fscan|nmap|masscan|nuclei|ffuf|feroxbuster|gobuster|dirsearch|wfuzz|hydra|medusa|hashcat|sqlmap|wpscan|ncrack|netexec|crackmapexec|httpx|subfinder|amass|katana|naabu|massdns|dnsx|tshark|xray|gau|waybackurls)\b`),
		// 本部署改名后的扫描器（fs.exe/spray.exe/ehole.exe）与端口全扫。
		regexp.MustCompile(`(?i)\b(fs\.exe|spray(\.exe)?|ehole(\.exe)?)\b`),
		regexp.MustCompile(`(?i)(-p\s*1-65535|--top-ports)`) .Copy(),
		regexp.MustCompile(`(?i)\bdd\s+if=`),
		regexp.MustCompile(`(?i)\bpython[\w.]*\s+[^\s|;]*\.py\b`),
		regexp.MustCompile(`(?i)\bpython\b.*\b(scan|brute|spray|enum|crawl|fuzz)`),
	}
	reNBNonSleepWait = []*regexp.Regexp{
		regexp.MustCompile(`(?i)while\s*\(\s*(1|true)\s*\)`),
		regexp.MustCompile(`(?i)\b(retry|cooldown|冷却|退避)\b`),
	}
	reNBSleep  = regexp.MustCompile(`(?i)(?:start-sleep\s*(?:-seconds|-s)?\s*(\d+)|sleep\s+(\d+))`)
	reNBLogRedir = []*regexp.Regexp{
		regexp.MustCompile(`\*>`),
		regexp.MustCompile(`>>`),
		// RE2 不支持 (?!&) 负前瞻：改用「> 后跟非 & 且非空白字符」的保守匹配。
		regexp.MustCompile(`>[ \t]*[^&\s]`),
		regexp.MustCompile(`(?i)\b(out-file|tee-object|add-content|set-content|start-transcript|tee)\b`),
		regexp.MustCompile(`(?i)redirectstandard(output|error)`),
	}
	reNBScriptCall = regexp.MustCompile(`(?i)^\s*(?:&\s*)?["']?[^"'\s|;]*\.(ps1|sh|bash|cmd|bat|py)["']?(\s|$)`)
	reNBSlowMCP    = []*regexp.Regexp{
		regexp.MustCompile(`(?i)workflow_`),
		regexp.MustCompile(`(?i)vshell_(exec|spawn|list_clients)`),
		regexp.MustCompile(`(?i)mcp__.*__(scan|attack|recon|hunt|pivot)`),
		regexp.MustCompile(`(?i)(fofa|quake|shodan|zoomeye).*(search|query)`),
	}
)

// nbRepeatBook 是 R5 的同参重试台账（key = session|tool|args；只记最近一次）。
var (
	nbRepeatMu   sync.Mutex
	nbRepeatBook = map[string]nbRepeatState{}
)

type nbRepeatState struct {
	N      int
	LastTs int64
}

func nbArgsFingerprint(raw []byte) string {
	if len(raw) == 0 {
		return "{}"
	}
	var v any
	if err := json.Unmarshal(raw, &v); err == nil {
		if b, err := json.Marshal(v); err == nil {
			return string(b)
		}
	}
	return string(raw)
}

func nbLongTask(cmd string) string {
	for _, re := range reNBLongTask {
		if m := re.FindString(cmd); m != "" {
			return m
		}
	}
	return ""
}

func nbInPlaceReason(cmd string, cfg nbConfig) string {
	for _, re := range reNBNonSleepWait {
		if re.MatchString(cmd) {
			return "命令命中原地等待特征（无限循环 / retry / 冷却退避）"
		}
	}
	m := reNBSleep.FindStringSubmatch(cmd)
	if m == nil {
		return ""
	}
	secs, _ := strconv.Atoi(firstNonEmpty(m[1], m[2]))
	if cfg.minSleepS > 0 && secs < cfg.minSleepS {
		return ""
	}
	return fmt.Sprintf("命令含 %ds 睡眠（≥ %ds 阈值）", secs, cfg.minSleepS)
}

func nbHasLogRedirect(cmd string) bool {
	for _, re := range reNBLogRedir {
		if re.MatchString(cmd) {
			return true
		}
	}
	return false
}

func firstNonEmpty(a, b string) string {
	if a != "" {
		return a
	}
	return b
}

// nonblockingDecide 对一次工具调用做 R1–R8 判定。返回 Rule 为空表示放行。
func nonblockingDecide(tool string, input []byte, agentType string) nonblockingRule {
	cfg := loadNBConfig()
	if !cfg.enabled {
		return nonblockingRule{}
	}
	now := nowMillis()

	// R5：慢 MCP/探测工具同参数原样重试。
	if cfg.repeatMs > 0 && nbSlowTool(tool) {
		key := tool + "|" + nbArgsFingerprint(input)
		nbRepeatMu.Lock()
		rec, ok := nbRepeatBook[key]
		eff := cfg.repeatMs
		if ok && rec.N > 0 {
			eff = cfg.repeatMs << minInt(rec.N-1, 4)
			if eff > 600000 {
				eff = 600000
			}
		}
		if ok && now-rec.LastTs <= int64(eff) {
			rec.N++
			rec.LastTs = now
			nbRepeatBook[key] = rec
			nbRepeatMu.Unlock()
			nextS := eff * 2 / 1000
			if nextS > 600 {
				nextS = 600
			}
			return nonblockingRule{Rule: "R5", Message: fmt.Sprintf(
				"慢 MCP 工具「%s」在 %ds 前用完全相同参数刚调过一次（本窗口第 %d 次）。这类工具同步阻塞、单次上限 60s，连打 = 把回合钉死。正确姿势：①换参数（换 vantage/换端口集/缩范围）；②改用后台子任务；③先读已产出的结果再决定下一步。下一次同参调用需等 ≥%ds。",
				tool, (now-rec.LastTs)/1000, rec.N, nextS)}
		}
		// 清理过期记录，避免台账无限增长。
		if len(nbRepeatBook) > 500 {
			for k, v := range nbRepeatBook {
				if now-v.LastTs > int64(cfg.repeatMs)*4 {
					delete(nbRepeatBook, k)
				}
			}
		}
		nbRepeatBook[key] = nbRepeatState{N: 0, LastTs: now}
		nbRepeatMu.Unlock()
	}

	switch tool {
	case "TaskOutput":
		var in struct {
			Block     bool `json:"block"`
			TimeoutMS int  `json:"timeout_ms"`
		}
		_ = json.Unmarshal(input, &in)
		if !in.Block {
			return nonblockingRule{}
		}
		if isSubagentType(agentType) {
			return nonblockingRule{Rule: "R2", Message: "子 agent 禁止阻塞等待后台任务（block:true）。请用 block:false 立即读当前输出，或先结束本回合等通知。"}
		}
		if in.TimeoutMS > cfg.maxJobWaitMs {
			return nonblockingRule{Rule: "R1", Message: fmt.Sprintf(
				"拒绝阻塞等待后台任务 %dms（> %dms）。请改用 block:false 只读当前输出；需要等它完成就等通知或先做别的，不要把回合钉死。",
				in.TimeoutMS, cfg.maxJobWaitMs)}
		}
		return nonblockingRule{}

	case "sleep":
		var in struct {
			Seconds int `json:"seconds"`
		}
		_ = json.Unmarshal(input, &in)
		if cfg.minSleepS > 0 && in.Seconds >= cfg.minSleepS {
			return nonblockingRule{Rule: "R3", Message: fmt.Sprintf(
				"拒绝 sleep %ds：等待只认事件（后台任务完成通知 / TaskOutput 读当前输出），不要原地空转。先做别的事或结束回合等结果。",
				in.Seconds)}
		}
		return nonblockingRule{}

	case "Bash":
		var in struct {
			Command         string `json:"command"`
			TimeoutMS       int    `json:"timeout_ms"`
			RunInBackground bool   `json:"run_in_background"`
		}
		if err := json.Unmarshal(input, &in); err != nil {
			return nonblockingRule{}
		}
		cmd := strings.TrimSpace(in.Command)
		if cmd == "" {
			return nonblockingRule{}
		}
		// R4：后台任务不该挂前台墙钟。
		if in.RunInBackground && in.TimeoutMS > 0 {
			return nonblockingRule{Rule: "R4", Message: "已设 run_in_background:true 时不要再传 timeout_ms（后台任务会被墙钟 kill 且输出丢失）。去掉 timeout_ms 重试。"}
		}
		// R7：后台命令必须有落盘重定向（默认拒绝，可按 warnRules 降级）。
		if in.RunInBackground && cfg.requireLogRed {
			if !nbHasLogRedirect(cmd) {
				return nbRuleOrWarn(cfg, "R7", "后台命令缺少落盘重定向（> / >> / tee / Out-File 等）。产物只活在内存环里，进程一停就丢。请重定向到日志文件再重试，例如：`命令 > logs/<task>.log 2>&1`。")
			}
		}
		// R8：前台超长单行且不是脚本调用（默认 warn）。
		if !in.RunInBackground && len(cmd) > cfg.maxInline && !reNBScriptCall.MatchString(cmd) {
			return nbRuleOrWarn(cfg, "R8", fmt.Sprintf(
				"前台单行命令 %d 字符（上限 %d）。长逻辑应落脚本文件再执行（如 `bash probe.sh` / `python probe.py`），既可分块也能加进度输出。",
				len(cmd), cfg.maxInline))
		}
		if in.RunInBackground {
			return nonblockingRule{}
		}
		// R6：前台显式墙钟超过上限。
		if in.TimeoutMS > cfg.foregroundMs {
			return nonblockingRule{Rule: "R6", Message: fmt.Sprintf(
				"拒绝前台 %dms 墙钟（上限 %dms）。请传 run_in_background:true（不要传 timeout_ms）并重定向输出到日志文件；或缩小命令范围后前台执行。",
				in.TimeoutMS, cfg.foregroundMs)}
		}
		// R3：长任务 / 原地等待而未后台化。
		if hit := nbLongTask(cmd); hit != "" {
			return nonblockingRule{Rule: "R3", Message: fmt.Sprintf(
				"拒绝同步执行「%s」：前台墙钟仅 %dms，长任务应异步。请加 run_in_background:true 并把输出重定向到日志文件（例如 `... > logs/scan.log 2>&1`），随后用 TaskOutput 读当前输出。",
				hit, cfg.foregroundMs)}
		}
		if why := nbInPlaceReason(cmd, cfg); why != "" {
			return nonblockingRule{Rule: "R3", Message: fmt.Sprintf(
				"拒绝同步等待：%s。前台墙钟仅 %dms。请改为后台执行 + 落盘重定向，或等事件通知。", why, cfg.foregroundMs)}
		}
	}
	return nonblockingRule{}
}

// nbRuleOrWarn 把 warnRules 里的规则降级为 warn（只记日志、不拒绝）。
func nbRuleOrWarn(cfg nbConfig, rule, msg string) nonblockingRule {
	if cfg.warnRules[rule] {
		return nonblockingRule{Rule: rule, Message: msg, Warn: true}
	}
	return nonblockingRule{Rule: rule, Message: msg}
}

func nbSlowTool(tool string) bool {
	for _, re := range reNBSlowMCP {
		if re.MatchString(tool) {
			return true
		}
	}
	return false
}

func isSubagentType(agentType string) bool {
	return strings.Contains(strings.ToLower(agentType), "subagent") ||
		strings.Contains(strings.ToLower(agentType), "worker")
}

func minInt(a, b int) int {
	if a < b {
		return a
	}
	return b
}

// nonblockingLog 记录一次判定（JSONL，带时间戳/规则/工具）。
func nonblockingLog(rule, tool, action, msg string) {
	line, _ := json.Marshal(map[string]any{
		"ts":     time.Now().Format(time.RFC3339Nano),
		"rule":   rule,
		"tool":   tool,
		"action": action,
		"note":   truncatePolicy(msg, 300),
	})
	appendPolicyLog("nonblocking-decisions.jsonl", line)
}

func truncatePolicy(s string, n int) string {
	r := []rune(s)
	if len(r) <= n {
		return s
	}
	return string(r[:n]) + "…"
}
