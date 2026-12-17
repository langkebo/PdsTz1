package db

import (
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"

	"github.com/langkebo/PdsTz1/config"
)

// dshMcpSeed 描述一个随仓库分发的 stdio MCP server（来自原 DesBot/DSH 的 MCP 能力面）。
// 目录相对 config.BaseDir()（即二进制所在目录），脚本相对该目录。
type dshMcpSeed struct {
	Name   string
	Dir    string
	Script string
}

// dshMcpSeeds 是「ARTEX 后端 + DSH 内核」整合的 MCP 能力面：
//   - workflow-pipeline：25 个 workflow_* 工具（A 线 fscan/spray/ehole 扫描编排）
//   - pentrack：20 个工具（项目图谱：项目/事实/资产/漏洞/链路/报告）
//
// 这两个 server 都是纯 Python stdio MCP，ARTEX 现有 MCP 客户端（mcp_servers 表）
// 可直接拉起，无需改内核。默认 enabled=false，由用户在「系统 → MCP」页启用，
// 避免自动拉起未配置的外部工具链。
var dshMcpSeeds = []dshMcpSeed{
	{"workflow-pipeline", "mcp-servers/workflow-pipeline", "mcp_server.py"},
	{"pentrack", "mcp-servers/pentrack", "mcp_server.py"},
}

// resolvePythonForMCP 解析 MCP server 使用的 Python 解释器：
//
//	env PdsTz_PYTHON > 能 import mcp 的 python3/python > 任意 python3/python
//
// workflow-pipeline 的 mcp_server.py 依赖 mcp 库（FastMCP），所以优先挑一个
// 真能 import mcp 的解释器（本机常见：Anaconda python、嵌入式 python）。
func resolvePythonForMCP() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_PYTHON")); v != "" {
		return v
	}
	var cands []string
	seen := map[string]bool{}
	add := func(p string) {
		p = strings.TrimSpace(p)
		if p == "" || seen[strings.ToLower(p)] {
			return
		}
		if _, err := os.Stat(p); err != nil {
			return
		}
		seen[strings.ToLower(p)] = true
		cands = append(cands, p)
	}
	for _, c := range []string{"python3", "python"} {
		if p, err := exec.LookPath(c); err == nil {
			add(p)
		}
	}
	// Windows 上 LookPath 只返回第一个命中；用 `where` 拿到全部候选（如 Anaconda
	// 的 python 常排在 workbuddy 自带 python 之后）。
	if runtime.GOOS == "windows" {
		for _, c := range []string{"python3", "python"} {
			if out, err := exec.Command("where", c).Output(); err == nil {
				for _, line := range strings.Split(string(out), "\n") {
					add(line)
				}
			}
		}
	}
	// 优先能 import mcp 的
	for _, p := range cands {
		if pythonHasMCP(p) {
			return p
		}
	}
	if len(cands) > 0 {
		return cands[0]
	}
	return ""
}

// pythonHasMCP 判断解释器能否 import mcp。
func pythonHasMCP(py string) bool {
	cmd := exec.Command(py, "-c", "import mcp")
	return cmd.Run() == nil
}

// seedDSHMcpServers 把 DSH 侧的 MCP server 种进 mcp_servers 表（幂等：仅缺失时插入，
// 不覆盖用户已编辑/已启用的配置）。脚本不存在时跳过，保证在未携带 mcp-servers/
// 的部署里也能正常启动。
func (d *DB) seedDSHMcpServers() error {
	base := config.BaseDir()
	py := resolvePythonForMCP()
	if py == "" {
		py = "python"
	}
	for _, s := range dshMcpSeeds {
		script := filepath.Join(base, s.Dir, s.Script)
		if _, err := os.Stat(script); err != nil {
			continue // 仓库未带该 MCP，跳过
		}
		args, _ := json.Marshal([]string{script})
		env, _ := json.Marshal(map[string]string{})
		if _, err := d.Exec(`
INSERT INTO mcp_servers(name, transport, command, args, env, enabled)
VALUES ($1, 'stdio', $2, $3, $4, false)
ON CONFLICT (name) DO NOTHING`, s.Name, py, string(args), string(env)); err != nil {
			return fmt.Errorf("seed dsh mcp %s: %w", s.Name, err)
		}
		// 已存在的行：若 command 指向的解释器不能 import mcp（如首次 seed 时挑到了
		// 没有 mcp 库的 python），自动纠正到当前解析到的解释器。不动 args/env/enabled。
		if _, err := d.Exec(`
UPDATE mcp_servers SET command=$2
WHERE name=$1 AND transport='stdio' AND command<>$2
  AND (command ILIKE '%python%' OR command='')`, s.Name, py); err != nil {
			return fmt.Errorf("fix dsh mcp %s command: %w", s.Name, err)
		}
	}
	return nil
}
