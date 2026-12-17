# 原项目（DesBot/DesRedTeam）如何把「ARTEX 后端 + DSH 内核」揉到一起

> 2026-12-17。依据：`docs/DesRedTeam-技术文档及功能实现细节.md`（五层架构/插件/数据模型）、`output/pdstz/dsh-home/profiles/desktop/cordis.patch.yml`、运行目录的 `dsh-bridge.js`/`drt-launch.region.js` 实测核对。
> 关键认知：**它不是把两个后端「合并」成一个，而是让两个独立进程（DRT 后端 :8080 + DSH 内核 :43110）并存，靠 4 种「薄耦合」拼成一个产品。**

## 一、一句话结论

**ARTEX（DRT 后端 :8080）做「业务平台与账本」，DSH（Electron+Node 内核 :43110）做「AI 决策与工具执行」。两者各有各的进程、各有各的端口、各有各的数据库；真正的「结合」发生在 4 个薄点上：① iframe 界面互嵌 ② MCP 工具双向注册 ③ 会话/项目双图数据双写 ④ 配置层（cordis.patch.yml）把 DSH 插件注册成业务能力。**
这不是深度集成，是**松耦合拼装**——所以两边都能独立演进、也能被替换。

## 二、两条线各管什么（分工）

| | DRT 后端 (drt-lite.exe, :8080) | DSH 内核 (Electron + Node, :43110) |
|---|---|---|
| 来源 | ARTEX 的 Go 后端（脱壳/补丁复用） | DeepSeek Harness（上游 open 源码 + Cordis 插件） |
| 角色 | **业务平台**：资产/项目/漏洞/对话/工作流/设置/RBAC 的业务 API 与界面 SPA | **AI 决策与执行**：会话循环、模型路由、工具注册、技能、子 agent、上下文管理 |
| 数据 | conversations.db(SQLite) 等业务库 | `dsh-home/sessions/*`（每会话分帧文件）、`bot/state.json`、pentrack SQLite |
| 界面 | DRT SPA 的 16 个页面（主界面） | 4 个会话标签页 / 对话 / 命令返回界面（被 iframe 嵌入） |

**界面主从——`DesRedTeam.exe`（Electron 壳）加载的是 `drt-lite.exe` 的 DRT 单页应用，不是 DSH 原生界面。**
DSH 的对话/资产页只是 DRT 里的几个 iframe 页面。

## 三、4 个「结合点」（怎么拼到一起的）

### 结合点 1：界面互嵌（iframe + 桥接文件）

```
DesRedTeam.exe（Electron 窗口）
  └── 加载 DRT SPA（drt-lite.exe，默认 :8080）
        ├─ 16 个原生页面（dashboard/projects/vulnerability/assets/...）
        ├─ 「DeepSeek 对话」页 → iframe 指向 DSH(:43110?token=…)
        ├─ 「DRT Mode / 资产管理 / 漏洞视察」页 → iframe 指向 dsh-synapse / pentest 视图
        └─ 「DesShell 企业版」页 → iframe 指向 :8095（SSO 免登录）
```

桥接方法（`dsh-bridge.js`，实测）：
- Electron 主进程把 DSH 的**带 token 地址**写到 `resources/drt-runtime/web/static/dsh-port.json`（`publishHarnessPort(hostUrl)`）。
- DRT 前端 `dsh-bridge.js` 读 `/static/dsh-port.json` 拿 `url`（含 token），赋给 iframe 的 `src`；读不到才 fallback 探 3080/3081。**零后端改、零模板改**。

### 结合点 2：MCP 工具双向注册（DSH ↔ 平台能力）

DSH 的 MCP 客户端从 `cordis.patch.yml` 里 `@deepseek-ai/dsh-mcp-client` 的 entry 拉起 6 个 MCP server（stdio JSON-RPC），工具以 `mcp__<server>__<tool>` 暴露给模型：

| MCP server | 干什么 | 后端 |
|---|---|---|
| `pentrack`(20) | 项目图谱：项目/事实/资产/漏洞/链路/报告落库 | `mcp_server.py`+SQLite |
| `platform-vuln`(3) | 回写平台漏洞库 | `platform_vuln_mcp.py` → :8080 |
| `workflow-pipeline`(25) | A 线扫描（fscan/spray/ehole） | A线-workflow-pipeline/mcp_server.py |
| `desshell-c2`(25) | C2/webshell/终端 | vshell_mcp → :8095 |
| `chrome`(~26) | 浏览器 CDP 取证 | chrome-devtools-mcp |
| `ida`(~10) | 反编译 | ida-pro-mcp |

**关键**：平台的「能力面」被做成 MCP server 挂给 DSH 的 agent——**DSH 不内嵌这些能力，而是把它们当外部工具调用**。
同时 DSH 也有**自己的内建工具**（read/write/pwsh/subagent/workflow/skill 等 14 族）和**会话内自带的探索链路工具**（`pentest_*`，`@desredteam/dsh-pentest` 插件）。

### 结合点 3：数据双写（会话图 ↔ 项目图谱 ↔ 平台库）

| 对象 | 会话内真相源（DSH 会话） | 项目级持久化（pentrack SQLite） | 平台（DRT :8080） |
|---|---|---|---|
| 目标 | `pentest_add_goal` | `project_create` | — |
| 资产 | `pentest_add_asset` | `asset_batch_add` | 平台资产库（同步钩子） |
| 漏洞 | `pentest_add_finding` | `vuln_add` | `record_vulnerability` |
| 链路 | — | `chain_node/edge` | 画板 |
| 报告 | `pentest_report` | `report_generate` | 平台报告 |

**这是"双写"而不是"主从"**：会话图（我刚想到什么）、项目图谱（这个项目知道什么）、台账（客户清单打到哪了）**三套账各管一段**，靠双写钩子同步到平台；映射缓存在 `pentrack/.drt_project_map.json`（本地项目名→平台项目 UUID，防重复建项目）。

### 结合点 4：配置层——Cordis 声明式补丁（把 DSH 插件注册成业务能力）

`cordis.patch.yml` 是 DSH 的**声明式插件注册表**，它把「原项目要加的能力」以"新增/覆盖/禁用插件"的方式挂进 DSH：

- 关掉 stock 插件（`disabled: true`，如品牌占位）；
- 新增插件（`insert:` + `id/name/config`）：MCP 客户端、drt-console（控制台）、drt-coverage（台账）、drt-fpguard（指纹闸）、drt-nonblocking（非阻塞硬闸）、dsh-synapse（作战图）等 21+ 个业务插件；
- 用 `!!js` 表达式注入运行时路径（如 `process.env.DSH_HOME + '/egress/...'`）。

**二开主战场在「插件层 L3」，不在内核 L2**：改插件 = 改文本 → 刷新（约 47ms），不改 asar、不重打包。

## 四、五层架构在「谁拥有什么」上的视角

```
L5 交付：Electron 壳 + DRT SPA(:8080) + 内嵌 DSH(:43110) + C2(:8095)   ← 界面拼装层（iframe）
L4 团队：ds-bot（roster/groups/parts/memory/goals/IM）             ← DSH 侧团队层插件
L3 能力：drt-console/synapse/pentest-coverage/fpguard/... 二开插件   ← DSH 插件层（结合的核心）
L2 内核：DeepSeek Harness（会话循环/工具注册/模型路由/压缩/委派）     ← DSH 内核
L1 执行：MCP servers(pentrack/workflow/vshell/chrome/ida) + fscan/spray/ehole  ← 工具执行层
```

> 另注意：**ARTEX 的 Go 后端（drt-lite）是"无源码二进制"，只能打 3 字节补丁**；原项目的"业务化改造"其实是 **在 DSH 的插件层（L3）做文章**，而不是改 Go 后端。所以「ARTEX + DSH」的结合 = Go 后端当业务 API/账本 + DSH 当 agent 内核 + L3 插件把两者粘起来。

## 五、启动顺序（两者如何同时起来）

1. `Desbot.exe`（GUI 启动器，8KB）先做四件事（预检/环境），然后拉起 Electron（`DesRedTeam.exe` → DSH :43110）。
2. Electron 主进程（`main.js`）里注入的 `pdstz-hook`（本项目的补丁）：`startDrt()` 拉起 `drt-lite.exe`(:8080)，并把 DSH 带 token URL 写入 `dsh-port.json`；`startC2()` 拉起 `server_winsvc.exe`(:8095)。
3. 于是：**DRT SPA 在 :8080 做"壳"，DSH 在 :43110 做"脑"，C2 在 :8095 做"手"**，三者进程独立、端口独立、通过桥接文件 + MCP + 数据双写拼成一体。

## 六、这套「结合方式」的精髓（对 PdsTz 重写的启示）

1. **松耦合、协议化**：界面用 iframe+桥接文件，能力用 MCP(stdio JSON-RPC)，数据用双写——每层边界都是协议/文件，所以两边能独立升级、也能替换。
2. **业务逻辑在 Go 后端 + DSH 插件层，不在内核**：L3 插件层可热改（47ms），不用动 asar。
3. **数据「三套账」+ 双写**：既有会话内的探索图（含负结果），又有项目图谱、平台库——避免"聊天记录里翻"。
4. **纪律做成机制**：非阻塞闸(R1–R8)、指纹闸、台账覆盖率、审批门——写在机制里而非提示词/手册里。
5. **界面主从**：DRT SPA 是主，DSH 只是被嵌的一个 iframe 页——如果你要重写界面，**只重写 DRT 这一层**（对应我们的 PdsTz 方案），DSH 内核/插件/MCP/数据全都原样复用。

## 七、与你「ARTEX 改造」决策的关系

- 你现在的「ARTEX 后端（drt-lite）」和「DSH 内核」已经是**松耦合**的：Go 后端没有源码、但 DSH 侧全可用插件/MCP 扩展。
- 所以"在 ARTEX 上改"其实等价于「**改 DSH 插件层 L3 + 改 DRT 前端**」，不是改 Go 后端——这正好对应我们 PdsTz 的开发方案（复用 drt-lite 后端 + 重写前端）。
- 要新增能力（比如把某新工具接进来）：**写个 MCP server + 在 cordis.patch.yml insert 一条 entry**，即可被 agent 调用，不用动 Go 后端。
