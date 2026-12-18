# DSH 内核接入方案（后端先行）

> 2026-12-17 · 依据 `docs/原项目集成分析-ARTEX后端如何结合DSH.md` 的 4 个结合点
> 目标：把 PdsTz（ARTEX 去品牌版）的 Go 后端与 DSH 内核（DeepSeek Harness，原 DesBot 的「脑」）揉到一起。

## 一、背景：原项目怎么结合的（4 个薄耦合点）

| 结合点 | 原项目做法 | PdsTz 现状 |
|---|---|---|
| ① 界面互嵌 | DRT 前端 iframe 嵌 DSH(:43110)，靠 `dsh-port.json` 找带 token 地址 | 后端**已补**桥接（见下） |
| ② MCP 双向注册 | DSH 用 cordis 拉 6 个 MCP server（pentrack/workflow/vshell/chrome/ida/platform-vuln） | **已补**：workflow-pipeline + pentrack 种入 `mcp_servers` |
| ③ 数据双写 | 会话图 ↔ 项目图谱(pentrack) ↔ 平台库 | pentrack MCP 自带双写钩子（可指向 PdsTz） |
| ④ 配置层 | `cordis.patch.yml` 声明式插件 | ARTEX 侧对应 `mcp_servers` 表 + `skills/*/SKILL.md` 的 `mcps:` |

## 二、本次后端改动（已落地）

### 2.1 DSH 配置（`config/config.go`）

```json
{ "dsh": { "dsh_home": "I:/REA/pdstz/output/pdstz", "dsh_port": 43110, "dsh_exe": "DesRedTeam.exe" } }
```

优先级：`PdsTz_DSH_HOME` / `PdsTz_DSH_PORT` / `PdsTz_DSH_EXE` > `config.json` 的 `dsh.*` > 默认（未配置时 DSH 是可选增强，不阻塞主链路）。

### 2.2 DSH 内核桥（`server/dsh.go`）

- `GET  /api/dsh/status` —— 返回 `{configured,home,exe,port,running,url,token,pid,port_file}`
- `POST /api/dsh/start`  —— 拉起 DSH 进程（清 `ELECTRON_RUN_AS_NODE`、设 `DSH_HOME`），等端口就绪后写桥文件
- `POST /api/dsh/stop`   —— 只停本进程拉起的 DSH（不影响外部启动的）
- `GET  /api/dsh/port`   —— 返回带 token 的 DSH 地址（前端 iframe 用）
- `GET  /static/dsh-port.json` —— 静态桥文件（与旧 `dsh-bridge.js` 约定一致）
- 桥文件：`<dataDir>/dsh-port.json` = `{"port","src","ts","url":"http://127.0.0.1:43110/?token=..."}`

### 2.3 DSH 能力面 MCP（`db/dsh_seed.go`）

种入两个 stdio MCP server（默认 disabled，用户在「系统 → MCP」页启用）：

| MCP | 工具数 | 说明 |
|---|---|---|
| `workflow-pipeline` | 25 | `workflow_scan_a / workflow_launch_b / workflow_check / workflow_attack / workflow_test ...`（A 线 fscan/spray/ehole 编排） |
| `pentrack` | 25 | `project_create / fact_add / asset_batch_add / vuln_add / chain_node / report_generate ...`（项目图谱 + 双写钩子） |

- 脚本：`resources/workflow/A线-workflow-pipeline/mcp_server.py`（DSH `cordis.patch.yml` 里由 `DSH_PENTRACK_DIR` 上级 + `/workflow/A线-workflow-pipeline/` 拼出，运行时用这份）、`mcp-servers/pentrack/mcp_server.py`；仓库内 `mcp-servers/workflow-pipeline/` 系同源副本，已 `.gitignore`
- Python 解析：`PdsTz_PYTHON` > 能 `import mcp` 的 python > 任意 python（Windows 用 `where` 收集全部候选）
- 已存在行的 command 若指向没有 mcp 库的 python，seed 会自动纠正（不动 args/env/enabled）

### 2.4 stdio 命令解析增强（`server/mcpdiscover.go`）

- `python` / `python3` → 解析为实际解释器（`lookPath`）
- args 里的仓库相对路径（如 `mcp-servers/pentrack/mcp_server.py`）→ 解析为绝对路径（相对 `config.BaseDir()`）

### 2.5 技能 `mcps:` 绑定（skill-gated MCP）

| 技能 | 绑定 MCP | 效果 |
|---|---|---|
| `skills/pentest-batch-techniques/SKILL.md` | `workflow-pipeline` | 该技能被调用时才解锁 25 个 workflow 工具 |
| `skills/pentrack-drt-dualwrite/SKILL.md` | `pentrack` | 该技能被调用时才解锁 25 个 pentrack 工具 |

（norma skill 格式：frontmatter `mcps: <name>`，可逗号分隔多个。）

## 三、实测结果（本机 Windows）

- `go build ./...` ✅ 通过
- 启动后 `/api/mcp` 列出：ScopeSentry(http)、browser(npx)、**workflow-pipeline(D:\Anaconda\python.exe)**、**pentrack(D:\Anaconda\python.exe)**
- `POST /api/mcp/7/refresh` → 发现 **25 个** `mcp__workflow-pipeline__workflow_*` 工具 ✅
- `POST /api/mcp/8/refresh` → 发现 **25 个** `mcp__pentrack__*` 工具 ✅
- 配 `PdsTz_DSH_HOME=I:/REA/pdstz/output/pdstz` 后 `/api/dsh/status` → `configured:true, exe:I:\REA\pdstz\output\pdstz\DesRedTeam.exe, port:43110` ✅

## 四、三个组件要不要进开发目录（回答）

| 组件 | 结论 | 理由 |
|---|---|---|
| **workflow-pipeline** | ✅ **已进**（运行时在 `resources/workflow/A线-workflow-pipeline`，40MB 含 3 个扫描器 exe；仓库内 `mcp-servers/workflow-pipeline` 为同源副本、已 `.gitignore` 不入库） | 是 MCP server，ARTEX 直接能接；已验证 25 工具发现成功 |
| **pentrack** | ✅ **已进**（`mcp-servers/pentrack`，1.2MB） | 是 MCP server（项目图谱+双写），已验证 25 工具发现成功 |
| **DSH 内核源码** | ⚠️ **不进仓库**（34MB tar 留在 `PdsTz/backend/dsh-kernel-source`） | 它是 Node/Electron 应用（运行时 246MB `DesRedTeam.exe`），仓库里放不下也不该放；接入方式 = 用 `PdsTz_DSH_HOME` 指向已安装的 DSH 运行目录 |
| **DesShell** | ⚠️ **不进仓库**（53MB：server_winsvc.exe + www） | C2 面板是独立进程（:8095），ARTEX 没有对应界面；且是编译产物无源码。要用时以外部进程方式接入（如 `PdsTz_DSH_HOME` 旁路或单独启动） |

## 五、下一步（前端/后续）

1. 前端加「DSH 对话」页：读 `/api/dsh/port`（或 `/static/dsh-port.json`）→ iframe 指向带 token 的 DSH 地址
2. 「系统 → MCP」页启用 workflow-pipeline / pentrack 并配置环境变量
3. pentrack 双写钩子指向 PdsTz：`PENTRACK_DRT_URL=http://127.0.0.1:8787` + 账号密码（或用 `/mcp` 访问令牌）
4. 可选：把 `vshell_mcp`（C2）也做成 MCP server 种入（需要 DesShell 在跑）
