# DS-Bot 二开版 · 技术介绍

> 版本：2026-11-19 交付版（**2026-12-19 起基线已升至 DSH Desktop `0.3.0-rc.4`，见「附：0.3.0 现状」**）
> 基线：DSH Desktop `0.2.1-rc.2`（`app.asar` sha256 `37554CD7…`）+ DS-Bot `0.3.1`
> 定位：在 **DSH 底座 + DS-Bot 团队机制** 之上，补齐"能干活"的三件基础设施（资产覆盖、代理池、指纹闸），
> 并把 DRT 相关的观测面接进同一个界面。

> ⚠️ **文档基准说明**：下文正文（§0–§7）仍按 0.2.1-rc.2 的实测写成，属历史基线；当前 `D:\PdsTz` 已升级到 0.3.0-rc.4 并打了补丁，**以文末「附：0.3.0 现状」为准**（完整差异见 `docs/现状-0.3.0.md`）。

---

## 0. 一页速览

| 维度 | 结论 |
|---|---|
| 交付形态 | 源码包 `.7z`（47 MB / 339 MB 解开）+ 可运行包 `.zip`（537 MB） |
| 插件层 | DSH 插件，装载在 profile 的 `node_modules`，**不进 `app.asar`** |
| 二开循环 | 改文本 → 投放 → 刷新，实测 **47 ms**，无构建、无打包 |
| 长会话 | DS-Bot 自带 parts 机制：**checkpoint 就地压缩** 或 **换新段+交接便签**，由独立"上下文管家"模型决定 |
| 资产覆盖 | 分母账本 + 状态机 + 证据哈希 + 派单链路（资产清单 → 建会话 → 投任务书） |
| 代理池 | 自研引擎（19991）+ 控制面 UI + 真出站验证（出口 IP 会变） |
| 指纹闸 | 出站内容携带平台标识即拒绝，覆盖 Windows `.exe` 与全路径写法 |
| 已知边界 | L3 内核围栏未做；代理池尚无真实出口池；长会话摘要仍有损 |

---

## 1. 架构：三层，三档成本

```
┌─────────────────────────────────────────────────────────┐
│  DSH Desktop（Electron 壳 + app.asar）                    │
│  ├─ @deepseek-ai/dsh-*          内核：会话/工具/模型路由    │
│  └─ profile patch 注册插件                                  │
├─────────────────────────────────────────────────────────┤
│  DS-Bot（团队层）                                          │
│  ├─ host：roster / groups / parts / memory / goals ...     │
│  └─ client：团队侧栏、Bot 卡片、群聊界面                     │
├─────────────────────────────────────────────────────────┤
│  本群二开件（能力层）                                       │
│  ├─ 观测：drt-console / coverage / runtimestats            │
│  ├─ 出站：drt-proxy + ctl + tools / fpguard                │
│  ├─ 视图：dsh-synapse（DRT Mode 画板）                      │
│  └─ 品牌：drt-lite-desktop（侧栏 logo）                     │
└─────────────────────────────────────────────────────────┘
```

**关键事实：二开主战场是插件层，不是 asar。**

| 层 | 载体 | 改动循环 | 要重打包吗 |
|---|---|---|---|
| 插件层 | `dsh-home/profiles/desktop/node_modules/<pkg>` | 改文本 → 投放 → 刷新 | **不要** |
| 8080 前端 | `drt-runtime/web/`（= 03 树，逐文件 sha256 一致） | 改 → 覆盖 → 刷新 | **不要** |
| DSH 本体 | `resources/app.asar`（= 01 树构建） | 改 → 构建 → 换 asar | 要（当前用不上） |

---

## 2. 长会话：DS-Bot 的 parts 机制（本质）

这是二开版最重要的一处"本质功能"，多数人只知道"聊久了会变蠢"，不知道机制长什么样。

### 2.1 两条线，别混

| 层 | 机制 | 触发条件 |
|---|---|---|
| **DSH 底座** | `compaction-basic`：把最旧区间摘要成一条 checkpoint | `floor(min(W×0.8, W−O−65536))` |
| **DS-Bot** | `parts`：checkpoint 就地压缩 **或** 开新段 + 交接便签 | 越过 check 线后由"上下文管家"模型判决 |

> `W` = 模型窗口，`O` = 回复预留，`65536` = 余量。近端逐字保留 `(W−O)×16%`。

### 2.2 DS-Bot 的阈值（源码口径）

```js
usable = max(window − reserve, window / 2)   // 模型不声明窗口时按 500K
check  = usable × 0.8                        // 默认 checkRatio，可配
hard   = usable × 0.95
```

- 越过 **check** 线 → 起一次独立小模型调用（预算 6000 tokens），只回答一个问题：**现在是自然的停点吗？**
  - 是 → `switch`：开新段，写交接便签，带最近 16384 tokens + 更早清单 4096 tokens
  - 否 → `compact`：就地压缩，旧消息换成 checkpoint
- 越过 **hard** 线 → 不问，直接走
- 手动入口：Bot 聊天里的「New session」= 手动 switch

### 2.3 三个设计细节（决定它比裸压缩强）

1. **用户和其他 Bot 发来的消息逐字保留**，只压缩 Bot 自己的输出 —— 别人说的话不可再生。
2. 交接便签由 Bot 自己写，模板硬性要求保留精确路径/命令/数字/错误串，并要求**合并**上一份 checkpoint 而非照抄。
3. 便签被输出上限截断会重试一次更短的版本；连续失败退化为**确定性交接包**（不丢结构）。

### 2.4 真正的风险（写在文档里，不藏）

管家的判据是"是否到了自然停点"。**渗透任务几百轮里永远处于"还在进行中"**，于是它几乎每次判 `compact`，很少 `switch` —— 同一个会话里反复就地压缩。源码注释自己承认："每次压缩丢一些细节，摘要的摘要丢更多。"

**工程结论**：机制够用，但不要拿它当记忆。

- 阶段边界**手动**开新段（信息收集完 / 打点完 / 提权完 / 交付）
- 关键结论落盘（台账、证据文件、报告），对话只是工作台
- 若模型窗口小，可下调 `checkRatio` 让压缩更早发生、每次压得少

---

## 3. 本轮新增功能

### 3.1 会话切换器（DSH ↔ Bot 双面）

- 机制：`localStorage['ds-bot:surface'] = 'agent' | 'bot'` + `location.reload()`
- 移植：把参考实现的 `installUiSwitch` / `installSwitchHider` 追加进 `ds-bot/client.js` 末尾（+7591 B）
- 注意：`04` 出厂件 **不含** 这段，直接"从 04 覆盖回 profile"会静默丢掉切换器。已把 master 归一到 `04`，`installUiSwitch` 命中数为 3

### 3.2 资产覆盖台账（coverage）

**是什么**：客户资产清单是**分母**，测试记录是**分子**。没有分子就无法证明"打过"。

| 工具 | 作用 |
|---|---|
| `coverage_import` | 导入资产（幂等去重），支持裸字符串或 `{type,value,group,note}` |
| `coverage_mark` | 标记 `tested` / `blocked` / `skipped`，可带证据与 `evidence_file`（落库算 sha256） |
| `coverage_next` | 取未测清单，收口前必须跑 |
| `coverage_status` | 覆盖率 + 按类型/分组分解 |
| `coverage_report` | 出 Markdown 报告（可 `verify` 重算证据哈希） |

**实测链路**（真跑，不是示意）：

```
import 3 条资产        → 总资产=3 未测=3 覆盖率=0%
mark blocked / tested  → 已测=1/3 未测=1 覆盖率=33.3%
coverage_next          → 未测 1 条：http://10.0.0.3/admin
```

**必须知道的两点**：

1. 它是**账本**，不替你测，也不判断"测够没测够"。覆盖率能不能 100% 取决于导入是否穷尽 + 每条是否真被标记。
2. 不绑定证据文件的标记，报告里算 **"不可独立校验"**（`证据哈希=0`）。这是设计上的防自欺机制，别绕。

**派单链路（资产清单 → 渗透任务）**：

```
面板勾选资产 → 「派 AI 渗透任务」 → postMessage → client 用 ctx.sessions.create()
            → 投任务书（含 pentest_add_goal 指令）→ POST 记账 → 进度靠 targets 回台账比对
```

⚠️ `POST /drt-console/api/dispatch` **只记账**，不建会话；真正建会话发生在 client 侧的 postMessage 桥。

### 3.3 出站指纹闸（fpguard）

**目的**：探测可以继续做，但**出站内容与落地样本不能携带平台标识**（`desredteam` / `deshack` / `desshell` / `desmin` …）。

**实现**：从 1.6 的 `dsh-drt-fence` 中**只拆出指纹闸**，不带命令拦截与路径闸，避免锁死工具链。

```
工具调用参数 → 抽"会离开本机"的部件（url/ua/header/body/filename）
            → 归一化（%XX / base64 / hex 各解一层）
            → 扫平台标识（短词按边界判定）
            → 命中即拒绝，返回可读理由
```

**为什么用 `ctx.tools.guard` 而不是事件钩子**：本机壳里 `ctx.on('tools/pre-execute')` 不触发（实测无日志）；`ctx.tools.guard(fn)` 同步返回字符串即拒绝，是唯一可靠路径。

**两个只在 Windows 现形的绕过（都已修）**：

| 写法 | 修前 | 原因 |
|---|---|---|
| `curl.exe -A "<品牌>/2.0" …` | 放行 | 动词表是 `curl`，`.exe` 后缀查不到 |
| `C:\Windows\System32\curl.exe -A "<品牌>/2.0" …` | 放行 | shell 分词把 `\` 当转义吃掉，basename 拿不到分隔符 |

修法三层：剥 `.exe` → `basename` 同时认 `/` 和 `\` → 结构化判不出"出站"时用正则兜底，把整条命令当 body 再扫（宁可多拦，不漏拦）。

**验证**：离线 `8/8`；现场 `curl.exe` + 指纹 → 拒绝、干净命令 → 放行、本机写文件出现平台名 → 不拦。

### 3.4 代理池（engine + ctl + UI + tools）

**契约目标**：AI 无论怎么写命令，都出不了池子外；判据只有一条 —— 要么走池，要么根本没发出去。

**四层防线与我们的落地**：

| 层 | 机制 | 我们做到哪 |
|---|---|---|
| L1 注入 | 注入 `HTTP(S)_PROXY` | 未做（插件侧待接） |
| L2 判据 | 拦截绕代理写法 | 判据层 `leakScan` 已写，41/41 |
| L3 内核 | 专用 uid + iptables owner | **未做**（唯一硬保证，上生产前提） |
| L4 验证 | 定时断言出口 IP ∈ 池 | 做了 `exit_ip` 采样 |

**引擎**：`pool-engine.py`，零依赖，只绑 `127.0.0.1:19991`，同口三协议（HTTP CONNECT / 明文 / SOCKS5），控制 API：

```
GET  /ctl/status     池状态（total/alive/upstreams/last_probe/exit_ip）
GET  /ctl/events     连接流水（session/upstream_id/target/bytes_out/bytes_in）
POST /ctl/upstreams  覆盖上游表（自动体检）
POST /ctl/health     立即体检（真出站）
```

**验证结果**：

```
直连出口    223.87.117.10
经池出口    103.102.5.27      ← P0 成立（出口真的换了）
Socks5     103.102.5.27
验收 10/10 · selftest 17/17 · 判据 41/41 · UI 22/22 · 结构门禁 20/20
```

**踩过的真 bug（都已修）**：

- 明文请求的字节在解析阶段就被消费，不 seed 进统计 → `bytes_out` 永远 0
- POST body 落在第二个 TCP 段里，不按 `Content-Length` 补读就解析失败
- 装上游后不立刻体检，首次请求被判"池空" → 502
- **防环**：验收用「引擎 → 夹具 → 引擎」回环证明过池，未加标记时内层再转发，一次跑出 2023 条事件；加 `X-Pool-Hop` 后回到 5 条

**界面**：`/drt-proxy/` 控制面板（上游表可编辑、立即体检、连接流水），同时被 DRT 控制台的第三个页签以 iframe 复用。

### 3.5 DRT Mode 画板（synapse）

- 会话/工作区数据由宿主 postMessage 推给 iframe，**只在 DRT Mode 打开时才同步**（后台不空转）
- 画板渲染实测 **4–16 ms**（241 DOM 节点 / 1 MB 堆）—— 卡顿不在画板
- 切换卡顿的真因是**每次切换都向 host 写一遍整份 `workspaces.json`**（序列化 + 临时文件 + rename + 加锁）。已按内容签名去重
- 底色修复：背景原来挂在**会参与变换的 content 层**（视口大小的盒子），图铺开后必然露底；改为挂在不变换的 canvas 层，并统一走主题变量（否则面板与画布差一档色，出现接缝）

### 3.6 侧栏品牌 logo（drt-lite-desktop）

**事故**：插件按 `textContent` 命中品牌词，把**员工卡**（`<button class="bt-row">`，内容是"名字+消息预览"）误判成品牌按钮 → 整卡 innerHTML 被替换、点击被劫持。

**v2 判据**：座位优先（`[data-window-drag]`）→ 硬排除员工卡/会话行/列表 → 文字长度闸（>40 字符排除）→ 宽度自适应（<140px 只留 20px 图标）。

**验证**：jsdom 6/6；负控（用原始有 bug 版本跑同一套测试）3/6 失败、exit 1 —— 门禁能红才算数。

### 3.7 运行时采样（runtimestats）

每 15 s 采 `process.memoryUsage` + `monitorEventLoopDelay` p50/p99，落 `evidence/dsh-health/runtime-YYYYMMDD.jsonl`。用于判断"卡顿是 GC 还是主线程阻塞"。

---

## 4. 本质性发现（机制层）

这些不是功能，是踩出来的规律，写进文档避免后人重复踩。

### 4.1 插件装载的三条规则

| 事实 | 说明 |
|---|---|
| 改**已有**插件的 `lib/index.js` **不热更** | 文件改了、进程里还是旧代码；`ui.html/ui.js` 每次读盘，所以页面会先变 |
| 新增插件**可以**热加载 | patch 追加 insert 条目 → 约 2 秒装载（实测探针） |
| entry id **一旦加载失败就被拉黑** | 之后每次 patch 刷新都会重放，但不再重试这个 id。换一个新 id 立刻能装 |

**推论**：改了已加载插件的代码，只有"重启"或"换新 id 重新注册"两条路；同一 scope 注册同名工具（如 `fp_scan`）会抛错，换 id 时务必删旧条目。

### 4.2 patch 热重载有边界

连续多次改写 `cordis.patch.yml` 后，watcher 可能不再响应（加条目、删条目都不加载）。此时只能受控重启。

### 4.3 状态必须单一真相

这轮三个 bug 是同一个模式：**同一事实有多个来源**。

- 池级 `last_probe` 与每条上游的 `latency_ms` 来自不同轮次 → 面板显示"刚体检过 + 每条尚未体检"
- 秒 / 毫秒混用 → 前端 `new Date()` 渲染成 1970
- 派单记录与台账进度各算一遍 → 状态对不上

**对策**：覆盖上游表时把池级结果一并清零（新表 = 没体检过）；时间统一毫秒整数；状态只从一处推导。

### 4.4 Windows 专属坑（Linux 上永远测不出来）

| 坑 | 表现 | 规避 |
|---|---|---|
| `curl.exe` | 动词表匹配失效，闸门整条放行 | 剥 `.exe` 后缀 |
| `C:\...\curl.exe` | 分词吃反斜杠，basename 失败 | 同时认 `/` 与 `\` |
| PowerShell 5.1 + BOM-less UTF-8 中文 `.ps1` | 解析报错 | 启动脚本一律纯 ASCII |
| 中文文件名进 zip | bsdtar 打成乱码，`启动DSH.bat` 变成 `���DSH.bat` | 交付包内文件名一律 ASCII |

### 4.5 验证必须"能红"

门禁写完就绿等于装饰。本轮所有关键测试都做了负控：

- logo 插件：用有 bug 的旧版跑同一套测试 → 3/6 失败、exit 1
- 控制台结构：删掉一个 `</section>` 复现 → 5/10 失败并指向根因
- 验收脚本：端口被别的实例占用时会拒绝跑，避免"打到别人身上还全绿"

---

## 5. 交付物

### 5.1 三个包

| 包 | 体积 | 内容 |
|---|---|---|
| `DSH-DSBOT-CLEAN-20261119.zip` | 537 MB | 可运行版：DSH + DS-Bot + 本群插件 |
| `DRT-DSH-DSBOT-CLEAN-20261119.7z` | 47 MB（339 MB 解开） | 源码版：DSH 源码 + DS-Bot + 二开产物 + 插件源码 |
| `DSBOT2-CHATLOG-20261119.zip` | 4.8 MB | 本群对话日志（可读 jsonl + 原始 zstd） |

### 5.2 不含什么（以及为什么）

| 剔除项 | 原因 |
|---|---|
| `c2/`、`drt-runtime/`、`workflow/`、`desshell/` | DRT 平台能力，不属于本交付定位 |
| `dsh-home/sessions/` | 历史会话（隐私） |
| `dsh-home/bot/`、`attachments/`、`storages/` | Bot 工作区与会话库（隐私） |
| `.credentials.yaml` | 模型 Key（凭据） |
| `resources/vault-assets/` | 加密资产库（DRT 侧） |

> 清理时在 `01` 树的 `apps/desktop/resources/drt-runtime/` 里发现过**自签私钥**与 `auto-login.js` 中的**硬编码口令**，已删除；
> `dsh-drt-proxy` 内的 mihomo secret 已脱敏为占位符。

### 5.3 部署三步

1. 解压 → 双击 `start-dsh.bat`（**不要**直接双击 `DesRedTeam.exe`：未清 `ELECTRON_RUN_AS_NODE` 会静默退出）
2. 首次启动配置自己的模型 Key
3. 需要重建源码时：在 `01-dsh-desktop-src` 内 `pnpm install`（依赖闭包 1.96 GB 未打进包）

---

## 6. 已知边界与后续

| 项 | 状态 | 说明 |
|---|---|---|
| L3 内核围栏 | **未做** | 专用 uid + iptables owner，是"AI 怎么写都出不了池"的唯一硬保证 |
| 代理池真实出口 | 无 | 目前只有本机 7897 一个上游；"有上游但全挂"未验 |
| 引擎服务化 | 未做 | 裸进程，机器重启不自启 |
| 长会话摘要损失 | 机制性 | 只能靠"阶段手动开新段 + 关键结论落盘"缓解 |
| 出厂 Bot 团队预置 | 设计完成 | 载体是 `bot/state.json`（50 KB）；需洗 id、改绝对路径、首次复制不覆盖 |
| 引擎工具补齐 | 已有 3 个 | `proxy_upstreams` / `proxy_health` / `proxy_events` |

---

## 7. 附：测试与门禁清单

| 套件 | 结果 | 覆盖 |
|---|---|---|
| `poc/acceptance.py` | 10/10 | 控制面可达、粘性、字节记账、空池 fail-closed、引擎挂掉可读报错 |
| `poc/selftest.py` | 17/17 | 引擎全链路 + 无矛盾态门禁 |
| `poc/judge.test.mjs` | 41/41 | `judgeHealth` / `pick` / `leakScan`（含 8 条防误杀） |
| `poc/ui-states.test.mjs` | 22/22 | UI 三态 + 缓存 + 布局规则 |
| `poc/console-structure.test.mjs` | 20/20 | DOM 结构 + 懒加载接线（含负控） |
| `poc/logo-plugin.test.mjs` | 6/6 | 品牌座替换、员工卡零改动（含负控 3/6 红） |
| `poc/fpguard.test.mjs` | 8/8 | 干净放行、本机留痕放行、三类泄漏拦截 |

---

## 8. 附：0.3.0 现状（2026-12-19，当前生效）

> 本节是 0.3.0-rc.4 升级后的现状快照；正文 §0–§7 为 0.2.1 历史基线。
> 完整差异与补丁清单见 [`现状-0.3.0.md`](现状-0.3.0.md)；未完成项见 [`优化方案-2026-12-18.md`](优化方案-2026-12-18.md)。

| 方面 | 0.2.1-rc.2（正文基线） | 0.3.0-rc.4 现状（已打补丁） |
|---|---|---|
| 首启鉴权 | `?token=` launch token | `dsh-desktop-session` cookie；补 `PDSTZ_NOAUTH_V1` + `PDS_AUTH_COOKIE_V1`（`dsh-home/dsh-auth.json`） |
| 全局钩子 | 旧 `vault-strip` 钩子 | 已剥除（`PDSTZ_NOAUTH_STRIPPED`），改为 asar 内生命周期补丁 |
| 子进程 runner | Win32 Job runner 正常 | 0.3.0 的 Job runner 在部分机器 exit 5 → `windowsJobUnavailable` 粘滞位 + `DSH_WINDOWS_JOB_RUNNER=0` 降级 + `PDS_RUNNER_STDERR_V1` |
| PTC 运行时 | — | `cordis.patch.yml` `ptc-runtime` 改用随包 `node.exe` + `dsh-home/ptc-bootstrap/process.js` |
| 插件兼容校验 | 看 `peerDependencies` | 有 `engines.dsh` 就只认它 → `dsh-pentest` 加 `engines.dsh`（`patch-dsh-pentest-dsh030.mjs`） |
| ToolsService | `ctx.tools.schemas()` | 已移除 → `ds-bot` 加 `dsBotToolNames()`（`patch-dsbot-dsh030.mjs`） |
| 便携隔离 | 读写 `~/.dsh` / 宿主 userData | `PDSTZ_PORTABLE_USERDATA_V1`（`dsh-home/userData`）+ `resolveDshHome` 默认 `dsh-home` |
| 出厂种子 | §6 设计完成未实施 | `start-all.bat` + 后端 `ensureDSHSeed` 双路径首启复制（已洗数据，幂等不覆盖）；`seed_drift` 自检通过 |
| 代理池 | 裸进程（§6「引擎服务化未做」） | `start-all.bat` 按需拉起 `pool-engine.py :19991`；**L1 注入**已做（`dsh-drt-proxy-inject` 给 pwsh/bash 前缀 `HTTP_PROXY`）；**L3 内核围栏仍待 Linux** |
| 市场安装器 | 依赖随包 pnpm | `fix-pnpm-link.mjs` 建 junction；`resolveDshEntry` 修 argv[1] 非 bin.js 的入口识别（`failed 0`） |
| 启动自检 | 无 | `GET /api/dsh/selfcheck` 7 项 checks + `runner`/`DSH` 运行检查，`overall=ok`（`data/selfcheck.json`） |
| 后端守护 | 无 | `server/dsh_guard.go` 20s 探测 + 退避重拉 |
| 当前进程 | — | DSH `:43110`（`PdsTzTeam.exe` ×6）/ DRT `drt-lite.exe :3573` / C2 `server_winsvc.exe :8095/:8084` / PG `:5432` / 后端 `:8787/:8080/:8788` / 代理池按需 `:19991`（详见 `开发方案.md` §2.3） |
| 团队与二开 Bot | §6 的 7 个 Bot + 1 群 | 7 个原团队 Bot + 3 个二开专门 Bot（`team_dev_lead` / `team_dev_dsh` / `team_dev_app`，标记 `team_bots_dev_v1`），agents 15→18 |
| 自改进周期 | — | `scripts/dev-eval.mjs`（8/8 门禁）+ `dev-improve.mjs` + `docs/dev-archive.jsonl`（genid 1-6）；automation「PdsTz 二开自改进周期」每日 09:00 |
