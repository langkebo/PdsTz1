package db

import "testing"

func TestExternalMcpSeedsRegistered(t *testing.T) {
	byName := map[string]externalMcpSeed{}
	for _, s := range externalMcpSeeds {
		byName[s.Name] = s
	}
	for _, name := range []string{"chrome", "ida"} {
		if _, ok := byName[name]; !ok {
			t.Fatalf("external MCP seed %q not registered", name)
		}
	}
}

func TestChromeExternalSeedResolve(t *testing.T) {
	var seed *externalMcpSeed
	for i := range externalMcpSeeds {
		if externalMcpSeeds[i].Name == "chrome" {
			seed = &externalMcpSeeds[i]
		}
	}
	if seed == nil {
		t.Skip("chrome seed missing")
	}
	cmd, args, _, ok := seed.Resolve("python")
	if !ok {
		t.Skip("npx not available on this host — skip")
	}
	if cmd != "npx" || len(args) < 2 {
		t.Fatalf("chrome resolve = (%q, %v), want npx + package args", cmd, args)
	}
	found := false
	for _, a := range args {
		if a == "chrome-devtools-mcp@1.17.0" {
			found = true
		}
	}
	if !found {
		t.Fatalf("chrome args missing pinned package: %v", args)
	}
}

func TestIdaExternalSeedResolve(t *testing.T) {
	var seed *externalMcpSeed
	for i := range externalMcpSeeds {
		if externalMcpSeeds[i].Name == "ida" {
			seed = &externalMcpSeeds[i]
		}
	}
	if seed == nil {
		t.Skip("ida seed missing")
	}
	cmd, args, _, ok := seed.Resolve("")
	if ok {
		t.Fatalf("ida seed with empty python should be unavailable, got %q %v", cmd, args)
	}
}
