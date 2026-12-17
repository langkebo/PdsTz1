package configs

import "testing"

func TestDefaultAssetRules(t *testing.T) {
	rules, err := DefaultAssetRules()
	if err != nil {
		t.Fatalf("DefaultAssetRules: %v", err)
	}
	if len(rules) == 0 {
		t.Fatal("expected at least one default asset rule")
	}
	found := false
	for _, r := range rules {
		if r.Pattern == "" || r.Kind == "" {
			t.Fatalf("empty rule: %+v", r)
		}
		if r.Kind == "exact_ip" && r.Pattern == "47.108.214.29" {
			found = true
			if !r.Enabled {
				t.Fatalf("production-server rule should be enabled: %+v", r)
			}
		}
	}
	if !found {
		t.Fatalf("production-server exact_ip rule missing: %+v", rules)
	}
}

func TestTranslateAssetEntry(t *testing.T) {
	cases := []struct {
		name        string
		entry       assetEntry
		wantKind    string
		wantPattern string
	}{
		{"ip regex", assetEntry{Kind: "ip", Pattern: `\b47\.108\.214\.29\b`}, "exact_ip", "47.108.214.29"},
		{"plain ip", assetEntry{Kind: "ip", Pattern: "203.0.113.10"}, "exact_ip", "203.0.113.10"},
		{"domain", assetEntry{Kind: "domain", Pattern: "example.com"}, "exact_domain", "example.com"},
		{"cidr", assetEntry{Kind: "cidr", Pattern: "203.0.113.0/24"}, "cidr", "203.0.113.0/24"},
		{"url", assetEntry{Kind: "url", Pattern: "https://a.example/login"}, "exact_url", "https://a.example/login"},
		{"empty", assetEntry{Kind: "ip", Pattern: "  "}, "", ""},
		{"unknown kind", assetEntry{Kind: "regex", Pattern: ".*"}, "", ""},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			k, p := translateAssetEntry(c.entry)
			if k != c.wantKind || p != c.wantPattern {
				t.Fatalf("got (%q,%q), want (%q,%q)", k, p, c.wantKind, c.wantPattern)
			}
		})
	}
}
