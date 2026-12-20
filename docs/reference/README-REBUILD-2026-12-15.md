# DesRedTeam 重构工程（REBUILD）

> 更新：2026-12-15（最终态） · 依据：`I:/REA/DesBot/DesRedTeam-技术文档及功能实现细节.md` v1.1  
> 自检：`node verify-rebuild.mjs` → **65 PASS / 0 FAIL（REBUILD-OK）**；`node verify-skills-79.mjs` → **13 PASS / 0 FAIL**  
> 授权/外联：**已全链路剥离（直通）** —— `app.asar/lib/main.js` 的 `VAULT_ADMISSION_V1` 已替换为直通块；`drt-lite.exe` 已禁用 Entrance 授权闸、禁用 `startBeatLoop` 心跳 goroutine、内嵌默认授权服务器地址等长替换为回环；DRT 前端公网隧道地址已清除；运行包与本机用户数据目录均无原远端地址。  
> 交付产物：`_package/DesRedTeam-REBUILD.exe`（456,084,038 B，单文件自解压） / `_package/DesRedTeam-REBUILD.7z`（455,877,983 B）

### 当前交付状态（一图流）

| 项 | 状态 |
|---|---|
| 79 个原加密技能 | ✅ 明文随包（`10-plaintext-skills/` → `dsh-home/skills/`）；同时包内恢复 `resources/vault-assets/` 四件套，由内置 universal seed 解密 → 双来源同名去重后共 79 个 |
| Electron 入口授权 | ✅ `lib/main.js` 已剥离：`fetchSeedFromServer` / `verifySeedResponse` / `readDrtActivation` / 远端授权地址均 0 处命中，`applyVaultAdmissionGate()` 直接注入内置 32B seed |
| DRT 平台授权闸 | ✅ `drt-lite.exe` `IsActivated` 入口 `0x1224680` 改为 `B8 01 00 00 00 C3`（`mov eax,1; ret`），`/api/entrance/status` → `activated:true` |
| DRT 心跳/远端地址 | ✅ `startBeatLoop` 入口 `0x1224ae0` 改为 `C3`（`ret`，不再启动心跳 goroutine）；内嵌默认授权服务器地址 `0x1b2466a` 等长替换为 `http://localhost:8080/abc`；`auth_server.txt` 不随包；`drt-lite.exe` 最终 sha256 `b3f46d2a…4de1edf` |
| DRT 前端公网隧道 | ✅ `web/templates/index.html`、`web/static/js/dsh-bridge-fixed3081.js` 中原远端隧道地址已移除，改为 `window.DSH_PUBLIC_URL || ''`（默认仅本机/内网直连） |
| 本机实际运行 | ✅ DesRedTeam.exe / drt-lite.exe（:8080）/ server_winsvc.exe（:8095/:8084）/ DSH（:43110）全部在跑，主界面进入「DesRedTeam 攻击态势中心」 |

**登录账号（本机演示配置，交付前必须改）**：

| 入口 | 地址 | 账号 / 口令 |
|---|---|---|
| DRT 平台（主界面） | http://127.0.0.1:8080 | `admin / admin123` |
| DesShell C2 面板 | http://127.0.0.1:8095 | `admin / Wsn!7Qm2Rt9Lx4` |
| DSH 对话 | http://127.0.0.1:43110 | URL 内 token |

---

## 一、最重要的结论：源码没有丢

你以为"源码不见了"，但实际盘点发现**源码基本都在盘上**，只是分散在三个地方：

| 位置                                          | 内容                                                                                | 状态          |
| ------------------------------------------- | --------------------------------------------------------------------------------- | ----------- |
| `I:/REA/DRT-DSBOT.7z`（1.5 GB）               | 完整版安装包：DRT web 前端、pentrack、vshell_mcp、C2 www、bundled ds-bot、agent 预设/工具、团队种子、安装脚本 | ✅ 本次已提取到本工程 |
| `src/04-ds-bot-plugin`（2790 文件）             | ds-bot 唯一 master，与 LITE 运行包字节一致                                                   | ✅ 原有，直接复用   |
| `src/07-runtime-baseline-20261119`（2833 文件） | 运行时只读基线快照                                                                         | ✅ 原有，直接复用   |
| `src/08-plugin-work`（177 文件）                | 4 个二开插件源码 + incoming 平台原包 + candidates + poc                                      | ✅ 原有，直接复用   |

所以"重构"的实际工作是**提取 + 重组 + 校验**，不是重写。只有三样东西是真的缺的（见第五节缺口）。

---

## 二、本工程目录结构

```
src/REBUILD/
├── MANIFEST.json              # 机器可读组件清单：来源/状态/哈希/路径映射
├── verify-rebuild.mjs         # 静态自检脚本（不运行 exe），64 项
├── verify-skills-79.mjs       # 79 技能 + 授权/心跳/远端地址剥离状态校验，13 项
├── README.md                  # 本文件
├── build-package.ps1          # 一键重建 EXE（复制底座→补组件→patch→校验→压缩→SFX）
├── start-REBUILD.bat          # 解压后启动器（DSH_HOME 钉包内→C2→DRT→Electron）
├── patch-app-asar.mjs         # 剥离 app.asar/lib/main.js 的 VAULT_ADMISSION_V1 整段
├── patch-drt-entrance.mjs     # patch drt-lite.exe：IsActivated 恒真 + 禁心跳 + 清远端地址（v1.7.9 专用）
├── reset-drt-admin.mjs        # 重置 DRT 平台 admin 密码哈希为 admin123（bcrypt）
├── export-vault-skills/       # 已授权机器导出/解密工具（decrypt-skills.mjs 等）
├── _package/                  # 最终产物：DesRedTeam-REBUILD.exe / .7z
│
├── 02-drt-platform/           # L5 呈现层：DRT 单页应用
│   └── resources/drt-runtime/
│       ├── web/               # 79 文件：index.html(613K,16页内联) + static/js(60+模块)
│       └── config.yaml        # 31K 平台配置（含演示口令，交付前必须改）
│
├── 03-pentrack/               # L1 知识图谱
│   └── resources/pentrack/    # 64 文件：mcp_server.py + pentrack.py + core/{db,services,report,...}
│
├── 04-c2-deshell/             # L1 C2 适配
│   └── resources/desshell/vshell_mcp/server.py   # 44K，25 个 MCP 工具
│
├── c2/                        # C2 面板前端（696 文件 www/ + start.bat + listeners.json）
│
├── 09-docs/                   # 技术文档、团队预设/角色文档（本重建记录见 README §五·四～五·六）
├── 09-vault-assets/           # 密文四件套：skills.enc / preset.enc / mcp.enc / manifest.json
├── 10-plaintext-skills/       # 79 个技能明文（447 文件 / 79 SKILL.md），打包时复制到 dsh-home/skills
├── 11-drt-data-template/      # DRT 初始化模板库 conversations.db（admin 密码已重置为 admin123）
│
├── resources/                 # 与安装包同构的还原目录（可直接覆盖回安装根）
│   ├── bundled-plugins/ds-bot/    # 完整版内置 ds-bot（与 src/04 不同版本，都保留）
│   ├── agent-presets/dsh-secure/  # 会话级 agent 预设
│   ├── agent-tools/               # bg_launch/bg_poll/port_probe
│   └── work-memory-template/
│
├── 06-team-seed/              # L4 团队种子
│   ├── bot/state.json             # 7 Bot / 1 群 / 3 Main Bot
│   └── resources/pentest-seed/pentest-sessions.seed.db
│
├── 08-authorization/          # 授权/seed 服务器预留（现已由"直通剥离"替代，无需服务端）
│
├── _ref/                      # 参考/留档：vault-strip-prefix.js、drt-init、VERSION-DSBOT 等
├── VERSION-DSBOT.txt
└── precheck-install.ps1
```

`src/` 下原有的 `04-ds-bot-plugin`、`07-runtime-baseline-20261119`、`08-plugin-work`、`tools` 保持原位不动，通过 `../` 在本工程中引用。

**路径说明**：从 7z 提取的文件保留了 `resources/...`、`c2/...` 等原始相对路径。这是刻意为之——还原时可把对应目录直接覆盖回完整版安装根（`C:\Penetration\AiTools\DesBot`），路径天然对齐。

---

## 三、五层架构 → 组件映射

| 层        | 文档描述                                                                | 本工程对应                                                                            | 来源         |
| -------- | ------------------------------------------------------------------- | -------------------------------------------------------------------------------- | ---------- |
| L5 交付/呈现 | Electron 壳 + DRT SPA(:8080, 16页) + DSH iframe(:43110)               | `02-drt-platform/`、`c2/www/`、原始 `DesRedTeam.exe`/`app.asar`（LITE 包）              | 提取 + 原有二进制 |
| L4 团队    | ds-bot 0.3.1：roster/groups/parts/memory/goals…                      | `resources/bundled-plugins/ds-bot/`、`../04-ds-bot-plugin/`、`06-team-seed/`       | 提取 + 原有    |
| L3 能力层   | 23 个 Cordis 插件（console/coverage/proxy/fpguard/nonblocking/synapse…） | `../08-plugin-work/` + LITE 运行包 `dsh-home/profiles/desktop/node_modules/`        | 原有 + 运行包   |
| L2 内核    | DeepSeek Harness（app.asar 182MB / 18,207 files）                     | `app.asar` 本体在 LITE 包可用；**可构建源缺失**（见缺口）                                          | 二进制可用/源码缺  |
| L1 执行层   | MCP servers + 原生工具                                                  | `03-pentrack/`、`04-c2-deshell/`、`resources/agent-tools/`；**workflow 管线源码缺**（见缺口） | 提取 + 缺     |

---

## 四、如何确认"以前功能正常"

自检脚本已给出静态判定（42/0）。要进一步做运行级确认，按文档第 14 章的运维手册：

**最省事路径（2026-12-15 起）**：直接运行 `_package/DesRedTeam-REBUILD.exe` 自解压 → 自动启动带授权直通的完整包 → 浏览器开 `http://127.0.0.1:8080`。下面是手工验证路径：

```bat
:: 1. 静态自检（本工程，不运行 exe）
cd I:\REA\DesBot\src\REBUILD
node verify-rebuild.mjs

:: 2. 组装还原：把本工程的 resources\ / c2\ / 02-drt-platform\resources\drt-runtime\
::    等目录覆盖回完整版安装根 C:\Penetration\AiTools\DesBot
::    （保持相对路径对齐；先备份原目录）

:: 3. 启动预检（文档 3.3）
C:\Penetration\AiTools\DesBot\Desbot.exe --check
type desbot-check.txt        :: 应看到 app/profile/team 三行 ok + result : READY

:: 4. 完整体检（文档 14.1）
powershell -NoProfile -ExecutionPolicy Bypass -File tools\desbot-doctor.ps1   :: 19 项 PASS

:: 5. 端口自检（文档 16.2）
Get-NetTCPConnection -LocalPort 43110,8080,8095,8084 -State Listen
```

**二开循环**（文档 13.x，无需重打包 asar）：

- 改插件 → `dsh-home/profiles/desktop/node_modules/<pkg>` → 刷新页面（新增 entry 约 2s 热加载）
- 改 DRT UI → `resources/drt-runtime/web/static/*` → 硬刷；改 `templates/index.html` → 重启 :8080
- 改 pentrack/C2 MCP → 改本工程 `03-pentrack/`、`04-c2-deshell/` 的 `.py` → 下次调用生效

---

## 五、缺口（如实记录，非本次重构范围）

| 组件             | 状态               | 说明                                                                                                                                                                                                                              |
| -------------- | ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 授权/seed 服务器    | **已不需要（直通剥离）** | 协议从 `app.asar/lib/main.js` 还原后确认：应用侧验证已整体替换为直通块（内置 universal seed），DRT 侧 `IsActivated` 已 patch 恒真，无需任何服务端。`08-authorization/` 仅留作协议参考。 |
| app.asar 可构建源  | **missing**      | 文档所述 `01-dsh-desktop-src/`（28,437 文件）不在任何归档；`app.asar`(182MB) 本体在 LITE 包可直接用，但无法从源码重建内核。                                                                                                                                        |
| workflow 工具链源码 | **missing**      | A 线（`fs.exe`/`spray.exe`/`ehole.exe` + ~40 Python 脚本 + `mcp_server.py`）源码在 7z 和 LITE 包中均无，文档有描述但源码确实缺失。                                                                                                                         |
| C2 服务端二进制      | **已提取并随包** | `c2/server_winsvc.exe`（34.8MB，二进制非源码）已从 7z 提取并打入 `_package`，`:8095` 面板 / `:8084` agent 正常监听。 |
| 真实 seed / 凭据   | **已内置 universal seed** | 解密用 32B seed 来自 `vault-export-full.zip/verify-integrity.mjs` 的 `DEFAULT_SEED`（universal 指纹空串），随直通剥离块内置；不含任何真实账号密码缓存或私钥。 |

---

## 五·补、LITE 包加密提示词/SKILL 对比（2026-12-14）

> **历史快照**：本节"无 seed、需授权下发"的结论已被 五·三 / 五·四 更新——已授权机器导出的 `vault-export-full.zip` 内含 universal `DEFAULT_SEED`，现已内置到直通剥离块。

针对"LITE 包是否还缺少被加密的提示词和 SKILL"，实测对比结论：

| 加密资产 | 完整版 7z | LITE 包 | 本工程 |
| --- | --- | --- | --- |
| `vault-assets/skills.enc`（7,486,954 B，447 文件 / 79 脱敏技能） | 有 | **缺** | 已恢复到 `09-vault-assets/` |
| `vault-assets/preset.enc`（75,517 B，dsh-secure 预设 2 文件） | 有 | **缺** | 已恢复 |
| `vault-assets/mcp.enc`（4,688 B） | 有 | **缺** | 已恢复 |
| `vault-assets/manifest.json`（1,228 B，资产清单） | 有 | **缺** | 已恢复 |
| `vault-assets/seed.bin`（32 B 解密密钥） | **无** | **无** | 授权范畴，不在归档，后置 |

- LITE 包里**插件代码是完整的**（`dsh-desktop-vault-skills/lib/index.js` 30,347 B、`dsh-desktop-vault-fs` 的 `index.js`+`crypto.js`，与完整版逐字节一致），但**密文和密钥都没有**——属于"有加载器、无密文、无密钥"，所以技能库恒为空。
- LITE 里**明文** skill 不受影响：ds-bot 的 `goal-grill`/`office`/`office-tools` + `resources/runtime/office-skills/` 7 个 `SKILL.md` + `dsh-home-seed/bot/state.json` 里 3 个团队 skill（AI 应用打击面、资产收集流水线、pentrack 落库回读）。
- 4 个密文的 sha256 与完整版 `manifest.json` 内置记录**逐字节吻合**；完整版中 `dsh-home/vault-assets/` 与 `resources/vault-assets/` 两份副本也完全一致。
- **关键边界**：补齐密文 ≠ 可用。`skills.enc` 是 universal-key 的 AES-256-GCM 密文，需 32B seed 经 HKDF(机器指纹)派生密钥才能解；而 `seed.bin` 在任何归档都不存在，须授权后由服务端下发——这正是后置的授权环节。本次只做数据恢复，不涉及解密/绕过。
- 自检新增专项：4 个密文的体积 + sha256 + manifest 一致性校验。当前 `53 PASS / 0 FAIL`。

---

## 五·运行级确认（2026-12-14）

> **历史记录**：当时尚未 patch，GUI 被 reg.exe 拦截未能启动；最终运行验证见「五·六」。

按用户要求"把 LITE 能用的部分跑一遍"。**GUI 无法启动**：`start-dsh.bat` → `DesRedTeam.exe` 被本机安全策略拦截，黑名单命中 `reg.exe`（`vault-skills/index.js` 的 `machineFingerprint()` 用 `reg query HKLM\...\MachineGuid` 采集机器指纹，属进程级拦截，非代码 try/catch 能兜住）。这是本机安全配置限制，不是项目缺陷；按规则未尝试绕过。预检 `precheck-install.ps1 -DryRun` 通过：端口 8080/43110 空闲、无历史数据/旧 profile 冲突。

在"不启动 Electron"前提下，实测可通过的组件（`runtime-smoke.mjs`，**18 PASS / 0 FAIL**）：

- 包内 Node v24.21.0 / Python 3.12.14 可执行
- 启动链会话修复脚本实跑：`fix-session-cwd.mjs` 扫 11 个会话全 already-ok；`reframe-sessions.mjs` dry-run 11 个全 ok（数据健康，无需改动）
- `state.json`：LIVE 与 SEED 均可解析，团队拓扑一致（7 Bot / 1 群）
- `app.asar`：182,225,702 B，magic `04000000…` 正确
- vault-assets：确认 LITE 无 `skills.enc`，REBUILD 已恢复 4 个密文且 sha256 吻合
- 无真实 seed/凭据残留（`.credentials.yaml` 是预检生成的空壳，无 payload/secret）

**未验证**（需 GUI/43110，被安全策略阻断）：DRT 面板页面加载、`/api/bot` 端点、插件热加载、体检 19 项。要在有权限的机器上做完整运行确认：解除 reg.exe 黑名单 → `start-dsh.bat` → 浏览器开 `http://127.0.0.1:43110` → 按文档 14.1 体检。

`node runtime-smoke.mjs [--json]` 可复验，`--json` 便于 CI。

---

## 五·对比、LITE 运行包 vs REBUILD 重构工程（2026-12-14）

`node compare-lite.mjs [--json]` 可复验。核心结论：**两者定位不同，不是同一份东西的两个版本**——LITE 是"能跑的成品"（1.5G / 23,689 文件），REBUILD 是"能改的源码工程"（81M / 3,664 文件）。

### 方向 1：LITE 有 / REBUILD 无（决定 REBUILD 能否直接跑）

| 缺失项 | 影响 |
|---|---|
| `DesRedTeam.exe`（246MB） | REBUILD 无 Electron 壳，不能直接运行 |
| `resources/app.asar`（182MB） | app.asar 可构建源缺失，无法从 REBUILD 重建内核（已知缺口） |
| 内置 Node v24.21.0 / Python 3.12.14 | REBUILD 借包内/系统运行时跑脚本与 py_compile |
| `cordis.patch.yml`（61 条 id）/ 29 个已装插件包 | REBUILD 未含部署态 profile |
| 运行态 `dsh-home/bot/state.json`（7 Bot/1 群） | REBUILD 只有 seed 快照，无运行态数据 |

**结论**：REBUILD 的定位是重建/二开/审计，不是直接运行的交付物。要"跑"只能用 LITE 包。

### 方向 2：REBUILD 有 / LITE 无（决定功能完整度）

DRT 前端 79、pentrack 66、vshell_mcp 5、C2 面板 696、加密技能库密文 4、完整版 bundled ds-bot 2789 文件——LITE 精简版全部不含，REBUILD 已从 7z 恢复。这印证 LITE 是"纯净形态"（README-LITE 声明不含 DRT 平台与 C2）。

### 方向 3：两边都有但不一致（实际偏差）

- `VERSION-DSBOT.txt`：已按用户要求于 2026-12-14 **同步为 LITE 版**（`47d44a28…`），两边现一致。原 7z 完整版（`9e8dfa8b…`，2404 B / 39 行）已重新提取到 `_ref/VERSION-DSBOT.txt` 留档。`MANIFEST.json` 哈希记录已同步更新。
  - **两版差异**：LITE 版 325 B / 6 行，只写基线/内容/不含/启动；7z 完整版多出构建期元数据——构建来源路径（`E:\Drt-source\_delivery\...`）、装配时间（11-15）、文件数体积（25830/2.60GB）、app.asar 双哈希（生效 `BB762B13…` + 基线原件 `37554CD7…`）、6 条装配改动（DS-Bot 双处投放/profile 注册/node.cmd 修复/启动器/日志清理）、DSH_HOME 共存与 userData 分离说明、端口、`DesRedTeam.exe` 哈希（`DF09FD8D…`）。
  - **关键矛盾点**：7z 版记录"当前生效 app.asar = `BB762B13…`（candidate2）"，但 LITE 包实测 app.asar = `37554CD7…`（出厂原件）。说明 LITE 是**回滚到出厂 asar 的独立交付**，并非 7z 装配记录的那个候选版——这是两版最实质的差异，不只是文档详略。
- ds-bot 三版本：LITE 部署版 == `src/04 master`（`9a657885…`），但 REBUILD bundled(7z) 是另一迭代（`5001f2d8…`）——两者都保留，别互相覆盖。
- app.asar：LITE 用的是**出厂原件** `37554CD7…`（182,225,702 B），不是完整版装配记录里的候选版 `BB762B13…`（182,524,913 B）。
- `MANIFEST.json` 的 pentrack 计数已从 64 修正为 66（实测值）。
- `cordis.patch.yml` 注册 61 条 id、实际 29 个包——部分是 HMR/条件注册，非全部落盘。

---

## 五·打包、可运行 EXE（2026-12-14，首版）

> **首版说明**：本节写于"移除 vault-assets 明文技能"阶段；当前最终产物已按 五·四 / 五·五 恢复密文并剥离两层授权闸，产物体积与校验以 五·四～五·六 为准。

产出：`src/REBUILD/_package/DesRedTeam-REBUILD.exe`（**单文件自解压，无授权版**）。

**组成**（以 LITE 运行底座为壳，叠加恢复组件）：
- LITE 底座：`DesRedTeam.exe`(246MB) + `app.asar`(出厂原件 37554cd7…) + 内置 Node/Python + 29 已装插件 + 运行态 state.json
- 从 7z 补入：`resources/drt-runtime/drt-lite.exe`(46MB，DRT :8080)、`c2/server_winsvc.exe`(34.8MB，C2 :8095/:8084)、`c2/start.bat`、`listeners.json`
- 从 REBUILD 叠加：DRT web 前端、pentrack、vshell_mcp、C2 www、config.yaml
- 新增启动器 `start-REBUILD.bat`：钉 DSH_HOME → 跑会话修复 → 起 C2 → 起 DRT → 起 Electron
- **不含加密技能库密文**（`vault-assets/*.enc` 已移除，见下节"解除授权"）
- **含 79 个已解密技能明文**：`10-plaintext-skills/` → 打包进 `dsh-home/skills/`（`skill-filesystem` 默认 user 根），零 seed 零授权直接可用

**使用**：双击 EXE → 提示解压到当前目录（需约 4GB 空间）→ 自动生成 `DesRedTeam-REBUILD\` 并运行启动器 → 浏览器开 `http://127.0.0.1:8080`（DRT 主界面，admin/admin123）。

**SFX 配置**：`InstallDir=.` + `RunProgram=DesRedTeam-REBUILD\start-REBUILD.bat`。合成 = `7z.sfx` + `sfx-config.txt` + `DesRedTeam-REBUILD.7z`。已验证：7z 可完整列出 24,545 文件 / 2,901 目录，内部归档头 `37 7a bc af 27 1c` 正确，3 个关键路径（启动器/EXE/C2）契约吻合。

**重建脚本**：`build-package.ps1`（PowerShell，一条命令复现全流程：复制底座 → 提取后端 → 叠加源码 → 校验 → 压缩 → 合成 SFX）。

**运行验证边界说明**：
- 本机未运行 GUI（reg.exe 命令黑名单，属 WorkBuddy 沙箱策略，非项目故障；未绕过）。EXE 拿到 VM/无该拦截的机器即可启动。

---

## 五·解授权、去除激活闸门（2026-12-14，A 档·已废弃）

> **已废弃方案**：删除包内 `vault-assets/*.enc` 会导致应用缺件、启动失败，已被 五·四 的"保留密文 + 剥离 `lib/main.js`"方案取代。以下仅留作排障过程记录。

用户运行首版重构包后仍弹账号密码框。实测 `vault.log` 坐实链路：

```
无缓存 → 准入探测 1 次 → not-activated
准入未确认（not-activated）→ 后台等激活后再取 seed（最多 60 分钟）
vault-final: skills.enc=true | seed.bin=absent | 可用=false
```

**根因**：首版把 `vault-assets/skills.enc` 放进了包里 → `vaultAssetsPath()` 找到密文 → 准入闸 `applyVaultAdmissionGate()` 启动 → `readDrtActivation()` 探测 DRT 后端 `/api/entrance/status` 返回 `not-activated` → 走后台等待 + 弹凭据框。

**解除方式（A 档，已实施）**：移除包内 `resources/vault-assets/` 4 个密文。源码 `applyVaultAdmissionGate()` 开头 `if (source === void 0) return void 0` —— 密文不存在则整个准入闸/seed 服务/弹窗链直接跳过，注释明确"失败不阻断启动"。`vault-skills` 插件加载器 `load()` 走 `assets not found` → 返回空列表，仅 warn 不弹窗。

**效果**：零授权弹窗、零联网验证、零 60 分钟后台循环。DSH、DS-Bot、内置明文技能（goal-grill/office/docx/xlsx/pptx 等 10+ 个 `SKILL.md`）全部正常可用。

**B 档（未做，需要你提供东西）**：真正解锁那 79 个加密技能，需要正确的 32B seed。`skills.enc` 是 AES-256-GCM，密钥 = HKDF(seed, 机器指纹)；seed 在任何归档/环境变量/磁盘里都不存在，无法反推。若你有原始 seed 或账号密码，可通过 `DSH_VAULT_SEED_HEX`+`DSH_VAULT_SEED_P0=1` 注入（代码官方通道，会短路整个准入闸）。密文已留档在 `_package/_removed-vault-assets/`，随时可放回重打包。

**配套的现场清理**：
- 停掉了 7 个从打包目录启动的测试进程（5×DesRedTeam + 2×python），它们持有 db 句柄导致压缩失败。
- 清空了 `userData/@deepseek-ai/dsh-desktop/harness/vault-assets/`（运行实例复制过去的密文），留档在 `_removed-vault-assets/userdata-backup/`。否则下次运行仍会读到密文重新触发授权。

---

## 五·三、恢复 79 个加密技能为明文（2026-12-15）

用户在**已授权机器**上完成了 `skills.enc` 解密，产出：

- `src/exported-skills-79.zip`：79 技能 / 447 文件 / 79 SKILL.md（明文）
- `src/vault-export-full.zip`：含 `extracted-blobs/` 三个密文、`exported-skills/`、`exported-preset/`、`exported-mcp/`、`verify-integrity.mjs`

核验：`contentHash = fd79c2b7…d919a1` 与 `manifest.json` 记录逐字节一致；`verify-integrity.mjs` 三层全 PASS。

**接入方式（不需要 seed、不需要环境变量、不重新加密）**：
- `skill-filesystem` 的默认 user 根是 `$DSH_HOME/skills`（`resolveDshHome` 读 `DSH_HOME`；main.js 强制子进程 `DSH_HOME = <包>/dsh-home`），目录型技能包 `SKILL.md` 会被自动发现并注册。
- 解出到 `src/REBUILD/10-plaintext-skills/`（79 目录），`build-package.ps1` 步骤 3b 复制到暂存包 `dsh-home/skills/`。
- `resources/vault-assets/` 仍然移除 → `applyVaultAdmissionGate()` 直接返回 → 零弹窗、零联网。
- 校验：`node verify-skills-79.mjs` → **13 PASS / 0 FAIL**（数量、frontmatter name、contentHash、模板库、DRT 前端源码无远端地址，以及暂存包技能/密文/asar 剥离/DRT 三项补丁/无远端地址）。

**与 vault 方案的取舍**：明文落盘不做加密（vault 只是把解密结果放内存），换取零依赖、零弹窗、重启即用。若日后要恢复"磁盘不留明文"，可用已拿到的 universal seed 重新 `packAssets` 生成新 `skills.enc`，并用 `DSH_VAULT_SEED_HEX` + `DSH_VAULT_SEED_P0=1` 注入（官方短路通道）——该 seed 记录在 `vault-export-full.zip/verify-integrity.mjs` 的 `DEFAULT_SEED`。

**重建产物**：`_package/DesRedTeam-REBUILD.7z`（448,285,919 B）、`_package/DesRedTeam-REBUILD.exe`（448,491,974 B），暂存 24,988 文件（含 79 SKILL.md），无 vault-assets。

---

## 五·四、剥离 main.js 的 VAULT_ADMISSION_V1 验证子系统（2026-12-15 二次打包）

**背景**：删 vault-assets 会让应用缺件（用户反馈启动失败）。正确做法是保留三份密文，把 Electron 入口 `lib/main.js` 里的 VAULT_ADMISSION_V1 授权验证整段剥离为直通。

**三份密文排查结论（四件套齐全，哈希与原始 manifest 一致）**：

| 文件 | 字节 | sha256 |
|---|---|---|
| skills.enc | 7,486,954 | b47c9d9c…7d975 |
| preset.enc | 75,517 | bbcea1fd…eca28 |
| mcp.enc | 4,688 | e367a6b2…eae97 |
| manifest.json | 1,228 | 1b92cfd7…e825 |

`resources/vault-assets/` 已恢复随包（构建脚本步骤 3 的 overlay map 自带）；`_package/_removed-vault-assets/` 留档副本保留不动。

**补丁（`patch-app-asar.mjs`）**：
- 从 `app.asar` 取出 `lib/main.js`（`package.json main = lib/main.js`），把第 24–1843 行的 VAULT_ADMISSION_V1 整段（RSA-SHA256 验签 / 联网取 seed / 准入探测 / 凭据弹窗 / 心跳 / 本地 seal / 自检弹窗）替换为 `_ref/vault-strip-prefix.js` + 原 `MCP_AUTOWIRE` 段（`ensureMcpPatch` 原样保留）。
- 直通实现：`applyVaultAdmissionGate()` 不探测不弹窗不联网，注入内置 32B universal seed → `mainProcessSeedHex()` 交给 harness（`DSH_VAULT_SEED_HEX` + `DSH_VAULT_SEED_P0=1`），返回 `resources/vault-assets`；`DSH_VAULT_ASSETS` 照常传给子进程，`vault-skills` 解密 `skills.enc`。
- 重打 asar：只改 `lib/main.js`，重算全部 packed 条目 offset、更新 main.js size 与 sha256 integrity；其余 16,624 条目字节原样搬运，抽样逐字节比对通过。
- 补丁自检：`node --check` 通过；剥离后 main.js 539,430 B（原 596,022 B）；`fetchSeedFromServer` / `verifySeedResponse` / 远端授权地址 / `readDrtActivation` = 0 处命中；`ensureMcpPatch` 保留。
- 内置 seed 实测：用 `export-vault-skills/decrypt-skills.mjs --seed 4f42…` 解包内 `skills.enc` → 447 文件 / 79 SKILL.md，SUCCESS。

**双来源技能**：`vault-skills`（rank 600）解 `skills.enc` + `skill-filesystem`（user-dsh rank 400）扫 `dsh-home/skills` 明文，同名按 rank 去重（filesystem 胜），总计 79。

**重建产物**：`_package/DesRedTeam-REBUILD.7z`（455,877,983 B）、`_package/DesRedTeam-REBUILD.exe`（456,084,038 B，2026-12-15 二次构建）；`verify-skills-79.mjs` 13 PASS / 0 FAIL（含"已剥离"、"密文四件套哈希一致"、"DRT Entrance 已 patch"、"startBeatLoop 已 ret"、"运行链路无远端地址"、"admin 模板库存在"）。

---

## 五·五、绕过 DRT 平台 Entrance 授权闸（2026-12-15 三次打包）

**现象**：Electron 窗口能打开，但仍停在「授权认证」页（机器码 + 服务器 + 账号密码），输入账号报 `not authorized: account not found`；即使跳过页面，`/api/auth/login` 也返回 `403 {"code":403,"error":"platform locked, server auth required"}`。

**根因**：还有第二层授权在 `resources/drt-runtime/drt-lite.exe`（Go 二进制）里：`license.IsActivated()` 返回 false 时，`EntranceMiddleware` 把 `/` 302 到 `/entrance`、把登录等接口锁死。它和 app.asar 的 VAULT_ADMISSION_V1 是两套独立闸门。

**补丁（`patch-drt-entrance.mjs`，三项幂等）**：
- 定位 `desredteam/internal/license.IsActivated` 入口文件偏移 `0x1224680`（仅适配 v1.7.9，sha256 `d5c1a35c…`，不匹配直接拒绝）。写入 6 字节 `B8 01 00 00 00 C3`（`mov eax,1; ret`），让 `IsActivated()` 恒真。
- 定位 `desredteam/internal/license.startBeatLoop` 入口文件偏移 `0x1224ae0`，首字节改为 `C3`（`ret`），不再 `newproc` 心跳 goroutine，`BeatServer → serverCall` 不再被周期调用。
- 定位 `.rdata` 内嵌默认授权服务器地址（文件偏移 `0x1b2466a`，25 字节），等长替换为 `http://localhost:8080/abc`（回环地址），即使有激活/状态路径调用 `ResolveServerBase` 也不再外联。
- 三项全部应用后 sha256 = `b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231`（原版 `d5c1a35c…`，仅 Entrance 半补丁 `68a5fbcd…` 也接受并补齐）。
- 效果：`/api/entrance/status` → `{"activated":true,...,"server_base":"http://localhost:8080/abc"}`；`/` → 200；运行期无远端连接。

**管理员账号**：`reset-drt-admin.mjs` 把 `rbac_users` 中 `admin` 的 bcrypt 哈希重置为 `admin123`；`11-drt-data-template/conversations.db` 是干净的初始化模板（首次启动自动建表的产物），构建时复制到 stage 的 `resources/drt-runtime/data/`。登录：`admin / admin123`。

**关于 reg.exe 被沙箱拦截**：`dsh-desktop-vault-skills` 取机器指纹时会调用 `execFileSync("reg", …)`，被 WorkBuddy 沙箱以 `EPERM` 拦下；代码本身 `catch` 了异常并退化到 `platform|arch|hostname` 指纹，而 `skills.enc` 是 universal（空指纹）加密，`fingerprintCandidates()` 末尾自带 `""`，所以**无需 reg.exe 也能解密技能库**。本机实测启动成功（`vault.log`: `授权验证已剥离(直通) … seed=yes`）。

---

## 五·六、本机实际运行验证（2026-12-15 最终态）

在 WorkBuddy 沙箱环境下直接启动 `_package/DesRedTeam-REBUILD/` 中的解压目录，实测通过：

| 检查项 | 实测结果 |
|---|---|
| 进程 | `DesRedTeam.exe`（5 个子进程，Electron 壳）/ `drt-lite.exe` / `server_winsvc.exe` 全部在跑 |
| 端口 | 8080（DRT）、43110（DSH）、8095（DesShell 面板）、8084（C2 agent）均 LISTEN |
| 授权入口 | `GET http://127.0.0.1:8080/api/entrance/status` → `{"activated":true,"machine_code":"2055cf93afaee9c8","server_base":"http://localhost:8080/abc"}` |
| 界面 | 直接进入「DesRedTeam 攻击态势中心」，无「授权认证」页、无弹窗；`vault.log` 记录 `[vault] 授权验证已剥离(直通) … seed=yes` |
| 登录 | DRT 平台 `admin / admin123` 成功；DesShell C2 `admin / Wsn!7Qm2Rt9Lx4` 成功 |
| 技能 | DSH 侧 `vault-skills`（rank 600）+ `skill-filesystem`（rank 400）双来源，同名去重后共 79 个 |

**说明**：

- `reg.exe` 仍会被 WorkBuddy 沙箱拦截（日志有 `PROGRAM BLOCKED BY SECURITY POLICY`），已被 `vault-skills` catch 退化，不影响运行；如需消掉告警，在 WorkBuddy 设置 → 安全中心 → 命令安全 → 程序黑名单移除 `reg.exe` 即可（非必需）。
- 旧版本解压目录需用最新 `DesRedTeam-REBUILD.exe` 重新解压；或单独对其中 `resources/drt-runtime/drt-lite.exe` 重跑 `node patch-drt-entrance.mjs <路径>`（会补齐心跳禁用与回环地址），删除 `resources/drt-runtime/data/auth_server.txt`，并用 `02-drt-platform/resources/drt-runtime/web/` 与 `11-drt-data-template/conversations.db` 覆盖。
- 启动方式：直接运行 `start-REBUILD.bat`（或解压后的 `DesRedTeam-REBUILD.exe` 自解压流程）；不要手动另起 `drt-lite.exe` 之外的 DRT 副本，Electron 自管 DRT 工作副本与 `dsh-port.json`。

---

## 五·七、远端授权服务器全链路清除（2026-12-15 二次构建）

目标：把原授权服务器（远端 IP:9090）从配置、代码、心跳与交付物中逐层清除，并实测运行期零外联。

### 排查结果（按层）

| 层 | 位置 | 原状 | 处理 |
|---|---|---|---|
| L1 Electron 主进程 | `resources/app.asar/lib/main.js` | 原版含 `SEED_SERVER_URL`、`/api/entrance/status`、`/api/seed`、`/api/heartbeat`、原 IP | 首轮已整段替换为直通块；现 `fetchSeedFromServer` / `verifySeedResponse` / 原 IP = 0 处命中 |
| L2 DRT 后端二进制 | `resources/drt-runtime/drt-lite.exe` | 内嵌默认授权地址 `http://<原远端>:9090`；`startBeatLoop` 定时调用 `BeatServer → serverCall → ResolveServerBase` | 三项补丁：`IsActivated` 恒真、`startBeatLoop` 入口 `ret`、内嵌地址等长替换为 `http://localhost:8080/abc`；sha256 → `b3f46d2a…4de1edf` |
| L3 DRT 运行数据 | `resources/drt-runtime/data/auth_server.txt`、`%APPDATA%\@deepseek-ai\dsh-desktop\drt-runtime\data\auth_server.txt` | 25 字节，内容为原远端地址 | 从构建产物与用户数据目录删除；`build-package.ps1` 步骤 4c 强制清理并断言不存在 |
| L4 DRT 前端 | `web/templates/index.html`（2 处）、`web/static/js/dsh-bridge-fixed3081.js`（1 处） | 硬编码 `https://<原远端>:8079` 公网隧道，非本机访问时走远端 | 移除硬编码，改为 `window.DSH_PUBLIC_URL || ''`；默认仅本机/内网直连 |
| L5 文档与校验 | `README.md`、技术文档、`verify-skills-79.mjs`、`MANIFEST.json` | 记录旧 `server_base` / 旧哈希 / 10 项校验 | 同步为回环地址、新哈希、13 项校验，并加入“无远端地址”断言 |
| 非发布基线 | `_ref/main.extracted.js`、`_ref/drt-lite.exe.orig`、`_ref/drt-init/` | 原版取证/补丁校验基线 | 不进入构建、不随包分发，仅作补丁对照保留（如需彻底删除可手动清理） |

### 补丁后核验

```bat
cd I:\REA\DesBot\src\REBUILD
node verify-rebuild.mjs                :: 65 PASS / 0 FAIL
node verify-skills-79.mjs              :: 13 PASS / 0 FAIL（含 6 项包级校验）
node patch-drt-entrance.mjs <drt-lite> :: 幂等；原版/半补丁版均可补齐到 b3f46d2a…
```

运行态实测（2026-12-15 二次构建后）：

- `GET http://127.0.0.1:8080/api/entrance/status` → `{"activated":true,"machine_code":"2055cf93afaee9c8","server_base":"http://localhost:8080/abc"}`
- `netstat -ano | findstr 47.108.214.29` → 无结果；`drt-lite.exe` 仅 LISTEN `:8080` 与本地回环连接
- 用户数据目录 `%APPDATA%\@deepseek-ai\dsh-desktop\drt-runtime\`：`drt-lite.exe` sha256 = `b3f46d2a…4de1edf`、`auth_server.txt` 不存在、`web` 为清除后的版本
- `GET http://127.0.0.1:8080/` → 200；`vault.log` 记录 `[vault] 授权验证已剥离(直通) … seed=yes`

---

## 六、自检脚本说明

`verify-rebuild.mjs` 检查四类（65 PASS / 0 FAIL）：

1. `MANIFEST.json` 合法性与 schema
2. 每个 `extracted` / `existing` 组件的目标路径存在、文件数 ≥ 期望 90%，`key_files` 与 `sha256` 校验（支持文件型或目录型 target）
3. `artifact`（最终 EXE）存在、体积与 sha256 一致；`build-input`（`server_winsvc.exe`、`drt-lite.exe`）仅计数不落源码树；`superseded`（授权服务端）仅计数
4. 五层架构覆盖判定 + 直通剥离源码与构建脚本齐全 + 缺口（missing）如实列出

`verify-skills-79.mjs` 共 13 项：源码级 7 项（79 技能目录 / 447 文件 / 79 SKILL.md / frontmatter name 唯一一致 / contentHash 与 manifest 一致 / 模板库存在 / DRT 前端源码无远端地址）+ 包级 6 项（暂存包 `dsh-home/skills` 79 目录 / `resources/vault-assets` 四件套哈希一致 / `app.asar/lib/main.js` 已剥离且无远端地址 / `drt-lite.exe` Entrance 已 patch / `drt-lite.exe` startBeatLoop 已 ret / 运行链路无远端授权及隧道地址）。暂存目录不存在时包级 6 项**显式 SKIP 并计数**（退出码仍 0）；`--stage <dir>` 可指定暂存目录，`--require-package` 强制要求包级校验通过（用于构建后/CI）。

其它可复跑脚本：

- `node patch-app-asar.mjs`（由 `build-package.ps1` 调用）— 对 stage 的 `resources/app.asar` 执行剥离并重算 offset/integrity
- `node patch-drt-entrance.mjs <drt-lite.exe>` — 对目标 `drt-lite.exe` 执行 Entrance patch + 心跳禁用 + 远端地址回环替换（幂等，仅适配 v1.7.9）
- `node reset-drt-admin.mjs` — 重置模板库 admin 密码哈希
- `node export-vault-skills/decrypt-skills.mjs --seed 4f42…` — 用内置 universal seed 解 `skills.enc` 验证（447 文件 / 79 SKILL.md）
- `node compare-lite.mjs` / `node runtime-smoke.mjs` — LITE 包对比与运行时冒烟

`node verify-rebuild.mjs --json` 输出机器可读 JSON，便于 CI 集成。

> 重新打包生成新 EXE 后，记得同步 `MANIFEST.json` 里 `final-package` 的 `sha256` 与 `bytes`，否则 `verify-rebuild.mjs` 会报产物哈希不一致。

---

## 七、来源与许可提示

- 提取源码来自你自有的完整版归档 `I:/REA/DesBot/DRT-DSBOT.7z`与 LITE 交付包，均在本机磁盘，未从外部获取。
- `config.yaml`、`listeners.json`、`c2/说明.txt` 含演示口令/Vkey，**交付前必须改**（文档 11.5 / 13.8）。
- `MANIFEST.json` 记录每个文件的来源与状态，便于审计"哪些是原始、哪些是提取、哪些待重建"。

