package server

// 信息收集（FOFA / ZoomEye / Quake / Shodan）——对照原项目截图 2f45834c / f0b36d62。
//
// 原项目前端 info-collect.js 调用的接口：
//   POST /api/fofa/search  {provider, query, size, page, fields, full}
//   POST /api/fofa/parse   {provider, text} → {query, explanation, warnings[]}
// 这里在 PdsTz 上实现同名接口（provider 泛化为 fofa/zoomeye/quake/shodan）：
//   - 查询：按 provider 调各家 API，返回 {provider, query, fields, results[], total, page, size}；
//   - AI 解析：用当前激活 LLM 把自然语言翻成查询语法（无 LLM 时给降级提示）；
//   - 数据源配置：settings 表存 base_url / api_key（系统设置 → 资产管理卡片）；
//     环境变量 FOFA_API_KEY / ZOOMEYE_API_KEY / QUAKE_API_KEY / SHODAN_API_KEY 兜底。
//   - 入库：POST /api/recon/import → 复用 /api/assets/import 的落库逻辑（可带 project_id）。

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"strconv"
	"strings"
	"time"

	"github.com/Autumn-27/norma/llm"
)

const (
	settingReconFofaBase     = "recon_fofa_base"
	settingReconFofaKey      = "recon_fofa_key"
	settingReconZoomEyeBase  = "recon_zoomeye_base"
	settingReconZoomEyeKey   = "recon_zoomeye_key"
	settingReconQuakeBase    = "recon_quake_base"
	settingReconQuakeKey     = "recon_quake_key"
	settingReconShodanBase   = "recon_shodan_base"
	settingReconShodanKey    = "recon_shodan_key"
	defaultFofaBase          = "https://fofa.info/api/v1/search/all"
	defaultZoomEyeBase       = "https://api.zoomeye.org/v2/search"
	defaultQuakeBase         = "https://quake.360.net/api/v3/search/quake_service"
	defaultShodanBase        = "https://api.shodan.io/shodan/host/search"
	reconHTTPTimeout         = 25 * time.Second
	reconMaxSize             = 10000
)

// reconProvider 是某家测绘数据源的运行期配置。
type reconProvider struct {
	Name     string `json:"provider"`
	BaseURL  string `json:"base_url"`
	Key      string `json:"-"` // 不回传明文
	KeySet   bool   `json:"key_set"`
	EnvKey   bool   `json:"env_key"`
	EnvName  string `json:"env_name"`
	Default  string `json:"default_base"`
	FieldDef string `json:"field_default"`
}

func reconSettingKeys(provider string) (baseKey, keyKey, envName, defaultBase string) {
	switch strings.ToLower(strings.TrimSpace(provider)) {
	case "zoomeye":
		return settingReconZoomEyeBase, settingReconZoomEyeKey, "ZOOMEYE_API_KEY", defaultZoomEyeBase
	case "quake":
		return settingReconQuakeBase, settingReconQuakeKey, "QUAKE_API_KEY", defaultQuakeBase
	case "shodan":
		return settingReconShodanBase, settingReconShodanKey, "SHODAN_API_KEY", defaultShodanBase
	default:
		return settingReconFofaBase, settingReconFofaKey, "FOFA_API_KEY", defaultFofaBase
	}
}

// reconConfig 读取某 provider 的有效配置（settings 优先，环境变量兜底）。
func (s *Server) reconConfig(provider string) (base, key string) {
	pg := s.m.pg
	baseKey, keyKey, envName, defaultBase := reconSettingKeys(provider)
	base, key = defaultBase, ""
	if pg != nil {
		if v, ok, _ := pg.GetSetting(baseKey); ok && strings.TrimSpace(v) != "" {
			base = strings.TrimSpace(v)
		}
		if v, ok, _ := pg.GetSetting(keyKey); ok && strings.TrimSpace(v) != "" {
			key = strings.TrimSpace(v)
		}
	}
	if key == "" {
		key = strings.TrimSpace(os.Getenv(envName))
	}
	return base, key
}

// reconProviders GET /api/recon/providers —— 返回各数据源配置状态（key 只回 key_set）。
func (s *Server) reconProviders(w http.ResponseWriter, r *http.Request) {
	out := make([]reconProvider, 0, 4)
	for _, p := range []string{"fofa", "zoomeye", "quake", "shodan"} {
		baseKey, keyKey, envName, defaultBase := reconSettingKeys(p)
		base, key := s.reconConfig(p)
		item := reconProvider{
			Name: p, BaseURL: base, KeySet: key != "", EnvName: envName, Default: defaultBase,
			EnvKey: strings.TrimSpace(os.Getenv(envName)) != "",
		}
		_ = baseKey
		_ = keyKey
		out = append(out, item)
	}
	writeJSON(w, 200, map[string]any{"providers": out})
}

// reconConfigUpdate 是 PUT /api/recon/providers 的请求体（key 为空串=清除，null=不改）。
type reconConfigUpdate struct {
	Provider string  `json:"provider"`
	BaseURL  *string `json:"base_url"`
	APIKey   *string `json:"api_key"`
}

func (s *Server) saveReconConfig(w http.ResponseWriter, r *http.Request) {
	pg := s.pg(w)
	if pg == nil {
		return
	}
	var req struct {
		Providers []reconConfigUpdate `json:"providers"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	for _, up := range req.Providers {
		p := strings.ToLower(strings.TrimSpace(up.Provider))
		if p != "fofa" && p != "zoomeye" && p != "quake" && p != "shodan" {
			writeErr(w, 400, "unknown provider: "+up.Provider)
			return
		}
		baseKey, keyKey, _, _ := reconSettingKeys(p)
		if up.BaseURL != nil {
			v := strings.TrimSpace(*up.BaseURL)
			if v != "" {
				if _, err := url.ParseRequestURI(v); err != nil {
					writeErr(w, 400, "invalid base_url: "+v)
					return
				}
			}
			if err := pg.SetSetting(baseKey, v); err != nil {
				writeErr(w, 500, err.Error())
				return
			}
		}
		if up.APIKey != nil {
			if err := pg.SetSetting(keyKey, strings.TrimSpace(*up.APIKey)); err != nil {
				writeErr(w, 500, err.Error())
				return
			}
		}
	}
	s.reconProviders(w, r)
}

// reconSearchReq 对应原项目 POST /api/fofa/search 的请求体。
type reconSearchReq struct {
	Provider string `json:"provider"`
	Query    string `json:"query"`
	Size     int    `json:"size"`
	Page     int    `json:"page"`
	Fields   string `json:"fields"`
	Full     bool   `json:"full"`
}

func (s *Server) reconSearch(w http.ResponseWriter, r *http.Request) {
	var req reconSearchReq
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	req.Provider = strings.ToLower(strings.TrimSpace(req.Provider))
	if req.Provider == "" {
		req.Provider = "fofa"
	}
	req.Query = strings.TrimSpace(req.Query)
	if req.Query == "" {
		writeErr(w, 400, "query is required")
		return
	}
	if req.Size <= 0 {
		req.Size = 100
	}
	if req.Size > reconMaxSize {
		req.Size = reconMaxSize
	}
	if req.Page <= 0 {
		req.Page = 1
	}
	base, key := s.reconConfig(req.Provider)
	if key == "" {
		writeErr(w, 400, fmt.Sprintf("未配置 %s API Key（可在「系统设置 → 资产管理」或环境变量 %s 配置）", req.Provider, reconEnvName(req.Provider)))
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), reconHTTPTimeout)
	defer cancel()
	var (
		fields  []string
		results []map[string]any
		total   int
		err     error
	)
	switch req.Provider {
	case "fofa":
		fields, results, total, err = reconQueryFofa(ctx, base, key, req)
	case "zoomeye":
		fields, results, total, err = reconQueryZoomEye(ctx, base, key, req)
	case "quake":
		fields, results, total, err = reconQueryQuake(ctx, base, key, req)
	case "shodan":
		fields, results, total, err = reconQueryShodan(ctx, base, key, req)
	default:
		err = fmt.Errorf("unsupported provider: %s", req.Provider)
	}
	if err != nil {
		writeErr(w, 502, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{
		"provider": req.Provider,
		"query":    req.Query,
		"fields":   fields,
		"results":  results,
		"total":    total,
		"page":     req.Page,
		"size":     len(results),
	})
}

func reconEnvName(provider string) string {
	_, _, env, _ := reconSettingKeys(provider)
	return env
}

func reconSplitFields(raw string) []string {
	parts := strings.Split(strings.ReplaceAll(raw, "，", ","), ",")
	out := make([]string, 0, len(parts))
	for _, p := range parts {
		if v := strings.TrimSpace(p); v != "" {
			out = append(out, v)
		}
	}
	return out
}

func reconHTTPJSON(ctx context.Context, method, target string, headers map[string]string, body any) (map[string]any, error) {
	var rd io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return nil, err
		}
		rd = strings.NewReader(string(b))
	}
	req, err := http.NewRequestWithContext(ctx, method, target, rd)
	if err != nil {
		return nil, err
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("User-Agent", "PdsTz-Recon/1.0")
	for k, v := range headers {
		req.Header.Set(k, v)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return nil, err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return nil, fmt.Errorf("%s 返回 HTTP %d: %s", "上游", resp.StatusCode, truncateRunes(string(raw), 300))
	}
	var out map[string]any
	if err := json.Unmarshal(raw, &out); err != nil {
		return nil, fmt.Errorf("上游响应不是 JSON: %s", truncateRunes(string(raw), 200))
	}
	return out, nil
}

func reconString(v any) string {
	switch t := v.(type) {
	case string:
		return t
	case float64:
		if t == float64(int64(t)) {
			return strconv.FormatInt(int64(t), 10)
		}
		return strconv.FormatFloat(t, 'f', -1, 64)
	case bool:
		if t {
			return "true"
		}
		return "false"
	case nil:
		return ""
	default:
		b, _ := json.Marshal(t)
		return string(b)
	}
}

// reconQueryFofa：POST/GET https://fofa.info/api/v1/search/all?key=&qbase64=&fields=&page=&size=&full=
func reconQueryFofa(ctx context.Context, base, key string, req reconSearchReq) ([]string, []map[string]any, int, error) {
	fields := reconSplitFields(req.Fields)
	if len(fields) == 0 {
		fields = []string{"host", "ip", "port", "domain", "title", "protocol", "country", "province", "city", "server"}
	}
	u, err := url.Parse(base)
	if err != nil {
		return nil, nil, 0, err
	}
	q := u.Query()
	q.Set("key", key)
	q.Set("qbase64", base64.StdEncoding.EncodeToString([]byte(req.Query)))
	q.Set("fields", strings.Join(fields, ","))
	q.Set("page", strconv.Itoa(req.Page))
	q.Set("size", strconv.Itoa(req.Size))
	if req.Full {
		q.Set("full", "true")
	}
	u.RawQuery = q.Encode()
	data, err := reconHTTPJSON(ctx, http.MethodGet, u.String(), nil, nil)
	if err != nil {
		return nil, nil, 0, err
	}
	if code, ok := data["error"].(bool); ok && code {
		return nil, nil, 0, fmt.Errorf("FOFA 错误: %v", data["errmsg"])
	}
	total := int(reconFloat(data["total"]))
	rows := reconAnySlice(data["results"])
	results := make([]map[string]any, 0, len(rows))
	for _, row := range rows {
		arr, ok := row.([]any)
		if !ok {
			continue
		}
		m := map[string]any{}
		for i, f := range fields {
			if i < len(arr) {
				m[f] = arr[i]
			}
		}
		results = append(results, m)
	}
	return fields, results, total, nil
}

func reconFloat(v any) float64 {
	switch t := v.(type) {
	case float64:
		return t
	case int:
		return float64(t)
	case string:
		f, _ := strconv.ParseFloat(t, 64)
		return f
	}
	return 0
}

func reconAnySlice(v any) []any {
	if s, ok := v.([]any); ok {
		return s
	}
	return nil
}

// reconQueryZoomEye：POST {base}?query=&page=&pagesize=  Header API-KEY
func reconQueryZoomEye(ctx context.Context, base, key string, req reconSearchReq) ([]string, []map[string]any, int, error) {
	fields := reconSplitFields(req.Fields)
	if len(fields) == 0 {
		fields = []string{"ip", "port", "domain", "hostname", "title", "service", "app", "country", "city"}
	}
	u, err := url.Parse(base)
	if err != nil {
		return nil, nil, 0, err
	}
	q := u.Query()
	q.Set("query", req.Query)
	q.Set("page", strconv.Itoa(req.Page))
	q.Set("pagesize", strconv.Itoa(req.Size))
	u.RawQuery = q.Encode()
	data, err := reconHTTPJSON(ctx, http.MethodPost, u.String(), map[string]string{"API-KEY": key}, map[string]any{})
	if err != nil {
		return nil, nil, 0, err
	}
	total := int(reconFloat(data["total"]))
	rows := reconAnySlice(data["data"])
	if rows == nil {
		rows = reconAnySlice(data["matches"])
	}
	results := make([]map[string]any, 0, len(rows))
	for _, row := range rows {
		m, ok := row.(map[string]any)
		if !ok {
			continue
		}
		results = append(results, m)
	}
	// ZoomEye 的字段集合来自返回对象，按首条补全 fields（保留请求字段顺序优先）。
	if len(results) > 0 {
		seen := map[string]bool{}
		merged := make([]string, 0, len(fields)+8)
		for _, f := range fields {
			if !seen[f] {
				seen[f] = true
				merged = append(merged, f)
			}
		}
		for k := range results[0] {
			if !seen[k] {
				seen[k] = true
				merged = append(merged, k)
			}
		}
		fields = merged
	}
	return fields, results, total, nil
}

// reconQueryQuake：POST {base}  Header X-QuakeToken  body {query, start, size}
func reconQueryQuake(ctx context.Context, base, key string, req reconSearchReq) ([]string, []map[string]any, int, error) {
	fields := reconSplitFields(req.Fields)
	if len(fields) == 0 {
		fields = []string{"ip", "port", "domain", "service.name", "service.http.title", "location.country_cn", "location.province_cn", "location.city_cn"}
	}
	body := map[string]any{
		"query": req.Query,
		"start": (req.Page - 1) * req.Size,
		"size":  req.Size,
	}
	data, err := reconHTTPJSON(ctx, http.MethodPost, base, map[string]string{"X-QuakeToken": key}, body)
	if err != nil {
		return nil, nil, 0, err
	}
	if code := int(reconFloat(data["code"])); code != 0 && code != 200 {
		return nil, nil, 0, fmt.Errorf("Quake 错误: %v %v", data["message"], data["code"])
	}
	inner, _ := data["data"].(map[string]any)
	if inner == nil {
		inner = data
	}
	total := int(reconFloat(inner["total"]))
	rows := reconAnySlice(inner["items"])
	if rows == nil {
		rows = reconAnySlice(inner["data"])
	}
	results := make([]map[string]any, 0, len(rows))
	for _, row := range rows {
		m, ok := row.(map[string]any)
		if !ok {
			continue
		}
		results = append(results, reconFlattenQuake(m))
	}
	if len(results) > 0 {
		seen := map[string]bool{}
		merged := make([]string, 0, len(fields)+8)
		for _, f := range fields {
			if !seen[f] {
				seen[f] = true
				merged = append(merged, f)
			}
		}
		for k := range results[0] {
			if !seen[k] {
				seen[k] = true
				merged = append(merged, k)
			}
		}
		fields = merged
	}
	return fields, results, total, nil
}

// reconFlattenQuake 把 Quake 的嵌套字段摊平成 "a.b" 键，便于表格直接展示。
func reconFlattenQuake(m map[string]any) map[string]any {
	out := map[string]any{}
	var walk func(prefix string, v any)
	walk = func(prefix string, v any) {
		mm, ok := v.(map[string]any)
		if !ok {
			if prefix != "" {
				out[prefix] = v
			}
			return
		}
		for k, vv := range mm {
			key := k
			if prefix != "" {
				key = prefix + "." + k
			}
			switch vv.(type) {
			case map[string]any:
				walk(key, vv)
			default:
				out[key] = vv
			}
		}
	}
	walk("", m)
	return out
}

// reconQueryShodan：GET {base}?key=&query=&page=&minify=false
func reconQueryShodan(ctx context.Context, base, key string, req reconSearchReq) ([]string, []map[string]any, int, error) {
	fields := reconSplitFields(req.Fields)
	if len(fields) == 0 {
		fields = []string{"ip_str", "port", "hostnames", "domains", "org", "country_name", "product", "title", "server"}
	}
	u, err := url.Parse(base)
	if err != nil {
		return nil, nil, 0, err
	}
	q := u.Query()
	q.Set("key", key)
	q.Set("query", req.Query)
	q.Set("page", strconv.Itoa(req.Page))
	u.RawQuery = q.Encode()
	data, err := reconHTTPJSON(ctx, http.MethodGet, u.String(), nil, nil)
	if err != nil {
		return nil, nil, 0, err
	}
	total := int(reconFloat(data["total"]))
	rows := reconAnySlice(data["matches"])
	results := make([]map[string]any, 0, len(rows))
	for _, row := range rows {
		m, ok := row.(map[string]any)
		if !ok {
			continue
		}
		flat := map[string]any{}
		for _, f := range fields {
			if v, ok := m[f]; ok {
				flat[f] = v
			}
		}
		if v, ok := m["ip_str"]; ok {
			if _, has := flat["ip_str"]; !has {
				flat["ip_str"] = v
			}
		}
		if len(flat) == 0 {
			flat = m
		}
		results = append(results, flat)
	}
	if len(results) > 0 {
		seen := map[string]bool{}
		merged := make([]string, 0, len(fields)+8)
		for _, f := range fields {
			if !seen[f] {
				seen[f] = true
				merged = append(merged, f)
			}
		}
		for k := range results[0] {
			if !seen[k] {
				seen[k] = true
				merged = append(merged, k)
			}
		}
		fields = merged
	}
	return fields, results, total, nil
}

// ---------- AI 自然语言解析（自然语言 → 查询语法） ----------

// reconParseReq 对应原项目 POST /api/fofa/parse 的请求体。
type reconParseReq struct {
	Provider string `json:"provider"`
	Text     string `json:"text"`
}

const reconParseSystemPrompt = `你是网络测绘引擎的查询语法专家。把用户的中文/英文自然语言需求翻译成对应测绘平台的查询语句。
规则：
1. 只输出查询语句本身，不要解释、不要代码块、不要引号包裹整体。
2. 使用该平台支持的语法（FOFA: field="value" && || !；ZoomEye: field="value" AND/OR/NOT；Quake: field:"value" AND/OR；Shodan: key:value）。
3. 字符串值用双引号；不确定的字段用最常见等价写法。
4. 如果需求里没有明确的资产/技术特征，给出一个最接近的通用查询。`

// reconParse 用当前激活的 LLM 把自然语言解析为查询语法。
func (s *Server) reconParse(w http.ResponseWriter, r *http.Request) {
	var req reconParseReq
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	req.Provider = strings.ToLower(strings.TrimSpace(req.Provider))
	if req.Provider == "" {
		req.Provider = "fofa"
	}
	req.Text = strings.TrimSpace(req.Text)
	if req.Text == "" {
		writeErr(w, 400, "text is required")
		return
	}
	prov, ok := s.activeChatProvider()
	if !ok || prov == nil {
		writeErr(w, 400, "未配置可用的 LLM（请先在「系统 → LLM」配置并激活一个模型），可直接手写查询语法")
		return
	}
	ctx, cancel := context.WithTimeout(r.Context(), 30*time.Second)
	defer cancel()
	msg, _, _, err := prov.Complete(ctx, llm.CompletionRequest{
		System:    []string{reconParseSystemPrompt},
		Messages:  []llm.Message{llm.UserText(fmt.Sprintf("平台: %s\n需求: %s", req.Provider, req.Text))},
		MaxTokens: 256,
		Thinking:  "disabled",
	})
	if err != nil {
		writeErr(w, 502, "AI 解析失败: "+err.Error())
		return
	}
	q := strings.TrimSpace(msg.Text())
	q = strings.Trim(q, "`\n\r ")
	q = strings.TrimPrefix(q, "query:")
	q = strings.TrimSpace(strings.Trim(q, "\""))
	if q == "" {
		writeErr(w, 502, "AI 未返回查询语句")
		return
	}
	writeJSON(w, 200, map[string]any{
		"provider":    req.Provider,
		"query":       q,
		"explanation": "",
		"warnings":    []string{},
	})
}

// activeChatProvider 返回当前激活 LLM 配置对应的 provider（未配置返回 false）。
func (s *Server) activeChatProvider() (llm.Provider, bool) {
	if s.m == nil || s.m.pg == nil {
		return nil, false
	}
	active, err := s.m.pg.ActiveProfile()
	if err != nil || active == nil {
		return nil, false
	}
	prov, _, ok := s.providerForProfile(active.ID)
	return prov, ok
}

// reconImport POST /api/recon/import —— 把查询结果入库（复用资产导入逻辑）。
// 请求体：{"project_id":"2","assets":[{host,ip,domain,port,protocol,...}]}
func (s *Server) reconImport(w http.ResponseWriter, r *http.Request) {
	var req struct {
		ProjectID flexString `json:"project_id"`
		Source    string     `json:"source"`
		Assets    []struct {
			Target   string `json:"target"`
			Host     string `json:"host"`
			Domain   string `json:"domain"`
			IP       string `json:"ip"`
			Port     int    `json:"port"`
			Protocol string `json:"protocol"`
		} `json:"assets"`
	}
	if err := decode(r, &req); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	if len(req.Assets) == 0 {
		writeErr(w, 400, "assets is empty")
		return
	}
	// 组装成 /api/assets/import 的请求体再走同一逻辑（避免重复代码）。
	body := map[string]any{"source": req.Source, "assets": []map[string]any{}}
	for _, a := range req.Assets {
		item := map[string]any{"project_id": string(req.ProjectID), "target": a.Target, "host": a.Host, "domain": a.Domain, "ip": a.IP, "port": a.Port, "protocol": a.Protocol}
		body["assets"] = append(body["assets"].([]map[string]any), item)
	}
	raw, _ := json.Marshal(body)
	r2 := r.Clone(r.Context())
	r2.Body = io.NopCloser(strings.NewReader(string(raw)))
	s.dshImportAssets(w, r2)
}
