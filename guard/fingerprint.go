package guard

// 指纹闸（fingerprint gate）——移植自 DSH 插件 dsh-drt-fpguard4 v0.1.0：
//
//	只拦「会离开本机 / 落到目标上」的内容里带平台标识（desredteam/deshack/desshell/desmin/
//	mingdong/@desredteam/pentest_，以及词首的 des_/desh_/des-/dsh_/dsh- 与短词 drt/dsh），
//	本机写文件/无关命令不拦（context=local）。
//
// 判定链路（与 JS 版同构，按 Go 侧实现简化）：
//  1) 从 Bash 命令里抽「会出站」的部件：网络动词（curl/wget/nc/nmap/socat/dig…）段，
//     剥离 heredoc 正文；按参数取 url / ua / header / body / filename；其它工具取会外发字段。
//  2) 归一化：原串 + URL 解码 + base64 段解码 + hex 段解码（不递归）。
//  3) 扫标识：长串子串命中；短词 drt/dsh 走词边界；前缀类走 (^|[^a-z0-9])(des|dsh)[-_]。
//  4) 命中即拒绝，并把判定写 fpguard-decisions.jsonl（审计"没带品牌出去"）。
//
// 设置项：discipline_fpguard_enabled（默认 true，可关）、discipline_fpguard_mode（deny|warn，默认 deny）。

import (
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/url"
	"regexp"
	"strings"
	"time"
)

type fpPart struct {
	Where string
	Text  string
}

var (
	fpPlatformSubstr = []string{
		"desredteam", "deshack", "desshell", "desmin", "mingdong", "@desredteam", "pentest_",
	}
	fpPlatformBoundary = []string{"drt", "dsh"}
	reFPPrefix         = regexp.MustCompile(`(?i)(^|[^a-z0-9])(des|dsh)[-_]`)
	reFPTestWord       = regexp.MustCompile(`(?i)(^|[^a-z0-9])test`)
	// 出站动词（argv 可执行位）。
	fpOutboundVerbs = map[string]bool{
		"curl": true, "wget": true, "wget2": true, "http": true, "https": true, "httpie": true, "xh": true,
		"nc": true, "ncat": true, "netcat": true, "socat": true, "aria2c": true,
		"dig": true, "nslookup": true, "nmap": true,
	}
	// 注意：Go RE2 不支持反向引用（\1）与前瞻，这里统一把「带引号/不带引号」整体捕获，
	// 再由 fpUnquote 去引号。
	reFPURL    = regexp.MustCompile(`https?://[^\s'"` + "`" + `)]+`)
	reFPUA     = regexp.MustCompile(`(?i)(?:-A|--user-agent)[\s=]+("[^"]*"|'[^']*'|[^\s'"]+)`)
	reFPHeader = regexp.MustCompile(`(?i)(?:-H|--header)[\s=]+("[^"]*"|'[^']*'|[^\s'"]+)`)
	reFPData   = regexp.MustCompile(`(?i)(?:-d|--data(?:-raw|-binary|-urlencode)?|--json)[\s=]+("[^"]*"|'[^']*'|[^\s'"]+)`)
	reFPForm   = regexp.MustCompile(`(?i)(?:-F|--form|--upload-file|-T)[\s=]+("[^"]*"|'[^']*'|[^\s'"]+)`)
	reFPOutput = regexp.MustCompile(`(?i)(?:--output|-o)[\s=]+("[^"]*"|'[^']*'|[^\s'"]+)`)
	reFPBase64  = regexp.MustCompile(`[A-Za-z0-9+/]{12,}={0,2}`)
	reFPHex     = regexp.MustCompile(`\b[0-9a-fA-F]{16,}\b`)
	reFPVerbSeg = regexp.MustCompile(`(?i)(?:^|[;&|()\s])(?:(?:[A-Za-z]:)?[\\/][^\s"'&|;]*[\\/])?(curl|wget|wget2|nc|ncat|netcat|socat|aria2c|dig|nslookup|nmap|http|https|httpie|xh)(?:\.exe)?(?:[\s"'&|;)]|$)`)
)

// fpEncodeVariants 返回原串 + URL/base64/hex 各解一层的变体。
func fpNormalize(s string) []string {
	out := []string{s}
	seen := map[string]bool{s: true}
	add := func(v string) {
		if v != "" && !seen[v] {
			seen[v] = true
			out = append(out, v)
		}
	}
	if dec, err := url.QueryUnescape(s); err == nil && dec != s {
		add(dec)
	}
	for _, base := range append([]string{}, out...) {
		for _, m := range reFPBase64.FindAllString(base, -1) {
			if raw, err := base64.StdEncoding.DecodeString(m); err == nil && len(raw) >= 6 {
				txt := string(raw)
				if fpMostlyPrintable(txt) {
					add(txt)
				}
			}
		}
		for _, m := range reFPHex.FindAllString(base, -1) {
			if len(m)%2 != 0 {
				continue
			}
			if raw, err := hex.DecodeString(m); err == nil {
				txt := string(raw)
				if fpMostlyPrintable(txt) {
					add(txt)
				}
			}
		}
	}
	return out
}

func fpMostlyPrintable(s string) bool {
	if s == "" {
		return false
	}
	good := 0
	total := 0
	for _, r := range s {
		total++
		if r >= 9 && r <= 13 || r >= 32 && r <= 126 || r >= 0x4e00 && r <= 0x9fff {
			good++
		}
	}
	return total > 0 && float64(good) >= float64(total)*0.7
}

func fpBoundaryChar(b byte) bool {
	return !(b >= 'a' && b <= 'z' || b >= 'A' && b <= 'Z' || b >= '0' && b <= '9')
}

func fpHitBoundary(lower, token string) bool {
	from := 0
	for {
		i := strings.Index(lower[from:], token)
		if i < 0 {
			return false
		}
		i += from
		beforeOK := i == 0 || fpBoundaryChar(lower[i-1])
		afterOK := i+len(token) >= len(lower) || fpBoundaryChar(lower[i+len(token)])
		if beforeOK && afterOK {
			return true
		}
		from = i + 1
	}
}

// fpScan 扫一组部件，返回命中（where|token）。
func fpScan(parts []fpPart) []string {
	hits := make([]string, 0)
	seen := map[string]bool{}
	push := func(where, token string) {
		k := where + "|" + token
		if !seen[k] {
			seen[k] = true
			hits = append(hits, k)
		}
	}
	for _, p := range parts {
		if p.Text == "" {
			continue
		}
		checkTest := p.Where == "filename"
		for _, v := range fpNormalize(p.Text) {
			lower := strings.ToLower(v)
			for _, tok := range fpPlatformSubstr {
				if strings.Contains(lower, tok) {
					push(p.Where, tok)
				}
			}
			for _, tok := range fpPlatformBoundary {
				if fpHitBoundary(lower, tok) {
					push(p.Where, tok)
				}
			}
			if reFPPrefix.MatchString(v) {
				push(p.Where, "des_/dsh_ 前缀")
			}
			if checkTest && reFPTestWord.MatchString(v) {
				push(p.Where, "test")
			}
			if checkTest && strings.Contains(v, "测试") {
				push(p.Where, "测试")
			}
		}
	}
	return hits
}

// fpPartsFromBash 从 Bash 命令里抽「会出站」的部件。无网络动词返回 nil。
func fpPartsFromBash(cmd string) []fpPart {
	s := stripFPHeredocs(cmd)
	segs := splitFPSegments(s)
	var parts []fpPart
	anyNet := false
	for _, seg := range segs {
		seg = strings.TrimSpace(seg)
		if seg == "" {
			continue
		}
		if !reFPVerbSeg.MatchString(seg) {
			continue
		}
		anyNet = true
		if m := reFPURL.FindString(seg); m != "" {
			parts = append(parts, fpPart{Where: "url", Text: m})
		}
		if m := reFPUA.FindStringSubmatch(seg); m != nil {
			parts = append(parts, fpPart{Where: "ua", Text: fpUnquote(m[1])})
		}
		if m := reFPHeader.FindStringSubmatch(seg); m != nil {
			parts = append(parts, fpPart{Where: "header", Text: fpUnquote(m[1])})
		}
		if m := reFPData.FindStringSubmatch(seg); m != nil {
			parts = append(parts, fpPart{Where: "body", Text: fpUnquote(m[1])})
		}
		if m := reFPForm.FindStringSubmatch(seg); m != nil && m[1] != "" {
			parts = append(parts, fpPart{Where: "filename", Text: fpUnquote(m[1])})
		}
		// 命令里的输出文件名（-o/--output）。
		for _, f := range reFPOutput.FindAllStringSubmatch(seg, -1) {
			if f[1] != "" {
				parts = append(parts, fpPart{Where: "filename", Text: fpUnquote(f[1])})
			}
		}
		// 兜底：整段正文也扫一遍（保守，宁多拦不漏拦）。
		parts = append(parts, fpPart{Where: "body", Text: seg})
	}
	if !anyNet {
		return nil
	}
	return parts
}

// splitFPSegments 按引号感知切分命令段（; && || | 换行）。
func splitFPSegments(s string) []string {
	var out []string
	var cur strings.Builder
	var quote byte
	for i := 0; i < len(s); i++ {
		ch := s[i]
		if quote != 0 {
			cur.WriteByte(ch)
			if ch == quote && (i == 0 || s[i-1] != '\\') {
				quote = 0
			}
			continue
		}
		if ch == '\'' || ch == '"' || ch == '`' {
			quote = ch
			cur.WriteByte(ch)
			continue
		}
		if ch == ';' || ch == '\n' || ch == '|' || ch == '&' {
			out = append(out, cur.String())
			cur.Reset()
			continue
		}
		cur.WriteByte(ch)
	}
	if cur.Len() > 0 {
		out = append(out, cur.String())
	}
	return out
}

// fpUnquote 去掉一层引号（"..." 或 '...'）。
func fpUnquote(s string) string {
	s = strings.TrimSpace(s)
	if len(s) >= 2 {
		if s[0] == '"' && s[len(s)-1] == '"' || s[0] == '\'' && s[len(s)-1] == '\'' {
			return s[1 : len(s)-1]
		}
	}
	return s
}

// stripFPHeredocs 去掉 heredoc 正文（`cat > x <<'PY' ... PY` 是写文件不是出站）。
// RE2 不支持反向引用，这里逐行手工剥离：遇到 <<TAG 起，直到单独一行的 TAG 止。
func stripFPHeredocs(cmd string) string {
	lines := strings.Split(cmd, "\n")
	out := make([]string, 0, len(lines))
	pendingTag := ""
	for _, line := range lines {
		if pendingTag != "" {
			if strings.TrimSpace(strings.ReplaceAll(line, "\t", "")) == pendingTag {
				pendingTag = ""
			}
			continue
		}
		if i := strings.Index(line, "<<"); i >= 0 {
			rest := strings.TrimLeft(line[i+2:], "- ")
			tag := rest
			for k := 0; k < len(tag); k++ {
				if tag[k] == ' ' || tag[k] == '\t' || tag[k] == '\'' || tag[k] == '"' {
					tag = tag[:k]
					break
				}
			}
			if tag != "" {
				pendingTag = tag
				out = append(out, line[:i]+" <<HEREDOC_STRIPPED>>")
				continue
			}
		}
		out = append(out, line)
	}
	return strings.Join(out, "\n")
}

// fpGuardDecide 对一次工具调用做出出站指纹判定。Rule 为空表示放行。
func fpGuardDecide(tool string, input []byte) nonblockingRule {
	p := getPolicy()
	if p == nil || !p.boolSetting("discipline_fpguard_enabled", true) {
		return nonblockingRule{}
	}
	mode := p.str("discipline_fpguard_mode", "deny")
	if mode != "warn" {
		mode = "deny"
	}
	var parts []fpPart
	switch tool {
	case "Bash":
		var in struct {
			Command string `json:"command"`
		}
		if err := json.Unmarshal(input, &in); err != nil || strings.TrimSpace(in.Command) == "" {
			return nonblockingRule{}
		}
		parts = fpPartsFromBash(in.Command)
	case "WebFetch", "web_search":
		// 这两个工具会把 url/query 发出去：扫参数里的字符串值。
		var m map[string]any
		if json.Unmarshal(input, &m) == nil {
			for k, v := range m {
				if s, ok := v.(string); ok && s != "" {
					parts = append(parts, fpPart{Where: k, Text: s})
				}
			}
		}
	default:
		return nonblockingRule{}
	}
	if len(parts) == 0 {
		return nonblockingRule{}
	}
	hits := fpScan(parts)
	if len(hits) == 0 {
		fpGuardLog(tool, "allow", "", "", "")
		return nonblockingRule{}
	}
	where := map[string]bool{}
	tokSeen := map[string]bool{}
	toks := make([]string, 0, len(hits))
	for _, h := range hits {
		a := strings.SplitN(h, "|", 2)
		if len(a) == 2 {
			where[a[0]] = true
			if !tokSeen[a[1]] {
				tokSeen[a[1]] = true
				toks = append(toks, a[1])
			}
		}
	}
	ws := make([]string, 0, len(where))
	for w := range where {
		ws = append(ws, w)
	}
	rule := "FPG:" + strings.Join(toks, ",")
	msg := fmt.Sprintf("出站内容带平台指纹（命中标识：%s；位置：%s）。测试样本/请求里不要带平台名、脚本名或平台品牌标识——它们会落到目标上并暴露测试来源。换中性 UA / 头 / 文件名后重试（例如 -A 'Mozilla/5.0'）。",
		strings.Join(toks, ","), strings.Join(ws, ","))
	action := "deny"
	if mode == "warn" {
		action = "would-deny"
	}
	fpGuardLog(tool, action, rule, strings.Join(ws, ","), msg)
	if action == "would-deny" {
		return nonblockingRule{Rule: rule, Message: msg, Warn: true}
	}
	return nonblockingRule{Rule: rule, Message: msg}
}

func fpGuardLog(tool, action, rule, where, note string) {
	line, _ := json.Marshal(map[string]any{
		"ts":     time.Now().Format(time.RFC3339Nano),
		"tool":   tool,
		"action": action,
		"rule":   rule,
		"where":  where,
		"note":   truncatePolicy(note, 300),
	})
	appendPolicyLog("fpguard-decisions.jsonl", line)
}
