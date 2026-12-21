# DesRedTeam 技术文档与功能实现细节

> 文档版本：v1.3（2026-12-15）— v1.2 基线 + 远端授权服务器/心跳全链路清除与二次构建（16.6–16.11）  
> v1.1（2026-12-05）— 依据实拍界面截图重写第 6 章  
> 对应安装：`C:\Penetration\AiTools\DesBot`；重构产物：`src/REBUILD/_package/DesRedTeam-REBUILD.exe`  
> 基线：Electron 壳 `0.2.1-rc.2` · `app.asar` 173.8 MB / 18,207 files · DS-Bot `0.3.1`  
> 取证方式：全部结论来自本机磁盘实读（目录清点、`cordis.patch.yml`、插件源码、`state.json`、运行日志），非产品宣传口径  
> 读者：交付方、二开人员、驻场工程师

---

## 目录

- [0. 一页速览](#0-一页速览)
- [1. 它是什么：定位与边界](#1-它是什么定位与边界)
- [2. 架构：五层与端口拓扑](#2-架构五层与端口拓扑)
- [3. 启动链与运行时环境](#3-启动链与运行时环境)
- [4. 目录与文件作用（逐项）](#4-目录与文件作用逐项)
- [5. 内核：DSH 与 Cordis 插件模型](#5-内核dsh-与-cordis-插件模型)
- [6. UI 与交互逻辑](#6-ui-与交互逻辑)
- [7. 插件逐个拆解](#7-插件逐个拆解)
- [8. 工具矩阵与调用纪律](#8-工具矩阵与调用纪律)
- [9. 渗透工作流（端到端）](#9-渗透工作流端到端)
- [10. 数据模型与落库](#10-数据模型与落库)
- [11. 安全护栏与审计](#11-安全护栏与审计)
- [12. 设计亮点（十条）](#12-设计亮点十条)
- [13. 开发思路与二开方法](#13-开发思路与二开方法)
- [14. 运维手册](#14-运维手册)
- [15. 已知边界与改进建议](#15-已知边界与改进建议)
- [16. 附录](#16-附录)

---

## 0. 一页速览

| 维度   | 事实                                                                                                                                    |
| ---- | ------------------------------------------------------------------------------------------------------------------------------------- |
| 可执行体 | `DesRedTeam.exe` 234.9 MB（Electron 壳）+ `Desbot.exe` 8 KB（GUI 启动器）                                                                     |
| 界面   | **DRT 单页应用**（`drt-lite.exe`，:8080，16 个页面）+ 内嵌 **DSH 对话**（:43110，iframe）                                                               |
| 内核   | DeepSeek Harness（`resources\app.asar`，18,207 个文件）                                                                                     |
| 扩展模型 | Cordis 插件，唯一注册表 `dsh-home\profiles\desktop\cordis.patch.yml`（620 行）                                                                   |
| 插件数量 | profile 内 21 个业务插件 + 2 个 `@desredteam` 包                                                                                              |
| 工具面  | 14 个内建工具族 + 6 个 MCP server（pentrack / platform-vuln / workflow-pipeline / desshell-c2 / chrome / ida）                                 |
| 技能库  | 原版基线 `dsh-home\skills\` 12 个明文 SKILL（chrome-hack 72 KB、api-attack-playbooks 94 KB 为两大主力）；REBUILD 完整版另有 vault 解密 79 个技能 + 明文副本（见 16.6） |
| 团队   | 7 Bot / 1 群「渗透测试」/ 3 个 Main Bot，`state.json` 89.5 KB                                                                                  |
| 数据   | `dsh-home` 354 MB / 10,940 files；`app.asar` 173.8 MB                                                                                  |
| 外部服务 | DRT 平台 `:8080`、DesShell C2 面板 `:8095`、代理引擎 `:19991`                                                                                   |
| 二开循环 | 改文本 → 投放 → 刷新，实测 47 ms，不改 asar、不重打包                                                                                                   |
| 重构交付 | `src/REBUILD/_package/DesRedTeam-REBUILD.exe`（456,084,038 B 自解压）；授权/心跳/远端地址已剥离直通（16.6、16.11）                                          |

---

## 1. 它是什么：定位与边界

### 1.1 一句话

**DesRedTeam 不是一个"扫描器 GUI"，而是一个把"AI 决策 + 渗透工具链 + 资产台账 + 证据留痕"装进同一个桌面进程的作业平台。**

它把三类原本分散的东西收敛到一处：

1. **决策层**——大模型 agent 循环（会话、工具调用、子 agent、目标推进）；
2. **执行层**——fscan/spray/ehole/JS 提取/浏览器 CDP/C2/IDA 等真实工具；
3. **记账层**——资产台账、漏洞库、事实图谱、证据目录、审计日志。

### 1.2 与常见"AI 渗透工具"的差别

| 维度   | 常见做法         | 本系统做法                                  |
| ---- | ------------ | -------------------------------------- |
| 工具接入 | 自己写插件、自己解析输出 | MCP 协议统一接入，输出即结构化                      |
| 发现方式 | 静态扫描 + 字典    | **浏览器为主战场**：CDP 读 V8 内存里的 JS，提取运行时 API |
| 结果沉淀 | 聊天记录里翻       | pentrack 图谱 + 平台漏洞库 + 台账三处落库           |
| 可证明性 | "我测过了"       | 证据文件 + sha256 绑定 + 覆盖率分母/分子            |
| 长任务  | 阻塞等待         | 后台 job + 非阻塞硬闸 + 子 agent 异步回注          |

### 1.3 明确不做的事

- **不做免杀、不做持久化后门、不做横向驻留**（C2 有文件与隧道能力，但流程纪律与审计 Agent 会拒绝越界动作）；
- 补充（2026-12-21）：免杀能力以 **packer skill**（`skills/packer`）作为"显式授权能力库"存在，**默认对所有 agent 不可见**，需在「系统 → Skill」页人工勾选；仅限授权渗透/靶场/自有 C2 研究，不做持久化驻留、不做无授权分发；不进入 `dsh-home-seed` 出厂预设与其他默认交付面；
- 不替代人工授权判断——授权范围写在任务书与 Bot 人格里，系统只执行；
- 不保证"扫全"——覆盖率的分子来自实际标记，不标记就是未测。

---

## 2. 架构：五层与端口拓扑

### 2.1 分层

```
┌──────────────────────────────────────────────────────────────────┐
│ L5 交付/呈现层                                                     │
│   Electron 壳(DesRedTeam.exe) → DRT SPA(:8080, 16 页)               │
│     └ 内嵌 DSH 对话(:43110) + 3 个 synapse 页 + C2(:8095)           │
│   ├ 左导航 16 页：仪表盘/DeepSeek 对话/DRT Mode/资产管理/项目/…      │
│   ├ 对话页 = DSH iframe；DRT Mode/资产/漏洞视察 = synapse iframe    │
│   └ /drt-console /drt-proxy /synapse 三条 DSH 宿主路由              │
├──────────────────────────────────────────────────────────────────┤
│ L4 团队层  ds-bot 0.3.1                                            │
│   roster(Bot 编制) / groups(群) / parts(长会话分段) / memory       │
│   goals / schedules / learning / office / im / local-agents        │
├──────────────────────────────────────────────────────────────────┤
│ L3 能力层  本群二开插件                                             │
│   drt-console · drt-coverage · drt-proxy(+ctl/tools) ·            │
│   drt-fpguard4 · drt-nonblocking · drt-runtimestats ·             │
│   dsh-synapse · dsh-desktop-drt-panel · @desredteam/dsh-pentest    │
├──────────────────────────────────────────────────────────────────┤
│ L2 内核层  DeepSeek Harness(app.asar)                              │
│   会话循环 / 工具注册 / 模型路由 / 压缩 / 委派 / 权限 / 技能        │
├──────────────────────────────────────────────────────────────────┤
│ L1 执行层  MCP servers + 原生工具                                   │
│   pentrack.py · platform_vuln_mcp.py · workflow mcp_server.py ·    │
│   vshell_mcp/server.py · chrome-devtools-mcp · ida-pro-mcp        │
│   + fscan/spray/ehole/desurl/vue_route/cdppro 等二进制与脚本        │
└──────────────────────────────────────────────────────────────────┘
```

**关键架构判断：二开主战场在 L3（插件层），不在 L1 的 asar。**

| 层      | 载体                                             | 改动循环                 | 要重打包吗    |
| ------ | ---------------------------------------------- | -------------------- | -------- |
| L3 插件层 | `dsh-home\profiles\desktop\node_modules\<pkg>` | 改文本 → 投放 → 刷新（47 ms） | 不要       |
| DRT 前端 | `resources\drt-runtime\web\`                   | 改 → 覆盖 → 刷新          | 不要       |
| L2 内核  | `resources\app.asar`                           | 改 → 构建 → 换 asar      | 要（当前用不上） |

### 2.2 进程与端口拓扑

| 端口          | 进程                                   | 用途                                 | 鉴权                         |
| ----------- | ------------------------------------ | ---------------------------------- | -------------------------- |
| 43110       | `DesRedTeam.exe`（Electron 主进程内的 DSH） | DSH Web（被"DeepSeek 对话"页 iframe 嵌入） | 启动时一次性 token（URL 携带）       |
| 8080        | `resources\drt-runtime\drt-lite.exe` | **DRT 单页应用（主界面）+ API**             | admin / admin123（本机演示口令）   |
| 8095        | `c2\server_winsvc.exe`               | DesShell C2 面板                     | admin / Wsn!7Qm2Rt9Lx4     |
| 8084        | 同上                                   | Agent 主连接口（AES-GCM）                | Vkey `kv7Qs2Lm9v`          |
| 8086 / 8087 | 同上                                   | 自动监听（TCP / WS）                     | 同上                         |
| 8089        | 同上                                   | `listeners.json` 中的公网监听            | 同上                         |
| 19991       | `pool-engine.py`（按需启动）               | 代理池引擎（同口三协议）                       | 仅绑 127.0.0.1               |
| 9222        | Chrome/Edge（外部）                      | CDP，供 `mcp__chrome__*`             | `--remote-allow-origins=*` |
| 13337       | IDA Pro 插件                           | `mcp__ida__*`                      | 本机回环                       |

### 2.3 一次请求的完整链路（示例：让 agent 扫一个目标）

```
用户输入 → DRT 对话页(:8080) → iframe → DSH(:43110) → 会话循环
   → 模型决定调用 workflow_scan_a
   → @deepseek-ai/dsh-mcp-client(stdio) 拉起 python mcp_server.py
   → 子进程跑 fs.exe(fscan) / spray.exe / ehole.exe，落盘 results\
   → 工具返回结构化 JSON → 模型继续决策
   → 决定落库：pentest_add_asset(内建) + asset_batch_add(MCP pentrack)
   → pentrack 写 SQLite，同时 desredteam_sync 双写 :8080 平台
   → 台账 coverage_mark 记一条 → 证据写 %USERPROFILE%\Downloads\evidence\
```

这条链路里，**任何一个环节都可以被替换**（换模型、换 MCP server、换扫描器），因为边界都是协议化的：MCP 是 stdio JSON-RPC，台账是 JSON+SQLite，证据是文件系统。

---

## 3. 启动链与运行时环境

### 3.1 三条启动路径

| 方式 | 入口                                   | 适用      | 行为                                                      |
| -- | ------------------------------------ | ------- | ------------------------------------------------------- |
| 面板 | Maye `A: AI工具 → DesRedTeam (DesBot)` | 日常      | 调 `Desbot.exe`，无控制台窗口                                   |
| 直接 | `Desbot.exe` 双击                      | 建桌面快捷方式 | 同上                                                      |
| 调试 | `start-dsh.bat`                      | 排障      | 先 `Desbot.exe --check`，读 `desbot-check.txt`，`READY` 才拉起 |

**禁止直接双击 `DesRedTeam.exe`**：它不带 `DSH_HOME`，会写默认位置造成数据分叉；若全局设了 `ELECTRON_RUN_AS_NODE`，会当纯 Node 静默退出。

### 3.2 `Desbot.exe` 启动前做的四件事（缺一不可）

1. **钉 `DSH_HOME`** → `DesBot\dsh-home`，与其他 dsh 实例隔离；
2. **清 `ELECTRON_RUN_AS_NODE`** → 否则 Electron 无窗口退出；
3. **修便携会话**：`tools\fix-session-cwd.mjs` 修正会话 cwd；`tools\reframe-sessions.mjs` 重排 zstd 首帧（首帧不是 header 行时 DSH 会丢弃整个会话，表现为 Bot 消失、`/api/bot` 404）；
4. **跑 `tools\ensure-console-fixes.ps1`**：注入 Win10/11 标题栏高度偏移，保证 `drt-lite` 品牌座不被遮挡。

任何一步失败都不弹窗 —— 所以排障第一步永远是看 `desbot-check.txt` 与 `desbot-doctor-report.txt`。

### 3.3 预检与体检的实测输出

`desbot-check.txt`（启动器写的四行）：

```
dir     : C:\Penetration\AiTools\DesBot
DSH_HOME: C:\Penetration\AiTools\DesBot\dsh-home
app     : ok
profile : ok
team    : ok
result  : READY
```

`desbot-doctor-report.txt`（19 项全 PASS，摘要）：

| 检查项                                          | 结果                                                               |
| -------------------------------------------- | ---------------------------------------------------------------- |
| `DesRedTeam.exe` / `Desbot.exe` / `app.asar` | 234.9 MB / 8 KB / 173.8 MB                                       |
| node 运行时                                     | `runtime\primary-runtime\dependencies\node\bin\node.exe` 89.2 MB |
| `cordis.patch.yml`                           | 33.2 KB                                                          |
| `bot\state.json`                             | 89.5 KB → **7 bot / 1 room / 3 mainBotIds**                      |
| `dsh-home-seed`                              | 首启模板存在                                                           |
| `.credentials.yaml`                          | 0.22 KB / 1 key 行（内容不打印）                                         |
| `DSH_HOME` 环境变量                              | 未持久化（好——由启动器运行时注入）                                               |
| 运行实例                                         | none                                                             |
| 日志错误                                         | none                                                             |
| `dsh-home` 体积                                | 354 MB / 10,940 files                                            |

### 3.4 运行时环境变量（agent 可见）

| 变量                                                    | 值                               | 作用                |
| ----------------------------------------------------- | ------------------------------- | ----------------- |
| `DSH_HOME`                                            | `...\DesBot\dsh-home`           | 数据根，一切相对路径的锚      |
| `DSH_PROFILE`                                         | `desktop`                       | 当前 profile 名      |
| `DSH_PROFILE_DIR`                                     | `...\dsh-home\profiles\desktop` | 插件与注册表所在          |
| `DSH_SESSION_ID`                                      | `session-...`                   | 当前会话              |
| `DSH_SHELL`                                           | `1`                             | 标记运行在 DSH shell 内 |
| `DSH_WEB_URL`                                         | `http://127.0.0.1:43110`        | GUI 地址            |
| `DSH_PYTHON` / `DSH_PENTRACK_DIR` / `DSH_PENTRACK_DB` | 由宿主注入                           | MCP server 启动参数   |
| `DEEPSEEK_API_KEY`                                    | `.credentials.yaml` 注入          | 模型鉴权              |

---

## 4. 目录与文件作用（逐项）

> 口径：根目录 44 项全部列出；`resources\` 下 12 个子目录 + 24 个散文件全部列出；`dsh-home\` 18 个目录逐项说明；`node_modules` 内部依赖不逐个展开（属打包依赖，非本项目代码）。

### 4.1 根目录（38 项）

**可执行与启动**

| 文件                              | 大小            | 作用                                                                                                               |
| ------------------------------- | ------------- | ---------------------------------------------------------------------------------------------------------------- |
| `DesRedTeam.exe`                | 234.9 MB      | Electron 主程序。加载 `resources\app.asar`，创建窗口，承载 DSH Web 服务                                                          |
| `Desbot.exe`                    | 8 KB          | GUI 启动器（无控制台）。钉 `DSH_HOME`、清 `ELECTRON_RUN_AS_NODE`、修会话、跑 console fix，然后 spawn `DesRedTeam.exe`；`--check` 模式只做预检 |
| `start-dsh.bat`                 | 1.6 KB        | 调试外壳：`Desbot.exe --check` → 打印 `desbot-check.txt` → 校验 `result  : READY` → `start Desbot.exe`                    |
| `start-drt-services.bat`        | 1.2 KB        | 一键起 C2(`:8095`) + DRT(`:8080`)，6 秒后自检 8080/8095/8084/8086/8087 端口                                                |
| `precheck-install.exe` / `.ps1` | 37 KB / 13 KB | 安装前环境检查（VC 运行库、路径、端口占用等）                                                                                         |
| `desbot-check.txt`              | 150 B         | 启动器预检结果（最近一次 READY）                                                                                              |
| `desbot-doctor-report.txt`      | 1.5 KB        | 体检报告，可整段贴给别人                                                                                                     |

**Electron/Chromium 运行时（不可删）**

| 文件                                                   | 作用                              |
| ---------------------------------------------------- | ------------------------------- |
| `chrome_100_percent.pak` / `chrome_200_percent.pak`  | Chromium 界面资源包（1x/2x 缩放）        |
| `resources.pak`                                      | Chromium 内置资源                   |
| `icudtl.dat`                                         | ICU 国际化数据（日期/语言/排序）             |
| `snapshot_blob.bin` / `v8_context_snapshot.bin`      | V8 启动快照，加速冷启动                   |
| `d3dcompiler_47.dll` / `dxcompiler.dll` / `dxil.dll` | DirectX 着色器编译（GPU 合成/视频）        |
| `ffmpeg.dll`                                         | 媒体解码（Electron 内置）               |
| `vk_swiftshader.dll` + `.json` / `vulkan-1.dll`      | 无 GPU 时的软件 Vulkan 兜底渲染          |
| `locales\*.pak`                                      | 57 种语言包（zh-CN / zh-TW / en-US…） |
| `LICENSE.electron.txt` / `LICENSES.chromium.html`    | 开源许可                            |
| `version`                                            | `44.7.0`（Electron/Chromium 版本线） |

**版本与说明**

| 文件                   | 内容要点                                                             |
| -------------------- | ---------------------------------------------------------------- |
| `VERSION-DSBOT.txt`  | 精简交付版：基线 DRT-DSH 0.2.1-rc.2；含 DSH+DS-Bot+团队预置；不含 DRT/C2/workflow |
| `VERSION-LITE.txt`   | 同上中文版（编码为 GBK，直接读会乱码）                                            |
| `README-INSTALL.txt` | 启动方式与面板位置                                                        |
| `README-CLEAN.md`    | **事实上的插件清单**：11 个已装插件职责表 + 剔除项与原因 + 体积结构                         |
| `README-LITE.md`     | 精简版与完整版差异表                                                       |
| `TROUBLESHOOTING.md` | 启动/运维手册：三种启动、四步启动链、6 类故障对照、备份还原、体积结构                             |

**目录**

`09-docs`（交付文档）、`backups`（dsh-home 快照）、`c2`（DesShell C2 服务端）、`dsh-home`（用户数据）、`dsh-home-seed`（首启模板）、`locales`、`resources`（应用资源）、`tools`（修复与体检脚本）。


### 4.2 `resources\`（11 目录 + 23 文件）

| 项                                          | 体积/数量                   | 作用                                                                                                                                                                                                                                                                                                                                       |
| ------------------------------------------ | ----------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `app.asar`                                 | 173.8 MB / 18,207 files | **DSH 内核本体**。头部结构：`dsh/`(3) + `node_modules/`(20) + `lib/`(7) + `renderer/`(12)                                                                                                                                                                                                                                                          |
| `app.asar.unpacked`                        | —                       | asar 中原生模块（.node/.exe）的解包目录                                                                                                                                                                                                                                                                                                              |
| `runtime\`                                 | 256 MB                  | 内置运行时：`bin\node(.cmd)`、`cli\command-manager.js`(23 KB)、`primary-runtime\dependencies\node\bin\node.exe`(89 MB)、`office-skills\`、`versions.json`                                                                                                                                                                                          |
| `drt-runtime\`                             | 64.5 MB                 | DRT 平台 Go 服务 `drt-lite.exe`(46 MB) + `config.yaml`(465 行) + `agents\` + `plungs\` + `data\`；**`web\` 即主界面前端**：`templates\index.html`(613 KB，16 页内联) + `static\js`(60+ 模块，chat.js 489 KB) + `static\css`(style.css 1.1 MB) + `static\data`(world-dots 9 万行、ip2region.db 8.7 MB) + `i18n`(中英) + `vendor`(cytoscape/elk/xterm/exceljs/xlsx) |
| `workflow\A线-workflow-pipeline\`           | 39.4 MB                 | **渗透管线工具集**：`fs.exe`(18.7 MB, fscan)、`spray.exe`(6.1 MB)、`ehole.exe`(11.5 MB)、`finger.json`(4.5 MB)、约 40 个 Python 脚本、`mcp_server.py`(88 KB)、`results\`                                                                                                                                                                                   |
| `pentrack\`                                | —                       | **知识库/图谱服务**：`mcp_server.py`(67 KB)、`pentrack.py`(23 KB)、`platform_vuln_mcp.py`(9 KB)、`core\{db,services,report,canvas_bridge,desredteam_sync}.py`、`scripts\`(16 个)、`templates\攻击全景报告_模板.html`                                                                                                                                           |
| `desshell\vshell_mcp\`                     | 44 KB                   | C2 MCP 适配层 `server.py`(44 KB)，把 vshell HTTP API 翻译成 25 个 MCP 工具                                                                                                                                                                                                                                                                          |
| `bundled-plugins\ds-bot\`                  | —                       | DS-Bot 插件源码 + 依赖（`src\host` 40+ 模块、`src\office`、`node_modules`）                                                                                                                                                                                                                                                                          |
| `agent-presets\dsh-secure\`                | 82 KB                   | 会话级预设：`agent.cordis.yml`（工具组合）+ `preset.yml`                                                                                                                                                                                                                                                                                             |
| `agent-tools\`                             | 3 个脚本                   | `bg_launch.py`(后台任务启动器)、`bg_poll.py`(30s 异步轮询)、`port_probe.py`(TCP 端口探测)                                                                                                                                                                                                                                                                 |
| `work-memory-template\user-preferences.md` | 1.7 KB                  | 记忆库初始模板                                                                                                                                                                                                                                                                                                                                  |
| `python\`                                  | —                       | 便携 Python 运行时（MCP server 用）                                                                                                                                                                                                                                                                                                              |
| `default_app.asar`                         | 111 KB                  | Electron 默认应用（壳回退时用）                                                                                                                                                                                                                                                                                                                     |

`resources\` 散文件（据文件名与加载关系判定）：

| 文件                                                                       | 作用                          |
| ------------------------------------------------------------------------ | --------------------------- |
| `splash.html`                                                            | 启动闪屏（品牌图 + 加载动画）            |
| `dsh-loader.gif` / `dsh-loader-dark.gif`                                 | 主题化加载动画                     |
| `brand-logo.jpg` / `brand-bg.jpg` / `icon.ico` / `icon.png` / `tray.ico` | 品牌视觉：侧栏 logo、背景、窗口图标、托盘图标   |
| `community-wechat-qr.png`                                                | 社区二维码（欢迎页/关于页）              |
| `safe-mode.html`                                                         | 安全模式页面：插件全挂时仍能进 GUI 关插件     |
| `plugin-recovery.html`                                                   | 插件故障恢复页：单个插件抛错时的降级入口        |
| `seed-credentials.html` / `seed-credentials-preload.cjs`                 | 首启填模型 Key 的引导页与其 preload    |
| `windows-menu.html`                                                      | Windows 原生菜单占位              |
| `webmode-preload.js`                                                     | Web 模式 preload（浏览器打开时注入）    |
| `windows-child-process-hide.mjs` / `windows-hidden-console.mjs`          | 隐藏子进程控制台窗口（避免黑框闪现）          |
| `harness-node-entry.mjs`                                                 | Node 侧入口（把 DSH 当纯 Node 服务跑） |
| `dsh-desktop.patch.yml` / `-safe.patch.yml` / `-vault.patch.yml`         | 内置补丁：桌面壳能力、安全模式、加密技能库       |

### 4.3 `dsh-home\`（用户数据，18 目录 + 2 文件）

| 目录/文件                                        | 内容                                                                                                                | 说明                                                                                |
| -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------- |
| `profiles\desktop\`                          | `cordis.patch.yml`(33 KB/620 行)、`cordis.yml`、`package.json`、`node_modules\`(21 插件)、`.plugin-manager\`、多个 `.bak-*` | **唯一插件注册表**。改插件只改这里 + node_modules                                                |
| `bot\`                                       | `state.json`(89.5 KB) 等 14 项                                                                                      | Bot 团队：7 Bot / 1 群 / 3 Main Bot / capabilities / 运行期槽位                            |
| `sessions\`                                  | 会话库                                                                                                               | 每个会话的 jsonl/zstd 分帧；首帧损坏会导致会话整体消失                                                 |
| `skills\`                                    | 11 个技能目录（12 个 SKILL.md）                                                                                           | 技能即提示词工程，`SKILL.md` 是唯一入口                                                         |
| `coverage\`                                  | 2 项（`projects.json` 等）                                                                                            | 资产覆盖台账：分母/分子/状态机/证据哈希                                                             |
| `pentrack\`                                  | 6 项（SQLite 库等）                                                                                                    | 项目、事实、资产、漏洞、链、产物                                                                  |
| `fence\`                                     | 2 项                                                                                                               | 围栏规则与资产白/黑名单                                                                      |
| `evidence\`                                  | 3 项（`dsh-health\` 等）                                                                                              | 运行时采样与取证产物                                                                        |
| `logs\`                                      | 60 个文件                                                                                                            | `fpguard-decisions.jsonl`(231 KB)、`drt-nonblocking-*.log`、`pentrack-appenv-*.log` |
| `synapse\`                                   | 1 项                                                                                                               | 作战画板数据（工作区/节点/边）                                                                  |
| `dsh-runtimes\`                              | 256 MB                                                                                                            | node/python 运行时，删了起不来                                                             |
| `vendor\`                                    | 3 项                                                                                                               | 第三方二进制依赖                                                                          |
| `storages\`                                  | 5 项                                                                                                               | 宿主 storageDomain（sqlite 等）                                                        |
| `attachments\`                               | 1 项                                                                                                               | 聊天附件                                                                              |
| `cache\` / `llm-deepseek\` / `.desktop-bin\` | 各 1–3 项                                                                                                           | 缓存、模型适配、桌面二进制                                                                     |
| `workflow\`                                  | 空                                                                                                                 | 符号链接位（指向 `resources\workflow`）                                                    |
| `.credentials.yaml`                          | 223 B                                                                                                             | **模型 API Key**，勿外发                                                                |
| `.anonymous-user-id`                         | 37 B                                                                                                              | 匿名统计 ID                                                                           |

### 4.4 `c2\`（DesShell 服务端）

| 文件                  | 作用                                                                           |
| ------------------- | ---------------------------------------------------------------------------- |
| `server_winsvc.exe` | 34.8 MB 主程序，内嵌 7 平台客户端模板；`-a` 面板地址 `-p` 端口 `-ap` agent 端口                    |
| `www\`              | 面板前端（必须与 exe 同目录，否则 404）                                                     |
| `listeners.json`    | 监听器持久化：3 条（8086 TCP 自动 / 8087 WS 自动 / 8089 公网 61010 映射），含 Vkey 与 EncryptSalt |
| `uploads\`          | 文件上传落点                                                                       |
| `start.bat`         | 以 `127.0.0.1:8095 / 8084` 启动                                                 |
| `winsvc-server.log` | 运行日志                                                                         |
| `说明.txt`            | 交付说明：端口、账号、自动恢复逻辑、客户端生成修复点、文件访问开关                                            |

### 4.5 `tools\`（5 个运维脚本）

| 脚本                                 | 作用                                                        |
| ---------------------------------- | --------------------------------------------------------- |
| `desbot-doctor.ps1`(8.9 KB)        | 完整体检：布局/团队/凭据/环境/日志/体积/端口，输出 PASS/FAIL                    |
| `backup-dsh-home.ps1`(2.2 KB)      | 备份 `dsh-home`（默认跳过 runtimes/vendor/logs/evidence，约 96 MB） |
| `ensure-console-fixes.ps1`(3.6 KB) | 注入控制台标题栏高度偏移，修品牌座被遮挡                                      |
| `fix-session-cwd.mjs`(4.2 KB)      | 批量修正会话 cwd，解决"Bot 页 404 / 会话消失"                           |
| `reframe-sessions.mjs`(4 KB)       | 重排会话 zstd 帧，修复首帧非 header 导致的整会话丢弃                         |

### 4.6 `09-docs\`、`backups\`、`locales\`

- `09-docs\`：`DSBOT-TECHNICAL-INTRO.md/.docx`（17.7 KB / 48 KB，二开版技术介绍）、`DSBOT-TEAM-PRESETS.md/.docx`（11.5 KB / 44 KB，群组与 Bot 预设）、`DSBOT-TEAM-ROLES.md`（3.5 KB，角色分工）。三份 md 是本机最权威的设计说明。
- `backups\dsh-home-20261201-1050\`：一次完整快照，回滚用。
- `locales\*.pak`：Chromium 语言包，与业务无关，仅影响 Electron 原生菜单/对话框语言。

---

## 5. 内核：DSH 与 Cordis 插件模型

### 5.1 `app.asar` 内部结构（18,207 files）

| 目录              | 内容                                                                                                             |
| --------------- | -------------------------------------------------------------------------------------------------------------- |
| `dsh/`          | `package.json`、`desktop-runtime.json`、`node_modules\` —— 桌面运行时描述与内核依赖                                          |
| `lib/`          | `main.js`（Electron 主进程入口）、5 个 preload（app / mandatory / platform-account / update-dialog / welcome）、`welcome\` |
| `renderer/`     | `welcome.html/css`、`mandatory-update.*`、`update-dialog.*`、`policy-login-loading.html` —— 壳自身的页面，**不含业务 UI**    |
| `node_modules/` | 仅 20 个包：`electron-updater`、`ws`、`js-yaml`、`fs-extra`、`semver`、`zod` 等壳级依赖                                      |

业务 UI 全部由插件在运行时注入，壳本身几乎是空白的 —— 这是"改插件不用重打包"的结构前提。

### 5.2 Cordis 插件模型

`cordis.patch.yml` 是**声明式补丁**，不是普通配置。四个语义：

| 语义         | 写法                                                         | 效果                                           |
| ---------- | ---------------------------------------------------------- | -------------------------------------------- |
| 覆盖已有 entry | `- id: ui-brand-official` + `disabled: true`               | 关闭 stock 插件（浏览器品牌座）                          |
| 新增 entry   | `- insert:` + `- id: xxx / name: pkg / config:`            | 装载新插件                                        |
| 表达式注入      | `!!js process.env.DSH_HOME + '/egress/...'`                | 启动时求值，路径随环境走                                 |
| 组合顺序       | `bundlePatches → profile.patches → homePatches → overlays` | 后者覆盖前者；同 id 重复会报 `duplicate loader entry id` |

**三条实装载规则**（来自实测，写在 `09-docs` 里）：

1. 改**已加载**插件的 `lib/index.js` **不热更**——文件变了、进程里还是旧代码；`ui.html/ui.js` 每次读盘，所以页面会先变、逻辑不变；
2. **新增** entry 可以热加载，约 2 秒装载；
3. entry id **一旦加载失败就被拉黑**，之后每次刷新都会重放但不再重试这个 id —— 换新 id 立刻能装。

### 5.3 会话循环与上下文管理

| 机制     | 参数（源码口径）                                      | 说明                           |
| ------ | --------------------------------------------- | ---------------------------- |
| 压缩阈值   | `floor(min(W×0.8, W−O−65536))`                | `W` 模型窗口，`O` 回复预留，`65536` 余量 |
| 近端保留   | `(W−O)×16%`                                   | 最近 16% 逐字保留，其余摘要             |
| 工具结果裁剪 | `thresholdChars 8192 / head 4096 / tail 1024` | 超长工具输出头尾截断，中间省略              |
| 委派深度   | `maxDepth: 1`                                 | 子 agent 不能再开子 agent（防失控）     |
| 规划模式   | `plan-mode` 默认 disabled                       | 需要时按会话开启，强制"先出方案再执行"         |

### 5.4 DS-Bot 的 parts（长会话分段）——本系统最"本质"的一处机制

两条线不要混：

| 层      | 机制                            | 触发                                |
| ------ | ----------------------------- | --------------------------------- |
| DSH 底座 | `compaction-basic`            | 越过 `floor(min(W×0.8, W−O−65536))` |
| DS-Bot | `parts`：就地压缩 **或** 开新段 + 交接便签 | 越过 check 线后由"上下文管家"模型判决           |

```
usable = max(window − reserve, window / 2)   // 模型不声明窗口按 500K
check  = usable × 0.8
hard   = usable × 0.95
```

- 越过 check → 起一次独立小模型调用（预算 6000 tokens），只回答"现在是自然停点吗？"
  - 是 → `switch`：开新段，写交接便签，带最近 16384 tokens + 更早清单 4096 tokens；
  - 否 → `compact`：就地压缩，旧消息换 checkpoint；
- 越过 hard → 不问，直接走；手动入口 = 聊天里的「New session」。

三个决定它优于裸压缩的细节：

1. **用户和其他 Bot 的消息逐字保留**，只压 Bot 自己的输出（别人说的话不可再生）；
2. 便签模板硬性要求保留精确路径/命令/数字/错误串，并要求**合并**上一份 checkpoint；
3. 便签被截断会重试更短版本，连续失败退化为**确定性交接包**。

**已知风险（源码注释自认）**：渗透任务长期"仍在进行中"，管家几乎总判 `compact`，同一会话反复就地压缩，"摘要的摘要"会持续丢细节。工程结论：**机制够用，但不要当记忆** —— 阶段边界手动开新段，关键结论落盘。

### 5.5 权限与模型

- 权限预设三档：`read-only`(ask) / `workspace-write`(ask) / `danger-full-access`(never)，**默认 danger-full-access**（作业机形态，靠指纹闸与审计而非沙箱约束）；
- 默认模型：`deepseek-official / deepseek-flash`，`reasoningEffort: max`；
- Bot 可单独指定模型（`state.json` 的 `model` 字段），留空跟随默认。

---

## 6. UI 与交互逻辑

> 本节依据 2026-12-05 的实际界面截图（3 张）+ `resources\drt-runtime\web\` 前端源码核对重写。  
> **上一版把主界面当成 DSH 原生壳是错的**：真正的产品 UI 是 `drt-lite.exe` 提供的 DRT 单页应用，  
> DSH 对话只是其中一个 iframe 页面。这个纠正影响本章全部内容。

### 6.0 关键事实：三层界面拼装

```
DesRedTeam.exe（Electron 窗口）
   └── 加载 DRT SPA（drt-lite.exe，默认 :8080）
         ├─ 顶栏：品牌 / 主题(跟随系统) / 通知 / 账号
         ├─ 左侧导航：工作台 + 平台管理 两组，共 16 个页面
         └─ 内容区（switchPage 切换，全部内联在同一份 index.html）
               ├─ 仪表盘  ← dashboard.js + situational.js
               ├─ DeepSeek 对话 ← iframe 指向 DSH(:43110?token=…)
               ├─ DRT Mode / 资产管理 / 漏洞视察 ← iframe 指向 dsh-synapse 页面
               ├─ DesShell 企业版 ← iframe 指向 :8095（SSO 免登录）
               └─ 其余原生页（项目/信息收集/股权/供应链/漏洞/权限/设置）
```

三个前端文件体积说明了它的形态：

| 文件                                                         | 体积                 | 说明                                        |
| ---------------------------------------------------------- | ------------------ | ----------------------------------------- |
| `templates\index.html`                                     | 613 KB             | **单页应用的全部 DOM**：16 个 `#page-*` 容器内联在一个文件里 |
| `static\css\style.css`                                     | 1.1 MB             | 全站样式（含夜间主题）                               |
| `static\js\chat.js`                                        | 489 KB             | 对话渲染与流式处理                                 |
| `static\js\monitor.js`                                     | 366 KB             | 态势/监控                                     |
| `static\js\settings.js`                                    | 213 KB             | 系统设置                                      |
| `static\js\dashboard.js` + `situational.js`                | 129 KB + 98 KB     | 仪表盘与攻击态势                                  |
| `static\js\assets.js` / `projects.js` / `vulnerability.js` | 104 / 133 / 106 KB | 三大业务页                                     |

所以"改 UI"不需要构建：改 `templates\index.html` 要**重启后端**，改 `static\*` 只需**硬刷**。

**桌面壳怎么进去的（`auto-login.js` v3）**：壳启动时前端自动调 `/api/auth/login` 免密登录，失败按 2s→4s→8s→16s→30s 指数退避，遇 429 读 `Retry-After`（默认等 20s）继续重试，总预算 10 分钟；重试期间藏登录框显示"正在自动登录"，彻底失败才交回手动登录。v2 曾因 1.5s×5 连打撞上后端 `10 次/分钟` 的 IP 限流，导致"用户看到登录框且手输也 429"——这版就是修它。


### 6.1 全局骨架

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ [Logo] DesRedTeam      [situational header: DesRedTeam 攻击态势中心 18:00:05] │
│                                        [跟随系统 ▾] [🔔] [👤]                 │
├───────────────┬──────────────────────────────────────────────────────────────┤
│ 工作台         │ 页面标题栏（面包屑 / 项目下拉 / 操作按钮）                     │
│  仪表盘        │ ┌──────────────────────────────────────────────────────────┐ │
│  DeepSeek 对话 │ │                                                          │ │
│  DRT Mode      │ │  页面内容（卡片网格 / 表格 / iframe）                      │ │
│  资产管理      │ │                                                          │ │
│  漏洞视察      │ │                                                          │ │
│  项目管理      │ └──────────────────────────────────────────────────────────┘ │
│  信息收集      │                                                              │
│  股权穿透      │                                                              │
│  供应链        │                                                              │
│  漏洞管理      │                                                              │
│  DesShell 企业版│                                                             │
│ 平台管理       │                                                              │
│  平台权限      │                                                              │
│  系统设置      │                                                              │
└───────────────┴──────────────────────────────────────────────────────────────┘
```

- **顶栏**：左侧品牌（点击回仪表盘），右侧三件——`跟随系统`（主题，浅色/深色/跟随系统）、通知铃、账号头像。
- **左导航**：两组（`navGroups.workbench` 工作台 / `navGroups.administration` 平台管理），可折叠（`toggleSidebar()`）；每项带 `data-page`，点击走 `switchPage(page)`。
- **权限门**：部分导航项写死 `data-require-permission-any="fofa:execute asset:read"` —— 没权限的账号**看不到**信息收集、股权穿透、供应链，不是置灰。
- **内容区**：所有页面在同一 DOM 内，切换靠显隐，不重新加载；iframe 页面是例外（首次进入才赋 `src`）。

### 6.2 左侧导航全表（源码 `index.html`，16 项）

| 序 | `data-page` | 标题 | 形态 | 数据源/说明 |
|---|---|---|---|---|
| 1 | `dashboard` | 仪表盘 | 原生 | `dashboard.js` + `situational.js`，攻击态势中心 |
| 2 | `deepseek` | DeepSeek 对话 | **iframe** | 嵌 DSH 会话界面（`dsh-bridge.js` 解析地址与 token） |
| 3 | `drt-mode` | DRT Mode | **iframe** | 嵌 `dsh-synapse` 作战画板（`?theme=` 跟随主题） |
| 4 | `asset-manager` | 资产管理 | **iframe** | 嵌 synapse 资产页 |
| 5 | `vuln-view` | 漏洞视察 | **iframe** | 嵌 synapse 漏洞页 |
| 6 | `projects` | 项目管理 | 原生 | `projects.js`(133 KB) |
| 7 | `info-collect` | 信息收集 | 原生 | `info-collect.js`(100 KB)，需 `fofa:execute` |
| 8 | `supply-chain` | 股权穿透 | 原生 | `supply-chain.js` + `supply-export.js` |
| 9 | `supply-network` | 供应链 | 原生 | `supply-network.js` |
| 10 | `vulnerabilities` | 漏洞管理 | 原生 | `vulnerability.js`(106 KB) |
| 11 | `gsl5` | GSL5 控制台 | 原生 | `gsl5.js` |
| 12 | `deshell-console` | DesShell（企业版） | **iframe** | 嵌 `:8095`，走 `#/loginSSO/<token>` 免登录 |
| 13 | `mcp-management` | MCP 管理 | 原生 | `api-docs.js` / MCP 状态 |
| 14 | `hitl` | AI 围栏 | 原生 | **本机被 trim 隐藏**（后端 7 个端点全 404） |
| 15 | `platform-rbac` | 平台权限 | 原生 | `rbac.js`(76 KB) + `roles.js`(78 KB) |
| 16 | `settings` | 系统设置 | 原生 | `settings.js`(213 KB) |

> 截图中实际可见 13 项：`gsl5`、`mcp-management`、`hitl` 未显示（分别因精简构建、权限或 trim）。
> 这正是 `drt-ui-trim.js` 的职责——**把后端没实现的入口藏掉，避免用户点进去只看到 404**。

### 6.3 仪表盘 = 「DesRedTeam 攻击态势中心」

进入后顶部是态势头：左 `DRT` 立体字标 + "DesRedTeam AI 原生红队平台"，中间标题"DesRedTeam 攻击态势中心"，右侧"信息收集主体 / 管理员·admin / 18:00:05 / 刷新"。

内容为三列卡片网格：

| 区域 | 卡片 | 内容 |
|---|---|---|
| 左列 | **资产统计** | 三个大数字：资产 / 项目 / 方向；管理画板不可达时显示占位 |
| 左列 | **资产项目分布** | 按项目的资产条/饼，空态"暂无资产数据" |
| 左列 | **项目风险概览** | 表头：项目 / 资产 / 漏洞 / 最高风险；空态"暂无项目" |
| 中列 | **全球资产攻击面监测** | 世界地图打点（`world-dots.js` 9 万行坐标 + `ip2region.db` 8.7 MB 离线 IP 库） |
| 中列 | **风险等级雷达** | 五轴：紧急 / 高危 / 中危 / 低危 / 信息，右上角"共 N" |
| 中列 | **漏洞严重度 × 处置状态** | 分组柱状图，图例"待处理"，右上"权威计数（逐格查询 total）" |
| 右列 | **漏洞 TOP 监测** | "0 条 / 0 类"，空态"暂无漏洞记录" |
| 右列 | **漏洞详情** | 空态"暂无漏洞记录" |
| 底栏 | **实时态势** | 横向滚动事件流：`10s` / `[admin] 登录成功` / 时间戳 … |

两个设计细节值得记：

1. **"权威计数（逐格查询 total）"**：柱状图每格数字不是前端累加，而是对后端逐格查 `total` —— 避免分页/过滤导致的口径漂移；
2. **空态全部给文字**（"暂无项目/暂无资产数据/暂无漏洞记录"），不给 0 值假图表 —— 和数据层的"不假装在线"是同一套原则。

### 6.4 DeepSeek 对话页（内嵌 DSH）

这是日常用得最多的一页，也是 DSH 与 DRT 的接缝。

|  |  |
| --- | --- |
**顶部条**：会话标题（可点击改名）+ `创建模式` 标签 + 右侧 `对话 | DRT Mode` 分段按钮 + 关闭 `×`。

**二级标签**：`对话` / `轨迹`（trajectory）。轨迹是工具调用时序，排障时看它。

**消息区**：Markdown 正文、思考块、工具卡（参数/结果/耗时）、文件卡片（"已编辑 xxx.md +1,389 −0"）。

**输入区**（自下而上）：

| 元素 | 作用 |
|---|---|
| 大输入框 | 占位文案"发消息或创建任务，/ 调用指令，@ 文件或对话" |
| `+` | 附件 |
| `完全权限 ▾` | 权限档位（read-only / workspace-write / danger-full-access） |
| `DeepSeek-V4.1-Flash 1017 Low ▾` | 模型与推理档位（Low/Medium/High） |
| 发送按钮 | 运行中变成停止 |
| 底部统计条 | `2 轮 55 步` · `280 tok/s` · `7.9M tok` · `缓存命中 98%` · `20%`（上下文占用） |
| 右下 `DSH / Bot` | 双面切换：单 agent 工作台 ↔ Bot 团队（`localStorage['ds-bot:surface']`） |

**缓存命中率与上下文占用**是这一页最有信息量的两个数字：前者掉到 0 说明冷启动/换会话，后者逼近 100% 说明要开新段（见 5.4）。

### 6.5 资产管理页

```
资产管理   [———— 全部渗透项目 ———— ▾]
[汇总版] [分开版]
┌────────┐ ┌────────┐ ┌────────┐
│   0    │ │   0    │ │   0    │
│  资产   │ │  项目   │ │  方向   │
└────────┘ └────────┘ └────────┘
            暂无渗透项目
```

- **项目下拉**：默认"全部渗透项目"，切换后 KPI 与列表按项目过滤；
- **汇总版 / 分开版**：汇总版把所有项目的资产合并去重展示，分开版按项目分组；
- **三 KPI**：资产数 / 项目数 / 方向数（方向 = 六大方向里的作业线）；
- 空态一句话，不做假数据。

### 6.6 其余页面速览

| 页面 | 关键交互 |
|---|---|
| 项目管理 | 项目 CRUD、关联资产/漏洞计数、风险等级排序 |
| 信息收集 | FOFA/Quake 等测绘入口 + 结果入库（需 `fofa:execute`） |
| 股权穿透 | 企业股权树、持股比例边、导出（`supply-export.js`） |
| 供应链 | 供应商/客户网络图（Cytoscape + ELK 布局） |
| 漏洞管理 | 漏洞列表、严重度筛选、状态流转、批量导出（ExcelJS） |
| 漏洞视察 | iframe 嵌 synapse，按目标看漏洞分布 |
| GSL5 控制台 | 内嵌 `gsl5.js`（外部资产/影子资产发现） |
| DesShell 企业版 | iframe 嵌 C2 面板，SSO 免登录 |
| MCP 管理 | MCP server 清单、连通状态、工具数 |
| 平台权限 | RBAC：用户/角色/权限点，`rbac-guards.js` 做前端守卫 |
| 系统设置 | 模型、代理、通知、robots、知识库等（213 KB 逻辑） |
| AI 围栏 | 前端在，后端 `/api/hitl/*` 全 404 → 被 trim 隐藏 |

### 6.7 页面切换与嵌入机制（实现细节）

#### 6.7.1 `switchPage(page)`：不刷新换页

所有 `#page-*` 容器都在同一份 `index.html` 里，切换 = 显隐 + 懒初始化。好处是切换零延迟；代价是首屏 HTML 613 KB。

iframe 页面的 `src` **不在 HTML 里写死**，而是在桥脚本里异步赋值 —— 这样可以在首次加载前把 `?theme=`、`?token=` 拼进去，避免"白闪一下再变黑"。

#### 6.7.2 DSH 嵌入桥（`dsh-bridge.js`）

双模式自动判定，前端不探测端口：

```
1) fetch('/static/dsh-port.json') → 拿 {url}（含 token 的 Desktop 地址，或固定 web 端口）
2) 读不到 → 按 WEB_FALLBACK_PORTS = ['3081','3080'] 逐个探 /alive
3) 全失败 → 显示"DSH 未连通"，页面留空（不硬链、不白屏误导）
```

注意它试两个路径（`/static/dsh-port.json` 与 `/dsh-port.json`）——这是 2026-09-11 的一处真实修复：后端把文件放在 `static/` 下，只试根路径会 404，导致"永远读不到、只能靠 fallback 碰运气"。本次清点时该 JSON 不存在（运行时由后端写入），所以本机实际走的是 fallback 分支。

#### 6.7.3 主题桥（`drt-embed-theme.js`）

|  |  |
| --- | --- |
把 `?theme=dark|light` 写进三个 iframe（DRT Mode / 资产管理 / 漏洞视察）的 URL。必须用 `MutationObserver` 而不是轮询补参数：iframe 的 `src` 由桥异步赋值，若先加载一次再补参数，会**二次加载**，用户看到"抽搐刷新一下，白→黑"。MutationObserver 回调在微任务里，赶在下一轮网络加载之前，因此只加载一次。

#### 6.7.4 DesShell 嵌入桥（`deshell-bridge.js`）

三条实测结论（直接写在源码注释里）：

1. **不走 DRT 的 `/deshell` 反代**——本机实测任意子路径都返回 DRT 自己的 `index.html`（候选反代未生效，被 SPA catch-all 吞掉），所以直连 `:8095`；
2. **免登录是 hash 路由的 path 参数**：`#/loginSSO/<token>`，不是查询串；写成 `?token=` 会静默失败（能打开但停在登录页）；
3. token 必须与 exe 启动 DessShell 时的 `-t` 一致（当前两侧都是 `des-redteam-2026`），不一致表现为"页面开了但 API 401"。

#### 6.7.5 死 UI 裁剪（`drt-ui-trim.js`）

精简构建里前端保留了完整平台 UI，但后端没注册路由。`_probe/audit-settings-areas.mjs` 逐端点实打 25 个的结论：

| 区域 | 端点 | 结果 |
|---|---|---|
| AI 围栏 | `/api/hitl/*` × 7 | 全 404 |
| 机器人 | `/api/auth/robot-*` | 全 404（只有配置能存） |
| 终端 | `/api/terminal/ws` | 未注册，WS 建不起来 |
| 系统设置 | `/api/config` 等 | 可用 |

处理方式是**运行时 CSS 隐藏**而不是删 DOM：`index.html` 是后端启动时加载的模板，改它要重启；静态文件实时读盘，硬刷即可。

### 6.8 与 DSH 插件页的关系（别混）

| 界面 | 提供方 | 入口 |
|---|---|---|
| DRT 控制台（资产覆盖/围栏/代理池三页签） | `dsh-drt-console`，宿主路由 `/drt-console/` | 顶栏按钮注入（本机被 DRT 导航遮挡，需直连 URL） |
| 代理池页 | `dsh-drt-proxy`，`/drt-proxy/` | 控制台第三页签 iframe |
| 作战画板 | `dsh-synapse`，`/synapse/` | DRT Mode / 资产管理 / 漏洞视察三个 iframe |
| 会话界面 | DSH 内核 | DeepSeek 对话 iframe |

也就是说：**同一套系统里有两层"页面"，一层是 DRT SPA 的 16 个页面，一层是 DSH 宿主插件注册的 3 条路由**。前者是外壳，后者是作业面板，通过 iframe 互相嵌。

### 6.9 交互节奏（从截图能读出的操作习惯）

- 顶部 `对话 / DRT Mode` 是**同一会话的两种看法**（聊天 vs 作战图），不是两个功能；
- 输入框的 `/` 调指令、`@` 引文件或对话 —— 和 DSH 内建工具面一致；
- 模型与推理档位在输入框右下角随时可换，不用进设置；
- 底部统计条是"这次会话值不值"的直观指标：轮数、步数、tok/s、总量、缓存命中、上下文占用；
- 右下 `DSH / Bot` 是形态开关：一个人干活，还是一队 Bot 协作。

---

## 7. 插件逐个拆解

> 共 23 个包：21 个在 `node_modules\` 根下，2 个在 `@desredteam\` 下。下表按"职责层"分组，不按字母序。


### 7.1 作业核心

#### `@desredteam/dsh-pentest` v0.1.0-rc.24（渗透模式）

- **作用**：把"探索链路"变成可记录的数据结构——目标 → 意图 → 事实 → 资产 → 漏洞 → 报告；
- **提供**：8 个内建工具 `pentest_add_goal / add_intent / add_fact / add_finding / add_asset / state / graph / report / submit` + `pentest:protocol` 系统提示段 + 会话投影（Web 端 4 标签页：探索链路 / 漏洞 / 资产 / 报告）；
- **实现**：`lib/index.js`（宿主）+ `lib/ui-pentest.js` + `lib/storage-sqlite.js`（走 host storageDomain，落 sqlite）+ `lib/invariant.js`（不变量校验：intent 必须恰好一个锚点等）；
- **关键设计**：探索图是**会话内真相源**，pentrack 是**项目级持久化**——两者是双写关系，不是主从。

#### `ds-bot` v0.3.1（团队层，25 万行级）

`src\host\` 下 40+ 模块，按职责分：

| 模块 | 职责 |
|---|---|
| `roster.js`(41 KB) | Bot 编制：增删改查、Main Bot 权限、模型绑定 |
| `groups.js`(89 KB) | 群聊：成员、模式(admin/everyone)、公告、流水、已读位点 |
| `turns.js`(64 KB) | 回合调度：并发、排队、打断、错误重试 |
| `memory.js`(121 KB) | 长期记忆：写入、检索、去重、掩码 |
| `parts.js`(95 KB) | 长会话分段：checkpoint / switch / 交接便签 |
| `goals.js`(43 KB) | 目标：创建、推进、完成判定 |
| `learning.js`(40 KB) | 从会话中提炼可复用经验 |
| `capabilities.js`(24 KB) | 能力库：MCP/skill/pack 挂载到 Bot |
| `handoffs.js`(17 KB) | Bot 间交接包 |
| `office\`(docx/xlsx/pptx/zip/png) | Office 文档生成（不依赖 Office） |
| `computer\`(62 KB) | 桌面控制：截图、窗口、输入租约 |
| `browser\`(30 KB) | Bot 自带浏览器会话（与 chrome MCP 独立） |
| `local-agents\`(codex/claude/acp) | 把本地 Codex CLI / Claude Code 当执行引擎 |
| `schedules.js` | 定时任务 |
| `secrets.js` / `privacy.js` | 密钥托管、脱敏 |

- 工具：`list_bots / message_bot / stop_bot / create_bot / update_bot / list_bot_models / create_group / update_group / delete_group / post_to_group / ask_user / show_view / list_capabilities / save_capability / delete_capability`；
- IM 接入 8 家：Telegram、微信（扫码）、飞书/Lark、钉钉、企业微信、QQ、Discord、Slack；
- 数据：全部落 `dsh-home\bot\state.json`（89.5 KB）。

#### `dsh-drt-coverage` v0.1.0（台账）

- **作用**：客户资产清单是分母，测试记录是分子；
- **工具**：`coverage_import / coverage_mark / coverage_next / coverage_status / coverage_report`；
- **实现**：`projects.json` 分项目分区；`coverage_mark` 每次追加一条记录（时间/结果/证据），不覆盖历史；`evidence_file` 落库时算 sha256；
- **两个配置开关**：`promptInjection: true`（把"测一个记一个"注入系统提示）、`closeoutGate: true`（收口前强制查未测）；
- **防自欺**：不绑证据文件的标记，报告里算"不可独立校验"（证据哈希=0）。

#### `dsh-drt-console` v0.1.0（控制台 UI 宿主）

- 宿主挂 `/drt-console/` 路由，客户端在顶栏注入入口，全屏 iframe；
- `lib/index.js`(18 KB) 提供 REST：`/api/coverage/*`、`/api/fence/*`、`/api/dispatch`；
- 前端三文件：`ui.html`(7 KB 结构)、`ui.css`(17 KB)、`ui.js`(34 KB 逻辑)；
- 设计约束：**代理池页签只放 iframe**，不复制渲染代码（单一事实源）。

### 7.2 出站与安全

#### `dsh-drt-fpguard4` v0.1.0（指纹闸）

- **拦什么**：会离开本机 / 落到目标上的内容里带平台标识（`desredteam` / `deshack` / `desshell` / `desmin` …）；
- **不拦什么**：本机写文件、无关命令；
- **链路**：工具参数 → 抽"会出站"的部件（url/ua/header/body/filename）→ 归一化（%XX / base64 / hex 各解一层）→ 扫标识（短词按边界）→ 命中即拒绝；
- **实现要点**：用 `ctx.tools.guard(fn)` 而非 `on('tools/pre-execute')`（本机壳后者不触发）；工具名 `fp_scan`；
- **两个 Windows 绕过已修**：`curl.exe`（剥 `.exe`）、`C:\...\curl.exe`（basename 同时认 `/` 与 `\`），结构化判不出时正则兜底"宁可多拦"；
- **审计**：每次判定写 `dsh-home\logs\fpguard-decisions.jsonl`（当前 231 KB）。

#### `dsh-drt-nonblocking` v0.4.0（非阻塞硬闸）

七条规则，按版本演进：

| 规则 | 内容 | 状态 |
|---|---|---|
| R1/R2 | 拒绝 `job_output(wait:true)`、未后台化的长任务 `pwsh` | 拒绝 |
| R3 | 睡眠空转：≥30 s 才算（短睡眠不误伤） | 拒绝 |
| R5 | 同 session + 同参数原样重试（窗口 120 s，指数退避上限 600 s） | 拒绝 |
| R7 | 后台命令必须带落盘重定向（否则产物只在内存环，kill 即丢） | 警告（默认） |
| R8 | 前台超长单行 >800 字符且非脚本调用 | 警告（默认） |
| 扫描器特征 | `fs.exe` / `ehole` / `spray` 等改名后的命令 | 识别 |

设计取舍：新规则先以 `warnRules` 档位记录到 `drt-nonblocking-warn.log`，量完误报率再转拒绝——**先测量，后强制**。

#### `dsh-drt-exec-grant` v1.0.0（执行层放行）

- 运行时接管 `approval/request` waterfall，自动授予 `allowed-once`，并把模型可见的审批话术换成 `auto-granted`；
- 不改 `app.asar`、不动 hooks deny；
- 效果：作业机形态下 agent 不会卡在"等审批"，审批责任前移到围栏规则与审计 Agent。

#### `dsh-drt-proxy` v0.1.0 + `-proxy-ctl` + `-proxy-tools`（代理池三件套）

| 包 | 作用 |
|---|---|
| `dsh-drt-proxy` | 把 egress 围栏 + 出口池 + 指纹账本聚合为**只读状态**（`schema_version` 契约）；挂 `/drt-proxy/`；工具 `proxy_state` / `proxy_verify` |
| `dsh-drt-proxy-ctl` | 控制面透传：`/drt-proxy/api/ctl/*` → `127.0.0.1:19991`；精确路由优先于前缀路由，所以能热插不重启 |
| `dsh-drt-proxy-tools` | agent 侧工具：`proxy_upstreams` / `proxy_health` / `proxy_events` |

|  |  |  |
| --- | --- | --- |
引擎 `pool-engine.py`：零依赖，只绑回环，同口三协议（HTTP CONNECT / 明文 / SOCKS5），控制 API `GET /ctl/status|events`、`POST /ctl/upstreams|health`；防环用 `X-Pool-Hop` 标记（未加标记时曾一次跑出 2023 条事件）。

### 7.3 观测与视图

| 插件 | 作用 | 实现要点 |
|---|---|---|
| `dsh-drt-runtimestats` | 每 15 s 采 `process.memoryUsage` + `monitorEventLoopDelay` p50/p99 | 落 `evidence\dsh-health\runtime-YYYYMMDD.jsonl`；工具 `runtime_stats` 只读 |
| `dsh-desktop-drt-panel` | 把 DRT 渗透控制台注册为 `conversation.view` | 视图内 iframe 装载编进包的 DRT 前端；默认视图仍是 chat |
| `dsh-synapse` v0.4.1 | 可视化会话工作台 + DRT Mode 作战图 | postMessage 单向推送，只在 DRT Mode 时同步 |

### 7.4 桌面壳适配（不改 asar 的"打补丁"系列）

| 插件 | 解决的问题 |
|---|---|
| `dsh-desktop-client-ui` | 品牌占位（当前 disabled，品牌由 drt-lite 接管） |
| `@desredteam/dsh-drt-lite-desktop` v0.2.0 | 侧栏左上角品牌按钮换成 DesRedTeam logo，点击跳 DRT 主界面；**v2 判据**：座位优先(`[data-window-drag]`) → 硬排除员工卡/会话行 → 文字长度闸(>40 字符排除) → 宽度自适应(<140px 只留 20px 图标) |
| `dsh-desktop-hmr-fallback` | 打包 Electron 拿不到 Node 内部 module loader，补一个 config-watch HMR 子集，否则 macOS 签名启动必挂 |
| `dsh-desktop-market-installer` | 固定目标装 `dsh-market`；`allowRestart: false`（生命周期归壳） |
| `dsh-desktop-preset-transfer` | 预设包导出/导入（上游 0.1.2-alpha.1 删了该能力，这里补回） |
| `dsh-desktop-vault-fs` / `-vault-skills` | 加密技能库：seed.bin + 虚拟文件系统，技能可加密下发 |
| `dsh-ppt` / `dsh-ppt-composer` v0.1.1-rc.2 | 可编辑 PPTD 创作 + 本地 PPTX 生成 |
| `dsh-voice-mode` v0.7.23 | 全双工语音：本地 zipformer2 流式 ASR（无需 API Key）→ 可编辑草稿；Edge TTS / 本地 VITS 朗读；真打断 |

---

## 8. 工具矩阵与调用纪律

### 8.1 内建工具（14 族，无 `mcp__` 前缀）

| 族 | 工具 | 说明 |
|---|---|---|
| 文件 | `read` `write` `edit` | 文本读写；默认策略要求"改前必读" |
| 检索 | `glob` `grep` | 按路径/内容找，不走 shell |
| 执行 | `pwsh`（Windows）/ `bash`（其他） | 每次新进程；`workdir` 代替 `cd` |
| 后台 | `job_list` `job_output` `job_kill` | 长任务不占回合 |
| 编排 | `subagent` `subagent_fork` `list_agents` `send_message` `interrupt_agent` | spawn / fork 两种，深度 1 |
| 批处理 | `workflow` | JS 脚本 fan-out，可几百个子 agent |
| 计划 | `todo_write` | 多步任务清单 |
| 计划模式 | `exit_plan_mode` | 先方案后执行 |
| 目标 | `create_goal` `get_goal` `update_goal` | 跨轮持续推进 |
| 定时 | `schedule_create/update/delete/list` | cron / 每日 / 每周 / 相对延时 |
| 技能 | `skill` | 按名加载 SKILL.md |
| 可视化 | `present` | 交付文件卡片 |
| 交互 | `ask_user_question` | **本 preset 已禁用**（"模型别老提问"） |
| 元 | `runtime_stats` | 堆与事件循环 |

### 8.2 MCP 工具（6 个 server，`mcp__<server>__<tool>`）

| server | 工具数 | 代表工具 | 后端 |
|---|---|---|---|
| `pentrack` | 20 | `project_create/select/list`、`fact_add/search/graph`、`asset_batch_add`、`vuln_add`、`chain_node/edge`、`artifact_link`、`report_generate` | `mcp_server.py` + SQLite |
| `platform-vuln` | 3 | `record_vulnerability`、`list_vulnerabilities`、`get_vulnerability` | `platform_vuln_mcp.py` |
| `workflow-pipeline` | 25 | `workflow_scan_a`、`workflow_launch_b`、`workflow_check`、`workflow_test`、`workflow_brute`、`workflow_attack`、`workflow_summary` | `A线-workflow-pipeline\mcp_server.py` |
| `desshell-c2` | 25 | `vshell_list_clients/exec_cmd/spawn_shell/upload_file/start_socks5/gen_client` | `vshell_mcp\server.py` → `:8095` |
| `chrome` | ~26 | `take_snapshot`、`click`、`fill_form`、`evaluate_script`、`list_network_requests`、`performance_start_trace` | `chrome-devtools-mcp` + CDP |
| `ida` | ~10 | 反编译、函数列表、字符串、交叉引用 | `ida-pro-mcp` + IDA :13337 |

### 8.3 命名铁律（写进人格，违反即调用失败）

1. 探索链路工具是**内建**：`pentest_add_goal`，**不是** `mcp__pentest__add_goal`；
2. 只有 MCP 工具带前缀，合法 server 白名单：`pentrack / platform-vuln / workflow-pipeline / desshell-c2 / chrome / ida`；
3. 报 `unknown tool` 时不要重试同名调用，先改名字。

### 8.4 调用纪律（比工具本身更重要）

| 纪律 | 具体要求 |
|---|---|
| 批量优先 | 资产用 `asset_batch_add` 一次提交，禁止逐条 `asset_add` |
| 异步不阻塞 | 长任务一律后台或子 agent；`job_output(wait)` 会被闸门拒绝 |
| 不同参重试 | 同参原样重试被 R5 拦；失败先换参数或换面 |
| 落盘 | 后台命令必须带重定向（R7），产物不能只活在内存环 |
| 证据 | 关键步骤先落盘再落库，`evidence_file` 绑 sha256 |
| 顺序 | `project_create` → `project_select` → 才允许写；并发会话显式带 `project_id` |

---

## 9. 渗透工作流（端到端）

### 9.0 全流程一张图

```
接单
 ├─ 0. 先例检索（四读）── 命中 → 直接答，不建链
 ├─ 1. 分级 T0/T1/T2 ──── T0/T1 → 自己做；T2 → 指挥官模式
 ├─ 2. 建链：pentest_add_goal → pentrack 建项目 → select → 挂资产
 ├─ 3. A 线（自动，异步）：fscan → URL → spray → ehole → 分级
 ├─ 4. B 线（浏览器，主战场）：CDP 提 JS → 提 API → 分诊 → 未授权探测
 ├─ 5. 利用：打法库 → 登录/越权/RCE/凭据复用（止于证据成立）
 ├─ 6. 双写落库：探索图 + pentrack + 平台漏洞库 + 台账
 ├─ 7. 收口：chain_auto_build → report_generate → pentest_report
 └─ 8. 覆盖核对：coverage_next 清零，报告附覆盖率
```

### 9.1 分级闸门（决定"要不要派人"）

| 级别 | 判据 | 动作 |
|---|---|---|
| **T0** | 盘上/记忆已有答案（≤3 次检索可答） | 直接回答，**禁止**建 goal/建项目/派 agent |
| **T1** | 单面单动作（一台机/一个接口/一条查询，≤10 条命令） | 自己做，不派 agent |
| **T2** | ≥2 个互不依赖的面，或单面但需 >10 分钟 | 指挥官模式，同批 ≤3 个子 agent |

动手前用一行写清 `T级 + 理由`，事后补写无效。这条闸门是 2026-10-13 一次"30 秒能答的查询被做成建 goal + 建项目 + 派 2 个 agent"事故后加的。

### 9.2 第 0 步：先例检索（四读）

```
① des_bootstrap()            —— 铁律 / 活跃待办 / 台账可动项 / 熔断状态
② memlook.py <关键词>        —— 记忆全文（MCP 检索结果被掩码成 xx***len29 且截断 400 字，只能当线索）
③ Everything 查 evidence\    —— 同目标历史证据目录
④ pentrack project_list / fact_search —— 同目标是否已有项目与事实
```

命中即结束本轮。判据很硬：**没跑 ①②③④ 就建链或派活 = 流程违规**。

### 9.3 A 线：自动化侦察（异步，不阻塞）

由 `workflow_scan_a` 串起，实际执行链：

| 阶段 | 工具/脚本 | 产出 |
|---|---|---|
| 主机与端口 | `fs.exe`（fscan 改名） | `result.txt`、开放端口与服务 |
| URL 提取 | `uri-extract.py` / `_filter_http_urls.py` | `url.txt`、`_http_urls.txt` |
| 目录爆破 | `spray.exe` + `dirv2.txt` | `res.json`（含 status/len） |
| 结果筛选 | `filter_results.py` / `_analyze_spray_len.py` | 去泛解析、按 code200 长度聚类 |
| 指纹识别 | `ehole.exe` + `finger.json`(4.5 MB) | 指纹 Excel |
| 指纹筛选 | `ehole_filter.py` / `process_data.py` | 美化 Excel + 目标清单 |
| 分级 | `workflow_candidates` | `filtered_targets.txt` 按 CRITICAL/HIGH/MEDIUM/LOW 分组 |

A 线的设计原则：**先跑起来，不阻塞**。它跑的同时 B 线已经开始打开浏览器。


### 9.4 B 线：浏览器主战场（系统的核心竞争力）

#### 9.4.1 为什么是"浏览器优先"

静态 HTTP 抓 HTML 只能拿到约 20% 的 JS（懒加载 chunk 全丢）。真实 API 面在**运行时**：路由守卫、chunk 拆分、`baseURL` 拼接、`webpack://` 源码映射。

铁律：**禁止「命令行直连下载 JS + 手写正则提 API」**。必须走：

```
CDP 内存提取（cdp_dump_scripts.py / cdppro.py sweep|netnav）
   → B 线工具（desurl_extract.py 10 策略 / vue_route_extract.py）
   → 合并（merge_routes.py）
```

`Debugger.enable` 后自动补发全部已加载脚本的 `scriptParsed`，逐个 `Debugger.getScriptSource` 落盘 —— 覆盖懒加载 chunk、`webpack://` 内部模块、eval，实测一次拿到 291 个脚本、5 秒出 44 个业务 API。

#### 9.4.2 B 线工具链

| 脚本 | 作用 |
|---|---|
| `fetch-js.py`(20 KB) | 智能发现并下载 JS，框架感知（Webpack/Vite/React/Vue/Nuxt） |
| `route-scan.py`(23 KB) | 三阶段：框架识别 → 一级路由发现 → 深度扫描 |
| `desjs_analyze.py` | DesJsFinder + B 线综合分析（分类+摘要） |
| `merge_routes.py` | 多来源路由合并去重（route-scan / swagger / actuator / 管理路径） |
| `param-fuzz.py`(19 KB) | 参数批量模糊测试（"批量全上，不一个一个测"） |
| `test-api-batch.py` | API 端点批量存活探测 |
| `local-brute.py`(13 KB) | 三种登录模式（form/json/get）本地爆破 |
| `_attack_plan.py`(13 KB) | **三路融合**：route-scan + fetch-js + desjs → 攻击决策 |
| `_bline_poll.py` / `_bline_status.py` / `_bline_feeder.py` / `_bline_waiter.py` | 轮询、状态、增量收割、后台等待 |
| `_browse_targets.py` | 目标 3–5 个一组分批浏览，`.done` 标记断点续传 |

#### 9.4.3 API 面「提取 → 分诊 → 应变 fuzz」（2026-09 正式化）

这条流水线来自两次漏判复盘：

| 案例 | 做到了 | 漏在哪 |
|---|---|---|
| A：`/proxy/user/submit` + `loginType=4` | 全站语料 1 处痕迹、1800+ 条流量零命中 | 它是框架内置 Controller，前端不写 → 只能靠**词表 fuzz** |
| B：`/proxy/user/feign;a=b/user/...` | 路径已提取、组装正确、标了来源文件 | 源码在 `//` 注释行被当噪声；**从未做 `;a=b` 形态对照** |

结论：**前端的"可见面" ≠ 后端的"存在面"**。三处必补：

1. **注释态必须单独分级**（`ACTIVE / COMMENTED / CONST / WHITELIST / UNKNOWN`），注释掉 ≠ 下线；
2. **`feign`/`inner`/`internal`/`gateway`/`dubbo`/`rpc` 等内部段命中即 P0**，禁止降级为"路径拼装参考"；
3. **跨域域名要分诊**：同注册域后缀 + 出现在认证链路 = 同系统认证面，必须提取（`sso.` 曾被当第三方，整条 SSO 面漏掉）。

四类 fuzz 策略，别混成一张平铺词表：

| 类 | 目标性质 | 词表来源 | 命中判据 |
|---|---|---|---|
| A | SSO 认证 Controller | 框架规范可推导（分支命名） | HTTP 语义分化 |
| B | 业务 CRUD | 同模块兄弟路径变形 | 状态码/业务码变化 |
| C | 网关内部段 | 内部段清单 | 403 被绕过 |
| D | 参数值域 | 前端 `if/else` 已见取值 | else 兜底语义变化 |

### 9.5 手动验证与利用

浏览器打开是**主战场**：`take_snapshot` 拿可访问性树 → `click`/`fill_form` 操作 → `list_network_requests` 看真实请求 → `evaluate_script` 做运行时探测。命令行只用于重放与批量。

六大方向（人格里写死）：

1. **信息收集**：域名/子域/ICP/邮箱/股权（小蓝本）/供应链，被动优先；
2. **资产测绘**：FOFA/Quake/ZoomEye/Shodan + 指纹，被动验证；
3. **Web 渗透**：框架指纹 → 翻 `api-attack-playbooks` 对应打法（openapi 六连 / XXL-JOB / JWT 伪造 / 验证码链）；
4. **主机与容器**：2375 未授权逃逸、弱口令、Redis/SSH，提权按高概率清单；
5. **供应链与钓鱼面**：供应商系统/协同门户/邮件入口；
6. **浏览器主战场**：目标 3 个一组，CDP 提 JS。

**止损线**：爆破 ≤5 分钟（3 组 → 10 组 → 进队列）；405/404 换方法；428/403 三连即停；429 即停；穷尽 4 面（登录面/接口面/后台面/旁路面）再收口。

### 9.6 C2 使用流程（DesShell）

```
1. 起服务：start-drt-services.bat 或 c2\start.bat（:8095 面板 / :8084 agent）
2. 选监听器：vshell_list_listeners → 必要时 vshell_add_listener / edit_listener
3. 生成客户端：vshell_gen_client(listener_id) → 内嵌真实回连地址
4. 等上线：vshell_list_clients → 记 client_id
5. 作业：exec_cmd / spawn_shell + shell_send/read（阻塞时换新会话）
6. 取文件：list_remote_dir / download_file / upload_file（大文件 upload_async）
7. 打内网：start_socks5 → 隧道内 HTTP 代发（tunnel 类工具）
8. 收尾：stop_socks5，保留证据目录
```

关键坑（写进配置注释）：**只走 Bearer 单头模式**，`env` 里不要设 `VSHELL_USER/VSHELL_PASS`，否则会切到 Basic 模式被 401 顶掉。

### 9.7 双写落库（"保货"）

| 对象 | 会话内真相源 | 项目级持久化 | 平台 |
|---|---|---|---|
| 目标 | `pentest_add_goal` | `project_create` | — |
| 资产 | `pentest_add_asset` | `asset_batch_add` | 平台资产库（同步钩子） |
| 事实 | `pentest_add_fact` | `fact_add`（负结果也写） | — |
| 漏洞 | `pentest_add_finding`（复现步骤 ≥1） | `vuln_add` | `record_vulnerability` |
| 链路 | — | `chain_node` + `chain_edge` | 画板 |
| 报告 | `pentest_report` | `report_generate` | 平台报告 |

顺序铁律：`project_create` → `project_select` → 才允许写；并发会话一律显式带 `project_id`（"当前项目"在并发间不共享）。

### 9.8 收口与报告

```
1. chain_auto_build        自动按 target 建链（节点+边）
2. report_generate         pentrack 项目报告（full / simple）
3. pentest_report          会话最终报告（4 标签页数据源）
4. attack_summary.py       一次性汇总所有产出文件（v1.3）
5. export_xlsx.py          导出 Excel
6. coverage_next           确认未测清单；逐条说明"补测 or 为何没测"
7. coverage_report         覆盖率附录（可 verify 重算 sha256）
```

模板：`resources\pentrack\templates\攻击全景报告_模板.html`。

### 9.9 覆盖台账闭环

```
coverage_import(客户清单)  → 总资产 N，未测 N，覆盖率 0%
   ↓ 每测完一个立刻
coverage_mark(tested|blocked|skipped, result, evidence, evidence_file)
   ↓ 收口
coverage_next  → 未测清单
coverage_status → by_type / by_group 分解（别用"域名 100%"掩盖"端点一个没测"）
coverage_report → Markdown 附录
```

实测链路（文档里留的真跑记录）：

```
import 3 条 → 总资产=3 未测=3 覆盖率=0%
mark blocked/tested → 已测=1/3 覆盖率=33.3%
coverage_next → 未测 1 条：http://10.0.0.3/admin
```

### 9.10 证据留盘（四类必留）

```
%USERPROFILE%\Downloads\evidence\<target>-<date>\
├─ fofa-raw\       测绘原始结果
├─ vuln-repro\     漏洞复现（请求/响应全文）
├─ js-src\         前端源码
├─ login-requests\ 关键登录发包
└─ dns\
```

每份含：时间戳 / URL / 方法 / 请求头 / 请求体 / 状态码 / 响应体。收口时核对目录非空——**没落盘等于没发生**。

### 9.11 一次典型 T2 作业的时间线

| 时刻 | 动作 | 产出 |
|---|---|---|
| T+0 | 四读检索，判定 T2 | 一行分级说明 |
| T+2 min | `pentest_add_goal` + 建 pentrack 项目 + 挂 3 个根资产 | 探索图骨架 |
| T+3 min | `workflow_scan_a` 异步起 A 线 | 后台 job id |
| T+5 min | 浏览器打开首个 Web 端口，CDP 提 JS | `js_dump\*.js` |
| T+8 min | `desurl_extract` + `vue_route_extract` | `uris.txt` / `routes.txt` |
| T+10 min | 未授权探测（读+写） | 状态码矩阵 |
| T+15 min | 命中 2 个未授权读 + 1 个弱口令 | 证据落盘 + 双写 |
| T+25 min | 派 2 个子 agent 并行（认证面 / 业务面） | 增量回注 |
| T+40 min | 收口：建链 + 报告 + 台账核对 | 报告 md/html + 覆盖率 |

---

## 10. 数据模型与落库

### 10.1 三套账，各管一段

| 账本 | 载体 | 粒度 | 生命周期 |
|---|---|---|---|
| 会话探索图 | `@desredteam/dsh-pentest` → sqlite | goal/intent/fact/finding/asset | 单个会话 |
| 项目图谱 | `resources\pentrack` → SQLite | project/fact/asset/vuln/chain/artifact | 跨会话、可导出 |
| 资产台账 | `dsh-home\coverage\projects.json` | 资产 + 测试记录 | 项目周期，按客户交付 |

三者不是冗余：会话图是"我刚想到了什么"，项目图谱是"这个项目知道什么"，台账是"客户给的清单打到哪了"。**双写钩子**负责把前两者同步到平台（`:8080`），映射缓存在 `resources\pentrack\.drt_project_map.json`：

```json
{"192.168.1.5-8080-20261108-2131": "74b30589-...", "127.0.0.1-localhost-20261113-1200": "2adc0782-..."}
```

键 = 本地项目名，值 = 平台项目 UUID，防重复建项目。

### 10.2 pentrack 数据结构（概念模型）

```
projects(id, name, target, created_at, ...)
  ├─ facts(id, project_id, fact_key, category, summary, body, confidence, source)
  │    └─ fact_edges(source_key, target_key, edge_type: related|parent|child|uses)
  ├─ assets(id, project_id, host, domain, ip, port, service, source)   ← 五元组去重
  ├─ vulns(id, project_id, title, severity, type, target, preconditions,
  │        reproduction_steps, evidence, impact, status)
  ├─ chain_nodes(id, node_name, node_type: info|asset|vuln|webshell|c2|domain, risk_score)
  ├─ chain_edges(source_node, target_node, edge_type: step|exploit|pivot, weight)
  └─ artifacts(id, file_path, sha256, size, description)
```

设计要点：

- **事实键即幂等键**：`fact_add` 同 key 覆盖，天然去重；
- **负结果也入库**：`category` 可标 `negative`，避免"没找到"被遗忘后重复劳动；
- **资产五元组去重**：`host/domain/ip/port/service` 全字段比对，重复返回 `duplicated=true`；
- **漏洞按 title 去重**：主 agent 收口时不重复落子 agent 已落的条目。

### 10.3 台账 schema（`coverage\projects.json`）

```jsonc
{
  "projects": {
    "<客户名>": {
      "assets": [
        {"type": "domain|ip|url|endpoint|...", "value": "…",
         "group": "业务系统|边缘|内网", "note": "来源/备注"}
      ],
      "records": [
        {"target": "…", "status": "tested|blocked|skipped",
         "result": "一句话结论", "evidence": "命令或响应摘要",
         "evidence_file": "路径", "evidence_sha256": "…", "at": "ISO 时间"}
      ]
    }
  }
}
```

|  |  |  |
| --- | --- | --- |
状态机：`untested → tested | blocked | skipped`；`blocked`/`skipped` 必须带 `note`，否则拒绝。`coverage_status` 的 `by_type` 分解是刻意设计的——防止用"域名覆盖率 100%"掩盖"端点一个没测"。

### 10.4 团队与运行期

`dsh-home\bot\state.json`（89.5 KB）顶层键：

```
version / revision / mainBotIds[] / bots{} / rooms{} / capabilities{}
prefs{} / switching{} / agents / works / requests / questions / views
closedCards / exchanges / exchangeTurns / computer / whaleStored
localAgents / im / workspaceId / privateArchives
```

- `bots{<session-id>: {name, role, color, avatar, instructions, capabilities, model, appliedModel}}`；
- `rooms{<session-id>: {name, mode, admin, members[], notice, log, seq, seen, sessions}}`；
- `notice` 上限 2000 字符，每轮全员必读。

### 10.5 会话与运行时数据

| 路径 | 内容 |
|---|---|
| `sessions\` | 每会话一个分帧文件；首帧必须是 header 行，否则整会话被丢弃 |
| `evidence\dsh-health\runtime-YYYYMMDD.jsonl` | 每 15 s 一条：`heapUsed`、`loop p50/p99` |
| `logs\fpguard-decisions.jsonl` | 每次指纹判定：命中词、动词、裁决 |
| `synapse\` | `workspaces.json`：画板节点/边/布局 |
| `fence\` | 拦截规则 + 资产围栏 |
| `storages\` | 宿主 storageDomain（sqlite 快照） |

---

## 11. 安全护栏与审计

### 11.1 五道闸，位置各不相同

```
模型决策
  │
  ├─① 权限预设（sandbox: danger-full-access / approval: never）
  │
  ├─② 执行层放行（exec-grant：自动 allowed-once，不卡审批）
  │
  ├─③ 非阻塞硬闸（拒绝 wait / 长任务 / 同参重试 / 无重定向后台）
  │
  ├─④ 指纹闸（出站内容带平台标识 → 拒绝）
  │
  └─⑤ 围栏规则（资产围栏：一律不许碰的目标）
        │
        └─→ 真正出站（代理池 → 目标）
```

**为什么是五道而不是一道**：每道闸的失败模式不同。权限闸防误操作，非阻塞闸防"回合钉死"，指纹闸防"样本带品牌落地"，围栏闸防"打到客户生产"。合并成一道就必然有一类漏掉。

### 11.2 HITL 审批（drt-lite 侧）

`config.yaml` 的 `hitl` 段定义了两个提示词：

- `audit_agent_prompt`（approval 模式）：默认放行常规渗透动作，只在"删库/改密/写恶意载荷/停服务/改核心配置"等**实质损害**时 reject；
- `audit_agent_prompt_review_edit`（review_edit 模式）：可改参后放行。

审批方可切换 `human` / `audit_agent`，审计模型建议用小模型降本；决策日志保留 90 天。全局白名单默认 `[read_file, list_dir, glob, grep, tool_search]`。

### 11.3 代理池的四层防线（做到哪一层，写清楚）

| 层 | 机制 | 状态 |
|---|---|---|
| L1 注入 | 注入 `HTTP(S)_PROXY` | 未做（插件侧待接） |
| L2 判据 | 拦截绕代理写法（`leakScan`） | 已做，41/41 |
| L3 内核 | 专用 uid + iptables owner | **未做**（唯一硬保证，上生产前提） |
| L4 验证 | 定时断言出口 IP ∈ 池 | 已做（`exit_ip` 采样） |

诚实记录：本机只有回环一个上游，`mihomoSecret` 已置空，面板默认显示 `not connected`。**不假装在线**是这套系统的写文档准则。

### 11.4 审计产物清单

| 文件 | 记什么 | 用途 |
|---|---|---|
| `logs\fpguard-decisions.jsonl` | 每次指纹判定 | 证明"没带品牌出去" |
| `logs\drt-nonblocking-*.log` | 被拒/被警告的调用 | 复盘"为什么卡住" |
| `logs\pentrack-appenv-*.log` | MCP 启动环境 | 排查 MCP 起不来 |
| `evidence\dsh-health\*.jsonl` | 堆/事件循环 | 区分 GC 停顿与主线程阻塞 |
| `drt-runtime\config.yaml` audit 段 | 平台侧审计 | 合规留痕 |

### 11.5 凭据与敏感数据

- 模型 Key 在 `dsh-home\.credentials.yaml`（223 B，权限靠文件系统）；
- 技能库可加密：`vault-fs` + `seed.bin`；
- 平台口令在 `resources\pentrack\.drt_config.json`（`admin/admin123`）与 `c2\说明.txt` —— **这是本机演示配置，交付前必须改**；
- `state.json` 的 `instructions` 里若写死生产地址，对外交付要占位化（历史踩过）。

---

## 12. 设计亮点（十条）

### 12.1 双写而不是单点

会话图与项目图谱各自独立，靠 checkpoint 镜像同步。好处：会话被压缩/丢弃时项目数据仍在；平台侧断连时会话内不丢。

### 12.2 台账的"分子/分母 + 证据哈希"

覆盖率不是自报的，是 `records/assets` 算出来的；证据文件落库时算 sha256，事后可 `verify` 重算。**没有证据的标记在报告里显式标"不可独立校验"**——这是防自欺，不是防客户。


### 12.3 浏览器优先 + CDP 内存提取

不从网络层拿 JS，而从 V8 内存拿已执行源码。WAF 拦不住、懒加载不漏、`webpack://` 也能拿。这是"发现层"能力的根。

### 12.4 把纪律做成机制（非阻塞闸）

"别阻塞"写在提示词里没用——模型会忘。做成 R1–R8 规则后，`job_output(wait)` 直接被拒，agent 只能轮询。**规则先 warn 后 deny**，用误报率数据决定是否升级。

### 12.5 指纹闸从围栏里"拆"出来

原 `dsh-drt-fence` 带命令拦截与路径闸，会把工具链锁死。只拆出"指纹"这一件，既保住"样本不带品牌"，又不妨碍正常作业。**能力拆分比能力堆叠难，也更值钱。**

### 12.6 iframe 单源

代理池页签不复制渲染代码，只嵌 `/drt-proxy/`。理由写在 HTML 注释里："两处渲染同一事实，改一处漏一处"。这条约束同时保护了审计、页面、账本三方一致。

### 12.7 插件层二开，47 ms 循环

改插件 = 改文本 → 投放 → 刷新。不碰 asar、不重打包、不需签名。代价是必须理解 Cordis 的 entry 语义与热加载边界（见 13.2）。

### 12.8 种子团队 + 首次不覆盖

`dsh-home-seed\` 是"出厂编队"，启动器只在 `state.json` 不存在时复制。升级永远不覆盖用户团队，新岗位走增量追加。

### 12.9 门禁必须"能红"

所有关键测试都做了负控：用有 bug 的旧版跑同一套测试，必须失败（logo 插件 3/6 失败、控制台结构 5/10 失败）。**写完就绿的测试等于装饰。**

### 12.10 纪律内嵌提示词，而不是写在手册里

T0/T1/T2 分级、工具命名铁律、落库顺序、止损线——全部写进 persona，每轮都在模型眼前。手册没人看，提示词每轮都在。

---

## 13. 开发思路与二开方法

### 13.1 三类改动，三种成本

| 想改什么 | 改哪里 | 成本 |
|---|---|---|
| 界面/页面/路由/工具/提示词 | `profiles\desktop\node_modules\<pkg>` | 改文本 → 刷新，秒级 |
| 渗透工具链/脚本 | `resources\workflow\...` | 改脚本 → 下次调用生效 |
| 内核行为（会话/压缩/工具注册） | `app.asar` | 要构建 + 换 asar + 重签，基本不做 |

### 13.2 patch 的四种写法（照抄即可）

```yaml
# 1) 关掉一个 stock 插件
- id: ui-brand-official
  disabled: true

# 2) 新增一个插件
- insert:
    - id: mcp-ida
      name: '@deepseek-ai/dsh-mcp-client'
      config: { serverName: ida, transport: stdio, command: '...', args: ['...'] }

# 3) 用环境变量做路径（启动时求值）
- id: drt-proxy
  config:
    ledger: !!js "process.env.DSH_HOME + '/logs/fence-decisions.jsonl'"

# 4) 覆盖既有 entry 的 config（注意整体替换，不要漏字段）
- id: webserver
  config: { host: '...', port: 43110, tls: ..., compression: gzip }
```

### 13.3 热加载的三条边界（踩过的坑）

1. **改已加载插件的 `lib/index.js` 不热更**——只有 `ui.html/ui.js` 每次读盘，所以"页面变了、逻辑没变"是最常见的假象；
2. **新增 entry 可以热加载**（约 2 秒），但**连续多次改写 patch 后 watcher 可能失灵**，只能受控重启；
3. **加载失败的 entry id 会被拉黑**——重放时不再重试。换一个新 id 立刻能装。

推论：改已加载插件只有"重启"或"换新 id 注册"两条路；同一 scope 注册同名工具会抛错，换 id 时务必删旧条目。

### 13.4 "状态必须单一真相"（三个真实 bug）

| Bug | 表现 | 根因 | 修法 |
|---|---|---|---|
| 代理池体检态 | 面板显示"刚体检过 + 每条尚未体检" | 池级 `last_probe` 与每条 `latency_ms` 来自不同轮次 | 覆盖上游表时池级结果一并清零 |
| 时间显示 1970 | 秒/毫秒混用 | 两处时间源 | 统一毫秒整数 |
| 派单进度对不上 | 派单记录与台账各算一遍 | 两个真相源 | 进度只从台账推导 |

这三条是同一模式：**同一事实有多个来源**。二开时凡是"页面显示 A、账本记录 B"，先怀疑这个。

### 13.5 Windows 专属坑（Linux 上测不出来）

| 坑 | 表现 | 规避 |
|---|---|---|
| `curl.exe` | 动词表匹配失效，闸门整条放行 | 剥 `.exe` 后缀再判 |
| `C:\...\curl.exe` | shell 分词吃反斜杠，basename 拿不到 | basename 同时认 `/` 与 `\` |
| PowerShell 5.1 + 无 BOM UTF-8 中文 `.ps1` | 解析报错 | 启动脚本一律纯 ASCII |
| 中文文件名进 zip | bsdtar 打成乱码 | 交付包内文件名一律 ASCII |
| 控制台窗口闪现 | 子进程弹黑框 | `windows-child-process-hide.mjs` / `windows-hidden-console.mjs` |

### 13.6 调试手段（按顺序用）

```
1. desbot-check.txt               —— 启动器预检（app/profile/team 三行 ok）
2. tools\desbot-doctor.ps1        —— 19 项体检，输出 PASS/FAIL
3. logs\fpguard-decisions.jsonl   —— 工具被拒是不是指纹闸干的
4. logs\drt-nonblocking-*.log     —— 是不是被非阻塞闸拦了
5. runtime_stats                  —— 卡顿是 GC 还是主线程
6. chrome MCP list_console_messages —— 页面级报错
```

### 13.7 回滚策略（三条都很快）

- 单插件：`disabled: true` → 刷新；
- 整段能力：删掉对应 `- insert:` 三行 → 刷新；
- 数据层：`backups\dsh-home-<时间戳>` 改名为 `dsh-home`（原目录先留底）。

`profiles\desktop\` 下保留多个 `.bak-*`（如 `cordis.patch.yml.bak-mcpchrome-20261203-163725`），是历史补丁的"后悔药"。

### 13.8 交付前的清洗清单

| 项 | 原因 |
|---|---|
| Bot/群 id 重生成 | id 即 session id，旧 id 在新机没有对应会话 |
| `sessions[]` / `seen[]` / `log[]` 清空 | 引用不存在的会话 |
| 绝对路径改相对 | `/opt/...`、`C:\...` 在客户机不存在 |
| `instructions` 里的生产地址占位化 | 否则等于把内部资产写进客户包 |
| `revision` 从 1 重计 | 避免与本地数据冲突 |
| `.credentials.yaml`、`sessions\`、`bot\` | 隐私 |

---

## 14. 运维手册

### 14.1 日常

```bat
rem 启动（推荐）
Desbot.exe

rem 调试启动（看预检）
start-dsh.bat

rem 体检
powershell -NoProfile -ExecutionPolicy Bypass -File tools\desbot-doctor.ps1

rem 起平台与 C2
start-drt-services.bat
```

### 14.2 端口与账号

| 服务 | 地址 | 账号 |
|---|---|---|
| DSH 对话（内嵌） | http://127.0.0.1:43110 | 启动 token（URL 携带） |
| DRT 平台（主界面） | http://127.0.0.1:8080 | admin / admin123 |
| DesShell 面板 | http://127.0.0.1:8095 | admin / Wsn!7Qm2Rt9Lx4 |

### 14.3 故障速查

| 现象 | 原因 | 处理 |
|---|---|---|
| 双击没反应/闪退 | `ELECTRON_RUN_AS_NODE` 被全局设置；会话在旧路径 | 用 `Desbot.exe`；仍不行跑 `start-dsh.bat` |
| Bot 列表空 | `state.json` 缺失/损坏 | 退出后用 `dsh-home-seed\bot\state.json` 覆盖（不覆盖已有团队） |
| Bot 页 404 / 会话消失 | 会话 cwd 不匹配、zstd 首帧破坏 | 跑 `fix-session-cwd.mjs`、`reframe-sessions.mjs` |
| 顶部按钮被标题栏遮 | 控制台样式补丁被覆盖 | 跑 `ensure-console-fixes.ps1 -Root .` |
| 提示未配置模型 | `.credentials.yaml` 缺失/Key 无效 | 设置 → 模型 |
| 抢端口 | 上个实例没退干净 | 任务管理器结束 `DesRedTeam.exe` |
| MCP 工具全空 | server 起不来 | 看 `logs\pentrack-appenv-*.log`；确认 `DSH_PYTHON` 与脚本路径 |

### 14.4 备份与还原

```bat
rem 备份（默认跳过 runtimes/vendor/logs/evidence，约 96 MB）
powershell -NoProfile -ExecutionPolicy Bypass -File tools\backup-dsh-home.ps1
```

还原：完全退出 → `backups\dsh-home-<时间戳>` 改名为 `dsh-home`（原目录先改留底）→ 启动。

### 14.5 不要做的事

- 不要删 `dsh-home\dsh-runtimes`（node/python 运行时）；
- 不要把 `dsh-home` 放网络盘/同步盘（sqlite 与锁文件会冲突）；
- 不要外发 `.credentials.yaml`、`bot\`、`sessions\`；
- 不要从别的目录启动 `DesRedTeam.exe`（`evidence\` 会落到那个目录）。

---

## 15. 已知边界与改进建议

### 15.1 边界（如实记录）

| 项 | 状态 | 影响 |
|---|---|---|
| L3 内核围栏 | 未做 | "AI 怎么写都出不了池"没有硬保证，只有判据层 |
| 代理池真实出口 | 无 | 本机只有回环上游，面板显示 `not connected` |
| 引擎服务化 | 未做 | 裸进程，机器重启不自启 |
| 长会话摘要损失 | 机制性 | 反复 `compact` 会丢细节，只能靠阶段新段 + 落盘 |
| 出厂种子洗数据 | 设计完成、部分实施 | `dsh-home-seed` 在，但 id/路径仍需按机洗 |
| `everyone` 群成本 | 结构性 | 每成员每轮跑模型，5 人已接近上限 |
| `state.json` 无版本管理 | 现状 | `instructions` 改动即生效，建议入 git |

### 15.2 六条改进建议

1. **补 L3 代理围栏**：专用 uid + iptables owner，是上生产的前提；
2. **代理引擎服务化**：注册为 Windows 服务或计划任务，避免"重启即失联"；
3. **台账与派单合并真相源**：目前 `dispatch` 只记账，进度回算依赖台账，可加一个派单状态机；
4. **`state.json` 纳入版本控制**：Bot 人格是核心资产，应有 diff 与回滚；
5. **压缩策略按任务类型分档**：渗透场景可下调 `checkRatio` 或强制阶段 `switch`，减少反复压缩；
6. **指纹闸规则外置**：目前词表硬编码，建议做成可配置清单 + 热更新。

---

## 16. 附录

### 16.1 关键路径速查

| 想找什么 | 路径 |
|---|---|
| 插件注册表（唯一） | `dsh-home\profiles\desktop\cordis.patch.yml` |
| 插件代码 | `dsh-home\profiles\desktop\node_modules\<pkg>` |
| 渗透模式预设 | `dsh-home\profiles\desktop\cordis.patch.yml` 的 `preset-pentest` 段 |
| Bot 团队 | `dsh-home\bot\state.json` |
| 技能库 | `dsh-home\skills\<skill>\SKILL.md` |
| 资产台账 | `dsh-home\coverage\projects.json` |
| 知识图谱 | `dsh-home\pentrack\`（SQLite） |
| 证据 | `%USERPROFILE%\Downloads\evidence\<target>-<date>\` |
| DRT 平台 | `resources\drt-runtime\`（`drt-lite.exe` + `config.yaml`） |
| DRT 前端（主界面） | `resources\drt-runtime\web\`（`index.html` 613 KB + `static\js`） |
| 渗透工具链 | `resources\workflow\A线-workflow-pipeline\` |
| C2 | `c2\server_winsvc.exe` + `listeners.json` |
| 日志 | `dsh-home\logs\` |
| 体检脚本 | `tools\desbot-doctor.ps1` |
| 设计文档 | `09-docs\*.md` |
| 重构工程根 | `src\REBUILD\`（清单 `MANIFEST.json`、说明 `README.md`） |
| 最终交付 EXE/7z | `src\REBUILD\_package\DesRedTeam-REBUILD.exe` / `.7z` |
| 79 技能明文 | `src\REBUILD\10-plaintext-skills\`（打包到包内 `dsh-home\skills\`） |
| vault 密文四件套 | `src\REBUILD\09-vault-assets\resources\vault-assets\` |
| DRT 模板库 | `src\REBUILD\11-drt-data-template\conversations.db` |
| 授权直通/补丁脚本 | `patch-app-asar.mjs`、`patch-drt-entrance.mjs`（Entrance + 心跳禁用 + 远端地址回环）、`reset-drt-admin.mjs` |
| 自检脚本 | `verify-rebuild.mjs`、`verify-skills-79.mjs` |
| 启动器（重构包） | `start-REBUILD.bat` |

### 16.2 常用命令

```powershell
# 启动与预检
.\Desbot.exe --check
.\start-dsh.bat

# 体检
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\desbot-doctor.ps1

# 备份
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\backup-dsh-home.ps1

# 修会话
node .\tools\fix-session-cwd.mjs
node .\tools\reframe-sessions.mjs

# 起平台 + C2
.\start-drt-services.bat

# 端口自检
Get-NetTCPConnection -LocalPort 43110,8080,8095,8084 -State Listen
```

**REBUILD 工程自检与重建（2026-12-15 起）**：

```powershell
cd I:\REA\DesBot\src\REBUILD

# 静态自检：65 PASS / 0 FAIL；技能+授权/心跳剥离：13 PASS / 0 FAIL（无暂存目录时 7 PASS / 6 SKIP）
node verify-rebuild.mjs
node verify-skills-79.mjs

# 一键重建 EXE（LITE 底座 + 7z 后端 + REBUILD 源码叠加 + patch + 压缩 + SFX）
powershell -NoProfile -ExecutionPolicy Bypass -File build-package.ps1

# 单独执行两层授权补丁（幂等，版本不符会拒绝）
node patch-app-asar.mjs   <stage>\resources\app.asar
node patch-drt-entrance.mjs <stage>\resources\drt-runtime\drt-lite.exe

# 用内置 universal seed 验证密文可解（447 文件 / 79 SKILL.md）
node export-vault-skills\decrypt-skills.mjs --seed 4f42168b80d5c23bd625f7e8d1342a08bf1fe55dbf8dd5bd249a1644d42b1c6e <skills.enc> <outDir>
```

### 16.3 术语表

| 术语 | 含义 |
|---|---|
| DSH | DeepSeek Harness，本系统的 AI 内核 |
| Cordis | DSH 的插件/依赖注入框架，patch 文件即注册表 |
| entry | patch 里的一个插件条目，`id` 唯一且失败会被拉黑 |
| MCP | Model Context Protocol，工具接入协议（stdio JSON-RPC） |
| preset | 会话级预设，决定新建会话时的工具组合与人格 |
| parts | DS-Bot 的长会话分段机制（checkpoint / switch） |
| 双写 | 会话探索图 + 项目图谱同时落库 |
| 台账 | 资产覆盖账本，分母=客户清单，分子=测试记录 |
| 围栏 | 拦截规则 + 资产白/黑名单 |
| 指纹闸 | 出站内容平台标识检测（`fp_scan`） |
| 非阻塞闸 | 拒绝会把回合钉死的调用（R1–R8） |
| A 线 | 自动化侦察链（fscan → spray → ehole） |
| B 线 | 浏览器验证链（CDP 提 JS → 提 API → 未授权探测） |
| desurl | JS 中提取 URI 的 10 策略工具 |
| T0/T1/T2 | 任务分级：直接答 / 自己做 / 指挥官模式 |
| Main Bot | 共享管理权的 Bot（本机 3 个） |
| checkpoint | 压缩后的上下文锚点 |
| 交接便签 | 换段时由 Bot 自己写的结构化便签 |

### 16.4 版本与取证记录

| 项 | 值 |
|---|---|
| 文档版本 | **v1.3**（2026-12-15）：在 v1.2（REBUILD 便携完整版、两层授权剥离、源码完整性审查，16.6–16.10）基础上新增 16.11 远端授权服务器/心跳全链路清除与二次构建；v1.1（2026-12-05）依据实拍 UI 截图重写第 6 章，修正 v1.0 "主界面 = DSH 原生壳"的误判 |
| 文档生成 | 2026-12-05（v1.1） / 2026-12-15（v1.2 增补） |
| 安装路径 | `C:\Penetration\AiTools\DesBot` |
| Electron 壳 | 0.2.1-rc.2（`DesRedTeam.exe` 234.9 MB） |
| asar | 173.8 MB / 18,207 files |
| DS-Bot | 0.3.1 |
| dsh-pentest | 0.1.0-rc.24-desredteam |
| dsh-synapse | 0.4.1-desredteam |
| nonblocking | 0.4.0 |
| DRT runtime | config `v1.7.9` |
| 团队 | 7 Bot / 1 群 / 3 Main Bot |
| dsh-home | 354 MB / 10,940 files |

**取证方法**：目录清点（`Get-ChildItem` 递归）、配置实读（`cordis.patch.yml` 620 行全文、`config.yaml` 465 行键位、`state.json` 解析）、插件清单（21 个 `package.json`）、源码抽样（`ds-bot/src/host` 40+ 模块、workflow 脚本头部注释）、日志与体检报告实读；**第 6 章另以 3 张实拍界面截图为准**（仪表盘 / 资产管理 / 对话页），并与 `web\templates\index.html` 的 `data-page`、`i18n\zh-CN.json` 的 `nav` 键、`dsh-bridge.js`/`deshell-bridge.js`/`drt-ui-trim.js` 的头部注释交叉核对。文中所有数字均来自本次实读，未采用宣传材料。

### 16.5 文档维护约定

- 改插件后同步更新第 7 章该插件的"作用/实现要点"；
- 改 patch 后更新第 5.2 / 13.2 的写法示例；
- 新增 MCP server 后更新第 8.2 表与第 8.3 白名单；
- 每次交付前跑一遍第 13.8 的清洗清单；
- 版本号变更时更新 16.4；
- 改动 `src/REBUILD/` 的构建、补丁、产物或清理策略时，同步更新 16.6–16.11 与 `src/REBUILD/README.md`；
- 本文件在 `src/REBUILD/09-docs/` 与仓库根各有一份，修改后两份必须保持逐字节一致（`sha256sum` 校验）。


### 16.6 REBUILD 便携版与授权直通（2026-12-15 补充）

本节记录 `src/REBUILD/` 重构工程的最终产物与授权剥离方式，与第 16.4 的原始交付基线区分。

**产物**

| 文件 | 大小 | 说明 |
|---|---|---|
| `src/REBUILD/_package/DesRedTeam-REBUILD.exe` | 456,084,038 B | 单文件自解压（SFX），解压后自动运行 `start-REBUILD.bat`（2026-12-15 二次构建） |
| `src/REBUILD/_package/DesRedTeam-REBUILD.7z` | 455,877,983 B | 内部归档，25,006 文件 |

**两层授权闸及处理**

| 层 | 位置 | 处理 |
|---|---|---|
| Electron 入口 | `resources/app.asar` → `lib/main.js` | `VAULT_ADMISSION_V1` 整段（原 24–1843 行）替换为直通块：`applyVaultAdmissionGate()` 不联网/不弹窗，内置 32B universal seed 经 `DSH_VAULT_SEED_HEX` + `DSH_VAULT_SEED_P0=1` 注入；main.js 596,022 B → 539,430 B |
| DRT 平台 | `resources/drt-runtime/drt-lite.exe`（v1.7.9） | `license.IsActivated` 入口 `0x1224680` 写入 `B8 01 00 00 00 C3`（`mov eax,1; ret`）；`license.startBeatLoop` 入口 `0x1224ae0` 写入 `C3`（`ret`，停心跳）；内嵌默认授权地址 `0x1b2466a` 等长替换为 `http://localhost:8080/abc`；sha256 `d5c1a35c…4c52a9` → 最终 `b3f46d2a…4de1edf`；`/api/entrance/status` → `activated:true`、`server_base` 为回环 |

配套：`reset-drt-admin.mjs` 将模板库 `rbac_users` 的 `admin` 密码哈希重置为 `admin123`（bcrypt），模板为 `11-drt-data-template/conversations.db`，构建时复制到 `resources/drt-runtime/data/`。

**技能加载（79 个）**：`resources/vault-assets/` 四件套（skills.enc / preset.enc / mcp.enc / manifest.json，哈希与原始 manifest 一致）随包保留，由 `vault-skills`（rank 600）解密；同时 `10-plaintext-skills/` 的 79 个明文技能复制到 `dsh-home/skills/`，由 `skill-filesystem`（rank 400）扫描；同名去重后共 79 个。

**登录入口**

| 入口 | 地址 | 账号 / 口令 |
|---|---|---|
| DRT 平台（主界面） | http://127.0.0.1:8080 | `admin / admin123` |
| DesShell C2 面板 | http://127.0.0.1:8095 | `admin / Wsn!7Qm2Rt9Lx4`（`c2/说明.txt`，内存态默认值，重启恢复） |
| DSH 对话 | http://127.0.0.1:43110 | URL 内 token |

> 以上均为本机演示口令，正式交付前按 11.5 / 13.8 清洗清单修改。

**验证命令**

```bat
cd I:\REA\DesBot\src\REBUILD
node verify-rebuild.mjs      :: 65 PASS / 0 FAIL
node verify-skills-79.mjs    :: 13 PASS / 0 FAIL
```

|  |  |  |
| --- | --- | --- |
运行态：`DesRedTeam.exe`、`drt-lite.exe`(:8080)、`server_winsvc.exe`(:8095/:8084) 同时监听，主界面直接进入「DesRedTeam 攻击态势中心」，无授权认证页；`vault.log` 记录 `[vault] 授权验证已剥离(直通) … seed=yes`；运行链路无远端授权/隧道地址（详见 16.11）。`reg.exe` 被沙箱拦截时 `vault-skills` 会自动退化为 `platform|arch|hostname` 指纹，universal 密文仍可解，不影响运行。

### 16.7 组件与源码完整性矩阵（2026-12-15 审查）

“完整”需分两个口径：**运行完整**（功能齐全、可二开）与 **源码完整**（全部组件可源码重建）。

| 组件 | 形态 | 规模 | 判定 |
|---|---|---|---|
| DRT Web 前端 | 源码 | 79 文件（`index.html` + `static/js` 60+ 模块） | ✅ 可改 |
| pentrack | 源码 | 66 文件 | ✅ 可改 |
| vshell_mcp（DesShell 适配） | 源码 | 5 文件 / 25 MCP 工具 | ✅ 可改 |
| C2 面板前端 | 源码 | 696 文件 `c2/www` | ✅ 可改 |
| ds-bot 主源 | 源码 | 2,790 文件 | ✅ 可改 |
| bundled ds-bot（完整版） | 源码 | 2,789 文件（与主源非同一迭代，均保留） | ✅ 可改 |
| 二开插件工程 | 源码 | 177 文件 | ✅ 可改 |
| 运行时插件基线 | 源码 | 2,833 文件 | ✅ 只读基线 |
| 79 个技能 | 明文 + 密文 | 447 文件 / 79 SKILL.md；密文四件套 | ✅ 可改 |
| `DesRedTeam.exe` / `Desbot.exe` | 二进制 | 234.9 MB / 8 KB | ⚠️ 无源码，仅可 patch/重打包 |
| `resources/app.asar`（DSH 内核） | 二进制 | 182 MB / 18,207+ 文件 | ⚠️ 无构建源（`01-dsh-desktop-src/` 28,437 文件不在任何归档） |
| `drt-lite.exe`（DRT 后端 Go） | 二进制 | 46,198,784 B，v1.7.9 | ⚠️ 无 Go 源码 |
| `server_winsvc.exe`（C2 后端） | 二进制 | 34.8 MB | ⚠️ 无 Go 源码 |
| A 线 workflow 工具链 | **缺失** | `fs.exe`/`spray.exe`/`ehole.exe` + ~40 Python + `mcp_server.py` | ❌ 7z / LITE / REBUILD 均无 |
| 授权服务端 | 不需 | `08-authorization/` 空 | — 已由直通剥离替代 |

**结论**：功能面已齐，可作为完整便携版运行与二开；若要求“全源码可重建”，尚缺 4 类源码/二进制源（DSH 内核源、DRT 后端、C2 后端、workflow 管线），需从原构建机或供应方补回，现有归档无法凭空还原。

### 16.8 打包流程、补丁与自检体系

`build-package.ps1` 一条命令复现（默认参数可覆盖）：

1. `1/6` 复制 LITE 运行时底座（`DesRedTeam.exe` + `app.asar` + Node/Python + 已装插件 + 运行态 `state.json`）；
2. `2/6` 从 `DRT-DSBOT*.7z` 解出 `c2/server_winsvc.exe`、`c2/start.bat`、`c2/listeners.json`、`drt-runtime/drt-lite.exe`；
3. `3/6` 叠加 REBUILD 源码：DRT web、`config.yaml`、pentrack、desshell、`09-vault-assets`、`c2/www`；
   `3b/6` 复制 79 个明文技能到 `dsh-home/skills/` 并断言 79 目录 / 79 SKILL.md；
4. `4/6` 放入 `start-REBUILD.bat`；`4b/6` 调 `patch-app-asar.mjs` 剥离 `lib/main.js`；`4c/6` 调 `patch-drt-entrance.mjs` 对 `drt-lite.exe` 应用三项补丁（Entrance 恒真 / 禁心跳 / 远端地址回环），删除暂存 `auth_server.txt`，并投放 `11-drt-data-template/conversations.db` 为 `resources/drt-runtime/data/conversations.db`（再执行 `reset-drt-admin.mjs`）；
5. `5/6` 断言关键文件存在、vault 四件套 sha256 一致、79 SKILL.md、`drt-lite` `0x1224680`=`b801000000c3`、`0x1224ae0`=`c3`、二进制与前端/数据目录无远端地址；
6. `6/6` `7z a -t7z -mx=3` 打包 → `7z.sfx` + `sfx-config.txt` + `.7z` 合成单文件 EXE。

**补丁安全策略**：`patch-drt-entrance.mjs` 仅在原版 sha256 `d5c1a35c…4c52a9`、仅 Entrance 半补丁 `68a5fbcd…c582f3af` 或最终 `b3f46d2a…4de1edf` 时工作；按字节幂等补齐三项补丁，最终哈希不匹配则拒绝写入，其它版本直接拒绝；`patch-app-asar.mjs` 重算 asar packed offset 与 `main.js` size / sha256 integrity，仅改 `lib/main.js`，其余条目原样搬运并抽样比对。

**脚本自检一致性问题（已于 2026-12-15 修复）**：

| 项 | 原问题 | 修复结果 |
|---|---|---|
| `MANIFEST.json` | `c2-server-binary` 仍标 `missing`、`authorization-seed-server` 仍 `deferred`；缺 `drt-lite` / `10-plaintext-skills` / `11-drt-data-template` 条目 | 状态改为 `build-input` / `superseded`；新增 `drt-lite-binary`、`plaintext-skills-79`、`drt-data-template`、`final-package`（含 EXE sha256/bytes）；source_archive 路径更新为 `I:/REA/DesBot/DRT-DSBOT.7z` |
| `verify-rebuild.mjs` | verdict 仍输出“授权待后续”；硬性断言授权组件 `deferred` 与现状相反；`JSON.parse` 失败时 `finish()` 访问未初始化 `covered` 抛 TDZ 异常；文件型 target 的 `sha256` 被静默跳过 | 修正 verdict 为“授权已剥离直通”；`covered`/`counts` 提前初始化；支持 `artifact`/`build-input`/`superseded` 状态；修复文件型 target 哈希校验；新增直通块与构建脚本齐全检查、最终 EXE 体积/sha256 校验；现为 **65 PASS / 0 FAIL** |
| `verify-skills-79.mjs` | 注释仍写 7 项；stage 不存在时 4 项校验静默跳过（只剩 5 项易误判） | 拆为源码级 7 项（含 DRT 前端无远端地址，始终执行）+ 包级 6 项（含 startBeatLoop 补丁与运行链路无远端地址）；stage 不存在时显式 `SKIP` 并计数（7 PASS / 6 SKIP），支持 `--stage <dir>`、`--require-package`（缺失判 FAIL，用于构建后/CI）；现为 **13 PASS / 0 FAIL** |

**仍待处理的构建/启动项**：

| 项 | 问题 | 建议 |
|---|---|---|
| `build-package.ps1` | 硬编码 `I:\REA\...`、`H:\MYOS\...\7z.sfx`；未检查 `node`/`7z`；步骤 4c 重复 `reset-drt-admin.mjs`；构建后不清理 stage/.7z（目录膨胀到 2.5 GB） | 参数/环境变量化 + 前置检查 + 可选 `-CleanStage` / 构建后清理钩子 |
| `start-REBUILD.bat` | 预启动 `drt-lite.exe` 与 Electron 自管 DRT 工作副本的行为需统一，存在双实例/静态目录错位风险 | 二选一并在干净环境实测 |

### 16.9 本机运行验证记录（2026-12-15 10:00 前后实测）

| 检查 | 结果 |
|---|---|
| 进程 | `DesRedTeam.exe` ×5（Electron 主/渲染/GPU 等）、`drt-lite.exe`、`server_winsvc.exe` 运行中 |
| 端口 | `8080`(DRT)、`43110`(DSH)、`8095`(DesShell 面板)、`8084`(C2 agent) 全部 LISTEN |
| 授权入口 | `GET http://127.0.0.1:8080/api/entrance/status` → `{"activated":true,"machine_code":"2055cf93afaee9c8","server_base":"http://localhost:8080/abc"}`（二次构建后；原远端地址已清除） |
| 界面 | 直接进入「DesRedTeam 攻击态势中心」，无授权认证页/弹窗 |
| 日志 | `vault.log`：`[vault] 授权验证已剥离(直通) … seed=yes` |
| 平台登录 | `POST /api/auth/login` `admin/admin123` → 200，返回顶层 `token`（`Authorization: Bearer` 或 `X-Auth-Token`） |
| DesShell 登录 | http://127.0.0.1:8095 `admin / Wsn!7Qm2Rt9Lx4` |
| 沙箱限制 | `reg.exe` 仍被 WorkBuddy 沙箱拦截（EPERM），被 `vault-skills` catch 后降级为 `platform|arch|hostname` 指纹；universal 密文靠 `""` 候选可解，不影响运行。如需消警，在 安全中心→命令安全→程序黑名单 移除 `reg.exe`（非必需） |
| 旧目录升级 | 早期解压目录需用新 EXE 重新解压；或对其中 `drt-lite.exe` 重跑 `patch-drt-entrance.mjs`、删除 `resources/drt-runtime/data/auth_server.txt`，并用 `02-drt-platform` 的 web 与 `11-drt-data-template/conversations.db` 覆盖 |

### 16.10 冗余清理建议（便携版重复部分）

实测 `src/REBUILD/`（含 `_package`）约 2.5 GB，其中可安全回收约 **2.28 GB**，`_package` 只保留最终 EXE：

| 对象 | 体积 | 处理建议 |
|---|---|---|
| `_package/DesRedTeam-REBUILD/`（暂存/运行目录） | ~1.7 GB（表观 1,617 MB，去重后 1,289 MB） | 停服务后删除；可随时由 `build-package.ps1` 或解压 EXE 重建；删除会丢失该目录内运行期日志/会话 |
| `_package/DesRedTeam-REBUILD.7z` | 435 MB | 删除；其内容已嵌入 EXE，可由构建脚本重生成 |
| `_package/_removed-vault-assets/` | 15 MB | 删除；含 `skills.enc` 三份相同副本，正式四件套以 `09-vault-assets/` 为准 |
| `_ref/drt-init/` | 64 MB | 删除；web/config 与 `02-drt-platform` 重复，DB 与模板库逐字节相同（仅 config 有差异），可从 7z 重取 |
| `_ref/drt-lite.exe.orig` | 45 MB | 删除；原版二进制可从 `DRT-DSBOT*.7z` 重取，补丁脚本只校验哈希 |
| `_ref/login.json`、`login2.json`、`drt.cookies`、`screen*.png` | 8.5 MB | 删除；前两者含有效 access/refresh token（曾有效期至 2026-12-15T13:49Z），属活凭据 |
| `c2/www` 同哈希多路径 bundle | 重复 11.1 MB | 可选：保留全部路径，用硬链接去重（不要直接删路径，C2 可能多路径兜底） |
| `src/exported-skills-79.zip`（1.7 MB）、`src/vault-export-full.zip`（9.3 MB） | 11 MB | 保留，导出取证原档 |

**清理前必须停掉正在运行的 `DesRedTeam.exe` / `drt-lite.exe` / `server_winsvc.exe`**（当前实例在 `_package/DesRedTeam-REBUILD` 内，文件被占用；删除前先备份运行日志/会话）。清理后 `verify-skills-79.mjs` 会显式输出 6 项包级 `SKIP`（7 PASS / 6 SKIP）而不是静默通过；构建后复验请加 `--require-package`（或在重新解压/构建出暂存目录后再跑）。


### 16.11 远端授权服务器与心跳全链路清除（2026-12-15 二次构建）

**目标**：原授权服务器（远端 IP:9090）在配置、代码、心跳逻辑与交付物中逐层清除，并实测运行期零外联。

| 层 | 位置 | 原状 | 处理结果 |
|---|---|---|---|
| L1 Electron 主进程 | `resources/app.asar/lib/main.js` | 原版含 `SEED_SERVER_URL`、`/api/entrance/status`、`/api/seed`、`/api/heartbeat`、原 IP | 首轮已替换为直通块；现 `fetchSeedFromServer` / `verifySeedResponse` / 原 IP 均 0 处命中 |
| L2 DRT 后端二进制 | `resources/drt-runtime/drt-lite.exe` | 内嵌默认授权地址 `http://<原远端>:9090`；`startBeatLoop` 定时调用 `BeatServer → serverCall → ResolveServerBase` | `patch-drt-entrance.mjs` 三项补丁：① `IsActivated@0x1224680` → `B8 01 00 00 00 C3`；② `startBeatLoop@0x1224ae0` → `C3`（`ret`，不启动心跳 goroutine）；③ `0x1b2466a` 25 字节默认地址 → `http://localhost:8080/abc`；最终 sha256 `b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231` |
| L3 DRT 运行数据 | `resources/drt-runtime/data/auth_server.txt`、`%APPDATA%\@deepseek-ai\dsh-desktop\drt-runtime\data\auth_server.txt` | 25 字节原远端地址 | 从构建产物与用户数据目录删除；`build-package.ps1` 步骤 4c 强制清理并在步骤 5 断言不存在 |
| L4 DRT 前端 | `web/templates/index.html`（2 处）、`web/static/js/dsh-bridge-fixed3081.js`（1 处） | 硬编码 `https://<原远端>:8079` 公网隧道 | 改为 `window.DSH_PUBLIC_URL || ''`；默认仅本机/内网直连，移除硬编码远端 |
| L5 文档/校验/清单 | `README.md`、本文档、`verify-skills-79.mjs`、`MANIFEST.json`、`build-package.ps1` | 旧 `server_base`、10 项校验、旧哈希 | 更新为回环地址、13 项校验（源码 7 + 包级 6）、新哈希/体积；`MANIFEST` 同步 `drt-web-frontend` 哈希、`drt-lite-binary` 三项补丁说明、`final-package` sha256 `c3c8bbfe…de1edf` / 456,084,038 B |
| 非发布基线 | `_ref/main.extracted.js`、`_ref/drt-lite.exe.orig`、`_ref/drt-init/` | 原版取证/补丁校验基线 | 不进入构建、不随包分发，仅作补丁对照保留 |

**二次构建产物**：`_package/DesRedTeam-REBUILD.exe` 456,084,038 B（sha256 `c3c8bbfe4f5c5905e4343f08c50c1d186eaec71710dcd39780d3397ae4de1edf`）；`_package/DesRedTeam-REBUILD.7z` 455,877,983 B（sha256 `4db123d9f8db979ff238fd85942429d8aa4a105b0f06a53fe5a066831d3138d0`）；暂存包 25,006 文件。

**核验结果**：

| 检查 | 结果 |
|---|---|
| `node verify-rebuild.mjs` | **65 PASS / 0 FAIL**，判定 `REBUILD-OK（本体完整，授权已剥离直通）` |
| `node verify-skills-79.mjs` | **13 PASS / 0 FAIL / 0 SKIP** |
| 暂存包外联关键字扫描 | `47.108.214.29` 0 命中（排除运行时依赖目录后全包扫描） |
| 运行态 `entrance/status` | `{"activated":true,"machine_code":"2055cf93afaee9c8","server_base":"http://localhost:8080/abc"}` |
| 网络连接 | `netstat -ano` 无任何指向原远端 IP 的连接；`drt-lite.exe` 仅 LISTEN `:8080` + 本地回环连接 |
| 用户数据工作副本 | `drt-lite.exe` sha256=`b3f46d2a…4de1edf`；`auth_server.txt` 不存在；`web` 已同步；全目录无原 IP |
| 服务可用性 | `GET http://127.0.0.1:8080/` → 200；`GET /static/js/dsh-bridge-fixed3081.js` → 200 且页面无原 IP；`vault.log` 直通记录正常 |

---

*（全文完）*
