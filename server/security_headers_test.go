package server

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

// TestSecurityHeadersHTMLResponse asserts the securityHeaders middleware adds
// X-Content-Type-Options and X-Frame-Options to HTML responses, and that the
// headers are already visible to the wrapped handler before it writes a status
// (i.e. they land before WriteHeader).
func TestSecurityHeadersHTMLResponse(t *testing.T) {
	var sawNosniff, sawFrame string
	html := http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		// Middleware must have set the headers before the handler runs.
		sawNosniff = w.Header().Get("X-Content-Type-Options")
		sawFrame = w.Header().Get("X-Frame-Options")
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte("<!doctype html><html><body>ok</body></html>"))
	})

	rec := httptest.NewRecorder()
	securityHeaders(html).ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/", nil))

	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, want 200", rec.Code)
	}
	if sawNosniff != "nosniff" {
		t.Fatalf("header not set before handler ran: X-Content-Type-Options = %q", sawNosniff)
	}
	if sawFrame != "SAMEORIGIN" {
		t.Fatalf("header not set before handler ran: X-Frame-Options = %q", sawFrame)
	}
	if got := rec.Header().Get("X-Content-Type-Options"); got != "nosniff" {
		t.Fatalf("X-Content-Type-Options = %q, want nosniff", got)
	}
	if got := rec.Header().Get("X-Frame-Options"); got != "SAMEORIGIN" {
		t.Fatalf("X-Frame-Options = %q, want SAMEORIGIN", got)
	}
	if ct := rec.Header().Get("Content-Type"); !strings.HasPrefix(ct, "text/html") {
		t.Fatalf("Content-Type = %q, want text/html...", ct)
	}
	if !strings.Contains(rec.Body.String(), "<html>") {
		t.Fatalf("unexpected HTML body: %q", rec.Body.String())
	}
}

// TestSecurityHeadersAPIJSONUnaffected asserts wrapping the JSON API mux does
// not change status codes, Content-Type, existing response headers or bodies,
// while the security headers are still added.
func TestSecurityHeadersAPIJSONUnaffected(t *testing.T) {
	api := http.NewServeMux()
	api.HandleFunc("GET /api/health", func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		writeJSON(w, http.StatusOK, map[string]any{"ok": true})
	})
	api.HandleFunc("GET /api/protected", func(w http.ResponseWriter, _ *http.Request) {
		writeErr(w, http.StatusUnauthorized, "unauthorized")
	})
	root := http.NewServeMux()
	root.Handle("/api/", api)
	h := securityHeaders(root)

	t.Run("200 json", func(t *testing.T) {
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/health", nil))
		if rec.Code != http.StatusOK {
			t.Fatalf("status = %d, want 200", rec.Code)
		}
		if ct := rec.Header().Get("Content-Type"); ct != "application/json" {
			t.Fatalf("Content-Type = %q, want application/json", ct)
		}
		if cc := rec.Header().Get("Cache-Control"); cc != "no-store" {
			t.Fatalf("Cache-Control = %q, want no-store (handler header clobbered)", cc)
		}
		if got := rec.Header().Get("X-Content-Type-Options"); got != "nosniff" {
			t.Fatalf("X-Content-Type-Options = %q, want nosniff", got)
		}
		if got := rec.Header().Get("X-Frame-Options"); got != "SAMEORIGIN" {
			t.Fatalf("X-Frame-Options = %q, want SAMEORIGIN", got)
		}
		var body map[string]any
		if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
			t.Fatalf("body is not valid JSON: %v (%q)", err, rec.Body.String())
		}
		if body["ok"] != true {
			t.Fatalf("body = %v, want ok=true", body)
		}
	})

	t.Run("401 json", func(t *testing.T) {
		rec := httptest.NewRecorder()
		h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/api/protected", nil))
		if rec.Code != http.StatusUnauthorized {
			t.Fatalf("status = %d, want 401", rec.Code)
		}
		if ct := rec.Header().Get("Content-Type"); ct != "application/json" {
			t.Fatalf("Content-Type = %q, want application/json", ct)
		}
		if got := rec.Header().Get("X-Content-Type-Options"); got != "nosniff" {
			t.Fatalf("X-Content-Type-Options = %q, want nosniff", got)
		}
		if got := rec.Header().Get("X-Frame-Options"); got != "SAMEORIGIN" {
			t.Fatalf("X-Frame-Options = %q, want SAMEORIGIN", got)
		}
		var body map[string]any
		if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
			t.Fatalf("body is not valid JSON: %v (%q)", err, rec.Body.String())
		}
		if body["error"] != "unauthorized" {
			t.Fatalf("body = %v, want error=unauthorized", body)
		}
	})
}

// TestSecurityHeadersWebUIHandler wraps the real webui handler (embedded SPA
// with -tags embedui, 404 stub without) and verifies the headers are present
// without needing PostgreSQL. The no-embed stub returns 404; the embedui build
// returns 200 HTML — both must carry the headers.
func TestSecurityHeadersWebUIHandler(t *testing.T) {
	s := &Server{}
	h := securityHeaders(s.webuiHandler())
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/", nil))

	if rec.Code != http.StatusOK && rec.Code != http.StatusNotFound {
		t.Fatalf("unexpected status = %d, want 200 (embedui) or 404 (stub)", rec.Code)
	}
	if got := rec.Header().Get("X-Content-Type-Options"); got != "nosniff" {
		t.Fatalf("X-Content-Type-Options = %q, want nosniff", got)
	}
	if got := rec.Header().Get("X-Frame-Options"); got != "SAMEORIGIN" {
		t.Fatalf("X-Frame-Options = %q, want SAMEORIGIN", got)
	}
}
