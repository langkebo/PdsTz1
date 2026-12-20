package server

import (
	"context"
	"log"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"time"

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

	// 已是字面量的旧端口（历史安装/端口迁移后的遗留）：只归一化这两个 MCP 双写
	// env key 的 `http://127.0.0.1:<port>`，否则端口变更后 MCP 仍打向死端口
	// （ensureDSHCordisPatch 早期只认上面的 8080 旧形态，对 literal 不生效）。
	literalRe := regexp.MustCompile(`(DESREDTEAM_BASE_URL|PdsTz_DRT_URL):\s*"http://127\.0\.0\.1:\d+"`)
	s = literalRe.ReplaceAllString(s, `${1}: "`+target+`"`)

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

// ensureBotModelEffort 在启动时调用 scripts/fix-bot-model-effort.mjs，幂等补齐
// 运行态/seed Bot 缺失的 model/effort（2026-12-19：信息收集、C2 缺 model+effort，
// pentestdb 缺 effort）。纯 text/JSON 处理由脚本负责（保留原字节风格），Go 侧只负责
// 找 node 并以超时+非阻断方式调度；失败只记日志，不影响服务启动。
// 首次自举后 seed 已是修复版，这里主要覆盖「已 seed 过的旧安装」。
func ensureBotModelEffort() {
	home := config.DSHHome()
	if home == "" {
		return
	}
	script := filepath.Join(home, "scripts", "fix-bot-model-effort.mjs")
	if !fileExists(script) {
		return
	}
	node := patchCheckNodePath(home)
	if node == "" {
		if p, err := exec.LookPath("node"); err == nil {
			node = p
		}
	}
	if node == "" {
		log.Printf("[dsh-bot-effort] 未找到 node，跳过 Bot model/effort 补齐")
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, node, script, "--root", home)
	out, err := cmd.CombinedOutput()
	if err != nil {
		log.Printf("[dsh-bot-effort] 补齐失败（不阻断）: %v | %s", err, strings.TrimSpace(string(out)))
		return
	}
	text := strings.TrimSpace(string(out))
	if text != "" && !strings.Contains(text, "无需改动") {
		log.Printf("[dsh-bot-effort] %s", text)
	}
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
