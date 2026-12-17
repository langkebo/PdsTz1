package server

import (
	"path/filepath"

	"github.com/langkebo/PdsTz1/config"
	"github.com/langkebo/PdsTz1/guard"
)

// initDisciplinePolicy wires the two DSH-derived discipline gates (outbound
// fingerprint gate + non-blocking gate) into the guard package. Settings are read
// fresh from the DB on every call (cheap; the values are hot-tunable), and the
// decision logs go to <DSH_HOME>/dsh-home/logs (matching the DSH plugin layout)
// or <dataDir>/logs when DSH is not configured.
func initDisciplinePolicy(s *Server) {
	logDir := filepath.Join(s.dataDir, "logs")
	if home := config.DSHHome(); home != "" {
		logDir = filepath.Join(home, "dsh-home", "logs")
	}
	guard.SetPolicy(&guard.Policy{
		Enabled: true,
		LogDir:  logDir,
		Settings: func(key, def string) string {
			if s.m == nil || s.m.pg == nil {
				return def
			}
			v, ok, err := s.m.pg.GetSetting(key)
			if err != nil || !ok {
				return def
			}
			return v
		},
	})
}
