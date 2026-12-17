package server

import (
	"log"
	"os"
	"path/filepath"
	"strings"

	"github.com/langkebo/PdsTz1/config"
)

// ensureDSHCordisPatch 把 DSH 运行目录的 cordis.patch.yml 里 MCP 双写目标从
// DSH 默认的 8080 改成 PdsTz 的端口（默认 8787），并给 platform-vuln 注入
// HTTP 版所需 env。只在文件里仍是旧默认值时改写（幂等），首次改写前备份 .bak。
//
// 为什么需要：DSH asar 的 hostEnvironment 把 DSH_DRT_URL 写死为 8080（且会覆盖
// 外部传入的同名环境变量），DSH 会话里拉起的 pentrack/platform-vuln 会打 8080；
// PdsTz 虽然额外监听了 8080 兼容端口（见 cmd/pdstz/main.go），但直接把 MCP
// 目标指到真实端口更干净，也避免 8080 被 DRT 占用时写错库。
func ensureDSHCordisPatch() {
	home := config.DSHHome()
	if home == "" {
		return
	}
	p := filepath.Join(home, "dsh-home", "profiles", "desktop", "cordis.patch.yml")
	b, err := os.ReadFile(p)
	if err != nil {
		return
	}
	s := string(b)
	orig := s
	target := "http://127.0.0.1:" + itoa(config.SelfPort())

	// pentrack: 旧的 8080 默认 → PdsTz 端口
	s = strings.ReplaceAll(s,
		`DESREDTEAM_BASE_URL: !!js "process.env.DSH_DRT_URL || 'http://127.0.0.1:8080'"`,
		`DESREDTEAM_BASE_URL: "`+target+`"`)

	// platform-vuln: 旧的 PLATFORM_DB（sqlite 直连）→ HTTP 版 env
	oldPlatform := `        env:
          PLATFORM_DB: !!js "process.env.DSH_PLATFORM_DB"`
	newPlatform := `        env:
          PdsTz_DRT_URL: "` + target + `"
          PdsTz_DRT_USER: "PdsTz"
          DESREDTEAM_BASE_URL: "` + target + `"`
	s = strings.ReplaceAll(s, oldPlatform, newPlatform)

	if s == orig {
		return
	}
	// 首次改写前备份（只备份一次）。
	bak := p + ".pdstz-bak"
	if _, err := os.Stat(bak); os.IsNotExist(err) {
		_ = os.WriteFile(bak, b, 0o644)
	}
	if err := os.WriteFile(p, []byte(s), 0o644); err != nil {
		log.Printf("[dsh] 更新 cordis.patch.yml 失败: %v", err)
		return
	}
	log.Printf("[dsh] 已把 cordis.patch.yml 的 MCP 双写目标改为 %s", target)
}

func itoa(n int) string {
	if n == 0 {
		return "0"
	}
	neg := n < 0
	if neg {
		n = -n
	}
	var buf [20]byte
	i := len(buf)
	for n > 0 {
		i--
		buf[i] = byte('0' + n%10)
		n /= 10
	}
	if neg {
		i--
		buf[i] = '-'
	}
	return string(buf[i:])
}
