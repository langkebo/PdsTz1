// Package configs 内嵌随仓库发布的配置素材（目前是资产拦截默认规则
// configs/assets.json，含生产服务器 IP 红线）。
package configs

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"regexp"
	"strings"
)

//go:embed assets.json
var assetsJSON []byte

// DefaultAssetRule 是一条内置资产拦截规则（对应 asset_intercept_rules 一行）。
type DefaultAssetRule struct {
	Enabled bool
	Kind    string // exact_domain|exact_ip|exact_url|fuzzy_domain|fuzzy_ip|fuzzy_url|cidr
	Pattern string
	Note    string
}

type assetFile struct {
	Version int          `json:"version"`
	Assets  []assetEntry `json:"assets"`
}

type assetEntry struct {
	ID      string `json:"id"`
	Pattern string `json:"pattern"`
	Flags   string `json:"flags"`
	Note    string `json:"note"`
	Kind    string `json:"kind"`
	Enabled *bool  `json:"enabled"`
}

var ipv4Re = regexp.MustCompile(`\d{1,3}(?:\.\d{1,3}){3}`)

// DefaultAssetRules 解析内嵌的 configs/assets.json，翻译为 PdsTz 的
// asset_intercept_rules 规则（kind/pattern 体系）。
//
// 原项目（DesBot）的 assets.json 用正则 + kind=ip 表达一条拦截；PdsTz 管理页与
// 匹配层用枚举 kind + 纯值 pattern，所以这里把 kind=ip 的正则抽成 IPv4 地址、
// 落成 exact_ip（cidr/domain 等则原样透传）。
func DefaultAssetRules() ([]DefaultAssetRule, error) {
	var f assetFile
	if err := json.Unmarshal(assetsJSON, &f); err != nil {
		return nil, fmt.Errorf("parse configs/assets.json: %w", err)
	}
	out := make([]DefaultAssetRule, 0, len(f.Assets))
	for _, a := range f.Assets {
		enabled := true
		if a.Enabled != nil {
			enabled = *a.Enabled
		}
		kind, pattern := translateAssetEntry(a)
		if kind == "" || pattern == "" {
			continue
		}
		out = append(out, DefaultAssetRule{
			Enabled: enabled,
			Kind:    kind,
			Pattern: pattern,
			Note:    strings.TrimSpace(a.Note),
		})
	}
	return out, nil
}

// translateAssetEntry 把原项目的 kind（ip/domain/cidr/url）翻译成 PdsTz 的
// 规则类型与匹配值。
func translateAssetEntry(a assetEntry) (kind, pattern string) {
	p := strings.TrimSpace(a.Pattern)
	if p == "" {
		return "", ""
	}
	switch strings.ToLower(strings.TrimSpace(a.Kind)) {
	case "ip":
		// 原项目写的是正则（如 \b47\.108\.214\.29\b），抽出其中的 IPv4。
		norm := strings.ReplaceAll(p, `\.`, ".")
		if ip := ipv4Re.FindString(norm); ip != "" {
			return "exact_ip", ip
		}
	case "domain":
		return "exact_domain", p
	case "cidr":
		return "cidr", p
	case "url":
		return "exact_url", p
	}
	return "", ""
}
