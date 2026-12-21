# pdstz · 复刻工程工作区

> 创建：2026-12-15 · 定位：以 DesRedTeam / DesBot 现有资产为基础，重组一个**无加密、无授权**的可运行项目 `pdstz`
> 当前状态：**复刻完成（含 P8 workflow 管线补齐 + P8b DSH 内核源码 + P9 Web 前端源码补齐 + 单文件 pdstz.exe 打包与 4 项启动/连通修复 + 黑窗隐藏修复）**——运行目录 `output\pdstz\`（25,049 文件）与单文件 `output\pdstz.exe`（451 MiB，sha256 `4026184c…a5065e`）均已构建，双击可自解压并自动启动（无 cmd 黑窗）；静态自检 **113 PASS / 0 FAIL** + **19 PASS / 0 FAIL / 0 SKIP**；EXE 解压启动后 8080/43110/8095/8084 四端口就绪、DSH 与 DesShell 连通、跳过 DeepSeek 认证页直入工作区、MCP 返回 25/25 `workflow_*` 工具（详见 [`docs/验收记录-2026-12-16.md`](docs/验收记录-2026-12-16.md) §8）。
> 详细方案见 [`docs/pdstz-复刻方案.md`](docs/pdstz-复刻方案.md)。
> 源码复刻范围与仍未复刻的缺口（Go 后端、扫描器 exe、C2 面板编译产物、DSH 未接入构建的包）见 [`docs/源码复刻范围与缺口盘点.md`](docs/源码复刻范围与缺口盘点.md)。

## 一、约束与边界（本工程的前提）

1. **项目名 `pdstz`**：新工程、新启动器、新产物名称；界面/文档/包名中的 `DesRedTeam` 表层品牌已替换为 `pdstz`（`DesRedTeam.exe` 文件名/图标、`app.asar` 内 `productName` 按决策不改）。
2. **不需要加密和授权功能**：
   - 不包含 `vault-assets` 密文资产（`skills.enc` / `preset.enc` / `mcp.enc`）、不注入 seed、不启动 `vault-skills` / `vault-fs` 加载链；
   - 不包含 `VAULT_ADMISSION_V1` 授权验证、Entrance 授权闸、心跳与远端授权服务器；
   - 技能直接以明文形式放在 `dsh-home/skills`（79 个，源在 `components/skills/`）。
3. **DesShell 使用现有的**：复用 `server_winsvc.exe`（原版二进制，`vendor/deshell/`）+ `c2/www` 面板 + `vshell_mcp`，不重写 C2 后端。
4. **缺失文件从 `I:\REA\DesBot\DRT-DSBOT.7z` 找**：已提取 `drt-lite.exe`、`server_winsvc.exe` 到 `vendor/` 及完整 `workflow-pipeline` 管线到 `components/workflow-pipeline/`，并锁定哈希；构建不再依赖该归档解压。
5. **内核与 Web 前端补源**：DSH 内核 `app.asar/lib/main.js` 与 Web 前端 `dsh-web-frontend/dist` 均已由上游源码重建（快照、构建步骤与预构建产物在 `components/dsh-kernel-source/`）；DRT 后端（`drt-lite.exe`）与 DesShell 后端（`server_winsvc.exe`）仍沿用原版二进制 + 三项字节补丁 / 哈希锁定，不从源码重建。

## 一·补、已确认决策（2026-12-15）

| 项 | 决策 |
|---|---|
| 品牌替换深度 | **只做表层**：启动器名、页面/窗口标题、包名（`pdstz`）、文档与产物名。**不改** `DesRedTeam.exe` 文件名、图标、`app.asar` 内 `productName`；有源码的组件（DRT Web、pentrack、vshell_mcp、ds-bot、插件、技能）按源码级方式修改，无源码二进制与编译产物（Go 后端、扫描器 exe、C2 面板前端）只做最小补丁 / 原样复用，详见 [`docs/源码复刻范围与缺口盘点.md`](docs/源码复刻范围与缺口盘点.md) |
| 技能平台 | **Windows + Linux 双平台**：80 个技能脚本以 Python 为主，统一 `python3`/`pathlib`/`os.environ`/`sys.platform` 写法并补 Linux 说明；宿主程序（`DesRedTeam.exe` / `drt-lite.exe` / `server_winsvc.exe`）为 Windows PE，整套运行面仍仅 Windows（详见方案 §5.3） |
| 交付形态 | 运行目录 `output\pdstz\` + 单文件自解压 `output\pdstz.exe`（**2026-12-16 变更**：原「不打包 EXE」决策改为「打包成 `pdstz.exe` 并要求可正常启动」）。SFX 用 7zsfxmm `vendor/sfx/7zsd_All_x64.sfx` + `GUIMode="2"` + `InstallPath="."` + `RunProgram="pdstz\start-pdstz.bat"`（解压纯 LZMA2，`-mf=off` 禁用 ARM64 BCJ 过滤器），解压到 EXE 同目录 `pdstz\` 后自动启动；**双击启动无黑窗**：`start-pdstz.bat` 被双击时经 `run-hidden.vbs`（WScript.Shell Run window style 0）重新隐藏启动自身并退出原控制台，C2/DRT/Electron 三进程均 `/min` 启动；`PDSTZ_QUIET=1` 可保持控制台可见；复跑 `node scripts\build-pdstz-exe.mjs` |
| 登录口令 | **保持不变**：DRT 平台 `admin / admin123`；DesShell 面板 `admin / Wsn!7Qm2Rt9Lx4`；不参数化、不轮换 |
| workflow 工具链 | **完整版实现，已补齐**：完整版归档 `resources\workflow\A线-workflow-pipeline\` 实际含完整管线（99 条目 / 90 文件：`mcp_server.py` 注册 **25 个 `workflow_*` 工具** + `fs.exe`/`spray.exe`/`ehole.exe` + `finger.json` + `dirv2.txt` + 56 个 Python 脚本）。已提取为 `components\workflow-pipeline\`（剔除历史扫描产物与 5 个 404 垃圾 `.ts` 后 66 文件）、完成跨平台适配，构建到 stage `resources\workflow\A线-workflow-pipeline\` 并**启用 `mcp-workflow`**；DSH 内核自带通用 `workflow`（JS fan-out）工具同样可用 |
| 旧实例 / 授权页 | 旧 REBUILD 实例已全部停止；Linux 侧只做 `py_compile` + 静态检查（不跑 WSL/容器实测）。第二轮曾允许 `mcp-workflow` 置 `disabled: true`，后在 7z 中复核到完整管线（见一·三），最终**启用** `mcp-workflow` |

## 一·二、登录口令（保持不变，2026-12-15 确认）

| 入口 | 地址 | 用户名 | 密码 | 说明 |
|---|---|---|---|---|
| DRT 平台（主界面/平台） | http://127.0.0.1:8080 | `admin` | `admin123` | 本地 `conversations.db` RBAC；模板库已重置为该口令，构建不改 |
| DesShell C2 面板 | http://127.0.0.1:8095 | `admin` | `Wsn!7Qm2Rt9Lx4` | `server_winsvc.exe` 内存默认值，重启后恢复为原值 |
| DSH 内核 | http://127.0.0.1:43110 | — | — | 无需登录（`start-pdstz.bat` / 启动日志给出带 token 的 URL） |

> 按用户决策，两套口令**保持不变**：不轮换、不参数化、不写入构建脚本的替换逻辑；新构建与旧版本登录方式一致。

## 一·三、workflow 工具链结论（2026-12-15 复核更正：已补齐）

- 初次清点误判归档内 `resources\workflow` 为空目录（实际仅看了首行目录项）；**复核更正**：`DRT-DSBOT.7z` 中 `resources\workflow\A线-workflow-pipeline\` 共 **99 条目 / 90 文件**，包含完整实现：
  - `mcp_server.py`（92,038 B，sha256 `0199ae37…bc2e4`）：注册 **25 个 `workflow_*` 工具**（`workflow_scan_a` / `workflow_launch_b` / `workflow_attack` / `workflow_bline_entry` / `workflow_status` / `workflow_check` / `workflow_poll` / `workflow_candidates` / `workflow_summary` / `workflow_plan` / `workflow_desjs` / `workflow_brute` / `workflow_fuzz` / `workflow_extract` / `workflow_browse` / `workflow_harvest_bline` / `workflow_assign_agent` / `workflow_mark_browsed` / `workflow_browse_init` / `workflow_browse_next` / `workflow_browse_status` / `workflow_install` / `workflow_engage` / `workflow_test` / `workflow_log`）；
  - 二进制与字典：`fs.exe`（fscan，18,679,808 B）、`spray.exe`（6,145,024 B）、`ehole.exe`（11,501,568 B）、`finger.json`（4,507,263 B）、`dirv2.txt`；
  - 56 个 Python 脚本 + `config.json` + Windows 批处理。
- pdstz 处理：提取为 `components\workflow-pipeline\A线-workflow-pipeline\`（**66 文件**；剔除历史扫描产物 `results/20261108_212953`、`url.txt`/`result.txt`/`res.json`/`filtered_targets.txt` 等运行数据及 5 个 nginx 404 垃圾 `.ts`）；所有 56 个 `.py` 在 `python3` 下编译通过；`mcp_server.py` 等完成跨平台适配（见 §六）。
- 构建到 `resources\workflow\A线-workflow-pipeline\`，`cordis.patch.yml` 中 `mcp-workflow` **保留同构条目并启用**（不再 `disabled: true`）；运行实测 DSH 拉起该 MCP 子进程，stdio `tools/list` 返回 **25 个工具**。
- 说明：`fs.exe`/`spray.exe`/`ehole.exe` 为 Windows PE，A 线实际扫描在 Linux 下需换用等价二进制（`fscan`/`spray`/`ehole` Linux 版或 Wine）；Python 侧与 MCP 注册已跨平台。

## 二、目录结构

```
I:\REA\pdstz\
├── README.md                          # 本文件
├── MANIFEST.json                      # pdstz 资产清单（组件哈希 / vendor 二进制 / 外部输入 / 产物哈希）
├── docs\
│   ├── pdstz-复刻方案.md              # ★ 复刻方案（设计、WBS、验收标准、实施记录）
│   ├── 验收记录-2026-12-15.md         # P6/P7 构建与验收证据
│   ├── DesRedTeam-技术文档及功能实现细节.md   # 产品全貌基线（v1.3）
│   ├── DSBOT-TEAM-PRESETS.md / .docx
│   ├── DSBOT-TEAM-ROLES.md
│   ├── DSBOT-TECHNICAL-INTRO.md / .docx
│   └── reference\                     # 旧 REBUILD README / 文档副本
├── components\                        # 可直接修改的源码/数据组件
│   ├── drt-platform\                  # DRT SPA 前端（79 文件，title/品牌已改 pdstz）+ config.yaml
│   ├── pentrack\                      # 知识图谱 MCP（66 文件，Python）
│   ├── c2-deshell\                    # DesShell MCP 适配（vshell_mcp，5 文件）
│   ├── workflow-pipeline\             # A线/B线 workflow 管线（66 文件：mcp_server.py 25 工具 + fs/spray/ehole.exe + finger.json + 56 py）
│   ├── c2-panel\                      # DesShell 面板前端（699 文件）+ start.bat + listeners.json + 说明.txt
│   ├── ds-bot\                        # ds-bot 插件 master（2,790 文件）
│   ├── plugin-work\                   # 二开插件工作物（177 文件）
│   ├── runtime-baseline\              # 运行时只读基线（2,833 文件）
│   ├── resources\                     # 内置 ds-bot（完整版）+ agent-presets/tools + work-memory-template
│   ├── team-seed\                     # 团队种子（7 Bot / 1 群 / 3 Main Bot + 渗透会话种子库）
│   ├── skills\                        # 79 个明文技能（447 文件 / 79 SKILL.md；Windows+Linux 双平台适配）
│   └── drt-data-template\             # DRT 初始化模板库 conversations.db
├── scripts\                           # pdstz 构建/补丁/校验脚本
│   ├── build-pdstz.ps1                # ★ 一键构建 output\pdstz（无 EXE/SFX）
│   ├── patch-app-asar.mjs             # app.asar/lib/main.js 无授权直通块 + 启动钩子去密钥注入
│   ├── strip-vault-stage.mjs          # 清理 stage vault 注册/资产/插件 + 保留并启用 mcp-workflow + 回环 IP
│   ├── patch-drt-entrance.mjs         # drt-lite 三项补丁（授权闸 / 心跳 / 远端地址）
│   ├── reset-drt-admin.mjs            # 重置 DRT admin 密码为 admin123
│   ├── verify-rebuild.mjs             # 工程静态自检（100 项）
│   ├── verify-skills-79.mjs           # 79 技能 + 包级自检（19 项）
│   ├── gen-manifest.mjs               # 生成/刷新 MANIFEST.json
│   ├── start-pdstz.bat                # 运行目录启动器
│   ├── compare-lite.mjs / runtime-smoke.mjs / precheck-install.ps1 / VERSION-DSBOT.txt  # 历史参考脚本
│   └── src-tools\                     # 交付期修复工具三件套（构建时复制到 stage\tools\）
├── vendor\                            # 从 7z 提取的现成二进制（哈希锁定）
│   ├── deshell\server_winsvc.exe      # DesShell C2 后端（34,767,360 B，sha256 c7491d52…103d2）
│   └── drt-runtime\drt-lite.exe       # DRT 后端 v1.7.9 原版（46,198,784 B，sha256 d5c1a35c…4c52a9）
├── reference\                         # 参考/反编译材料（不进入构建、不随包）
│   ├── noauth-strip-prefix.js         # ★ 无授权/无加密直通块（替换 VAULT_ADMISSION_V1 区段）
│   ├── drt-lite.exe.orig              # 与 vendor 同哈希的原版备份
│   ├── main.extracted.js / main.stripped.js / vault-strip-prefix.js（旧 REBUILD 直通块）
│   └── dsh-desktop-host.js / dsh-skill-index.js / home-paths.js / skill-fs-index.js
└── output\
    └── pdstz\                         # ★ 已构建运行目录（25,045 文件，约 1.7 GB）
```

## 三、外部输入（体积大，不移动，构建脚本直接引用）

| 输入 | 路径 | 用途 |
|---|---|---|
| LITE 运行底座 | `I:\REA\DesBot\DSBOT-LITE-20261119\DSBOT-LITE` | `DesRedTeam.exe`、`resources\app.asar`、内置 Node/Python、已装插件、`dsh-home` 运行态（构建时 `robocopy /E` 到 `output\pdstz`） |
| 完整版归档 | `I:\REA\DesBot\DRT-DSBOT.7z` | vendor 两个二进制与 `components\workflow-pipeline` 的来源（均已提取并锁定哈希，构建不再解压） |
| 明文技能原档（可选） | `I:\REA\DesBot\src\exported-skills-79.zip` | `components\skills` 已是其解包结果（并完成跨平台适配） |

## 四、有意不迁入 / 构建时清除的内容

| 路径/项 | 原因 |
|---|---|
| `09-vault-assets/`、`export-vault-skills/` | 加密技能库密文四件套；pdstz 不需要加密功能 |
| `08-authorization/` | 授权服务端预留（空目录）；pdstz 无授权功能 |
| stage 中 `vault-skills` 注册、`dsh-desktop-vault-{fs,skills}`、`dsh-desktop-vault.patch.yml`、`seed-credentials*`、`agent-presets/dsh-secure`、`logs/vault.log` | 由 `strip-vault-stage.mjs` 在构建时移除，启动日志不再出现 vault 流程 |
| stage 中 `resources\drt-runtime\data\auth_server.txt` | 不随包持久化远端授权地址 |
| `_package/`（旧 REBUILD 暂存与 EXE） | 旧产物，已不再使用 |
| workflow 历史扫描产物（`results/20261108_212953`、`url.txt`/`result.txt`/`res.json`/`filtered_targets.txt`/`_des_target.txt`/`_bline_epoch.json` 等）与 5 个 404 垃圾 `.ts` | 属于上一轮对 `127.0.0.1` 的历史测试数据，不随包；构建仅携带代码/字典/二进制 |

## 五、构建、自检与运行

```powershell
# 0) 先停占用端口的旧实例（8080/43110/8095/8084）
Get-Process DesRedTeam,drt-lite,server_winsvc -ErrorAction SilentlyContinue | Stop-Process -Force

# 1) 一键构建（约 1–2 分钟；自动清空并重建 output\pdstz）
powershell -NoProfile -ExecutionPolicy Bypass -File I:\REA\pdstz\scripts\build-pdstz.ps1

# 2) 刷新清单（可选；构建后需更新产物哈希）
node I:\REA\pdstz\scripts\gen-manifest.mjs

# 3) 静态自检
node I:\REA\pdstz\scripts\verify-rebuild.mjs
node I:\REA\pdstz\scripts\verify-skills-79.mjs --stage I:\REA\pdstz\output\pdstz --require-package

# 4) 运行（二选一）
# 4a) 单文件 EXE（推荐）：双击 output\pdstz.exe → 解压到同目录 pdstz\ 并自动启动
I:\REA\pdstz\output\pdstz.exe
# 4b) 直接使用运行目录
I:\REA\pdstz\output\pdstz\start-pdstz.bat
# 浏览器：http://127.0.0.1:8080 （pdstz 平台） / http://127.0.0.1:8095 （DesShell）
# 启动后直接进入工作区（已跳过 DeepSeek 账号/API key 认证页）；API key 在「系统设置 / DeepSeek 对话」里自行配置
# 重新打包 EXE：node I:\REA\pdstz\scripts\build-pdstz-exe.mjs
```

> 说明：`start-pdstz.bat` 通过 `start` 依次拉起 DesShell C2（8095/8084）、DRT 平台（8080）、Electron/DSH 宿主（43110），并调用 `tools\` 修复脚本。若在自动化/沙箱终端中由 `cmd /c` 启动且会话退出后子进程被回收，属终端作业对象行为；正常双击运行不受影响。自动化冒烟时可直接分别后台启动三个进程（见 `docs/验收记录-2026-12-15.md`）。

## 六、已完成项与关键改造点（2026-12-15）

- **P1 基线冻结**：核对 LITE 底座关键哈希（`DesRedTeam.exe df09fd8d…`、原始 `app.asar 37554cd7…`、`python.exe`、`state.json`）、7z 归档哈希（`37769440…`）；确认 7z 中 `plungs/*.tgz`、`agents/`、`drt-lite.ico` 与旧可用 REBUILD 一致地不随包；重写 `MANIFEST.json`（`pdstz-rebuild-manifest/v1`，source/vendored/excluded/missing/artifact）。
- **P2 脚本适配**：新增 `build-pdstz.ps1`、`strip-vault-stage.mjs`、`gen-manifest.mjs`、`start-pdstz.bat`；重写 `patch-app-asar.mjs`、`verify-rebuild.mjs`、`verify-skills-79.mjs`；删除旧 `build-package.ps1` / `start-REBUILD.bat`。
- **P3 去授权/去加密**：
  - 新直通块 `reference/noauth-strip-prefix.js`（标记 `PDSTZ_NOAUTH_STRIPPED`）：无密钥注入、无 `DSH_VAULT_*`、无 `vault-assets`/`skills.enc`/`fetchSeedFromServer`/`verifySeedResponse`/`47.108.214.29`；
  - `patch-app-asar.mjs` 同时替换宿主启动钩子为 `PDSTZ_NOAUTH_HOOK`（只保留 `startDrt` + `ensureMcpPatch`），删除子进程 env 中两个 `DSH_VAULT_*` 注入项，并移除仅用于授权子系统的 `_vault*` 导入；
  - 产物 `main.js` 535,246 B，sha256 `19eef90aab846e3a…`；打补丁后 `app.asar` 182,164,926 B，sha256 `39a1853625124d09…`；
  - `strip-vault-stage.mjs` 清理 stage 的 vault 注册/插件/页面/预设，并将 `mcp-workflow` 保留同构条目且**启用**（移除 `disabled: true`）；3 处硬编码 `10.10.1.157` 改为 `127.0.0.1`；
  - `drt-lite.exe` 三项补丁哈希 `b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231`；无 `auth_server.txt`。
- **P3·5 技能双平台**：适配 4 个含 Windows 线索的脚本（`edge-debug-browser/scripts/stop_edge_debug.py` 增 POSIX `ps`+信号杀进程树；`windows-no-bash/scripts/win_fallback.py` 的 `norm`/`run` 平台感知；`mcp-server-deployment/scripts/spawn_mcp_call.py` 文档跨平台化；`windows-service-launcher/templates/start_all.py` 条件化 `DETACHED_PROCESS`、路径/浏览器/Java 跨平台查找）；2 个 ps1 增加 Linux/pwsh 回退（`infogather_dns.ps1` 的 `dig` 回退与 `$HOME` 输出、`domain-icp-scan.ps1` 输出目录跨平台）；`gh-env.sh` 补跨平台说明；80 个 `.py` 全部 `python3` 编译通过，2 个 ps1 PowerShell 解析通过，`bash -n` 通过。技能内容基线 `contentHash = fbb96eb043481cd3c5c4cc38cce467f25dfb34a51d5695bb89ccd8bc5f88f4f1`（已更新到 `verify-skills-79.mjs`）。
- **P4 DesShell 集成**：`vshell_mcp/server.py` 默认 `VSHELL_URL=http://127.0.0.1:8095`，新增 `VSHELL_DESHELL_USER/VSHELL_DESHELL_PASS` 自动登录换取 session token（实测列出 25 个工具并成功调用 `vshell_list_listeners`）；`run_vshell_mcp.bat` 改为 `%~dp0` + `%DSH_PYTHON%`。
- **P5 表层品牌**：`components/drt-platform/.../web` 与 `config.yaml` 中 `DesRedTeam` → `pdstz`（14 文件 / 52 处，含 `<title>`、品牌 wordmark、i18n、API 文档、entrance 文案）；启动器 `start-pdstz.bat`；文档与运行目录名 `pdstz`；`DesRedTeam.exe` 文件名/图标与 `app.asar` `productName` 未改。
- **P6 构建产出**：`output\pdstz\` 25,045 文件（含 workflow-pipeline 66 文件）；关键产物哈希见 `MANIFEST.json.outputs`（9 项 + `main_js`）。**不生成 EXE/SFX**。
- **P7 验收**：`verify-rebuild.mjs` **100 PASS / 0 FAIL**；`verify-skills-79.mjs --require-package` **19 PASS / 0 FAIL / 0 SKIP**；运行冒烟：三进程/四端口就绪、`/api/entrance/status` 返回 `activated:true` 且 `server_base=http://localhost:8080/abc`、DRT 页面 200 + 登录 200、DesShell 面板 200 + 登录成功、DSH 带 token 访问 200、DSH 拉起 `resources/workflow/A线-workflow-pipeline/mcp_server.py` 子进程且 stdio `tools/list` 返回 25 个 `workflow_*` 工具、无远端连接、`vault.log` 未被写入、无 `vault-assets`/`*.enc` 随包。
- **P8 workflow 管线补齐（复核更正后新增）**：
  - 从 `DRT-DSBOT.7z` 解出 `resources\workflow\A线-workflow-pipeline\`（99 条目），核对 `mcp_server.py` 25 个 `@mcp.tool` 与 3 个 exe/finger.json/dirv2.txt 哈希；
  - 落为 `components\workflow-pipeline\A线-workflow-pipeline\`（66 文件；`results\` 为空目录，构建时创建）；
  - 跨平台适配：`mcp_server.py`（`_bg`/`_run` 把裸 `python`/`pip` 归一为当前解释器；`_is_running` 分平台；`DESJS_DIR` 可用环境变量/`~/Downloads/desjs_auto`；`_cdp_dump_script` 优先 `DSH_HOME`；`workflow_install` 多平台浏览器探测 + POSIX `des` 包装脚本）；`_launcher.py`/`_launch_b.py`/`des.py`/`_bline_waiter.py` 的 `taskkill/tasklist/start/CREATE_*` 按平台分派；5 个脚本去 `D:\Backup` 盘符；修复 `_strings_from_jar.py` 语法错误、`_test_mcp.py` 绝对路径；56 个 `.py` 全部编译通过；
  - `build-pdstz.ps1` 新增 workflow 哈希锁定与 66 文件/25 工具/无历史产物断言；`strip-vault-stage.mjs` 改为保留并**启用** `mcp-workflow`；`gen-manifest.mjs`/`verify-rebuild.mjs`/`verify-skills-79.mjs` 同步；
  - 最终 `cordis.patch.yml`（32,587 B，sha256 `733ba3d2…f189c3`，`mcp-workflow` 启用）。
- **P8b DSH 内核上游源码补齐（2026-12-16）**：
  - 落地上游 `deepseek-harness@dsh-v0.2.1-rc.2` 源码快照（commit `687f282e…`，34 MB tar）、构建说明与预构建 `main.js` 到 `components/dsh-kernel-source/`；新增 `scripts/build-dsh-kernel.mjs`（解压 → `pnpm install --frozen-lockfile` → `npm run build:lib:host` → 写回 prebuilt）；
  - `scripts/patch-app-asar.mjs` 新增 `--upstream-main=` 模式：注入 DRT 生命周期段、MCP 随包配置直通、profile 隔离 + `DSH_*` 环境、宿主启动钩子、`enterWorkspace` 导航到 DRT URL；`node --check` 与禁用串自检通过；
  - `build-pdstz.ps1` 默认使用上游源码 `main.js` 重建 `app.asar`；产物 `main.js` 526,476 B，sha256 `ab49d0bb8282b02c…`，`app.asar` 182,156,156 B；`MANIFEST.json` 组件 `dsh-kernel-build-source` 由 `missing` 改为 `source`，20 个组件现为 source 14 / vendored 2 / excluded 3 / missing 0 / artifact 1。
- **P9 Web 前端源码补齐（2026-12-16）**：
  - 同一份上游快照包含 Web 界面源码：`apps/web/`（Vite 入口）、`packages/client/web` + 66 个 `packages/client/ui-*` 组件、`packages/bundle/web-app`（服务端装配）；`scripts/build-dsh-web.mjs` 补齐 `pnpm install` → `build:lib:client` → `build:web` 链路；
  - 以 `DSH_CLIENT_TITLE=DeepSeek Harness` 构建，dist 90 文件 / 5,357,686 B，`distSha256 eb77f9a8…d09284f`；与 LITE `app.asar` 内 `@deepseek-ai/dsh-web-frontend/dist` **逐文件 SHA256 完全一致**；
  - `scripts/patch-web-dist.mjs` 在构建时校验/替换 asar 内该子树（当前幂等 no-op）；`MANIFEST.json` 新增组件 `dsh-web-frontend-build-source` 与 `outputs.web_dist.matchesSource=true`；`verify-rebuild.mjs` 增加源码一致性断言。

## 七、收尾加固与后续可选

**已完成的收尾加固（2026-12-15 复核）**：
- `components/workflow-pipeline/` 中 19 个 Docker/RCE 辅助脚本（`_check_redis.py`、`_check_ssh.py`、`_docker_pwn*.py`、`_explore_shield.py`、`_extract_*.py`、`_find_apis.py`、`_install_ssh*.py`、`_redis_*.py`、`_star_rce*.py`）+ `_parse_swagger.py` 去掉硬编码局域网地址 `192.168.1.5:2375/8001/8010`，统一改为 `os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")` 与 `127.0.0.1` 默认值；56 个 workflow `.py` 编译通过，stage 复核无局域网地址硬编码；
- 重建 `output\pdstz\`（25,048 文件）并刷新 `MANIFEST.json`：`verify-rebuild.mjs` **113 PASS / 0 FAIL**（`PDSTZ-OK`，21 组件 / source 14 / vendored 3 / excluded 3 / missing 0；`c2-panel` 前端为编译产物，已由 `source` 更正为 `vendored`，详见 [`docs/源码复刻范围与缺口盘点.md`](docs/源码复刻范围与缺口盘点.md)）、`verify-skills-79.mjs --require-package` **19 PASS / 0 FAIL / 0 SKIP**；`conversations.db` 哈希以最新清单为准（每次构建随 bcrypt 重置变化）；
- 上游内核运行冒烟：`[pdstz-hook] startDrt -> http://127.0.0.1:8080/`、`[mcp] 使用随包 cordis.patch.yml（含 mcp-workflow），跳过自动装配`、`dsh web: http://127.0.0.1:43110/?token=…`；带 token 访问 DSH Web 200，MCP `tools/list` 返回 25 个工具。

**后续可选（非本次范围）**：
- DRT Go / DesShell Go 后端仍无源码，沿用二进制补丁；DSH 内核与 Web 前端已可源码重建，但 `dshBuildDirty=true` 与原包 `dshBuildCommit` 差异保留（不伪造上游内部提交）；
- workflow A 线 exe（`fs.exe`/`spray.exe`/`ehole.exe`）在 Linux 下如需原生运行，可另替换为等价 Linux 二进制（当前为 Windows PE，MCP 与 Python 层已跨平台）。
