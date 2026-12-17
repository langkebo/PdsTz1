# 原项目（DRT-DSBOT.7z）提取素材

> 来源：`I:\REA\DesBot\DRT-DSBOT.7z`（1514 MB / 28883 文件）
> 提取时间：2026-12-17
> 用途：作为 PdsTz 二开时的**替换/参考素材**（图片、提示词、配置、桥接脚本、插件源码），**不是运行代码**。

> ⚠️ 已脱敏：`VSHELL_TOKEN`、内网 IP（192.168.x.x）、测试口令等已替换为 `<REDACTED_*>` 占位；原项目真实数据（含 `projects.json` / `pentrack` 报告）未提取。

## 目录结构

```
reference/original-dshbot/
├── README.md                 本文件
├── images/                   ★ 品牌图片 / 图标 / 加载动画（可直接替换 PdsTz 的对应资源）
├── prompts/                  ★ 提示词 / 人格 / 团队配置（核心参考）
├── configs/                  DSH/DRT 配置文件、i18n 文案、拦截规则
├── legacy-frontend/          旧 DRT 前端的 iframe 桥接脚本（JS，参考实现）
├── plugins/ds-bot/           ds-bot 插件源码（提示词/团队/工具/浏览器/IM 等）
├── skills/                   office 系列技能 + goal-grill
├── mcp-servers/vshell_mcp/   DesShell C2 的 MCP server（Python，25 工具）
└── docs/                     原项目说明文档（README / 版本 / 技术介绍）
```

## 一、images/ —— 品牌图片（替换用）

| 文件 | 尺寸/大小 | 原用途 | PdsTz 建议 |
|---|---|---|---|
| `brand-logo.jpg` / `brand-logo-light.png` | 31KB / 244KB | DRT 前端品牌 logo | 替换前端 logo（`web/public/` 或 `components` 里的 brand logo） |
| `brand-bg.jpg` | 145KB | 登录/背景图 | 登录页背景（`(auth)/login`） |
| `icon.png` / `icon.ico` | 65KB / 36KB | 应用图标（Electron/窗口） | 应用图标、favicon |
| `tray.ico` | 37KB | 托盘图标 | 桌面版托盘 |
| `dsh-loader.gif` / `dsh-loader-dark.gif` | 139KB / 130KB | DSH 加载动画（亮/暗） | DSH 页/加载态 |
| `drt-lite.ico` | 30KB | DRT 后端图标 | 服务图标 |
| `logo.png` / `logo_transparent.png` | 31KB / 36KB | 旧 DRT 静态 logo（`web/static/`） | 备选 |
| `favicon.ico` / `community-wechat-qr.png` / `vDNVTc5Cp.png` | — | favicon / 微信二维码 / C2 图标 | 按需 |

> 同名文件在 7z 解压时会被覆盖（如多个 favicon.ico），当前 `images/` 里只剩最后解出的那个；如需特定来源的版本，回原包按路径重新取（见文末命令）。

## 二、prompts/ —— 提示词与人格（核心参考）

| 文件 | 说明 |
|---|---|
| `prompt.js` | **DS-Bot 系统提示词生成器**（`TEAM_RULES` 团队协作规则、工具使用纪律、消息/群聊/视图规则等）— 10.8KB |
| `agent.cordis.yml` | **agent 预设**（dsh-secure 预设：82KB，含完整 agent 配置与指令） |
| `preset.yml` | 预设元信息（150B） |
| `state.json` | 原项目 bot 状态快照（5 个 bot：Des/侦察兵/打点手/内网手/记录官，含 name/role/color/model/instructions；**已脱敏**） |
| `team-bots-instructions.md` | **从 state.json 提取的 5 个 Bot 人格 instructions**（可读版；可直接对照写 PdsTz 的 agent 提示词） |
| `DSBOT-TEAM-PRESETS.md` | 出厂预置团队说明（Des/侦察兵/打点手/内网手/记录官） |
| `DSBOT-TEAM-ROLES.md` | 团队角色定义与分工 |

**PdsTz 对照**：PdsTz 的 agent 提示词在 `db/db.go` 的 `builtinAgents`（goals/planner/mainagent/worker/auto/asset_mapper/pentest）+ `server` 的 PromptOverride 机制；DSH 侧这些人格可迁移为「自定义 agent 提示词」。

## 三、configs/ —— 配置 / 文案 / 规则

| 文件 | 说明 |
|---|---|
| `config.yaml` | 原 DRT 后端配置（31KB：端口/AI 通道/工具白名单等）— 参考配置项 |
| `cordis.patch.yml` / `cordis.yml` | DSH 插件注册表（Cordis 声明式补丁，见技术文档 §5.2/§13.2） |
| `dsh-desktop.patch.yml` / `-safe` / `-vault` | DSH 桌面端补丁（禁用/新增插件） |
| `rules.json` | **拦截规则 10 条**（F01 递归删根、F02 格式化、F03 关机、F04 fork 炸弹、F05 破坏性 SQL…）— 可对照 PdsTz 的 intercept 规则 |
| `assets.json` | 拦截资产规则 |
| `pentest-sessions.seed.db` | 探索图 seed 库结构（表：units/globals/goals/intents/facts/findings/assets/edges）— 空表，仅结构参考 |
| `i18n/zh-CN.json`、`i18n/en-US.json` | 原 DRT 前端文案（各 ~220KB）— 参考 UI 文案 |

## 四、legacy-frontend/ —— 前端桥接脚本（参考实现）

| 文件 | 说明 |
|---|---|
| `dsh-bridge.js` | DSH iframe 桥：读 `/static/dsh-port.json` 拿带 token URL → iframe src（含 `dsh:base-ready` 事件） |
| `dsh-bridge-fixed3081.js` | 同上的 3081 端口兜底版本 |
| `deshell-bridge.js` | DesShell C2 iframe 桥：`#/loginSSO/<token>`（hash path 参数，**不是 query**） |
| `drt-embed-theme.js` | 父页主题变化 → iframe 主题联动 |

> PdsTz 后端已实现 `/api/dsh/port` + `/static/dsh-port.json`（`server/dsh.go`），前端「DSH 对话」页可直接照 `dsh-bridge.js` 逻辑写。

## 五、plugins/ds-bot/ —— ds-bot 插件源码（109 文件）

| 目录/文件 | 说明 |
|---|---|
| `src/host/prompt.js` | ★ 系统提示词（TEAM_RULES 等） |
| `src/host/goals.js` / `goals`、`handoffs.js`、`parts.js`、`roster.js`、`groups.js` | 团队/目标/交接/长会话分段/名册 |
| `src/host/memory.js` / `memory-pending.js` / `learning.js` | 记忆与学习 |
| `src/host/tools.js`、`tools`、`approvals.js`、`permissions.js` | 工具注册/审批/权限 |
| `src/host/browser/*.js` | 浏览器协作（门控/循环/挂载） |
| `src/host/connectors/*`、`im/platforms/*` | 外部连接器与 IM 平台（钉钉/飞书/企微/QQ/Slack/Telegram/Discord/微信） |
| `src/host/local-agents/*` | 本地 agent 适配（claude/codex/acp/mcp） |
| `src/office/*.js` | office 文档工具（docx/pptx/xlsx/zip 等） |
| `src/shared/*.js` | 共享（群回复/提及/IM 平台定义） |
| `README.md`、`cordis.patch.yml`、`package.json` | 插件说明与注册 |

## 六、skills/ —— office 系列技能

`goal-grill`、`office`、`office-tools`、`office-docx`、`office-export-pdf`、`office-pptx`、`office-recalculate`、`office-render`、`office-xlsx`、`office-skill`（+ `office/references/sidecar.md`）。
> 与 PdsTz `skills/` 的 82 个技能互补；PdsTz 迁入的 79 个是旧 `PdsTz/skills/`，这 10 个 office 类可另按需拷贝进 `skills/`。

## 七、mcp-servers/vshell_mcp/ —— DesShell C2 的 MCP

`server.py`（44KB，25 工具：vshell_list_clients/exec_cmd/spawn_shell/upload_file/start_socks5/gen_client 等）、`run_vshell_mcp.bat`、`__init__.py`。
> PdsTz 的 `mcp-servers/` 目前有 workflow-pipeline、pentrack；`vshell_mcp` 可作为第三个 MCP 接入（需要 DesShell `server_winsvc.exe` 在跑 + `VSHELL_TOKEN`）。

## 八、docs/ —— 原项目说明

- `README-CLEAN-原项目.md`（DSH+DS-Bot 精简交付版说明，含已装插件清单）
- `README-LITE-原项目.md`
- `VERSION-DSBOT.txt` / `VERSION-LITE.txt`（版本基线与生成时间）
- `DSBOT-TECHNICAL-INTRO.md`（技术介绍）

## 九、回原包重新提取（需要特定来源文件时）

```bash
cd I:/REA/DesBot
# 列出某路径的东西
7z l DRT-DSBOT.7z | grep -i "关键字"
# 解出单个文件到目标目录
7z e DRT-DSBOT.7z -oI:/REA/pdstz/PdsTz/PdsTz/reference/original-dshbot/<目录> -y "路径\\文件"
```

## 十、替换对照（PdsTz 侧应该去哪里改）

| 原项目素材 | PdsTz 替换点 |
|---|---|
| images/brand-logo* / brand-bg.jpg | `web/public/`（Next 静态资源）、登录页组件 |
| images/icon.png / icon.ico | `web/public/favicon.ico`、桌面打包图标 |
| prompts/*（人格/团队规则） | `db/db.go` `builtinAgents` 或 agent 提示词覆盖（`server` 的 PromptOverride） |
| configs/rules.json（拦截规则） | `db/db.go` 的 `seedDefaultInterceptRules*`（F 系列安全规则） |
| configs/i18n/*.json | `web` 的 i18next 文案（`web/src/locales` 或 `messages`） |
| legacy-frontend/dsh-bridge.js | 前端「DSH 对话」页（if→`/api/dsh/port`） |
| legacy-frontend/deshell-bridge.js | 前端「DesShell 控制台」页（iframe :8095） |
| mcp-servers/vshell_mcp | `db/dsh_seed.go` 加第三个 MCP seed |

---

### 备注：未提取的内容

- `app.asar`（18k 文件、DSH 内核主体）— 不是素材，是内核运行时
- `dsh-home/sessions`、`dsh-home/bot/workspace`、`dsh-home/attachments`、`evidence/` — 原项目真实会话/目标数据（敏感，不入库）
- `resources/python`、`dsh-home/dsh-runtimes`、`node_modules` — 运行时/第三方依赖
- `resources/pentrack/reports`、`configs/projects.json` — 真实项目报告与目标数据（已排除）
- DSH 内核源码 tar（`dsh-kernel-source/deepseek-harness-*.tar.gz`）— 在 `PdsTz/backend/dsh-kernel-source`
- 旧 DRT 前端全量（`templates/index.html` + 48 JS）— 在 `PdsTz/frontend/_legacy-drt-web/`
