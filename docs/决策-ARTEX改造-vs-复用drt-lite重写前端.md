# 决策分析：在 ARTEX 上改造 vs 复用 drt-lite + 重写前端

> 2026-12-17。问题：「我们在 RuoJi6/ARTEX 基础上改造优化是否更简单？」

## 结论

**视「你要的成品边界」而定，但总体：在 ARTEX 上改对「做自主渗透平台/前端」更简单，对「保留 pdstz 既有能力（DSH内核+C2+workflow）」不更简单。**
一句话：**重写前端 → ARTEX 路线更省；要保留原项目全家桶 → 现路线（复用 drt-lite 后端）更省。**

## 一、ARTEX 的优势（「在它上改」省在哪）

1. **现成前端**：Next.js 完整 SPA，仪表盘/任务/资产/覆盖图/发现/流量/对话/Agent/LLM/拦截审批/日志/系统配置页都有；静态导出一份就内嵌进 Go 单二进制。省掉「重写 29 个页面 + 桥接 iframe」这一整个大模块。
2. **后端是 Go 源码、可改**：原项目 DRT 后端是 **Go 无源码**（只能打 3 字节补丁）；ARTEX 后端源码全开，能自由加模块/改数据模型。这是「原路线」的最大硬伤被它抹平。
3. **多 Agent 框架现成**：planner/worker/mainagent + 双图（探索图/资产图）+ 审批门 + MCP 服务端 + skills 加载（SKILL.md + scripts，已验证是 Claude-skill 格式，**可直接丢新技能目录**）——这些都是你原项目 `workflow-pipeline`/多代理要重造的东西。
4. **产品化程度高**：PostgreSQL 幂等迁移、Docker/install/update/回滚、ScopeSentry 资产同步、6 渠道通知、i18n 中英、CI 报告 SARIF。
5. **技术栈匹配**：Go 后端 + Next.js 前端，正是你 `开发方案.md` 里「后端复用 Go + 重写前端」的现成实现版，且前端是可改源码（不是编译产物）。

## 二、ARTEX 的代价（「在它上改」不省的地方）

1. **不是「改几行就行」**，而是「换底座」：ARTEX 自带数据模型/引擎/agent 框架，改它等于嵌进它的体系。你原项目的 DSH 内核、DesShell C2、workflow A 线（fscan/spray/ehole/vshell_mcp）、pentrack、gsl5、供应链/态势网络——**这些 ARTEX 一个都没有**，要重做成 ARTEX 的 skill/tool/MCP 放进去。
2. **数据库依赖重**：ARTEX 强依赖 **PostgreSQL** + 可选 Docker/TUN 透明网关/沙箱容器。原项目是「单 exe 绿色运行 + Electron 桌面壳」的形态，换 ARTEX 意味着部署形态大改（要装 PG、可能要 Docker），桌面一键跑体验会丢。
3. **形态不同**：原项目是「桌面 Electron 壳 + 多内嵌面板（DSH 43110 / DesShell 8095）+ C2」；ARTEX 是「浏览器访问的 Go 单体」。若你的产品必须保留 Electron 桌面壳 + C2 面板，ARTEX 覆盖面不够，得另起模块对接。
4. **Codebase 体量大、耦合深**：Go 后端有 engine/norma SDK/双图/guard/intercept/traffic/mcphttp/notify/report/selfupdate 等大量子系统，改核心流程 = 读大量 Go 代码；前端 Next.js 也大。「改造」的实际成本 ≈ 学习 ARTEX 内部 + 迁移你的差异化能力。
5. **许可**：ARTEX 是 **AGPL-3.0**——如果你打算闭源分发/商业化，AGPL 传染性强（衍生必须开源）；原路线（复用 drt-lite 二进制 + 自研前端）没有这个约束。**这是最容易被忽略的硬门槛。**
6. **平台差异**：ARTEX 透明网关 TUN+gVisor/iptables 是 Linux 特性；Windows 上那套沙箱/网关能力有限（它发了 Windows 包，但网络层能力主要面向 Linux/Docker）。

## 三、两条路线的成本对照

| 维度 | 路线 A：复用 drt-lite 后端 + 重写前端（现方案） | 路线 B：在 ARTEX 上改造 |
|---|---|---|
| 前端界面 | 现为 6197 行原生 JS 要重写（Vue3/React 29 页）— **主要工作量** | Next.js 现成，可改源码 — 省整块 |
| 后端源码 | Go 无源码，只能补丁复用 | Go 源码全开，可改 — 优 |
| 保留 DSH/C2/workflow | 原生就有（现成能跑） | 全要重做/另起模块 — 劣 |
| 多 Agent 自主渗透能力 | 有（但旧、分散在 workflow/prompt） | 现成成熟（planner/worker/双图）— 优 |
| 部署形态 | Electron 桌面单 exe 绿色 | 浏览器 + PG（+Docker）— 劣 |
| 学习/改造成本 | 前端重写为主 | 读懂 Go 大系统 + 迁移差异化能力 | 
| 许可 | 无约束（自研） | **AGPL-3.0 传染** — 劣 |

## 四、给你的一句话决策建议

- 若目标是**「做一个 AI 自主渗透平台（Web 版）前端/产品」**、且能接受 PostgreSQL / 浏览器访问 / AGPL：**在 ARTEX 上改更简单**，直接复用它的平台骨架 + 双图 agent，把 pdstz 的 workflow（fscan/spray/ehole）写成它的 skill/tool；你甚至可拿它的前端当参考实现。
- 若目标是**「保留原 pdstz 全家桶（Electron 桌面壳 + DSH 内核 + DesShell C2 + workflow A 线）且要自主可控/可闭源/绿色运行」**：**现路线（复用 drt-lite 二进制 + 重写前端）更稳**，且避免 AGPL 风险；重点是照 ARTEX 的**前端页面结构与交互**重写界面、照它的**审批门/MCP/双图**补强后端能力。
- **折中（推荐考虑）**：**前端界面与交互照着 ARTEX 抄/借**（Next.js 静态导出，或者 Vue 重写），但**后端继续用 drt-lite**（不换 PG/不改引擎），两个世界各取其长，且不沾 AGPL（只借鉴思路/布局，不复制代码）。

## 五、若选 ARTEX，必须提前评估的 4 件事

1. **AGPL 合规**（能否闭源/商用）。
2. **PostgreSQL / Docker 部署验收**（你的用户是否接受）。
3. **C2 / DSH 内核 / workflow 的迁移落地方式**（做成 skill 或 MCP 工具接入 ARTEX agent 的工具集）。
4. **ARTEX 后端本身也要改**（不是零改）——评估你团队对 Go 的熟悉度。
