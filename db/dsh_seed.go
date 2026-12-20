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
// Env 是种子时写入 mcp_servers.env 的默认环境变量（可为 nil）。已存在的行不会被覆盖，
// 因此用户改过的 env 永远优先；这里只负责「新装即配好」。
type dshMcpSeed struct {
	Name   string
	Dir    string
	Script string
	Env    map[string]string
}

// dshMcpSeeds 是「ARTEX 后端 + DSH 内核」整合的 MCP 能力面：
//   - workflow-pipeline：25 个 workflow_* 工具（A 线 fscan/spray/ehole 扫描编排）
//   - pentrack：25 个工具（项目图谱：项目/事实/资产/漏洞/链路/报告）
//   - vshell_mcp：DesShell C2 的 MCP（需本机 :8095 的 server_winsvc.exe 在跑）
//
// 这些 server 都是纯 Python stdio MCP，ARTEX 现有 MCP 客户端（mcp_servers 表）
// 可直接拉起，无需改内核。默认 enabled=false，由用户在「系统 → MCP」页启用，
// 避免自动拉起未配置的外部工具链。
var dshMcpSeeds = []dshMcpSeed{
	{Name: "workflow-pipeline", Dir: "mcp-servers/workflow-pipeline", Script: "mcp_server.py"},
	{Name: "pentrack", Dir: "mcp-servers/pentrack", Script: "mcp_server.py"},
	// platform-vuln：平台漏洞库写入/查询（HTTP 调 /api/vulnerabilities 等，见 platform_vuln_mcp.py）。
	{Name: "platform-vuln", Dir: "mcp-servers/pentrack", Script: "platform_vuln_mcp.py"},
	{Name: "vshell_mcp", Dir: "mcp-servers/vshell_mcp", Script: "server.py"},
}

// externalMcpSeed 描述「不在仓库内、由外部包提供」的 stdio MCP server（原项目
// 的 chrome / ida）：命令不是仓库里的 .py 脚本，而是 npx 包（chrome-devtools-mcp）
// 或 pip 包（ida-pro-mcp 的 idalib-mcp 无头入口）。本机未就绪（没装 npx / 没装
// idapro）时 Resolve 返回 ok=false，种子直接跳过，不产生永远起不来的死条目。
type externalMcpSeed struct {
	Name    string
	Resolve func(py string) (cmd string, args []string, env map[string]string, ok bool)
}

// externalMcpSeeds 是原项目 6 个 MCP 里 PdsTz 仓库内没有源码的两个：
//   - chrome：chrome-devtools-mcp（npm 包，需 Node/npx + 本机 Chrome，CDP 取证 ~38 工具）
//   - ida：ida-pro-mcp 2.x 的 idalib-mcp 无头入口（pip 包，需 IDA Pro 9+ 的 idalib 已激活，
//     反编译/函数列表/字符串/交叉引用等 ~66 工具；与 GUI 插件的 :13337 不同，无头模式不需开 IDA）
var externalMcpSeeds = []externalMcpSeed{
	{
		Name: "chrome",
		Resolve: func(string) (string, []string, map[string]string, bool) {
			if _, err := exec.LookPath("npx"); err != nil {
				return "", nil, nil, false
			}
			return "npx", []string{
				"-y", "chrome-devtools-mcp@1.17.0",
				"--headless", "--isolated",
				"--no-usage-statistics", "--no-performance-crux",
			}, nil, true
		},
	},
	{
		Name: "ida",
		Resolve: func(py string) (string, []string, map[string]string, bool) {
			if py == "" || !pythonHasIdaProMCP(py) {
				return "", nil, nil, false
			}
			return py, []string{"-m", "ida_pro_mcp.idalib_supervisor", "--stdio", "--max-workers", "2"}, nil, true
		},
	},
}

// pythonHasIdaProMCP 判断解释器是否装了 ida-pro-mcp 与 idapro（idalib 的 Python 绑定）。
// 两个都要：ida_pro_mcp 是 MCP 服务本体，idapro 是其 worker 加载 IDA 库的入口。
func pythonHasIdaProMCP(py string) bool {
	cmd := exec.Command(py, "-c", "import ida_pro_mcp.idalib_supervisor, idapro")
	return cmd.Run() == nil
}

// hasPythonMCP 判断解释器是否能 import mcp（与 pythonHasMCP 同义，供外部种子复用）。

// dshSeedEnv 返回某个 seed 的默认 env（在 seed 时注入）。
// pentrack 的双写钩子（core/desredteam_sync.py）默认写死 DRT :8080；PdsTz 的端口
// 通常不同，这里按当前运行配置注入双写目标，让「装好即能双写」。
func dshSeedEnv(name string) map[string]string {
	switch name {
	case "pentrack":
		return map[string]string{
			// 双写目标 = PdsTz 自身（端口来自配置/环境变量，默认 18810）
			"PENTRACK_DRT_URL":    "http://127.0.0.1:" + selfPort(),
			"DESREDTEAM_BASE_URL": "http://127.0.0.1:" + selfPort(),
			// 双写默认开启；口令留空（由用户在「系统 → MCP」页或 .drt_config.json 填）
			"DESREDTEAM_SYNC": "1",
			// 双写钩子默认用 admin 登录 DRT；PdsTz 的登录用户名固定是 PdsTz。
			"DESREDTEAM_USER":   "PdsTz",
			"PENTRACK_DRT_USER": "PdsTz",
		}
	case "platform-vuln":
		// 平台漏洞库写入/查询（HTTP 版 platform_vuln_mcp.py）：与 pentrack 同一套双写配置。
		return map[string]string{
			"PdsTz_DRT_URL":       "http://127.0.0.1:" + selfPort(),
			"DESREDTEAM_BASE_URL": "http://127.0.0.1:" + selfPort(),
			"PdsTz_DRT_USER":      "PdsTz",
			"DESREDTEAM_USER":     "PdsTz",
			"DESREDTEAM_SYNC":     "1",
		}
	case "vshell_mcp":
		// C2 面板默认端口 :8095（Windows=DesShell server_winsvc.exe，Linux=vshell）。
		// 认证按环境切换（见 mcp-servers/vshell_mcp/server.py 三模式）：
		//   - 配了 PdsTz_VSHELL_USER（或 config deshell.vshell_user）→ 正版 vshell 双头
		//     （VSHELL_USER/VSHELL_PASS：POST /api/login 拿 JWT + Basic）；
		//   - 否则 → 本地 DesShell Bearer（VSHELL_TOKEN，须与 server_winsvc -t 一致）。
		url := strings.TrimRight(strings.TrimSpace(config.VshellURL()), "/")
		if url == "" {
			url = "http://127.0.0.1:8095"
		}
		if user := config.VshellUser(); user != "" {
			return map[string]string{
				"VSHELL_URL":  url,
				"VSHELL_USER": user,
				"VSHELL_PASS": config.VshellPass(),
			}
		}
		token := strings.TrimSpace(os.Getenv("PdsTz_DESHELL_TOKEN"))
		if token == "" {
			token = "des-redteam-2026"
		}
		return map[string]string{
			"VSHELL_URL":   url,
			"VSHELL_TOKEN": token,
		}
	}
	return nil
}

// selfPort 返回本进程的监听端口（取 PdsTz_PORT 环境变量，默认 18810）。
// 后端启动时会把 -addr 的端口写进 PdsTz_PORT（见 cmd/pdstz/main.go），
// 因此这里能拿到真实端口（非默认端口部署时双写目标也不会错）。
func selfPort() string {
	if v := strings.TrimSpace(os.Getenv("PdsTz_PORT")); v != "" {
		return v
	}
	return "18810"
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
		seedEnv := dshSeedEnv(s.Name)
		if seedEnv == nil {
			seedEnv = map[string]string{}
		}
		env, _ := json.Marshal(seedEnv)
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
		// 已存在的行：只补 env 里**缺失**的种子键（右侧已存在的 env 优先，不覆盖用户
		// 已填的值）。升级路径：早期 seed 的行 env 是 {}，补上双写目标/用户名等默认值。
		if len(seedEnv) > 0 {
			if _, err := d.Exec(`
UPDATE mcp_servers SET env = $2::jsonb || COALESCE(env, '{}'::jsonb)
WHERE name=$1`, s.Name, string(env)); err != nil {
				return fmt.Errorf("fill dsh mcp %s env: %w", s.Name, err)
			}
		}
	}
	// 外部包 MCP（chrome / ida）：本机已具备运行条件才种，缺失则跳过。
	for _, s := range externalMcpSeeds {
		cmd, args, seedEnv, ok := s.Resolve(py)
		if !ok || cmd == "" {
			continue
		}
		if seedEnv == nil {
			seedEnv = map[string]string{}
		}
		argsJSON, _ := json.Marshal(args)
		envJSON, _ := json.Marshal(seedEnv)
		if _, err := d.Exec(`
INSERT INTO mcp_servers(name, transport, command, args, env, enabled)
VALUES ($1, 'stdio', $2, $3, $4, false)
ON CONFLICT (name) DO NOTHING`, s.Name, cmd, string(argsJSON), string(envJSON)); err != nil {
			return fmt.Errorf("seed external mcp %s: %w", s.Name, err)
		}
	}
	return nil
}
