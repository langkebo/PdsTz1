package server

import (
	"context"
	"encoding/json"
	"log"
	"os"
	"path/filepath"
	"strconv"
	"time"

	"github.com/langkebo/PdsTz1/config"
)

// ============================================================================
// 双写凭据同步（pentrack / platform-vuln 的 .drt_config.json）
//
// 背景：pentrack 的双写钩子（core/desredteam_sync.py）与 platform-vuln（HTTP 版）
// 都从各自目录的 `.drt_config.json` 读平台地址与凭据；没有凭据时双写会「静默跳过」，
// 表现是「pentrack 落库成功、平台看不到」。
//
// P2-9：不再把登录口令明文写入 .drt_config.json，改为签发短时服务 token
// （HS256 JWT，scope=service，带 pwd_ver，有效期 serviceTokenTTL）。
//   - 调用方优先使用 token；config 中不再包含 password 字段；
//   - 改密会 bump pwd_ver，旧 token 立即失效，由 syncDualWriteConfig 重签；
//   - 文件权限 0600，并已在 .gitignore 中排除，不入库。
//
// 写入位置：
//   - <BaseDir>/mcp-servers/pentrack/.drt_config.json   （PdsTz 自己拉起的 MCP）
//   - <DSH_HOME>/resources/pentrack/.drt_config.json    （DSH 内核拉起的 MCP）
// ============================================================================

type drtConfig struct {
	URL       string `json:"url"`
	Username  string `json:"username,omitempty"`
	Token     string `json:"token,omitempty"`
	ExpiresAt string `json:"expires_at,omitempty"`
}

// dualWriteConfigPaths 返回需要写入 .drt_config.json 的目录（不存在则跳过）。
func dualWriteConfigPaths() []string {
	var dirs []string
	if base := config.BaseDir(); base != "" {
		dirs = append(dirs, filepath.Join(base, "mcp-servers", "pentrack"))
	}
	if home := config.DSHHome(); home != "" {
		dirs = append(dirs, filepath.Join(home, "resources", "pentrack"))
	}
	return dirs
}

// syncDualWriteConfig 把平台地址与短时服务 token 写入 pentrack 的 .drt_config.json。
// 不再需要明文口令；无法签发（如 jwtKey 未初始化）时跳过。
func (s *Server) syncDualWriteConfig() {
	if s == nil || len(s.jwtKey) == 0 {
		return
	}
	ver, err := s.authPasswordVersion()
	if err != nil {
		log.Printf("[dualwrite] 读取口令版本失败，跳过同步: %v", err)
		return
	}
	token, err := signAuthJWT(s.jwtKey, ver, serviceTokenKey, serviceTokenTTL)
	if err != nil {
		log.Printf("[dualwrite] 签发服务 token 失败: %v", err)
		return
	}
	cfg := drtConfig{
		URL:       "http://127.0.0.1:" + strconv.Itoa(config.SelfPort()),
		Username:  "PdsTz",
		Token:     token,
		ExpiresAt: time.Now().Add(serviceTokenTTL).UTC().Format(time.RFC3339),
	}
	data, err := json.MarshalIndent(cfg, "", "  ")
	if err != nil {
		return
	}
	for _, dir := range dualWriteConfigPaths() {
		if fi, err := os.Stat(dir); err != nil || !fi.IsDir() {
			continue
		}
		p := filepath.Join(dir, ".drt_config.json")
		if err := os.WriteFile(p, append(data, '\n'), 0o600); err != nil {
			log.Printf("[dualwrite] 写入 %s 失败: %v", p, err)
			continue
		}
		// WriteFile 不会收紧已存在文件的权限，显式 chmod 保证 0600。
		if err := os.Chmod(p, 0o600); err != nil {
			log.Printf("[dualwrite] 收紧 %s 权限失败: %v", p, err)
		}
		log.Printf("[dualwrite] 双写配置已同步（服务 token，有效期 %s）: %s", serviceTokenTTL, p)
	}
}

// dualWriteTokenRenewInterval 双写服务 token 的续期间隔：TTL 的一半（12h）。
// 原机制仅在登录/改密/服务启动时签发一次；服务长运行且期间无人登录时，
// 24h TTL 过期后 pentrack/platform-vuln 的双写会静默 skip（"落库成功但平台看不到"）。
const dualWriteTokenRenewInterval = serviceTokenTTL / 2

// runDualWriteTokenRenewer 按 interval 周期性重签双写服务 token，直到 ctx 结束。
// interval 独立成参数便于单测注入短间隔；生产由 startDualWriteTokenRenewer 调用。
func (s *Server) runDualWriteTokenRenewer(ctx context.Context, interval time.Duration) {
	if s == nil || len(s.jwtKey) == 0 || interval <= 0 || ctx == nil {
		return
	}
	t := time.NewTicker(interval)
	defer t.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-t.C:
			s.syncDualWriteConfig()
		}
	}
}

// startDualWriteTokenRenewer 在后台启动续期器（12h 一次，非阻断）。
// s.ctx 在运行态可能为 nil，此时退化为进程级 context，不影响续期。
func (s *Server) startDualWriteTokenRenewer() {
	if s == nil {
		return
	}
	ctx := s.ctx
	if ctx == nil {
		ctx = context.Background()
	}
	go s.runDualWriteTokenRenewer(ctx, dualWriteTokenRenewInterval)
}
