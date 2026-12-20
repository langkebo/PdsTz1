# DRT-DSH-DSBOT · CLEAN 源码交付包（2026-11-19）

本包只交付 **DSH（DeepSeek Harness）本体 + DS-Bot 插件 + 本群二开工作物**，
**不含 DesRedTeam（DRT）平台本体、运行物与任何平台功能数据**。

---

## 一、包内有什么

| 目录 | 内容 | 文件数 | 约体积 |
|---|---|---|---|
| `01-dsh-desktop-src/` | DSH Desktop 0.2.1-rc.2 源码本体（`apps/` `packages/` `scripts/` `patches/` `docs/` 等） | 28,437 | 257 MB |
| `04-ds-bot-plugin/` | DS-Bot 插件源码（含自带 `node_modules` 闭包，可离线；已含切换器移植块 `installUiSwitch`） | 2,790 | 30 MB |
| `08-plugin-work/` | 本群二开全部工作物：1.6 插件原包与契约、代理池 POC、工作流文档 | 177 | 5.2 MB |
| `07-runtime-baseline-20261119/` | 运行期插件基线（只读锚点，含 md5 清单，回滚用） | 2,833 | 31.3 MB |
| `tools/` | 交付期修复工具三件套（见三之二） | 3 | 12 KB |

合计 **34,241 文件 / 323.6 MB**（解开后，含本说明）。

### 01 树的排除项

`node_modules/ dist/ out/ .desktop-build/ .git/ .turbo/ .pnpm-store/ .cache/ *.log`

> `01` 里原本有 1.96 GB / 78,458 个文件的 `node_modules`，那是 pnpm 依赖闭包不是源码，
> 与原始源码包口径一致予以排除。重建前在 `01-dsh-desktop-src/` 执行 `pnpm install`。

---

## 二、包内明确**不含**什么

1. **DRT 平台本体**：`02-drt-source/`、`03-drt-web-frontend/`、`05-switch-ui-source/`、`06-patch-and-tools/` 全部不带。
2. **DRT 运行物**：`drt-lite.exe`、`drt-runtime/`（含 `web/`、`data/conversations.db`、`selfsigned_*.pem`）已从 `01` 里删除。
3. **其他系统的运行物/服务**：`workflow`、`c2`、`desshell`、`pentrack` 相关全部不带。
4. **隐私与凭据**：`dsh-home/sessions`、`bot`、`vault-assets`、`.credentials.yaml` 不带；包内已无可用的口令/私钥/API key。
5. **客户数据**：`08-plugin-work/incoming/data-samples/`（1.6 上的客户资产测试记录样本）已排除。

### 清理与脱敏记录（相对源树 `E:\DRT-DSBOT-SOURCE-20261118-0347`）

| 动作 | 对象 | 原因 |
|---|---|---|
| 删除 | `01-dsh-desktop-src/apps/desktop/resources/drt-runtime/`（202 文件 / 85.4 MB） | DRT 运行物：`drt-lite.exe`、`conversations.db`、自签私钥、`auto-login.js` 硬编码口令 |
| 删除 | `08-plugin-work/incoming/data-samples/`（11 文件 / 5.2 MB） | 客户资产与测试结论样本，属客户数据 |
| 脱敏 | `incoming/**/dsh-drt-proxy/lib/index.js` 的 `mihomoSecret` | 1.6 本机 mihomo 控制口密钥 |
| 脱敏 | `08-plugin-work/LOCALIZATION.md` 中对上述 secret 的引用 | 同上 |
| 脱敏 | `07-runtime-baseline-20261119/desktop-cordis.patch.yml.{current-20261119,pre-drtlite-disable}`、`08-plugin-work/candidates/patch-snapshot-20261119-0905.yml` 的 `VSHELL_TOKEN` | 平台明文口令 → `<set-at-install>`；三份历史快照因此不再与当时文件逐字节一致（有意为之） |

> ⚠️ 因为脱敏，`incoming/` 里 `MD5SUMS-1.6.txt` 对 `dsh-drt-proxy/lib/index.js` 的哈希**不再匹配**，
> 这是有意为之；其余条目仍与 1.6 原包逐字节一致。

---

## 三、插件清单（逐个一句话职责）

**必装（本包核心）**

- `ds-bot`（04）：DSH 内的「员工/Bot 面板」插件，host 侧 `index.js` + 浏览器侧 `client.js`，含 DSH↔Bot 切换器。

**DRT 相关、可选（装了才会出现对应页面/能力；不装不影响 DSH + DS-Bot 运行）**

- `dsh-synapse`：`/synapse/` 画板 + 资产视图 + 漏洞视图（DRT Mode）。
- `@desredteam/dsh-pentest`：会话内「渗透探索链路」四标签视图。
- `@desredteam/dsh-drt-lite-desktop`：DSH 侧栏品牌位 logo + 跳转（可关）。
- `dsh-drt-console`：顶栏「DRT 控制台」胶囊 → 资产覆盖 / 围栏规则 / 代理池三 tab。
- `dsh-drt-coverage`：资产覆盖台账的数据与工具（写 `coverage/projects.json`）。
- `dsh-drt-fence`：出站/命令围栏（**会拦命令，装前务必确认**）。
- `dsh-drt-proxy`：代理池聚合状态 + 页面宿主（`/drt-proxy/`）。
- `dsh-drt-runtimestats`：每 15s 采样堆用量与事件循环延迟。
- `dsh-drt-proxy-ctl`（本群新增）：代理池控制面 4 条 exact 透传路由。
- `dsh-drt-fpguard3`（本群新增）：指纹闸，只拦平台特征泄漏，不拦命令。
- `08-plugin-work/poc/pool-engine.py`：独立代理池引擎（127.0.0.1:19991，零第三方依赖）。

---

## 三之二、`tools/` 三件套（交付期修复，运行包首启应调用）

| 脚本 | 作用 |
|---|---|
| `reframe-sessions.mjs` | 修复会话日志的 zstd 首帧分帧：header 单独一帧、正文一帧。分帧不合规会被 DSH 判定为损坏并**静默丢弃**，表现为「会话文件在磁盘上、但点不开」。幂等、`--apply` 才写盘、每条留 `.bak-reframe-*`、写前逐字节回环比对。 |
| `fix-session-cwd.mjs` | 把会话 header 里的 `cwd` 改成本机路径。跨机器迁移后必须做：`cwd` 对不上会让 workspace 插件 init 抛错，进而拖垮 `sessionController`，表现为 `/api/bot` 404、Bot 点不进去。 |
| `ensure-console-fixes.ps1` | 幂等守卫：保证 DRT 控制台浮层让出窗口标题栏高度（`--dsh-windows-titlebar-height`），且品牌 logo 插件 `drt-lite` 处于 disabled。 |

**为什么必须进运行包首启流程**：这三类问题都会让「装完打不开」，而用户不会去翻日志。
运行包应放在 `tools\`，并在 `start-dsh.bat` 启动前调用：

```bat
if exist "%ROOT%tools\reframe-sessions.mjs" node "%ROOT%tools\reframe-sessions.mjs" "%ROOT%dsh-home" --apply --quiet
if exist "%ROOT%tools\ensure-console-fixes.ps1" powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%ROOT%tools\ensure-console-fixes.ps1" -Root "%ROOT%" >nul 2>&1
```

> 注意：`reframe-sessions.mjs` 要求 DSH 进程**已停止**（改的是会话日志，运行中改会与新写入冲突）。
> 两个 `.ps1` 刻意写成 ASCII 纯英文：Windows PowerShell 5.1 会按 ANSI 解析 BOM-less UTF-8，中文会解析失败甚至写坏文件。

---

## 四、从这份源码重建运行版本

### 1) 构建 DSH 本体（需要 Node ≥ 22、pnpm）

```powershell
cd 01-dsh-desktop-src
pnpm install
# 构建桌面端（Electron 打包）
pnpm --filter @deepseek-ai/dsh-desktop build
# 产物在 apps/desktop/.desktop-build/ 下；把它投回运行包 resources/ 即可
```

### 2) 装 DS-Bot 插件

```powershell
# 目标 profile（DSH 运行期目录），示例：
$profile = "<DSH_HOME>\profiles\desktop"
Copy-Item 04-ds-bot-plugin "$profile\node_modules\ds-bot" -Recurse -Force
# 让 loader 知道它：profile 的 package.json 的 dsh.profile.bundles 加入 "ds-bot"
# 或在 profile\cordis.patch.yml 里 insert 一行 - id: ds-bot / name: ds-bot
```

### 3) （可选）装 DRT 相关插件

```powershell
# 包本体在 07-runtime-baseline-20261119/ 与 08-plugin-work/incoming/ 里
# 放进 <profile>\node_modules\<包名>，再在 cordis.patch.yml 追加对应 insert 条目
# 注意：dsh-drt-fence 会拦命令，先确认再装
```

### 4) 启动

```powershell
$env:DSH_HOME = "<DSH_HOME>"
DesRedTeam.exe            # 或对应 Electron 启动器；GUI 默认 http://127.0.0.1:43110
```

### 5) 代理池 POC（与 DRT 无关，可独立跑）

```powershell
cd 08-plugin-work\poc
powershell -ExecutionPolicy Bypass -File start-engine.ps1 -Health
python acceptance.py     # 期望 10/10
python selftest.py       # 期望 17/17
node --test judge.test.mjs   # 期望 41/41
```

---

## 五、边界说明（重要）

- DSH 源码里**仍保留 DRT 集成钩子**（如 `apps/desktop` 内的 DRT 启动/桥接代码）。本次只删除了 DRT **运行物与数据**，没有改 DSH 源码——因为剥离会破坏构建，且用户要求「DSH 源码不裁剪」。若要彻底剥离，需要单独改造。
- 本包是**源码**，不是开箱即用的运行包；运行包请另取（其中含 `drt-lite.exe` 等 DRT 运行物，不属于本交付）。
- 插件目录里的 `.bak-*` 文件是历史备份，保留以保持基线可回滚；投放运行物时只拷 `package.json` / `lib/` / `client.js` / `ui.*`。

## 六、本群二开插件源码（补录 2026-11-19）

`08-plugin-work\packages\` 下是本轮实际写出来的插件源码，可直接投进 profile 的 `node_modules` 使用：

| 目录 | 职责 | 现役名 |
|---|---|---|
| `dsh-drt-fpguard` | 出站指纹闸：拦截携带平台标识的出站命令（含 Windows `.exe` 后缀修正） | `dsh-drt-fpguard4` |
| `dsh-drt-proxy-ctl` | 代理池控制面透传路由 `/drt-proxy/api/ctl/*` | 同名 |
| `dsh-drt-proxy-tools` | 代理池工具 `proxy_upstreams` / `proxy_health` / `proxy_events` | 同名 |
| `dsh-drt-lite-desktop` | 侧栏品牌 logo（v2 判据：只碰品牌座，不碰员工卡） | `@desredteam/dsh-drt-lite-desktop` |

> 注：fpguard 的包名在运行环境里迭代过（v1→v4），源码目录统一叫 `dsh-drt-fpguard`；
> 部署时把 `package.json` 的 `name` 改成你要用的名字即可。

指纹闸的两个已验证行为（见 `poc\fpguard.test.mjs`，8/8 通过）：
- `curl.exe -A "DesRedTeam/2.0" …` → 拒绝（Windows 后缀已修正；不修时会被判「非出站」放行）
- `curl.exe https://…`（干净）→ 放行；本机写文件里出现平台名 → 不拦
