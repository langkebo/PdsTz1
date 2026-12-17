package toolguard

import (
	"strings"
	"testing"
)

func TestScrubSecretsDropsInfraCredentials(t *testing.T) {
	in := []string{"PATH=/bin", "PdsTz_PG_DSN=postgres://a:b@pg/x", "PdsTz_DOCKER_PROXY_TOKEN=t", "PdsTz_GATEWAY_TOKEN=g", "POSTGRES_PASSWORD=p", "HOME=/tmp"}
	got := strings.Join(ScrubSecrets(in), " ")
	if got != "PATH=/bin HOME=/tmp" {
		t.Fatalf("ScrubSecrets = %q", got)
	}
}
