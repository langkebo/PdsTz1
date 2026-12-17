package server

import (
	"encoding/json"
	"log"
	"os"
	"path/filepath"
	"strconv"

	"github.com/langkebo/PdsTz1/config"
)

// ============================================================================
// 双写凭据同步（pentrack / platform-vuln 的 .drt_config.json）
//
// 背景：pentrack 的双写钩子（core/desredteam_sync.py）与 platform-vuln（HTTP 版）
// 都从各自目录的 `.drt_config.json` 读平台地址与凭据；没有凭据时双写会「静默跳过」，
// 表现是「pentrack 落库成功、平台看不到」。
//
// PdsTz 的登录是单管理员（用户名固定 PdsTz，口令以 bcrypt 存 settings 表），
// 所以在「首次 setup / 登录成功 / 改密成功」时把口令写到两份 .drt_config.json：
//   - <BaseDir>/mcp-servers/pentrack/.drt_config.json   （PdsTz 自己拉起的 MCP）
//   - <DSH_HOME>/resources/pentrack/.drt_config.json    （DSH 内核拉起的 MCP）
//
// 说明：原项目（DesRedTeam）也是把平台口令明文放在 .drt_config.json（见技术文档 11.5），
// 这里保持同样约定；文件权限 0600，并已在 .gitignore 中排除，不入库。
// ============================================================================

type drtConfig struct {
	URL      string `json:"url"`
	Username string `json:"username"`
	Password string `json:"password"`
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

// syncDualWriteConfig 把平台地址与账号口令写入 pentrack 的 .drt_config.json。
// 密码为空时不做任何事（例如启动时没有明文口令可用）。
func (s *Server) syncDualWriteConfig(password string) {
	if password == "" {
		return
	}
	cfg := drtConfig{
		URL:      "http://127.0.0.1:" + strconv.Itoa(config.SelfPort()),
		Username: "PdsTz",
		Password: password,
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
		log.Printf("[dualwrite] 双写配置已同步: %s", p)
	}
}
