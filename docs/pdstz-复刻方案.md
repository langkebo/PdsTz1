# pdstz 复刻方案

> 版本：v1.5 · 2026-12-16 **终稿（P0–P8 + P8b + P9 全部执行完成；含 workflow-pipeline、DSH 内核与 Web 前端上游源码补齐）** · 按用户确认决策修订：表层品牌 / 技能双平台 / 不打包 EXE / 口令不变 / workflow 按完整版
> 工作区：`I:\REA\pdstz`
> 依据：`docs/DesRedTeam-技术文档及功能实现细节.md`（v1.3）、旧 REBUILD 记录（`docs/reference/README-REBUILD-2026-12-15.md`）、磁盘实盘与 `DRT-DSBOT.7z` 条目清点
> 约束：无加密、无授权；复用现有 DesShell；缺失项从 `I:\REA\DesBot\DRT-DSBOT.7z` 获取
> 当前状态：**复刻完成（含 P8 + P8b + P9）**——运行目录 `output\pdstz\`（25,048 文件）的内核 `main.js` 与 Web 前端 dist 均由上游源码重建，静态自检 113 PASS / 0 FAIL + 19 PASS / 0 FAIL / 0 SKIP，运行冒烟四端口通过且 MCP 返回 25 个 `workflow_*` 工具；证据见 `docs/验收记录-2026-12-15.md` 与 `docs/验收记录-2026-12-16.md`。
> 文档版本关系：v1.0 迁移与方案初稿；v1.1 按第一轮决策修订（§13.1）；v1.2 按第二轮三项确认执行并收尾（§13.2、§14）；v1.3 复核更正 workflow 结论并从 7z 补齐 A线/B线管线（§15，P8 完成）；v1.4 补齐 DSH 内核上游源码与可复现构建（§16，P8b 完成）；**v1.5 补齐 Web 前端源码与 dist 构建/校验链（§17，P9 完成）**。

---

## 1. 目标与范围

### 1.1 目标

以 `I:\REA\DesBot\src\REBUILD` 的既有成果为起点，重组一个名为 **pdstz** 的独立工程，最终产出可一键构建、可直接运行的 pdstz 工程与运行目录 `output\pdstz\`：

- **呈现/交互**：DRT 单页应用（`web/` 79 文件 + `config.yaml`）；
- **内核/运行时**：LITE 运行底座（`DesRedTeam.exe` + `resources/app.asar` + 内置 Node/Python + 已装插件 + `dsh-home`）；
- **团队/能力**：ds-bot、79 个明文技能、pentrack MCP、DesShell MCP 适配、agent 预设/工具、团队种子；
- **C2**：**复用现有 DesShell**（`server_winsvc.exe` + `c2/www` 面板 + `vshell_mcp`），不重写后端；
- **去掉**：加密技能库（vault / seed / HKDF / AES-GCM 资产加载）、授权验证（`VAULT_ADMISSION_V1`）、Entrance 授权闸、心跳与远端授权服务器、公网隧道硬编码。

### 1.2 范围边界

| 做 | 不做 |
|---|---|
| 组件迁移、路径适配、构建脚本改造、补丁改造、启动器改造、自检/验收脚本 | 重写 DSH Desktop 内核、DRT Go 后端、DesShell Go 后端 |
| 去掉授权与加密相关代码/资产/配置；无授权运行验证 | 提供授权服务端或重新实现加密技能库（明确不需要） |
| 用现有 DesShell 二进制与面板完成集成与联调 | 重写 DesShell 后端 |
| 从 7z 提取缺失二进制/配置 | 从 7z 凭空还原不存在的源码（DSH 源码、Go 源码） |
| 品牌改为 pdstz（仅表层：启动器 / 页面与窗口标题 / 包名 / 文档与产物名；源码级复刻有源码组件） | 改 `DesRedTeam.exe` 文件名、图标、`app.asar` 内 `productName`；打包 EXE / 便携版单文件自解压 |
| 技能支持 Windows + Linux（脚本跨平台规范与验证） | 把宿主 PE 二进制移植到 Linux（无 Linux 构建产物，见 §5.3） |

### 1.3 完成定义（Definition of Done）

1. `I:\REA\pdstz` 内工程完整，`MANIFEST.json` 与实际逐项一致；
2. 一条命令可从 LITE 底座 + 7z + `pdstz/components` 构建出 `output\pdstz\` 运行目录（不产出 EXE/SFX；7z 归档可选）；
3. 运行后：主界面直接进入（无授权页/无弹窗/无联网授权/无心跳外联），79 技能可用，DRT/DSH/DesShell 全部监听正常；
4. `verify-*.mjs` 全绿；暂存包与运行目录无 `47.108.214.29`、无 `vault-assets/*.enc`、无 seed 注入；
5. 方案、README、清单、脚本用法一致；已知缺口如实记录。

---

## 2. 资产盘点（现状）

### 2.1 已迁入 `I:\REA\pdstz` 的组件

| 组件 | 新位置 | 文件数 | 约体积 | 来源 | 说明 |
|---|---|---:|---:|---|---|
| DRT 前端 + 配置 | `components\drt-platform\` | 80 | 19 MB | 7z: `resources/drt-runtime/web/`、`config.yaml` | 含 `templates/index.html`、60+ JS、i18n、公开隧道地址已按上一轮清除 |
| pentrack | `components\pentrack\` | 66 | 1.6 MB | 7z: `resources/pentrack/` | `mcp_server.py` 等，Python 运行 |
| vshell_mcp | `components\c2-deshell\` | 5 | 103 KB | 7z: `resources/desshell/vshell_mcp/` | DesShell → MCP 适配（25 工具） |
| DesShell 面板 | `components\c2-panel\` | 699 | 19 MB | 7z: `c2/www/` + `start.bat` + `listeners.json` + `说明.txt` | 现有 DesShell 前端（`server_winsvc.exe` 另见 vendor） |
| ds-bot master | `components\ds-bot\` | 2,790 | 36 MB | 原 `src/04-ds-bot-plugin/` | 与 LITE 运行包字节一致的唯一可投放源 |
| 插件二开工作物 | `components\plugin-work\` | 177 | 5.6 MB | 原 `src/08-plugin-work/` | 4 个二开插件 + incoming 原包 + candidates/poc |
| 运行时基线 | `components\runtime-baseline\` | 2,833 | 37 MB | 原 `src/07-runtime-baseline-20261119/` | 只读回滚锚点 |
| 还原资源目录 | `components\resources\` | 2,795 | 35 MB | 7z: `resources/bundled-plugins/ds-bot/` + `agent-presets/` + `agent-tools/` + `work-memory-template/` | 完整版内置 ds-bot 与预设/工具 |
| 团队种子 | `components\team-seed\` | 3 | 152 KB | LITE `dsh-home-seed` + 7z `resources/pentest-seed/` | 7 Bot / 1 群 / 3 Main Bot + 会话种子库 |
| 79 明文技能 | `components\skills\` | 447 | 6.3 MB | 旧 `10-plaintext-skills/`（源 `src/exported-skills-79.zip`） | 79 目录 / 79 `SKILL.md` / contentHash `fd79c2b7…d919a1` |
| DRT 模板库 | `components\drt-data-template\` | 1 | 832 KB | 旧 `11-drt-data-template/` | `conversations.db`（admin 密码已重置为 `admin123`） |
| 现有 DesShell 后端 | `vendor\deshell\server_winsvc.exe` | 1 | 33.2 MB | **7z 提取** `c2\server_winsvc.exe` | 34,767,360 B，sha256 `c7491d52…103d2`，作为现有 DesShell 直接复用 |
| DRT 后端原版 | `vendor\drt-runtime\drt-lite.exe` | 1 | 44.1 MB | **7z 提取** `resources\drt-runtime\drt-lite.exe` | v1.7.9，46,198,784 B，sha256 `d5c1a35c…4c52a9`（补丁前） |
| 参考材料 | `reference\` | 8 | 46 MB | 旧 `_ref` 白名单 + 7z | `main.extracted.js`、`main.stripped.js`、`vault-strip-prefix.js`、host/skill 参考、`drt-lite.exe.orig` |
| 文档 | `docs\` | 6 + 3 | 392 KB | 旧 `09-docs` + 根目录技术文档 | 技术文档 v1.3、DSBOT 三件套、reference（旧 README/CLEAN） |
| 脚本 | `scripts\` | 15 | 112 KB | 旧 REBUILD 根 + `src/tools` | 见 §7；P2 已完成 pdstz 路径/名称适配（新增 `build-pdstz.ps1`、`strip-vault-stage.mjs`、`gen-manifest.mjs`、`start-pdstz.bat`） |

### 2.2 外部输入（不移动）

| 输入 | 位置 | 关键内容 |
|---|---|---|
| LITE 运行底座 | `I:\REA\DesBot\DSBOT-LITE-20261119\DSBOT-LITE` | `DesRedTeam.exe`（246,301,696 B）、`resources\app.asar`（182,225,702 B，sha256 `37554cd7…`）、`resources\runtime` + `resources\python`（内置 Node v24.21.0 / Python 3.12.14）、已装插件 profile、`dsh-home\bot\state.json`、`dsh-home-seed` |
| 完整版归档 | `I:\REA\DesBot\DRT-DSBOT.7z`（1,586,575,751 B，33,279 条目） | `c2\`（700+ 文件含 `server_winsvc.exe`）、`dsh-home\`（`dsh-runtimes` 7,661、`profiles` 5,261、`bot` 1,880、`sessions` 2,784…）、`resources\`（`drt-runtime` 106、`pentrack` 70、`desshell` 8、`bundled-plugins` 3,155、`runtime` 6,741、`python` 2,493、`app.asar.unpacked` 1,890） |
| 历史导出原档（可选） | `I:\REA\DesBot\src\exported-skills-79.zip`、`vault-export-full.zip` | 79 明文技能与取证记录；pdstz 不依赖 vault 密文 |

> **v1.3 更正**：此前误判 `7z` 中 `resources\workflow` 为空目录（仅看了首行目录项）。复核 `7z l -slt` 后确认该目录下 `A线-workflow-pipeline\` 实际有 **99 条目 / 90 文件**（完整管线 + 历史扫描产物），已在 P8 提取补齐（见 §15）。

### 2.3 有意不迁入（保留在旧 `I:\REA\DesBot\src\REBUILD`）

- `09-vault-assets\`（密文四件套）→ pdstz 无加密，不打包、不使用；
- `export-vault-skills\`（导出/解密工具）→ 同上；
- `08-authorization\`（空）→ pdstz 无授权服务端；
- `_package\`（2.5 GB，含当前运行中的 DesRedTeam 实例）→ 不移动；新产物输出到 `pdstz\output`，**测试新包前须先停掉旧实例**（避免端口 8080/43110/8095/8084 冲突与文件占用）；
- `_ref\` 的 `login.json` / `login2.json` / `drt.cookies` / `r.json` / `screen*.png` / `drt-init\` → 含活凭据、排障截图或重复副本，不进入新工程。

### 2.4 真实缺口（任何归档都没有）

| 缺口 | 影响 | pdstz 处理策略 |
|---|---|---|
| `01-dsh-desktop-src\`（28,437 文件） | 归档里的源码不完整（295 个包只有产物，0 `.d.ts` / 0 sourcemap） | P8b 已从上游 `deepseek-harness@dsh-v0.2.1-rc.2` 补齐源码（见 §16）；`app.asar` 其余条目仍沿用 LITE 二进制 |
| DRT 后端 Go 源码（`drt-lite.exe`） | 无法源码级改授权/心跳 | 沿用 7z 原版二进制 + 版本哈希锁定的三项字节补丁（§5.2） |
| DesShell 后端 Go 源码（`server_winsvc.exe`） | 不能源码级改 | **按既定约束复用现有二进制**，不改写 |
| ~~A 线 workflow 工具链~~（**v1.3 已解决**） | — | **复核更正并已补齐（P8）**：`DRT-DSBOT.7z` 的 `resources\workflow\A线-workflow-pipeline\` 实际含 99 条目 / 90 文件（`mcp_server.py` 88,751 B 注册 25 个 `workflow_*` 工具、`fs.exe`/`spray.exe`/`ehole.exe`、`finger.json`、`dirv2.txt`、56 个 Python 脚本 + 历史扫描产物）。已提取为 `components\workflow-pipeline\`（66 文件，剔除历史产物与 5 个 404 垃圾 `.ts`），跨平台适配后构建到 `resources\workflow\A线-workflow-pipeline\` 并启用 `mcp-workflow`（`cordis.patch.yml` 不再 `disabled: true`）。详见 §15 |

---

## 3. 目标架构与构建拓扑

### 3.1 运行拓扑（目标态）

```
pdstz 运行目录（output\pdstz\，直接运行，无需解压）
├─ DesRedTeam.exe（LITE 壳；沿用文件名不改）    ← Electron/DSH 内核 :43110
├─ resources\
│   ├─ app.asar（已补丁：去授权/去 vault，不注入 seed）
│   ├─ drt-runtime\
│   │   ├─ drt-lite.exe（已补丁：IsActivated 恒真/无心跳/无远端地址） → :8080
│   │   ├─ config.yaml、web\（DRT SPA 源）
│   │   └─ data\conversations.db（模板，admin/admin123）
│   ├─ pentrack\…（MCP）
│   └─ desshell\vshell_mcp\…（MCP 适配）
├─ c2\
│   ├─ server_winsvc.exe（现有 DesShell） → 面板 :8095 / agent :8084
│   └─ www\…（面板前端）
├─ dsh-home\
│   ├─ skills\（79 明文技能，唯一技能来源）
│   ├─ profiles\…（已装插件；移除/停用 vault 插件）
│   └─ bot\state.json …
└─ start-pdstz.bat（新启动器）
```

### 3.2 构建拓扑

```
外部输入                           pdstz 工程                              产物
───────────────                 ─────────────────                     ─────────────
LITE base ──(robocopy /E)──►  output\stage\  (pdstz 运行目录)
DRT-DSBOT.7z ─(7z 提取)────►      │
                                   ├─ overlay components\drt-platform (web, config)
                                   ├─ overlay components\pentrack
                                   ├─ overlay components\c2-deshell
                                   ├─ overlay components\c2-panel（www 等）
                                   ├─ copy components\skills → dsh-home\skills
                                   ├─ copy components\drt-data-template\conversations.db → resources\drt-runtime\data\
                                   ├─ vendor\drt-runtime\drt-lite.exe → 三项补丁
                                   ├─ vendor\deshell\server_winsvc.exe → c2\
                                   └─ patch app.asar/lib/main.js（去授权/去 vault）
                                   ↓
                               verify（静态断言）
                                   ↓
                          output\pdstz\ 运行目录（不打包 EXE/SFX；7z 归档可选）
```

---

## 4. 复刻总体路线（阶段）

| 阶段 | 名称 | 目标 | 状态 |
|---|---|---|---|
| P0 | 工程脚手架与迁移 | 建 `I:\REA\pdstz`、迁入组件/文档/脚本、提取 7z 缺失二进制、写方案与 README | ✅ 本轮已完成 |
| P1 | 基线冻结与清单 | 核对所有输入版本/哈希；新 `MANIFEST.json` 落地；确认 LITE 底座与 7z 完好 | ✅ 已完成 |
| P2 | 工程脚本适配 | 构建/补丁/校验/启动脚本改为 pdstz 路径与名称；去掉 vault 步骤 | ✅ 已完成 |
| P3 | 去授权/去加密改造 | `main.js` 无 seed 直通块、`drt-lite` 补丁、vault 插件/资产清理、前端去隧道 | ✅ 已完成 |
| P4 | DesShell 复用集成 | 现有 `server_winsvc.exe` + 面板 + `vshell_mcp` 联调，端口/登录可用 | ✅ 已完成 |
| P5 | 表层品牌 pdstz 化 | 启动器/页面与窗口标题/包名/文档名改为 pdstz；登录口令保持不变（README 说明） | ✅ 已完成 |
| P6 | 构建与产出 | 一键构建、断言，产出 `output\pdstz\` 运行目录（不打包 EXE、不做便携版） | ✅ 已完成 |
| P7 | 验证与验收 | 静态自检 + 运行冒烟 + 无外联/无授权页/技能可用；归档证据 | ✅ 已完成 |
| P8 | workflow-pipeline 补齐 | 复核 7z 中 workflow 管线并提取、跨平台适配、启用 `mcp-workflow` 25 工具 | ✅ 已完成（v1.3） |

> P1–P8 实施记录、产物哈希与验证证据见 §14、§15，以及 `docs/验收记录-2026-12-15.md`。

---

## 5. 去授权 / 去加密改造设计（核心）

### 5.1 现状（为什么必须改）

REBUILD 虽然已无授权运行，但它是**“绕过式直通”**，pdstz 要的是**功能级去除**：

| 层 | REBUILD 现状 | pdstz 目标 |
|---|---|---|
| Electron 主进程 `app.asar/lib/main.js` | `VAULT_ADMISSION_V1` 整段替换为“直通块”：**仍内置 32B universal seed**、设置 `DSH_VAULT_SEED_HEX` / `DSH_VAULT_SEED_P0=1` / `DSH_VAULT_ASSETS`，让 `vault-skills` 解密 `skills.enc` | 替换为**无 seed 直通块**：不注入 seed、不设置 `DSH_VAULT_*`、不引用 `vault-assets`；技能只走明文 `dsh-home/skills` |
| 包内资产 `resources/vault-assets/` | 四件套随包（skills.enc 等） | **不随包、不包含**；`vault-skills` / `vault-fs` 不启用 |
| DRT 后端 `drt-lite.exe` | 三项补丁：`IsActivated` 恒真、`startBeatLoop`→`ret`、内嵌远端地址替换为 `http://localhost:8080/abc` | 保留三项补丁（无源码唯一路径），版本哈希锁定；同时确保不随包 `auth_server.txt` |
| 运行数据 | `auth_server.txt` 删除；模板库 admin 重置 | 同；启动时 DRT 数据目录干净，无远端地址 |
| DRT 前端 | 两处公网隧道地址改为 `window.DSH_PUBLIC_URL || ''` | 保留并验证（`index.html`、`dsh-bridge-fixed3081.js`）；可选：清理“授权认证/entrance”文案与路由 |
| 运行期日志 | `vault.log` 记录直通与 seed | 目标不产生 vault 相关加载；如仍出现，定位并移除 vault 插件引用 |

### 5.2 具体做法

1. **`app.asar/lib/main.js` 最小直通块（新增/改造 `reference/` 下直通源）**
   - 定位仍用既有标记：`/* ===== VAULT_ADMISSION_V1 (` … `/* ===== /VAULT_ADMISSION_V1 ===== */`，区间内保留 `/* === MCP_AUTOWIRE` 起至段尾的既有内容（`ensureMcpPatch` 原样保留）。
   - 新的前缀只提供原区段对外暴露的符号（`applyVaultAdmissionGate` 等）的最小行为：返回 `undefined`、不创建 seed、不设置环境变量、不弹窗、不联网。**不得包含 `DSH_VAULT_SEED_HEX`、`DSH_VAULT_SEED_P0`、`DSH_VAULT_ASSETS`、`__VAULT_BUILTIN_SEED_HEX`、`skills.enc`** 等。
   - 用 `patch-app-asar.mjs` 重打 asar：重算所有 packed 条目 offset、`main.js` size 与 sha256 integrity；自检三件事：`node --check`、roundtrip 字节一致、其余 packed 条目抽样逐字节一致。
   - **实测验证**：启动后 DSH 正常加载，79 技能由 `skill-filesystem` 从 `dsh-home/skills` 提供；日志无 vault 报错或 vault.log 无 seed 记录。
2. **`drt-lite.exe` 补丁（改造 `patch-drt-entrance.mjs` → 建议命名 `patch-drt-noauth.mjs`）**
   - 输入用 `vendor\drt-runtime\drt-lite.exe`（原版 `d5c1a35c…4c52a9`）或其已修补版 `b3f46d2a…4de1edf`；
   - 三项幂等字节改动（沿用已验证偏移，仅适配 v1.7.9）：
     - `0x1224680` 起 6 字节 → `B8 01 00 00 00 C3`（`license.IsActivated` 恒真）；
     - `0x1224ae0` 1 字节 → `C3`（`license.startBeatLoop` 直接 `ret`，不启动心跳 goroutine）；
     - `0x1b2466a` 25 字节 → `http://localhost:8080/abc`（等长替换内嵌默认授权服务器地址，仅回环）；
   - 补丁前后哈希白名单硬校验，不匹配即拒绝；输出保持原文件大小；
   - 构建时从 `vendor\` 复制到 stage 的 `resources\drt-runtime\` 再 patch（不修改 vendor 原件）。
3. **清理 vault 资产与插件引用（先停用、后删除，分步验证）**
   - 不复制 `vault-assets\`（LITE 本身也没有该目录，天然干净）；
   - LITE 的 `dsh-home\profiles\desktop` 与 `resources\dsh-desktop-vault.patch.yml` 含 vault 插件注册/包（`dsh-desktop-vault-skills`、`dsh-desktop-vault-fs`、`seed-credentials.html` 等）。目标：**从 stage 的 `cordis.patch.yml` / profile 注册项中移除 vault 插件条目**；观察启动正常后再考虑删除对应包与页面文件；若移除导致启动失败，退回“禁用加载但保留文件”并记录原因；
   - stage 断言：不存在 `resources\vault-assets\`、`dsh-home\vault-assets\`，不存在 `*.enc`，`main.js` 无 seed/vault 字符串。
4. **运行数据**
   - stage 的 `resources\drt-runtime\data\` 删除 `auth_server.txt`（如 7z/底座带入）并断言不存在；
   - 用 `components\drt-data-template\conversations.db` 覆盖 `data\conversations.db`，执行 `reset-drt-admin.mjs` 保持 `admin / admin123`（**口令保持不变，不改**）；删除 `conversations.db-wal` / `-shm`。
5. **保留的登录（非授权，口令保持不变）**
   - DRT 平台管理员：`admin / admin123`（模板库已重置，构建时不改口令）；
   - DesShell 面板：`admin / Wsn!7Qm2Rt9Lx4`（内存默认值，重启恢复原值）；
   - 两项均在 README 中明确写明，不做参数化、不轮换。
6. **零外联断言**
   - stage 全量扫描（排除运行时依赖目录等噪声后报告）不得出现 `47.108.214.29`；`drt-lite.exe`、`index.html`、`dsh-bridge-fixed3081.js` 单独断言；
   - 运行时 `netstat`/`Get-NetTCPConnection` 无远端授权地址连接；`/api/entrance/status` 返回 `activated:true` 且 `server_base` 为回环。

### 5.3 技能 Windows + Linux 双平台设计

| 项 | 现状 | pdstz 做法 |
|---|---|---|
| 技能文件构成 | 447 文件 / 79 `SKILL.md`；233 md、80 py、2 ps1、1 sh、其余为知识库/样例数据 | 以 Python 脚本为跨平台主路径；md 中平台相关步骤补 Linux 对应命令 |
| Windows 硬编码 | 扫描 80 个 `.py` 仅 4 个含 Windows 线索：`windows-no-bash/scripts/win_fallback.py`、`edge-debug-browser/scripts/stop_edge_debug.py`（Win32）、`fofa-api/scripts/fofa.py`（win32 分支）、`mcp-server-deployment/scripts/spawn_mcp_call.py`（`C:/` 路径） | 统一改为 `pathlib.Path` / `os.environ` / `sys.platform` 分支；保留 Windows 行为并补 Linux 等价实现 |
| 平台脚本 | `infogather/scripts/*.ps1`（2 个）、`github-auth/scripts/gh-env.sh`（1 个） | `infogather` 增加或注明 Linux 等价步骤（Python 脚本可直接跑）；`gh-env.sh` 用 POSIX shell 并给出 Windows 对应写法 |
| 环境变量 | 大量指令使用 `%DSH_HOME%\skills\...` 形式 | 在技能说明/脚本中改为兼容写法（`$DSH_HOME` / `%DSH_HOME%` 并列，Python 用 `os.environ["DSH_HOME"]`）；不改变技能名与目录结构 |
| 验证 | 仅 Windows 实跑 | P7 增加静态检查：`python3 -m py_compile` 全部 80 个脚本；grep 无盘符路径/无未分支的 win32 调用；Linux 侧若有可用环境（WSL/容器）做只读冒烟 |
| 边界 | 宿主是 Windows PE 二进制 | **技能层双平台；整套运行面仍 Windows-only**（`DesRedTeam.exe`、`drt-lite.exe`、`server_winsvc.exe` 无 Linux 版本与源码，不在本工程重建范围）。Linux 下可直接用 `python3` 调用技能脚本与参考 `SKILL.md`，但无法启动 DesRedTeam 宿主 |

---

## 6. 工作分解（WBS）

> 时间估算仅针对工程工作量，不含不可控的二进制行为排障；按 1 人计。

### P0 工程脚手架与迁移（✅ 已完成）
- 创建 `I:\REA\pdstz` 结构化目录；
- 迁移 11 个组件目录、文档、脚本、参考材料；
- 从 7z 提取 `server_winsvc.exe`、`drt-lite.exe` 到 `vendor\`（哈希与 7z 原件一致）；
- 写入新 `README.md`、`MANIFEST.json`、本方案；保留旧 REBUILD 历史记录于 `docs\reference\`。

### P1 基线冻结与输入确认（✅ 已完成，估算 0.5 天）
1. 校验外部输入完好：LITE 关键文件（`DesRedTeam.exe`、`resources\app.asar`、`resources\runtime`、`resources\python`、`dsh-home\bot\state.json`）存在且哈希与旧记录一致；7z 可列目录（路径 `H:\RE_Tools\bin\7-Zip\7z.exe` 或 PATH 中的 `7z`）；**不做 SFX/EXE，无需检查 `7z.sfx`**。
2. 补齐 7z 中尚未落地的必需文件到 stage 或 vendor（逐项核对后决定，例如：`c2\start.bat`、`c2\listeners.json` 已在 `components\c2-panel`；是否需从 7z 取 `resources\drt-runtime\plungs\*.tgz`（`desredteam-dsh-pentest-0.1.0-rc.24`、`dsh-synapse-0.4.1`）与 `drt-runtime\agents`；LITE base 是否已含相同版本）。
3. 生成/校正 `MANIFEST.json`：每条记录 source/target/status/sha256/bytes；`status` ∈ `source | vendored | external-input | excluded | missing | planned`。

### P2 工程脚本适配（✅ 已完成，估算 0.5 天）
1. `scripts\build-package.ps1` → 改为 `build-pdstz.ps1`（保留旧文件名亦可，新文件更清晰）：
   - `$Rebuild` → `$PSScriptRoot` 的父目录（即 `I:\REA\pdstz`）；
   - overlay 映射改为：`components\drt-platform\resources\drt-runtime\web` → `resources\drt-runtime\web`；config、pentrack、c2-deshell、c2-panel（`www`）同理；
   - 删除 `09-vault-assets` overlay 与四件套哈希断言；增加 "stage 不存在 vault-assets" 断言；
   - `components\skills` → `dsh-home\skills`（79 目录 / 79 `SKILL.md` 断言）；
   - `components\drt-data-template\conversations.db` → stage 数据目录，跑 `reset-drt-admin.mjs`；
   - `vendor\drt-runtime\drt-lite.exe` → stage，跑 `patch-drt-entrance.mjs`（改名后脚本）；
   - 从 `vendor\deshell\server_winsvc.exe` 复制到 stage `c2\`，覆盖/确认 7z 提取步骤（或不再重复提取）；
   - 启动器 `scripts\start-pdstz.bat` → stage 根（仅表层品牌；Windows 批处理随宿主保持）；
   - 输出目录 `I:\REA\pdstz\output`，运行目录固定 `output\pdstz\`；**不生成 SFX/EXE**，7z 归档可选；
   - 前置检查：`node`、`7z`、LITE 路径、7z 路径、输出空间；运行前检测端口/进程占用并提示停旧实例。
2. `scripts\patch-app-asar.mjs`：默认 `ASAR` 路径指向 `output\...\resources\app.asar` 或要求显式传参；`PREFIX_FILE` 指向新直通块 `reference\noauth-strip-prefix.js`（新建，见 P3）；`HERE` 下 `_ref` 写回路径改为 `reference\`。
3. `scripts\patch-drt-entrance.mjs`：默认/参数处理沿用；哈希白名单保留原版与最终版（`d5c1a35c…`、`b3f46d2a…`）；如改名，更新 build 脚本调用。
4. `scripts\verify-rebuild.mjs` / `verify-skills-79.mjs` / `reset-drt-admin.mjs`：适配 `I:\REA\pdstz` 新路径与清单字段；`verify-skills-79.mjs` 把“四件套哈希一致”改为“不存在 vault 资产”；`--stage` 默认 `output\pdstz`；脚本内不要硬编码旧 `src\REBUILD`。
5. `scripts\start-REBUILD.bat` → 改写为 `scripts\start-pdstz.bat`：标题/注释/路径/echo 改为 pdstz；去掉“NO-AUTHORIZATION/通用 seed/vault 密文”等描述，改为“无加密无授权”；继续 `DSH_HOME=%~dp0dsh-home`、清 `ELECTRON_RUN_AS_NODE`、跑 `tools\` 修复脚本、起 C2 → 起 DRT → 起 Electron；端口 `8080/43110/8095/8084`；登录提示保留并使用保持不变的账号口令（DRT `admin/admin123`、DesShell `admin/Wsn!7Qm2Rt9Lx4`）。
6. 控制台修复工具 `scripts\src-tools\*` 在 stage 里对应 `tools\*`（旧 LITE base 已有 `tools/`；确认构建时是否覆盖为最新版本）。

### P3 去授权 / 去加密改造（✅ 已完成，估算 1–2 天）
1. 新写 `reference\noauth-strip-prefix.js`：最小无 seed 直通块（不引用 vault/seed/环境变量）；保留原区段中 `MCP_AUTOWIRE` 段。
   - 需先读 `reference\main.extracted.js` 的 `VAULT_ADMISSION_V1` 区间与 `main.stripped.js` 对照，列出对外符号/调用点，确保最小块语法与运行时兼容；
   - 用 `node --check` 与一次构建后的实际启动验证（技能加载、日志无异常）。
2. 构建时应用 `patch-app-asar.mjs`，并断言 `main.js`：含新标记（如 `PDSTZ_NOAUTH_STRIPPED`）、不含 `fetchSeedFromServer`、`verifySeedResponse`、`DSH_VAULT_SEED_HEX`、`DSH_VAULT_ASSETS`、`__VAULT_BUILTIN_SEED_HEX`、`47.108.214.29`。
3. 清理 stage 中 vault 相关：`dsh-home\profiles\desktop\node_modules\dsh-desktop-vault-*`（移除或禁用注册）、`resources\dsh-desktop-vault.patch.yml`、`resources\seed-credentials*`、`dsh-home\vault-assets`（若有）。**分步验证**：先禁注册不删文件 → 启动通过后再删文件；任一失败回退并记录。
4. DRT 补丁：确认 `drt-lite.exe` 字节断言 `0x1224680=b801000000c3`、`0x1224ae0=c3`、无 `47.108.214.29`；`data\auth_server.txt` 不存在。
5. DRT 前端：确认两处远端隧道地址无残留（`index.html`、`dsh-bridge-fixed3081.js`）；可选整理：移除“授权认证”页面/路由/文案（若该页面由 `entrance` 路由提供且不再可达，至少在 UI 隐藏入口；改动前先备份原文件到 `components/drt-platform` 之外或保留 `.bak` 不随包）。
6. 运行时检查脚本/日志：确认没有 `vault.log` 中的 seed 记录、没有向 `47.108.214.29`/远端尝试的连接；如出现，定位调用点。

### P3·5 技能跨平台适配（✅ 已完成，估算 0.5 天，可与 P4 并行）
1. 扫描 79 技能全部 `.py`（80 个）与 `.ps1`/`.sh`，产出平台依赖清单（当前已知 4 个 py + 3 个平台脚本，见 §5.3）；
2. 按 §5.3 规则整改：`pathlib`、`sys.platform` 分支、`os.environ`、兼容 `DSH_HOME` 写法；不改技能名、目录结构和 frontmatter；
3. `python3 -m py_compile` 全量通过；`grep` 无裸盘符路径、无未分支的 win32 依赖；
4. 在 `components\skills` 内保留改动最小化，改动项记录到方案与 README；有 Linux 环境（WSL/容器）则做只读冒烟。

### P4 DesShell 复用集成（✅ 已完成，估算 0.5 天）
1. 组装 stage 的 `c2\`：`components\c2-panel\www`、`start.bat`、`listeners.json`、`说明.txt` + `vendor\deshell\server_winsvc.exe`；
2. 核对 `listeners.json` 端口（旧：panel 8095 / agent 8084）与 C2 启动参数 `-a 127.0.0.1 -p 8095 -ap 8084`；
3. 核对 `components\c2-deshell\resources\desshell\vshell_mcp` 的配置（Bearer token、base URL）指向本机 `127.0.0.1:8095`；按需更新 `run_vshell_mcp.bat` / `server.py` 默认值（避免硬编码旧主机）；
4. 联调：登录面板（`admin / Wsn!7Qm2Rt9Lx4`，**口令保持不变**），确认 `/api/...` 可达；`vshell_mcp` 可列举工具（25 个）；记录实测结果。

### P5 表层品牌 pdstz 化（✅ 已完成，估算 0.5 天）
1. 盘点 `DesRedTeam` / `DesBot` / `drt` 品牌字符串出现的文件（DRT `web/templates/index.html`、`web/static/i18n/*`、`config.yaml`、启动器、脚本 echo、README/方案、输出目录名）；
2. 替换范围（**只做表层**）：
   - 改：启动器名 `start-pdstz.bat`、运行目录/包名 `pdstz`、页面 `<title>` 与窗口标题中的品牌、i18n 品牌文案、README/方案/清单标题、脚本 echo 中的项目名；
   - 不改：`DesRedTeam.exe` 文件名与图标、`app.asar` 内 `productName`、二进制内品牌、`config.yaml` 中非标题类配置键、数据库/种子中的字段；
3. **登录口令保持不变**：DRT `admin / admin123`、DesShell `admin / Wsn!7Qm2Rt9Lx4`，`reset-drt-admin.mjs` 默认口令不变；在 HTML 与 `components\c2-panel\说明.txt` 的账号说明中保留并提供给使用者；
4. 文档同步：`docs\pdstz-复刻方案.md`、`README.md`、`MANIFEST.json` 与实际产物保持一致（README 显著位置标注两项登录口令）。

### P6 构建与产出（✅ 已完成，估算 0.5–1 天）
1. 运行 `build-pdstz.ps1` 直接生成 `output\pdstz\` 运行目录，观察各步骤断言；
2. 静态自检全绿（见 §9）；**不打包 EXE、不做便携版单文件自解压**；7z 归档（`output\pdstz.7z`）仅在需要分发时手动可选生成；
3. 产物记录：记录 `output\pdstz\` 关键文件（`DesRedTeam.exe`、`resources\app.asar`、`drt-lite.exe`、`server_winsvc.exe`、`main.js` 补丁后哈希）到 `MANIFEST.json` 与 README；
4. 清理：构建临时目录按需保留/清理（大文件体积管理，见 §10）；`output\pdstz\` 即最终交付物。

### P7 验证与验收（✅ 已完成，估算 0.5–1 天）
1. **静态自检**：`node scripts\verify-rebuild.mjs`、`node scripts\verify-skills-79.mjs --stage ... --require-package`（适配后）全 PASS；
2. **运行冒烟**（先停旧 REBUILD 实例，再启动 pdstz 包）：
   - 进程：`DesRedTeam.exe`（多进程）、`drt-lite.exe`、`server_winsvc.exe`；
   - 端口：8080 / 43110 / 8095 / 8084 LISTEN；
   - `GET http://127.0.0.1:8080/api/entrance/status` → `activated:true`、`server_base` 回环；
   - `GET http://127.0.0.1:8080/` → 200，无授权页/无弹窗；直接进入主界面；
   - DRT 登录 `admin / admin123` 成功；DesShell 面板 `admin / Wsn!7Qm2Rt9Lx4` 登录成功；
   - 技能：`dsh-home\skills` 79 个被加载（通过 DSH 技能列表或日志确认）；无 vault 报错；
   - 网络：`netstat`/`Get-NetTCPConnection` 无远端 `47.108.214.29` 连接；`drt-lite.exe` 仅 LISTEN 与回环；无心跳周期请求；
   - 日志：`start-pdstz` 输出与 `vault.log`（若存在）无 seed/授权验证内容；
3. **回归**：对照 `docs\DesRedTeam-技术文档及功能实现细节.md` §16.9 / §16.11 的检查清单；
4. **证据留档**：命令输出、端口/接口响应、产物哈希存档到 `docs\`（或 `output\` 旁）；更新 `MANIFEST.json`。

### P8 workflow-pipeline 补齐（✅ 已完成，2026-12-15 v1.3）
- 复核更正：`DRT-DSBOT.7z` 的 `resources\workflow\A线-workflow-pipeline\` 含完整实现（99 条目 / 90 文件），此前“空目录”判断错误；
- 提取为 `components\workflow-pipeline\A线-workflow-pipeline\`（66 文件；剔除 `results\20261108_212953`、历史运行数据文件与 5 个 404 垃圾 `.ts`）；
- 跨平台适配：`mcp_server.py`（`_bg`/`_run` 归一解释器、`_is_running` 分平台、`DESJS_DIR` 环境变量/用户目录、`_cdp_dump_script` 优先 `DSH_HOME`、`workflow_install` 多平台浏览器探测）；`_launcher.py`/`_launch_b.py`/`des.py`/`_bline_waiter.py` 平台分派；5 个脚本去 `D:\Backup` 盘符；修复 `_strings_from_jar.py` 语法错误、`_test_mcp.py` 路径；
- 构建/补丁/校验：`build-pdstz.ps1` overlay + 哈希锁定 + 66/25 断言；`strip-vault-stage.mjs` 启用 `mcp-workflow`；`gen-manifest.mjs`/`verify-rebuild.mjs`/`verify-skills-79.mjs` 同步；
- 验证：构建 25,045 文件；`verify-rebuild.mjs` **100 PASS / 0 FAIL**；`verify-skills-79.mjs --require-package` **19 PASS / 0 FAIL / 0 SKIP**；DSH 启动拉起 `workflow-pipeline/mcp_server.py`，stdio `tools/list` 返回 **25 个 `workflow_*` 工具**、`workflow_status` 正常返回；
- 剩余上游缺口：仅 `dsh-kernel-build-source`（DSH 内核源码）；workflow 三个 exe 为 Windows PE（Linux 下需换等价二进制）；
- 详细记录见 §15 与 `docs\验收记录-2026-12-15.md` §7。

---

## 7. 关键文件改造清单（文件级 checklist）

| 文件（pdstz 内） | 动作 | 具体点 |
|---|---|---|
| `scripts\build-package.ps1` | 重写/另存 `build-pdstz.ps1` | 根目录 `$PSScriptRoot` 上级；映射新组件路径；删 vault 步骤与四件套断言；加“无 vault 资产”断言；复制 `vendor` 二进制；输出 `output\pdstz\`（无 SFX/EXE）；检测 `node`/`7z`/LITE/7z 归档；启动前提示停旧进程 |
| `scripts\start-REBUILD.bat` | 改写并改名 `start-pdstz.bat` | 标题/注释去 REBUILD/vault/seed 描述；路径不变逻辑；`ROOT=%~dp0`；端口与登录提示；确保 `tools\` 存在 |
| `scripts\patch-app-asar.mjs` | 改常量/路径 | `PREFIX_FILE` → 新直通块；`ASAR` 默认路径/参数；临时 check 文件写 `reference\` 或系统临时目录；自检断言新增标记与禁用串 |
| `reference\noauth-strip-prefix.js` | 新建 | 无 seed / 无 vault / 无环境变量的最小直通块；保留 MCP 段；必须 `node --check` |
| `scripts\patch-drt-entrance.mjs` | 改名/适配（可选 `patch-drt-noauth.mjs`） | 偏移/哈希不变；默认参数说明；输出断言；被 build 脚本引用 |
| `scripts\reset-drt-admin.mjs` | 路径参数化，口令固定 | 默认路径改为 stage 数据目录或参数；口令保持 `admin123` 不变 |
| `scripts\verify-rebuild.mjs` | 重写路径/清单字段 | 适配 `components\...`、`vendor\...`、`scripts\...`、`excluded/missing/planned` 状态；删除授权 deferred 旧断言；增加“无 vault/无远端地址/无 seed”断言 |
| `scripts\verify-skills-79.mjs` | 重写路径/断言 | 源码级：skills 79/447/frontmatter/contentHash/模板库/DRT 前端无远端地址；包级：skills 79/无 vault 资产/main.js 无 seed 且无远端地址/drt-lite 两处补丁/运行链路无远端地址；`--stage` 默认 `output\...` |
| `components\drt-platform\...config.yaml` | 检查 | 端口/日志路径；是否有授权相关配置项可去除；演示口令保留不变并记录 |
| `components\drt-platform\...index.html`、`dsh-bridge-fixed3081.js` | 已清除隧道地址，复核 | 搜索 `47.108.214.29`/`9090`/`8079` 应为 0；可选去授权页入口 |
| `components\skills\` | 跨平台适配（P3·5） | 447 文件 / 79 `SKILL.md`；80 个 py 用 `pathlib`/`os.environ`/`sys.platform` 适配 Windows+Linux；4 个 Windows 线索脚本与 2 ps1/1 sh 按 §5.3 处理；打包进 `dsh-home\skills` |
| `components\drt-data-template\conversations.db` | 核对 | admin 口令重置；无远端配置表项 |
| `components\c2-deshell\...\server.py`、`run_vshell_mcp.bat` | 核对配置 | 默认 base URL/token 指向本机 DesShell；无硬编码旧主机 |
| `components\c2-panel\listeners.json`、`start.bat`、`说明.txt` | 核对/品牌 | 端口 8095/8084；说明文案改 pdstz；口令保持 `admin/Wsn!7Qm2Rt9Lx4` |
| `MANIFEST.json` | 维护 | 已由 `gen-manifest.mjs` 生成（`pdstz-rebuild-manifest/v1`）：20 组件（source 13 / vendored 2 / excluded 3 / missing 1 / artifact 1）、`outputs.files` 9 项 + `main_js`、`external_inputs` 2 项；记录 workflow-pipeline 组件与 25 工具已补齐 |
| `README.md` | 维护 | 显著位置写明登录口令保持：DRT `admin/admin123`、DesShell `admin/Wsn!7Qm2Rt9Lx4`；写明不打包 EXE、技能双平台边界 |
| `components\c2-panel\说明.txt`、`start-pdstz.bat` | 核对口令 | 口令保持原值并明示；去掉旧 REBUILD 说明 |

---

## 8. 构建与运行流程（目标态，适配后）

```powershell
# 0) 先停止占用端口的旧实例（如旧 REBUILD 仍在跑）
Get-Process DesRedTeam,drt-lite,server_winsvc -ErrorAction SilentlyContinue | Stop-Process -Force

# 1) 一键构建（P2 适配后的脚本）
powershell -NoProfile -ExecutionPolicy Bypass -File I:\REA\pdstz\scripts\build-pdstz.ps1

# 2) 静态自检（在 pdstz 根）
node I:\REA\pdstz\scripts\verify-rebuild.mjs
node I:\REA\pdstz\scripts\verify-skills-79.mjs --stage I:\REA\pdstz\output\pdstz --require-package

# 3) 运行（直接使用 output\pdstz\，无 EXE/SFX）
I:\REA\pdstz\output\pdstz\start-pdstz.bat
# 浏览器：http://127.0.0.1:8080 （平台） / http://127.0.0.1:8095 （DesShell）
```

> v1.3 已完成态说明：P2–P8 的实际脚本名/路径/命令均已落地并与 §8 一致（`build-pdstz.ps1`、`patch-app-asar.mjs`、`strip-vault-stage.mjs`、`patch-drt-entrance.mjs`、`verify-rebuild.mjs`、`verify-skills-79.mjs`、`gen-manifest.mjs`、`start-pdstz.bat`）；workflow-pipeline 已从 7z 补齐并启用（§15）。实施结果与产物哈希见 §14。

---

## 9. 验收标准（检查清单）

### 9.1 静态/构建产物

| 检查项 | 期望 |
|---|---|
| `verify-rebuild.mjs` | 全 PASS（适配后脚本/清单） |
| `verify-skills-79.mjs --require-package` | 全 PASS、0 SKIP |
| `dsh-home\skills` | 79 目录、79 `SKILL.md`、447 文件 |
| `resources\vault-assets\`、`dsh-home\vault-assets\`、`*.enc` | 不存在 |
| `app.asar/lib/main.js`（或 stage 读取结果） | 含 `PDSTZ_NOAUTH` 标记；`fetchSeedFromServer`/`verifySeedResponse`/`DSH_VAULT_SEED_HEX`/`DSH_VAULT_ASSETS`/`__VAULT_BUILTIN_SEED_HEX`/`47.108.214.29` = 0 |
| `drt-lite.exe` | `0x1224680 = b801000000c3`、`0x1224ae0 = c3`、无 `47.108.214.29`、哈希为 `b3f46d2a…4de1edf` |
| `resources\drt-runtime\data\auth_server.txt` | 不存在 |
| DRT 前端源码/产物 | `index.html`、`dsh-bridge-fixed3081.js` 无远端隧道地址 |
| stage 全包扫描（排除运行时依赖噪声） | 无 `47.108.214.29` |
| `c2\server_winsvc.exe` | 存在，哈希 `c7491d52…103d2`（现有 DesShell 原版） |
| `DesRedTeam.exe` / `resources\app.asar` | 来自 LITE 底座，打包前后哈希不变（app.asar 仅 main.js 补丁导致变化，需记录预期新哈希） |
| 产物 | `output\pdstz\` 运行目录存在（**无 EXE/SFX**）；关键文件哈希写入清单；可选 7z |
| 技能跨平台 | 80 个 py 全部 `python3 -m py_compile` 通过；无裸盘符路径/未分支 win32 依赖；平台脚本按 §5.3 处理 |
| workflow 行为 | **v1.3**：`cordis.patch.yml` 保留并启用 `mcp-workflow`（`serverName: workflow-pipeline`，无 `disabled: true`）；stage `resources\workflow\A线-workflow-pipeline` 含 66 文件；`mcp_server.py` 注册 25 个 `workflow_*` 工具；内核 `workflow` 工具同样可用 |
| 品牌表层 | 页面/窗口标题、启动器名、运行目录名、文档名为 pdstz；`DesRedTeam.exe` 文件名/图标、`app.asar` productName 未改 |
| 文档一致性 | README/方案/清单/脚本用法互相对齐；修改后两份技术文档（若保留）需一致 |

### 9.2 运行态

| 检查项 | 期望 |
|---|---|
| 进程 | `DesRedTeam.exe`（多进程）+ `drt-lite.exe` + `server_winsvc.exe` |
| 端口 | 8080 / 43110 / 8095 / 8084 LISTEN |
| `GET /api/entrance/status` | `activated:true`，`server_base` 为回环（非远端） |
| `GET /` | 200，直接进入主界面，无授权认证页/无弹窗 |
| DRT 登录 | `admin / admin123`（保持不变）成功 |
| DesShell 面板 | `admin / Wsn!7Qm2Rt9Lx4`（保持不变）登录成功；C2 agent 端口可用；`vshell_mcp` 工具可列 |
| 技能 | 79 技能均出现在 DSH 技能加载结果；无 vault 报错/无 seed 记录 |
| 外联 | 无到 `47.108.214.29` 的连接；`drt-lite.exe` 无周期心跳外联 |
| 日志 | `vault.log` 无 `seed=yes`/授权直通记录（目标彻底无 vault 流程）；启动日志无 ERROR 阻断 |

---

## 10. 风险与对策

| 风险 | 影响 | 对策 |
|---|---|---|
| `drt-lite.exe` 补丁偏移仅适配 v1.7.9 | 换版本/换文件即失效或改坏 | 补丁脚本哈希白名单（原版 `d5c1a35c…`、最终 `b3f46d2a…`）不匹配直接拒绝；vendor 保存原版；版本冻结写入清单 |
| `app.asar` 重打破坏 integrity/offset | DSH 启动失败 | 沿用已自检通过的 patch-app-asar 逻辑（roundtrip + 抽样逐字节 + 总大小）；保留打补丁前备份；构建后 `node --check` |
| 移除 vault 插件/资产导致 DSH 启动失败 | 内核无法 boot | 分步：先只改 main.js 直通且不注入 seed → 测；再禁注册；再删文件；每步可回退；保留复现日志 |
| 无 DSH/DRT/DesShell 源码 | 无法源码重建/升级 | 明确边界；二进制 + 补丁哈希锁；把上游源码获取列为外部依赖 |
| workflow 工具链（v1.3 已补齐） | 曾误判归档无实现；若遗漏则 25 个 MCP 工具不可用 | 复核 `7z l -slt` 全量条目，从 `resources\workflow\A线-workflow-pipeline` 提取 66 文件到 `components\workflow-pipeline`，三处哈希锁定 + 25 工具断言；启用 `mcp-workflow` 后运行实测子进程与工具列表通过。Linux 下 exe 需替换等价二进制 |
| 旧实例占用端口/文件 | 构建或启动失败 | 构建前检查端口/进程并提示；stage 每次全新生成到 `output\`；测试前停旧进程 |
| 演示口令/明文凭据留在包内 | 安全风险 | 按用户决策**口令保持不变**并在 README 明示；不再轮换、不做参数化；如需修改另立子项 |
| 体积膨胀（LITE 1.5G + stage） | 磁盘占用 | 不打包 EXE/SFX/7z，只保留 `output\pdstz\` 运行目录；旧 REBUILD `_package` 待停旧实例后清理 |
| 技能 Windows 专属写法 | Linux 下部分技能脚本不可用 | 按 §5.3 逐项整改并 `py_compile`；宿主二进制仍 Windows-only，README 如实说明 |
| `reg.exe` 沙箱拦截 | 仅影响旧 vault 指纹采集 | pdstz 不含 vault，无需 `reg.exe`；若底层插件仍调用，确认 catch 不影响启动 |
| Windows 路径/中文/编码 | 脚本编码或路径错误 | PowerShell 脚本用 UTF-8；避开中文目录名在 stage 中；统一 `$PSScriptRoot` 相对路径 |

---

## 11. 排期与工作量估算

| 阶段 | 估算 | 实际状态 | 备注 |
|---|---:|---|---|
| P0 迁移 | — | ✅ 已完成 | 本轮完成 |
| P1 基线冻结 | 0.5 天 | ✅ 已完成 | 核对哈希/输入/清单 |
| P2 脚本适配 | 0.5 天 | ✅ 已完成 | 路径、名称、断言 |
| P3 去授权/去加密 | 1–2 天 | ✅ 已完成 | 核心；已实测启动 |
| P3·5 技能双平台 | 0.5 天 | ✅ 已完成 | 4 个 Windows 线索 py + 3 个平台脚本 + 80 py 校验 |
| P4 DesShell 集成 | 0.5 天 | ✅ 已完成 | 复用现有，联调通过 |
| P5 表层品牌 | 0.5 天 | ✅ 已完成 | 启动器/标题/包名/文档；口令不变 |
| P6 构建产出 | 0.5–1 天 | ✅ 已完成 | 端到端产出 `output\pdstz\`（无 EXE/SFX） |
| P7 验证验收 | 0.5–1 天 | ✅ 已完成 | 静态 80+18 项全绿 + 运行冒烟 + 证据归档 |
| **合计** | **约 4.5–6.5 人天** | **P0–P8 全部完成** | 不含上游源码补齐 |

---

## 12. 本轮迁移记录（2026-12-15，已完成）

- 新建 `I:\REA\pdstz`（`docs/components/scripts/vendor/reference/output` 六个目录）。
- 迁移组件（11 个）：`02-drt-platform`→`components\drt-platform`、`03-pentrack`→`components\pentrack`、`04-c2-deshell`→`components\c2-deshell`、`06-team-seed`→`components\team-seed`、`10-plaintext-skills`→`components\skills`、`11-drt-data-template`→`components\drt-data-template`、`c2`→`components\c2-panel`、`resources`→`components\resources`；`src\04-ds-bot-plugin`→`components\ds-bot`、`src\08-plugin-work`→`components\plugin-work`、`src\07-runtime-baseline-20261119`→`components\runtime-baseline`。
- 迁移文档：`09-docs\*` → `docs\`；根目录 `DesRedTeam-技术文档及功能实现细节.md` 同哈希副本移入 `docs\reference\`；旧 REBUILD `README.md`、`README-CLEAN.md` 移入 `docs\reference\`。
- 迁移脚本：旧 REBUILD 的 `build-package.ps1`、`patch-app-asar.mjs`、`patch-drt-entrance.mjs`、`reset-drt-admin.mjs`、`verify-rebuild.mjs`、`verify-skills-79.mjs`、`compare-lite.mjs`、`runtime-smoke.mjs`、`start-REBUILD.bat`、`precheck-install.ps1`、`VERSION-DSBOT.txt` + `src\tools\` 三件套 → `scripts\`（均为旧路径版本，待 P2 适配）。
- 迁移参考：`_ref` 中 `drt-lite.exe.orig`、`main.extracted.js`、`main.stripped.js`、`vault-strip-prefix.js`、`dsh-desktop-host.js`、`dsh-skill-index.js`、`home-paths.js`、`skill-fs-index.js` → `reference\`；`login*.json`、`drt.cookies`、`r.json`、`screen*.png`、`drt-init\` 未迁移。
- 提取二进制：`DRT-DSBOT.7z` 的 `c2\server_winsvc.exe` → `vendor\deshell\`（34,767,360 B，sha256 `c7491d52c89a331772308bd7a7e23fc24b65c37855fa974d3149302ef15103d2`）；`resources\drt-runtime\drt-lite.exe` → `vendor\drt-runtime\`（46,198,784 B，sha256 `d5c1a35ca8babd78e480a427258532d317293a6a69c7917fd6f229a7604c52a9`，与 `reference\drt-lite.exe.orig` 一致）。
- 未迁移：`09-vault-assets\`、`export-vault-skills\`、`08-authorization\`、`_package\`（运行中的旧实例）及 `_ref` 敏感/重复文件。
- 核对：79 技能目录 / 79 `SKILL.md` / 447 文件；`components\drt-platform` 80 文件；`components\c2-panel` 699 文件；`components\pentrack` 66 文件；`components\ds-bot` 2,790 文件；`components\resources` 2,795 文件；`components\runtime-baseline` 2,833 文件。

---

## 13. 已确认决策与执行结论（2026-12-15）

### 13.1 第一轮已确认（用户答复）

1. **品牌替换深度**：只改启动器、页面/窗口标题、包名、文档与产物名；`DesRedTeam.exe` 文件名/图标、`app.asar` 内 `productName` 不改。源码级复刻：有源码的组件直接改源码，无源码二进制仅最小补丁。
2. **技能平台**：技能支持 Windows + Linux（按 §5.3 适配并在 README 说明宿主仍 Windows-only）。
3. **交付形态**：不打包成 EXE、不做便携版单文件自解压；直接产出运行目录 `output\pdstz\`。
4. **登录口令**：保持不变 —— DRT `admin / admin123`，DesShell `admin / Wsn!7Qm2Rt9Lx4`；在 README 中说明。
5. **workflow 工具链**：~~完整版归档同样没有实现文件；按完整版实现 = 保留同构 `mcp-workflow` 注册条目，pdstz 首版明确不含 `workflow_*` 25 个工具；内核通用 `workflow` 工具保留。~~ **v1.3 复核更正**：7z 中 `resources\workflow\A线-workflow-pipeline\` 实际有完整管线（99 条目 / 90 文件），已提取 66 文件为 `components\workflow-pipeline`，启用 `mcp-workflow`，25 个 `workflow_*` 工具可用（§15）。

### 13.2 第二轮已确认并执行（2026-12-15，原“剩余待确认”三项已关闭）

| 原待确认项 | 用户确认结论 | 执行结果 |
|---|---|---|
| 旧 REBUILD 运行实例是否允许停掉 | **`DesRedTeam-REBUILD` 已停止** | 已确认无旧实例占用 8080/43110/8095/8084；构建与运行冒烟期间仅 pdstz 三进程 |
| `mcp-workflow` 启动报错时是否允许 stage 置 `disabled: true` | **允许**（保留条目） | 当时执行：`strip-vault-stage.mjs` 曾插入 `disabled: true`。**v1.3 更正**：复核到完整 workflow 管线后改为**移除 `disabled: true` 并启用**（保留 `serverName: workflow-pipeline`，条目结构与完整版一致），运行实测 DSH 拉起 `mcp_server.py` 且 25 工具可列 |
| Linux 侧是否需 WSL/容器实跑 | **只做 `py_compile` + 静态检查** | 80 个 `.py` 用 `python3` 编译全通过；2 个 `.ps1` PowerShell AST 解析通过；`gh-env.sh` `bash -n` 通过；未做 WSL/容器实跑（如实记录） |

---

## 14. P1–P7 实施记录与产物（2026-12-15）

### 14.1 实施结果概览

| 阶段 | 落地内容 | 结果 |
|---|---|---|
| P1 基线冻结 | 校验 LITE 底座关键哈希（`DesRedTeam.exe df09fd8d…f2ffd1`、原始 `app.asar 37554cd7…1890`、`python.exe 1a078825…9af5`、`state.json fa780b7b…a29d`、`version 3e1e0322…29a1`）与 7z 归档哈希（`37769440298a42ad…e7627`）；重写 `MANIFEST.json`（schema `pdstz-rebuild-manifest/v1`，20 个组件：12 source / 2 vendored / 3 excluded / 2 missing / 1 artifact），外部输入记录于 `external_inputs` | ✅ |
| P2 脚本适配 | 新增 `scripts/build-pdstz.ps1`、`strip-vault-stage.mjs`、`gen-manifest.mjs`、`start-pdstz.bat`；重写 `patch-app-asar.mjs`、`verify-rebuild.mjs`、`verify-skills-79.mjs`；删除旧 `build-package.ps1`、`start-REBUILD.bat` 与临时 probe/日志 | ✅ |
| P3 去授权/去加密 | 新 `reference/noauth-strip-prefix.js`（标记 `PDSTZ_NOAUTH_STRIPPED`）替换 `VAULT_ADMISSION_V1` 区段；启动钩子改 `PDSTZ_NOAUTH_HOOK`（仅 `startDrt` + `ensureMcpPatch`）；删除 `DSH_VAULT_SEED_HEX`/`_P0`/`DSH_VAULT_ASSETS` 注入与 `_vault*` 导入；`strip-vault-stage.mjs` 删除 `vault-skills` 注册、`vault-assets`、`dsh-desktop-vault.patch.yml`、`seed-credentials*`、`agent-presets/dsh-secure`、`node_modules/dsh-desktop-vault-{fs,skills}`、`logs/vault.log`；`10.10.1.157` → `127.0.0.1`；`drt-lite.exe` 三项补丁（v1.3：`mcp-workflow` 改为保留并启用） | ✅ |
| P3·5 技能双平台 | 适配 4 个含 Windows 线索脚本 + 2 个 `.ps1` + `gh-env.sh`；80 `.py` 编译通过、447 文件不变、79 `SKILL.md` 不变；`contentHash = fbb96eb043481cd3c5c4cc38cce467f25dfb34a51d5695bb89ccd8bc5f88f4f1` | ✅ |
| P4 DesShell 复用 | `server_winsvc.exe` 原版二进制 + `c2/www` 面板 + `vshell_mcp`；`server.py` 默认 `VSHELL_URL=http://127.0.0.1:8095`，新增 `VSHELL_DESHELL_USER/PASS` 登录换取 Bearer session token；实测 25 个 `vshell_*` 工具并成功调用 `vshell_list_listeners` | ✅ |
| P5 表层品牌 | `components/drt-platform` 的 `web` 与 `config.yaml` 中 `DesRedTeam` → `pdstz`（14 文件 / 52 处，含 `<title>pdstz</title>`、品牌 wordmark、i18n、entrance 文案）；启动器 `start-pdstz.bat`；运行目录 `output\pdstz`；`DesRedTeam.exe` 文件名/图标与 `app.asar` `productName` 不改 | ✅ |
| P6 构建产出 | `output\pdstz\` 共 25,045 文件（含 workflow-pipeline 66 文件）；无 EXE/SFX/便携版；`MANIFEST.json.outputs` 记录关键产物哈希（9 文件）与 `main_js` 标记 | ✅ |
| P7 验证验收 | `verify-rebuild.mjs` **100 PASS / 0 FAIL**，verdict `PDSTZ-OK（工程完整，无授权无加密，产物已构建）`；`verify-skills-79.mjs --require-package` **19 PASS / 0 FAIL / 0 SKIP**；运行冒烟通过（含 mcp-workflow 25 工具，见 `docs/验收记录-2026-12-15.md`） | ✅ |
| P8 workflow 补齐 | 7z 复核 → 提取 66 文件 → 跨平台适配 → overlay/哈希锁/25 工具断言 → 启用 `mcp-workflow` → 运行实测子进程 + stdio 25 工具 | ✅ |

### 14.2 产物哈希（`MANIFEST.json.outputs`）

| 产物（相对 `output/pdstz`） | 字节 | sha256 |
|---|---:|---|
| `DesRedTeam.exe` | 246,301,696 | `df09fd8df7a5c394efcce146bce2a82d8b09d382b6bafdb2c9afb53684f2ffd1` |
| `resources/app.asar` | 182,164,926 | `39a1853625124d092e15dbe20ee2daf73ee89a35c7543ab2873f65d63f2feb2b` |
| `resources/drt-runtime/drt-lite.exe` | 46,198,784 | `b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231` |
| `resources/drt-runtime/data/conversations.db` | 851,968 | `9b0752f5da1c1737b9f5a95f3d9f65350e1aa57f69a03206bb22196655d94693` |
| `c2/server_winsvc.exe` | 34,767,360 | `c7491d52c89a331772308bd7a7e23fc24b65c37855fa974d3149302ef15103d2` |
| `start-pdstz.bat` | 2,849 | `3ccbe0c618883675f9ce84ccbe6ae19c20cd6e30d46e57a3b6eef09e8882fb26` |
| `dsh-home/profiles/desktop/cordis.patch.yml` | 32,587 | `733ba3d20bb3444cdf1e13590fd694477f138c6a1c4694f575148befe0d189c3` |
| `resources/workflow/A线-workflow-pipeline/mcp_server.py` | 92,038 | `0199ae37e9a47eb3de4157818b09fcb045f8184bb15477687d613bdb4bbbc2e4` |
| `resources/workflow/A线-workflow-pipeline/fs.exe` | 18,679,808 | `5b7dd1b5077a30cff2b07fa39d51391e3e8ee0c0c924e9b6d366a37d5e610420` |
| `app.asar` 内 `lib/main.js` | 535,246 | `19eef90aab846e3af1d708d7d4fde13b6cd31b6a10e8e74858657a0c5866c16c`（`PDSTZ_NOAUTH_STRIPPED` 标记 = true） |

### 14.3 改造要点补充（实施中定位的问题与处理）

1. **直通块符号完整性**：`main.js` 的 MCP 段依赖 `execFileSync`、`runtime`、`drtWorkDirectory`。首版仅提供 `applyVaultAdmissionGate` 等导致启动报 `[mcp] 装配失败: drtWorkDirectory is not defined`；在 `noauth-strip-prefix.js` 补 `const execFileSync = _vaultExecFileSync; let drtWorkDirectory;` 与 `runtime = vaultRuntime` 后正常。
2. **`cordis.patch.yml` vault 残留**：存在含 `vault` 的乱码注释行导致 `dsh-desktop-vault` 子串断言失败，`strip-vault-stage.mjs` 增加删除含 `vault` 注释行后通过。
3. **`.enc` 扫描误报**：初次把 Python Tcl 系统文件（`ascii.enc` 等）当作 vault 密文；`strip-vault-stage.mjs`、`verify-rebuild.mjs`、`verify-skills-79.mjs` 统一改为仅匹配 `skills.enc` / `preset.enc` / `mcp.enc`。
4. **PowerShell 编码**：`build-pdstz.ps1` 与 `infogather_dns.ps1` 含中文路径/字符串，统一保存为 UTF-8 BOM，避免 Windows PowerShell 5.1 CodePage 解析乱码（曾致 `c2-panel file missing: 璇存槑.txt`）。`.bat` 使用 CRLF。
5. **`win_fallback.py` 平台判断**：原 `os.sep == "\\\\"` 判断错误，改为 `if os.sep == "\\":`。
6. **`infogather_dns.ps1` 语法**：原 `foreach ($line in $lines = ...)` 语法错误，改为先查 `$lines` 再遍历；AST 解析通过。
7. **旧运行残留（未清理，如实记录）**：
   - `output\pdstz\resources\python\requirements-vault.txt` 为 LITE 自带依赖说明文件（非密文）；
   - 用户目录 `%APPDATA%\@deepseek-ai\dsh-desktop\logs\vault.log` 与空目录 `harness\vault-assets` 为旧 REBUILD 运行遗留，本次 pdstz 运行未写入（时间戳未更新），未做删除。

---

## 15. P8：workflow-pipeline 复核与补齐（v1.3，2026-12-15）

### 15.1 复核更正

- 此前判定“完整版归档无 workflow 实现”源于只读了 `7z l` 的首行目录项；用 `7z l -slt` 全量列出后确认 `DRT-DSBOT.7z` 中 `resources\workflow\A线-workflow-pipeline\` 共 **99 条目 / 90 文件**：
  - `mcp_server.py` 88,751 B（原版）→ 注册 **25 个 `workflow_*` 工具**；
  - `fs.exe` 18,679,808 B（fscan 改名）、`spray.exe` 6,145,024 B、`ehole.exe` 11,501,568 B、`finger.json` 4,507,263 B、`dirv2.txt` 14,169 B、`config.json`；
  - 56 个 `.py`（`des.py`、`_launcher.py`、`_launch_b.py`、`bline.py`、`_bline_*.py`、`fetch-js.py`、`route-scan.py`、`uri-extract.py`、`param-fuzz.py`、`local-brute.py`、`attack_summary.py` 等）+ `.bat`；
  - 历史测试产物：`results\20261108_212953\{01_fscan,02_urls,03_spray,04_ehole,05_final}\*`、`url.txt`/`url.txt.stat`/`ip.txt`/`result.txt`/`res.json`/`filtered_targets.txt`/`_fscan_urls.txt`/`_http_urls.txt`/`_des_target.txt`/`_bline_epoch.json`（均针对 `127.0.0.1` 的旧测试数据）；
  - 5 个 162 B 的神秘 `.ts`（`admin_routes.ts` 等）实为 nginx 404 HTML 垃圾。
- 工具清单（25）：`workflow_bline_entry`、`workflow_scan_a`、`workflow_launch_b`、`workflow_attack`、`workflow_status`、`workflow_check`、`workflow_poll`、`workflow_candidates`、`workflow_summary`、`workflow_plan`、`workflow_desjs`、`workflow_brute`、`workflow_fuzz`、`workflow_extract`、`workflow_browse`、`workflow_harvest_bline`、`workflow_assign_agent`、`workflow_mark_browsed`、`workflow_browse_init`、`workflow_browse_next`、`workflow_browse_status`、`workflow_install`、`workflow_engage`、`workflow_test`、`workflow_log`。

### 15.2 组件化与取舍

- 新组件 `components\workflow-pipeline\A线-workflow-pipeline\` —— **66 文件**（90 - 10 个历史运行数据/结果集 - 5 个 `.ts` - results 目录内 9 文件 = 66），`results\` 保留空目录；
- `MANIFEST.json`：新增 `workflow-pipeline`（source，66 文件，key_files 6 个哈希），删除原 `workflow-toolchain-source`（missing）；组件计数 source 13 / vendored 2 / excluded 3 / missing 1 / artifact 1；
- 哈希锁（`build-pdstz.ps1`、`verify-rebuild.mjs`、`verify-skills-79.mjs` 三处一致）：
  - `mcp_server.py` `0199ae37e9a47eb3de4157818b09fcb045f8184bb15477687d613bdb4bbbc2e4`
  - `fs.exe` `5b7dd1b5077a30cff2b07fa39d51391e3e8ee0c0c924e9b6d366a37d5e610420`
  - `spray.exe` `8e43cf72b24bc3f7c804c0472b661a4e2cd4f4eff540ed0d2aa979ca29532518`
  - `ehole.exe` `7b5817ddc922b552e94c7d9115162be7ec854a5c02bdde5cafc05bbc4b02add6`
  - `finger.json` `e06612ca979accb09e22c41542cf4bd3b7743f46bb22089fd17af14f184d965e`
  - `dirv2.txt` `b902825651d08fce39c6b4e0764120627290be46362f13e219be49aafda46021`

### 15.3 跨平台适配

| 范围 | 改动 |
|---|---|
| `mcp_server.py` | `DESJS_DIR = env or ~/Downloads/desjs_auto`；`_PYQ`/`_norm_cmd` 将命令内裸 `python`/`pip` 归一为当前解释器；`_bg` Windows 新控制台 / POSIX `start_new_session`；`_is_running` POSIX `ps` 分支；`_check_desjs` 去盘符；`_bline_schedule_hint` 用 `_PYQ`；`workflow_install` 跨平台浏览器探测 + POSIX `des` 包装 + PATH 步骤分平台；`_cdp_dump_script` 优先 `DSH_HOME\skills` |
| `_launcher.py` / `_launch_b.py` / `des.py` / `_bline_waiter.py` | `os.system('start …')`、`taskkill`、`tasklist`、`CREATE_NO_WINDOW`、`CREATE_NEW_CONSOLE` 均按 `os.name` 分派；POSIX 用 `subprocess.Popen(start_new_session=True)` / `ps` / `pkill` |
| `attack_summary.py` / `desjs_analyze.py` / `read_desjs.py` / `_attack_plan.py` | `DESJS_DIR`/`DOWNLOADS` 去 `D:\Backup\Downloads\desjs_auto`，统一 `DESJS_DIR` 环境变量 / `~/Downloads/desjs_auto` |
| `_strings_from_jar.py` | 修复第 73 行括号缺失导致 `py_compile` 失败；Docker API 改 `DOCKER_API_BASE`（默认 `http://127.0.0.1:2375`） |
| 19 个 Docker/RCE 辅助脚本（`_check_redis.py`/`_check_ssh.py`/`_docker_pwn*.py`/`_explore_shield.py`/`_extract_*.py`/`_find_apis.py`/`_install_ssh*.py`/`_redis_*.py`/`_star_rce*.py`） | 去硬编码局域网地址：`BASE` 改 `os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")`，`HTTPConnection` 改 `127.0.0.1`；`_parse_swagger.py` 默认地址改 `127.0.0.1` |
| `_test_mcp.py` | 路径改同目录 `mcp_server.py`（去 `C:\Users\Administrator\...`） |

### 15.4 构建/补丁/校验同步

- `build-pdstz.ps1`：前置检查（`mcp_server.py`/`fs.exe`/`spray.exe`/`ehole.exe`）；workflow 组件哈希锁 + 25 `@mcp.tool()` 断言；overlay `components\workflow-pipeline\A线-workflow-pipeline` → `resources\workflow\A线-workflow-pipeline`；stage 必须存在 8 个文件；不得存在历史运行数据；`results` 为空；`cordis.patch.yml` 的 `mcp-workflow` 保留、含 `serverName: workflow-pipeline`、无 `disabled: true`；stage workflow 文件数 = 66。
- `strip-vault-stage.mjs`：`mcp-workflow` 由插入 `disabled: true` 改为**移除 `disabled: true`**（保留条目/配置），断言无 `disabled: true` 且保留 `serverName: workflow-pipeline`。
- `gen-manifest.mjs`：新增 workflow-pipeline 组件；`decisions.workflow` 更新；`outputs.files` 增 `mcp_server.py` 与 `fs.exe`（共 9 项）。
- `verify-rebuild.mjs`：新增 10 项 workflow 检查 → 合计 **100 PASS / 0 FAIL**；`verify-skills-79.mjs`：新增 workflow 包级检查并把 `cordis` 断言改为启用 → 合计 **19 PASS / 0 FAIL / 0 SKIP**。

### 15.5 验证结果（详见验收记录 §7）

- 构建：`output\pdstz\` **25,045 文件**；stage workflow 66 文件，`results` 空；
- 静态：100/0 与 19/0/0；`cordis.patch.yml` 32,587 B sha256 `733ba3d2…f189c3`（`mcp-workflow` 启用）；
- 运行冒烟（三进程后台 + 结果验证后全部终止）：
  - 端口 8080 / 43110 / 8095 / 8084 LISTEN；`/api/entrance/status` → `activated:true`、`server_base=http://localhost:8080/abc`；DRT `/` 200；DesShell `/` 200；DSH 无 token 401；
  - DSH 日志：`[pdstz-hook] startDrt` → `[mcp] Python 探测命中` → `ensureMcpPatch 完成` → `dsh web: http://127.0.0.1:43110/?token=…`，无装配失败；
  - `Get-CimInstance Win32_Process`：内置 Python 3.12.8（mcp 1.28.1）子进程包含 `resources/workflow/A线-workflow-pipeline/mcp_server.py`（PID 30240）；
  - 独立 stdio 测试：`initialize` → `workflow-pipeline` 1.28.1；`tools/list` → 25 个 `workflow_*` 工具；`tools/call workflow_status` → JSON 正常（无历史数据残留）；
- 收尾：终止全部进程、清理 `output\_smoke` 与 `_tmp_wf`；复跑校验仍为 100/19 全绿。

### 15.6 遗留说明

- `fs.exe`/`spray.exe`/`ehole.exe` 为 Windows PE；Linux 下 Python 层与 MCP 可运行，A 线实际扫描需用 Linux 等价工具替换或 Wine；
- 管线保留原完整版的渗透辅助脚本（`_docker_pwn*.py`、`_redis_exec.py`、`_star_rce*.py` 等），属既有功能实现；其中 19 个辅助脚本的 Docker API 端点由硬编码 `http://192.168.1.5:2375` 改为 `os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")`，`_star_rce*.py` 的 `HTTPConnection`/`_parse_swagger.py` 默认地址同步改为 `127.0.0.1`（可用环境变量或命令行参数覆盖），不再携带局域网地址；容器 ID 等历史样例备注保留；
- DSH 内核源码缺口已由 §16 的 P8b 补齐；DRT Go / DesShell Go 后端仍无源码。

---

## 16. P8b：DSH 内核上游源码补齐（2026-12-16）

### 16.1 补齐范围

| 项 | 结论 |
|---|---|
| 上游 | `github.com/deepseek-ai/deepseek-harness`，tag `dsh-v0.2.1-rc.2`，轻量 tag commit `687f282e8625c6b8d11ff58211a90524be2e4317` |
| 快照 | `components/dsh-kernel-source/deepseek-harness-0.2.1-rc.2.tar.gz`（34 MB，sha256 `dec9f36f…5690`） |
| 第一方包 | 306 个包全部与发行包 `app.asar` 内包名匹配；其中 295 个此前只有编译产物，补齐 TS 源码；0 `.d.ts` / 0 sourcemap 的发行缺口保留 |
| 版本 | 与 `app.asar:dsh/desktop-runtime.json` 一致：`0.2.1-rc.2` / hostProtocolVersion 4 / node 24.21.0 / pnpm 11.28.5 |
| 构建依赖 | `pnpm install --frozen-lockfile` → `npm run build:lib:host`（含 desktop `bundle`）；需要 git HEAD 提供 `dshBuildCommit`，离线快照用本地 commit，因此与原包的 `dshBuildDirty=true` 差异不伪造 |

### 16.2 内核接线差异（上游纯净 main.js → pdstz main.js）

| # | 注入 | 来源 / 作用 |
|---|---|---|
| 1 | 预置段 | `reference/drt-launch.region.js`：`findPreferredPort`(8080 优先) / `prepareWorkCopy` / `dsh-port.json` 桥 / `startDrt()` / `stopDrt()` |
| 2 | MCP | `reference/mcp-passthrough.section.js`：不再用 `ensureMcpPatch` 重写 `cordis.patch.yml`，保留随包配置中的 `mcp-workflow` 等全部条目 |
| 3 | 环境 | 宿主子进程 profile 隔离到 `dsh-home/profiles/desktop`，并注入 `DSH_HOME` / `DSH_PYTHON` / `DSH_PENTRACK_DIR` / `DSH_PENTRACK_DB` / `DSH_PLATFORM_DB` / `DSH_DRT_URL`（`!!js` 配置解析依赖） |
| 4 | 启动钩子 | `async start()` 内 `PDSTZ_NOAUTH_HOOK`：`await startDrt()` + `ensureMcpPatch()`，异常不阻断 |
| 5 | 导航 | `enterWorkspace` 的 `navigateMain(applicationUrl)` 改为 `navigateMain(await startDrt().catch(...) ?? applicationUrl)`，失败回退上游 URL |

上游源码本身不含 `VAULT_ADMISSION_V1`；`patch-app-asar.mjs --upstream-main=` 只注入上述 pdstz 接线与 `PDSTZ_NOAUTH_STRIPPED` 标记，其余 16,624 个 packed 条目字节原样搬运，只重算 `lib/main.js` 的 offset / size / SHA256 integrity。禁用串清单（`DSH_VAULT_*`、`skills.enc`、`47.108.214.29`、`VAULT_ADMISSION_HOOK` 等）全为 0，`node --check` 通过。

### 16.3 验证结果

- 构建：`output/pdstz/` 25,048 文件；`app.asar` 182,156,156 B；`main.js` 526,476 B sha256 `ab49d0bb8282b02c…`；
- 静态：`verify-rebuild.mjs` **106 PASS / 0 FAIL**（missing 组件归零）、`verify-skills-79.mjs --require-package` **19 PASS / 0 FAIL / 0 SKIP**；
- 运行：8080 `/api/entrance/status` → `activated:true`；8095/8084 就绪；上游内核日志出现 `[pdstz-hook] startDrt -> http://127.0.0.1:8080/`、`[mcp] 使用随包 cordis.patch.yml（含 mcp-workflow），跳过自动装配`、`dsh web: http://127.0.0.1:43110/?token=…`；带 token + cookie 访问 43110 返回 200；独立 stdio `tools/list` 返回 25 个工具；
- 清洁：测试进程已全部终止；`app.asar productName`、登录口令、`dshBuildDirty` 均按决策保留现状。

### 16.4 复现命令

```bash
node scripts/build-dsh-kernel.mjs --force   # 可选：从快照重新构建 main.js
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-pdstz.ps1
node scripts/gen-manifest.mjs && node scripts/verify-rebuild.mjs && node scripts/verify-skills-79.mjs --require-package
```

## 17. P9 — Web 前端上游源码补齐（2026-12-16）

### 17.1 源码清单

`:43110` 的 Web 界面源码与 P8b 快照同源（同一份 34 MB tar）：

| 路径 | 作用 |
|---|---|
| `apps/web/` | Vite/React 浏览器入口（`index.html`、`vite.config.ts`、`src/main.ts`、`src/preview.ts`） |
| `packages/client/web`、`packages/client/ui-*`（66 个包） | 会话/聊天/设置/插件等界面组件；`ui-theme` 提供 `brand-font.css` |
| `packages/bundle/web-app/` | `dsh web` 的服务端装配，`src/index.ts` 加载 `dsh-web-frontend/dist/index.html` |

tar 中相关 `.ts/.tsx/.css/.html` 源文件约 2,251 个。端口 43110 来自 pdstz 阶段配置 `dsh-home/profiles/desktop/cordis.patch.yml` 的 `webserver.port`，非上游硬编码。

### 17.2 构建与入 asar

- `scripts/build-dsh-web.mjs`：校验快照哈希 →（可选解压）→ `pnpm install --frozen-lockfile` → `npm run build:lib:client` → `DSH_CLIENT_TITLE=DeepSeek Harness pnpm --filter @deepseek-ai/dsh-web-frontend run build` → 按包 `files` 规则排除 `*.map` / `preview.html` / `preview/` → 写 `prebuilt/web-frontend-dist/` 与逐文件哈希清单。
- `scripts/patch-web-dist.mjs`：读 asar 中 `dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist`，与源码产物逐文件 SHA256 比较；一致则 no-op，不一致则替换子树、重算所有 packed 条目 offset/integrity，并做标题/入口/禁用串/roundtrip 自检。
- `build-pdstz.ps1` 新增参数 `-DshWebDist`，在 `patch-app-asar.mjs` 之后执行 `7b/10` 步骤。

### 17.3 验证结论

- 源码构建 dist：**90 文件 / 5,357,686 B / `distSha256 eb77f9a86b87ce7963672773c61bb2338ee165e4239738c19bd016e52d09284f`**；与 LITE `app.asar` 内 dist 逐文件 SHA256 **90/90 完全一致**，因此 P9 不改变 `app.asar` 最终字节（仍为 `ae2c715d…`，182,156,156 B）。
- 静态：新增组件 `dsh-web-frontend-build-source`，`outputs.web_dist.matchesSource=true`；`verify-rebuild.mjs` **113 PASS / 0 FAIL**，`verify-skills-79.mjs` **19 PASS / 0 FAIL / 0 SKIP**；21 组件中 source 15 / vendored 2 / excluded 3 / missing 0 / artifact 1。
- 运行：8080 `:activated:true`、8095/8084 就绪；Electron 日志打印 `dsh web: http://127.0.0.1:43110/?token=…`；运行期 `GET /assets/index-CN7NIWNw.js` HTTP 200 且 sha256 与源码构建产物一致（`4bc914bf…f1a9a5`）；MCP `tools/list` 25 个 `workflow_*` 工具。自动化终端中 Electron 后续被安全策略拦截 `reg.exe` 而退出，因此本轮未重跑带 token 的首页 200（P8b 轮已验证）；测试进程与端口已清理。

## 18. 源码复刻范围盘点与清单口径修正（2026-12-16）

- 新增 [`docs/源码复刻范围与缺口盘点.md`](源码复刻范围与缺口盘点.md)：按「能否从源码重建」真实口径盘点仍未复刻的部分，详见该文档。摘要：4 类完全无源码二进制（DRT / DesShell 两个 Go 后端、workflow 三扫描器、Electron 壳）、2 类有源码但未接入源码级构建链（DSH 其余约 349 个第一方包、C2 面板前端）、3 项刻意排除、433 个正常运行时依赖二进制。
- `c2-panel` 清单状态由 `source` 更正为 `vendored`：其 `www/` 为 657 个 hash 命名 JS + 32 CSS 的编译产物，无 `.vue`/`.ts`/`.tsx` 源码，7z 与 `src/` 原始树均不存在源码，不符合 `source` 定义。
- `MANIFEST.json` 组件统计口径更新为 **source 14 / vendored 3 / excluded 3 / artifact 1 / missing 0**（§17.3 中的 source 15 / vendored 2 为 P9 当时口径，保留为历史陈述）。自检 `verify-rebuild.mjs` 113 PASS / 0 FAIL、`verify-skills-79.mjs` 19 PASS / 0 FAIL / 0 SKIP，判定 `PDSTZ-OK`，产物字节未变。

