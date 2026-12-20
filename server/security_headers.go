package server

import "net/http"

// securityHeaders adds baseline defense-in-depth response headers to PdsTz's
// own HTTP responses (R6). Both headers are set on the ResponseWriter before
// the wrapped handler runs, so they are present before any WriteHeader call
// (including error/JSON paths and the webui static handler).
//
// Deliberately NOT set here:
//   - Content-Security-Policy: the embedded Next.js static export relies on
//     inline hydration scripts; a strict CSP would require nonces/hashes and
//     could break the UI, so CSP is deferred (see R6 report).
//   - Strict-Transport-Security: PdsTz is served over plain HTTP locally, so
//     HSTS would have no effect and could poison localhost HTTPS later.
//
// This middleware only wraps PdsTz's own handler. The separate vshell proxy
// (server/vshell_proxy.go) keeps stripping X-Frame-Options/CSP from proxied
// responses so the UI can embed vshell in an iframe.
func securityHeaders(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		h := w.Header()
		h.Set("X-Content-Type-Options", "nosniff")
		h.Set("X-Frame-Options", "SAMEORIGIN")
		next.ServeHTTP(w, r)
	})
}
