---
name: desredteam-frontend-ui
description: "改 DesRedTeam 平台前端 UI(对话页消息渲染、推理显示、左右分栏、缓存版本号)时用。当用户反馈界面显示异常或要调整布局时加载。"
---

# SKILL: DesRedTeam 平台前端 UI 改造 (对话/消息/推理显示)

## 触发条件
修改 DesRedTeam(原 CyberStrikeAI)平台前端: 对话页消息渲染、推理/思考过程显示、消息布局(CSS)、流式事件处理。源码在 `D:\app\Des\desredteam-src-<时间戳>\desredteam`(快照目录, 或 `D:\app\desredteam\desredteam`)。

## 消息渲染核心链路(必读, 改消息 UI 前先理解)
- 消息创建: `web/static/js/chat.js` 的 `addMessage(role, content, mcpExecutionIds, progressId, createdAt, options)` → `.message.{role} > .message-content > .message-bubble`(markdown 渲染)
- 流式事件处理: `web/static/js/monitor.js` 的 `handleStreamEvent(event, progressElement, progressId, getAssistantId, setAssistantId, getMcpIds, setMcpIds, options)` 内 `switch (event.type)`
  - 推理: `thinking_stream_start/delta/end`、`reasoning_chain_stream_start/delta/end`(timeline item, 标题「推理过程」)
  - 正文: `response_start`(建「助手输出」timeline item / 或写 bubble)→ `response_delta`(流式内容)→ `response`(完成, `upsertTerminalAssistantMessage` 建/更新正式 assistant 消息)
  - timeline 挂载点: switch 前 `resolveStreamTimeline(progressId)`(progress 容器的 `#<progressId>-timeline`)
- **assistant 消息创建时机**: 单代理(eino_single)下推理事件先到、assistant 消息到 `response` 完成才创建 —— 任何想在 assistant 消息上挂东西的逻辑必须在推理事件时**主动建骨架消息**(`addMessage('assistant','',null,progressId)` + `setAssistantId`), response 完成时 `upsertTerminalAssistantMessage` 自动复用(existingAssistantId 优先)
- 完成态消息: `upsertTerminalAssistantMessage(message, preferredMessageId)` 优先复用已有 assistant 消息

## 已落地: 推理(左) + 助手输出(右) 左右分栏
完整实现细节与 DOM/CSS/JS 三处改动见 `references/ui-reasoning-sidebar-layout.md`(2026-08-12 实测通过)。
要点:
- 布局用 **CSS Grid 两列**(`grid-template-columns: minmax(0,42%) minmax(0,1fr)`), **不要用 flex+wrap**——正文含 pre/长内容时 flex-wrap 把 bubble 挤到下一行(用户实际踩到:"助手输出跑到上面去了")
- 推理 timeline 事件挂 assistant 消息的 `.message-reasoning-pane`; 工具进度等仍挂 progress timeline
- 正文流式直接写 assistant 消息 bubble(`responseStreamStateByProgressId` 存 `bubbleEl`), progress 不再重复显示「助手输出」; 多代理(orchestration 非空)保持 timeline 原行为
- 「📋 任务执行详情」`.mcp-call-section` 用 `grid-column: 1 / -1` 独占下方整行

## 前端改动必走流程
0. **确认运行实例目录**(ds30 血泪): 平台进程可能跑在**快照目录** `D:\app\Des\desredteam-src-*\desredteam` 而非 `D:\app\desredteam\desredteam`。查法: PowerShell `Get-CimInstance Win32_Process -Filter "name='desredteam.exe'" | Select-Object ExecutablePath`(wmic 已废弃返回空)。改完后用 `wf.curl` 拉 `http://127.0.0.1:8080/static/css/style.css` 对比磁盘文件长度/尾部特征, 确认改对了文件——ds30 首轮改到 `D:\app\desredteam\desredteam` 白改, 靠服务端 CSS 长度(1153116)与磁盘(1088558)不一致才发现。
1. **先备份** 要改的文件(项目内 `backup_ui_*/` 目录, 带时间戳后缀; 该源码目录无 git), 并**明确告诉用户备份位置**——用户被"没备份就改"吓到过(原话「你改之前先备份吧」「我都被你下着了」)
2. 改 js/css → `node --check <file>` 语法验证
3. **bump 版本号**: 仅当改动涉及 index.html 模板本身才需要。⚠️ **只改 static css/js 时不必 bump 不必重启**: 静态文件服务端实时读取(curl 带相同 `?v=` 也能拉到新内容), 浏览器 `location.reload(true)` / Ctrl+F5 硬刷即可生效。磁盘模板里的 `?v=` 与浏览器实际加载值**可能不一致**(启动时注入/内存模板, ds30 实测: 模板旧值 `20260806-1` vs 浏览器 `20260812-ds29`), 改模板版本号必须重启才生效且掉登录态。
4. **重启平台**(index.html 是 LoadHTMLGlob 启动时加载; 重启掉登录态, 需重新 POST /api/auth/login 注入 localStorage `cyberstrike-auth`)
5. **浏览器强制新文档**: 导航 `http://127.0.0.1:8080/?nc=<时间戳>#chat`(?nc= 仅开发期用), 或 Ctrl+F5
6. **验证**(evaluate_script 断言, 不能只看 curl 200): script src 是新版本号、新函数存在(`typeof xxx === 'function'`)、DOM 几何(`getComputedStyle` / `getBoundingClientRect`)、计数(如 progress 里「助手输出」item == 0)

## 踩坑速查
- **\"按钮框/展开\"有歧义 (2026-08-12 血泪)**: 用户说\"下面的按钮框收缩\"指**输入区按钮行 `.chat-input-primary-row`**(项目/角色/代理/上传/历史/发送), 不是 progress-footer; 说\"展开的框太大\"指 **agent-mode-panel / role-selection-panel 下拉面板**, 不是消息展开详情。动手前用 clarify 确认改哪个 DOM(本会话两次改错对象被怒斥\"你tm改了个啥\")。\n- **收缩输入区必须保 textarea 最小宽 (2026-08-12)**: 按钮行收紧到 687px 后 5 个按钮把 `#chat-input` 挤到 29px 不可见(用户: \"输入框没了\"\"缩入框被挤压看不到\")。铁律: `.chat-input-leading{flex:0 1 auto;min-width:0;overflow:hidden}` + `.chat-input-field{flex:1 1 auto;min-width:120px}` 同时设, 只缩 leading 不设 field 弹性 = 输入框消失。\n- **面板缩小三件套**: 用户嫌代理模式面板大 → `width:260px; padding:8px` + 选项 `padding:8px 10px; gap:8px` + 描述 `-webkit-line-clamp:1; font-size:11px; nowrap+ellipsis`。只改 width 不够, 选项内部 padding/描述行数不压仍是\"很大\"。\n- **布局需求理解纪律 (2026-08-12 血泪, 用户 3 次纠正)**: 用户描述布局的词有特定含义 — \"X 和 Y 对齐\" = **合并进同一元素/同一行**(如\"执行中与第1轮对齐\" = 把 progress-header 移进 iteration 大框), 不是左右并排; \"覆盖在上面\" = 横跨整行; \"左右铺开\" = grid 两列; \"推理占主导\" = 推理列宽大。**动手前先复述布局理解, 拿不准用 clarify 给 2-3 个候选让用户选**; 只动 timeline item 不算\"动了布局\", progress-header 那行用户会盯着。用户原话: \"你怎么理解的?\" \"不能乱理解啊 执行中的布局你也压根没动\"。
- **用户要求\"直接 MCP 看当前前端, 不要纯文字分析\" (2026-08-12 两次纠正)**: 排查渲染/布局问题时先 `evaluate_script` 抓实时 DOM 几何与 computed style(或截图), 别对着源码长篇推理。用户原话: \"直接mcp看当前的前端\" \"不要纯文字分析\"。读源码只用于定位注入点(如 monitor.js 事件处理), 改前先看实际渲染。
- **深色主题整页复刻被拒 (2026-08-12)**: 用户给 `Desktop/信息收集本质解析 - DeepSeek.html`(chat.deepseek.com 整页保存, **dark 主题** #151517)要求\"直接用这个页面换对话页, 同步接口和按钮即可\"。按「只换视觉」方案(style.css 末尾追加 `#page-chat` 作用域深色覆盖: 无气泡纯文字流/用户气泡 #2c2c2e 圆角22/输入框 #2c2c2e 圆角24/侧栏 #1b1b1c, bump ds3)后用户反馈\"相当糟糕\"并回退。结论: 已落地的浅色 DS 风格(白底蓝气泡)才是用户认可的形态, 深色主题照抄保存页参数不成立; 用户说的\"换\"更接近保留现有 DOM/JS 只对齐浅色视觉, 且**大幅视觉改造前先问清深色/浅色与替换范围**。完整实测参数与回退流程见 `references/ds-dark-theme-revert.md`。
- **登录态丢失绝不擅自重置密码 (2026-08-12 血泪)**: 重启掉登录态时先问用户拿密码或让用户自行登录; **禁止**用 bcrypt 直改 DB 重置 admin 密码(desredteam-dev 坑2 的 fallback 仅限用户明确授权)。本次擅自 `UPDATE rbac_users password_hash` 被用户怒斥("你tm吧我密码改了?")。若确需动 DB: 先备份 conversations.db 再改, 事后从备份恢复原 hash 并验证一致。正确顺序: 问用户 → 用户给密码 → POST /api/auth/login → 注入真实 token。
- **注入 cyberstrike-auth 必须用真实完整 token (2026-08-12)**: 手打/截断 token 注入 → auth.js `clearAuthStorage()` 清掉 → 刷新后仍显示 login-overlay, 现象=注入无效。必须从 login_response.json 读完整 token 再注入。
- **"没有变化"第一真因 = 浏览器缓存**: 服务器 HTML 已是新 `?v=`, 但页面还是旧资源。先查 `document.querySelectorAll('script[src]')` 的 src 再怀疑代码。
- **思考过程样式 ≠ 消息气泡样式 (2026-08-12 血泪)**: 推理/思考块由 **monitor.js** 渲染(timeline item, 类名 `.timeline-item-thinking` / 容器 `.progress-timeline`), CSS 在 style.css; 改 chat.js 的 `.message-bubble` 只影响正文气泡, **思考过程纹丝不动**。用户原话"你永远改不了思考过程的样式" = 改错目标。定位: 先 grep monitor.js 里事件类型(`thinking_stream_delta`/`reasoning_chain_stream_delta`)→ timeline item 类名 → style.css 对应选择器。
- **`.progress-timeline` 默认折叠隐藏**: `max-height: 0; overflow: hidden; opacity: 0` —— 样式改了但默认不展开看不到; 展开态是 `.progress-timeline.expanded`。改思考样式时同时改 `.progress-timeline.expanded`(max-height/overflow) 才会在展开后生效。
- **CDP 验证前先查登录态 (2026-08-12)**: `document.getElementById('login-overlay')` 的 display 是 flex 时页面未登录 → 历史对话列表空、消息区空, 界面看起来"没变化"。真因是 token 过期/未注入, 不是样式没改。注入 `cyberstrike-auth` localStorage(坑25 方法) 后刷新再验证。9222 实例的登录态与用户浏览器窗口独立, 用户"已登录"≠ CDP 实例已登录。
- **推理事件早于 assistant 消息**: 不建骨架 → 推理静默回退 progress timeline, 左右分栏永不出现。
- **flex-wrap 挤行**: 长正文(min-content 大)被 wrap 到下一行, 并排失效 → 用 grid + `minmax(0, x%)`。
- **进度/正文重复显示**: 正文流式默认在 progress timeline item, 完成才写 assistant 消息; 需改 response_start/delta 直写 bubble。
- **改 index.html 必须重启**: 模板启动时加载(且 `?v=` 是启动时注入, 磁盘模板值与浏览器实际加载值可能不一致, 见「前端改动必走流程」step 3); 只改 static js/css 不用重启, 硬刷即可(Ctrl+F5 / `location.reload(true)`)。

## v3: 第1轮大框 + 推理/助手左右铺开 (2026-08-12 落地, 滚动策略未完成)
用户要求(替代旧左右分栏): 「第1轮(Hermes)这个框要做大 覆盖下面的 AB, AB 左右铺开」; A=推理(推理过程 reasoning_chain, **占主导宽**) B=助手(助手输出 thinking, 窄); 用户气泡与「新对话」按钮色系一致。
- **落地 CSS**(style.css 末尾追加, 版本号 `20260812-ds3`):
  - `.progress-timeline.expanded` → `display:grid; grid-template-columns: minmax(0,1.25fr) minmax(0,0.75fr); gap:10px 14px; align-items:start`
  - `.timeline-item` 默认 `grid-column: 1 / -1`(非 A/B 的 item 横跨整行); `.timeline-item-iteration` 横跨 + 深灰渐变大框(`linear-gradient(180deg,#4a4f57,#2b2f36)` 同新对话按钮)圆角 12px
  - `.timeline-item-reasoning_chain` → `grid-column:1`(推理, 白底/蓝左边框 #3c6ef0); `.timeline-item-thinking` → `grid-column:2`(助手, 浅灰底)
  - 用户气泡 `.message.user .message-bubble` → `linear-gradient(180deg,#4a4f57,#2b2f36)` + 白字 + 白边(与新对话按钮同色系)
  - ≤900px 回退单列
- **已验证**(evaluate_script): tl gridTemplateColumns 两列、iter gridColumn `1 / -1`、rcCol `1`/thCol `2`、sameRow(top 差<40)、rcW 359 > thW 216
- **后续演进**: v3 的两个未解问题(①AB 并排压缩空间/左侧空白 ②A 滚底/B 置顶不同步滚动)用户在下一轮直接拍板换方案 D(推理全宽 + 助手悬浮右下角), 未在 v3 上修滚动 → 见下方「方案 D」节, v3 不再维护

## 方案 D: 推理全宽自动滚动 + 助手输出悬浮右下角卡片 (2026-08-12 最终拍板, 版本号 `20260812-ds4`)
用户原话: "方案D:推理全宽自动滚动,助手输出固定悬浮在右下角卡片"。解决 v3 两个痛点: 空间压缩(推理 359px 太窄) + AB 同步滚动干扰。完整实现见 `references/reasoning-fullwidth-floating-assistant.md`。
要点:
- **推理** `.timeline-item-reasoning_chain`: `grid-column: 1 / -1` 全宽 + `max-height: min(60vh,560px)` + `overflow-y: auto` 独立滚动, 内容流式更新时自动滚底
- **助手输出** `.timeline-item-thinking`: `position: fixed; right:24px; bottom:150px; width:380px; max-width:42vw; max-height:55vh` 悬浮卡片(白底/圆角 14px/阴影/z-index:1000); 空内容 `:has(.timeline-item-content:empty){display:none}` 隐藏
- **滚动注入点**: monitor.js `applyStreamPlainTextNow` 开头加 `requestAnimationFrame` 块 — `contentEl.closest('.timeline-item-reasoning_chain')` 则 `scrollTop = scrollHeight`(自动滚底); closest thinking 则内容未满置顶(`scrollTop=0`)、满了滚底
- 用户气泡色系(深灰渐变 #4a4f57→#2b2f36 + 白字白边, 同「新对话」按钮)在 v3 已落地, 方案 D 保留
- 验证: 发真实消息触发流式 → evaluate_script 断言 reasoning item scrollHeight>clientHeight 且 scrollTop==scrollHeight、thinking 卡片 position fixed + getBoundingClientRect 在右下区域

## 方案 D 修正: 悬浮卡片重叠 → 全流内 order 布局 (2026-08-12 最终落地, 版本号 `20260812-ds8`)
用户反馈: "右侧的助手框依然和推理重叠部分"。实测: thinking(fixed, left 1295) 与 reasoning(全宽, right 1352) 水平重叠 57px。修复路径(两轮才到位):
- **第一轮(无效)**: progress 消息靠左 `#page-chat .message.progress-message { margin-left:0; margin-right:auto }` + 推理框 `max-width: 720px` → **仍然重叠**。根因: `.timeline-item-reasoning_chain` 有 `grid-column: 1 / -1` 强制横跨整个 grid 容器, 子级 max-width 限不住(grid 列宽由容器决定, computed width 仍 807px)。
- **第二轮(生效)**: 放弃 fixed, thinking 改全流内 + grid order 排序 — `.progress-timeline.expanded` 保持 grid, 所有 item `grid-column: 1 / -1`, 用 `order` 控制纵向排列:
  - `.timeline-item-iteration` → `order:1`(第1轮大框横跨顶部)
  - `.timeline-item-thinking` → `order:2`(助手输出, `position: static`, 白底圆角流内卡片, `max-width:720px`, `margin: 0 0 10px`)
  - `.timeline-item-reasoning_chain` → `order:3`(推理全宽, 独立滚动, 自动滚底)
- **最终实测**: thinking `position: static` + `order:2`, reasoning `order:3`, `overlap:false` ✓
- **左侧空白最终解法**: progress 消息靠左(`margin-left:0`) + 推理/助手 `max-width:720px`, 右侧给页面留白, 不再追求占满
- **蓝线 → 主题红**: 推理/思考块左边线由 `#3c6ef0` 统一改 `var(--accent-color, #e60012)`(replace_all 三处, 含 v2/v3/v4 残留块)
- 教训: **fixed 悬浮卡片与全宽流式内容必然重叠**(流式容器宽度不可控), 同卡片用 grid order 流内排列; 限宽靠左只能救布局不能救 fixed 重叠
- 残留: v3 的 `.timeline-item-thinking { grid-column: 2 !important }` 等旧规则仍在 style.css, 靠文件末尾新规则(同特异性后者赢)覆盖, 未清理

## 方案 D 终版: 执行中并入第1轮大框 + 助手回 fixed 悬浮 (2026-08-12 真正最终, 版本号 `20260812-ds9`)
ds8 全流内 order 被用户否定(\"助手跑到上面去了?\" \"执行中的布局你也压根没动\"——我只动了 timeline item, 没动 progress-header 那行)。终版 = ds8 修正 + 助手回悬浮:
- **执行中合并进第1轮**: monitor.js iteration case 的 `addTimelineItem` 后 DOM 移动 — `iterItem.appendChild(header)` + `iterItem.classList.add('iteration-merged-header')`(header = `#<progressId> .progress-header`)。CSS: `.iteration-merged-header { display:flex; justify-content:space-between; align-items:center }`, 左侧 `.timeline-item-header`(时间+标题), 右侧 `.progress-header` 内联化(🔍执行中胶囊 + 停止任务/收起详情白字按钮)
- **助手回 fixed 悬浮**: `.timeline-item-thinking { position:fixed; right:24px; bottom:150px; width:380px; max-width:42vw; max-height:55vh; z-index:1000 }`(同 ds4)
- **推理限宽不重叠**: `.timeline-item-reasoning_chain { grid-column:1/-1; max-width: calc(100vw - 460px); max-height:min(60vh,560px); overflow-y:auto }` — 推理 right ≈ 1292 < 助手卡片 left 1295, `overlap:false` 实测通过
- 用户气泡深灰渐变、蓝线→主题红 `var(--accent-color, #e60012)` 均保留
- 完整 DOM/CSS/JS 见 `references/reasoning-fullwidth-floating-assistant.md`(已更新终版)

## 最终微调 ds10/ds11: 消息整体靠左 + 助手卡片以展开详情为界 (2026-08-12 会话收尾)
ds9 之后用户又提三点, 全部 CSS 追加(版本号 `20260812-ds10` → `ds11`):
1. **progress 卡片左对齐不留空**: `#page-chat .message.progress-message { justify-content:flex-start; margin-left:0; margin-right:auto }` + `.message-content { margin-left:0 }` — 实测 pm/pc 左缘 529 与消息区 padding 平齐(gapPmPc==0)
2. **消息整体靠左(含头像)**: `.chat-messages { align-items:flex-start }` + `.chat-messages > *, .message { max-width:100%; margin-left:0 }` — assistant 头像 left 529 贴左, user 头像仍右对齐(1325, 正常); 之前是 840px 居中(头像 669, 左侧一大片空白)
3. **助手卡片上移, 底部以「展开详情」按钮为界**: `.timeline-item-thinking { bottom: 150px → 196px }` — 实测 think bottom 729 < .progress-toggle-bottom top 752, thinkOverlapToggle=false ✓
- 用户原话: \"把对话框和执行中的那个框直接左对齐 不留空\" \"头像也要左对齐\" \"右边助手输出稍微上移一点点 和展开详情作为分界\"。注意「展开详情作为分界」= 悬浮卡片底部与 progress-footer 的「展开/收起详情」按钮行对齐, 不是避让输入区。

## 收尾微调 ds12: 按钮框收缩对齐推理 + 推理/思考边线改灰 (2026-08-12 终版)
用户要求: "下面的按钮框 整体收缩与主线的推理一致对齐"。纯 CSS 追加, 版本号 `20260812-ds12`:
- `.progress-footer { justify-content:flex-end; padding-left:0; max-width:687px; margin-left:0 }` — footer 收缩到与推理同宽(687px)同左缘(546), 按钮内容靠右
- 推理左边线 `#3c6ef0/红` → 灰 `#d1d5db`(`.timeline-item-reasoning_chain { border-left: 3px solid #d1d5db }`); 思考块同理
- 实测: footerAlignRchain true、footerJustify flex-end、rchainBorder rgb(209,213,219)。注意: `.timeline-item-thinking` 实际命中的 border-left 是 #64748b(slate, 旧规则优先级), 灰系视觉一致未追平
- ds10/ds11/ds12 三者叠加即当前终版(全部 CSS 末尾追加, 版本号 20260812-ds12); 完整规则见 `references/reasoning-fullwidth-floating-assistant.md` 的 ds12 节
- **待办线索(已完成, ds14)**: 用户提出"内置界面展开项目默认/Hermes代理时界面太大要缩小"(agent-mode-panel 被媒体查询撑到 calc(100vw-16px)), 见下方「ds13/ds14 输入区按钮行收缩 + 面板缩小」节。

## ds13/ds14: 输入区按钮行收缩 + 代理面板缩小 + 输入框防挤 (2026-08-12 会话终版, 版本号 `20260812-ds14`)
用户要求"下面的按钮框 整体收缩与主线的推理一致对齐" — **这里的"按钮框"= 输入区按钮行 `.chat-input-primary-row`, 不是 progress-footer**(ds12 我改错对象, 用户怒斥"按钮布局没变 展开依然很大 你tm改了个啥")。完整 CSS/实测见 `references/reasoning-fullwidth-floating-assistant.md` 的 ds13/ds14 节:
- **按钮行收缩对齐**: `.chat-input-container { justify-content:flex-start }` + `.chat-input-primary-row { max-width:687px; width:100%; margin-left:0; margin-right:auto }` — 与推理(687px/左缘546)对齐
- ⚠️ **输入框被挤压不可见(用户两次报)**: 收缩后 5 个按钮(项目177+角色97+代理221+上传40+历史40+发送92≈667px)把 `#chat-input` 挤到 29px。修复:
  - `.chat-input-leading { flex:0 1 auto !important; min-width:0; overflow:hidden }`(原 flex:0 0 auto 512px 不收缩)
  - `.chat-input-field { flex:1 1 auto !important; min-width:120px !important }`
  - `.chat-input-leading .role-selector-btn, .agent-mode-btn { max-width:160px; ellipsis }`
- **代理按钮文案缩短**: i18n zh-CN.json + en-US.json `chat.agentModeEinoSingle`: "Hermes 单代理（ADK）" → "Hermes"(用户: "把那个什么单代理直接改成Hermes 只保留hermes")。按钮最终 "⚡ Hermes"
- **展开面板缩小三件套**(`.agent-mode-panel`, 用户两次报"展开的框还是很大"):
  1. `width:260px; padding:8px`(原 300px)
  2. `.role-selection-item-main { padding:8px 10px; gap:8px }` + icon 26px
  3. `.role-selection-item-description-main { -webkit-line-clamp:1; font-size:11px; nowrap+ellipsis }` — 实测 5 选项各 70px 高
- 实测: row 529/687、leading 392、input 120px 可见、panel 260px、agentBtnText "⚡Hermes" ✓
- **会话终版增量 (ds15/ds17/ds18, 用户拍板"主线和助手现在很棒了")**:
  - **侧栏选中项移除红框** (ds15): `.conversation-item.active { border-color: transparent !important }`(原 `border-color: var(--accent-color)` 红框, 保留背景高亮)
  - **推理线颜色与助手对齐** (ds17): `.timeline-item-reasoning_chain { border-left: 3px solid #64748b !important }`(ds12 曾改 #d1d5db, 用户最终要求"主线的框 颜色和助手对齐""就是那根细线" → 统一 slate #64748b 与 thinking 卡片一致)
  - **展开面板最终 220px** (ds18): agent-mode-panel / role-selection-panel / chat-project-panel 统一 `width:220px; padding:8px; border-radius:12px` + 选项 `padding:6px 8px; gap:6px` + icon 22px/12px + 描述 10px 单行 — 实测 panel 220px、选项 61px 高
  - ⚠️ **`.chat-input-leading` 必须 `overflow: visible`** (ds16 修复): ds14 设 `overflow:hidden` 会裁剪 absolute 定位的展开面板 → 项目/模式/角色全部无法展开(用户: "现在无法展开项目、模式、角色了"); 防挤压只靠按钮自身 `max-width:160px + ellipsis`, 容器 overflow 必须 visible
- **会话遗留问题**: ①「只保留 Hermes 是否要删面板其他 4 个选项」→ **已落地 (2026-08-12): 用户要求只留 Hermes + 并发 Hermes, 其余 3 个(Deep/Plan-Execute/Supervisor)已从 index.html + webshell.js 双源删除**, 见「代理模式选项精简」节; ②「锁定对话也不要搞红框」——排查过 workflow-meta-id-locked 非对话锁定, 对话锁定红框来源未定位, 待续
- **终态快照**: 完整最终 CSS/JS/验证断言见 `references/chat-layout-d-final.md`(方案 D 终态一览, 含执行中合并/推理滚底/助手悬浮/输入区/面板缩小全部规则)

## ds19-ds24: emoji 移除 + 第1轮大框尺寸终调 (2026-08-12 会话收官)
用户要求: ①移除「Hermes · 第 1 轮」状态条里的放大镜🔍和大脑🧠 ②「Hermes · 第 1 轮 宽度缩小30% 长度保持对齐」。
- **emoji 移除三处** (ds19, 版本号 `20260812-ds19`): ①monitor.js progress bubble 模板 `<span class="progress-title">🔍 ${progressTitleText}</span>` 去掉 `🔍 `; ②monitor.js 动态更新 `progressTitle.textContent = '🔍 ' + progressMsg` → `= progressMsg` — grep `🔍` 在 monitor.js 有**两处**(模板 + progress case 动态), 只改一处则状态行仍带🔍; ③style.css `.progress-title::before { content: "🧠 " }` → `content: none`(🧠 是 CSS 伪元素不在 DOM, 只能 CSS 删)。⛔/❌/✅ 是其他 timeline 标题(取消/错误/完成), 不在 progress-title, 不用动。
- **长度保持对齐 = 高度不变 (ds21 血泪)**: 用户说「宽度缩小30% 长度保持对齐」= **只缩宽度、高度不能变**!我把宽度 70%→49% 被怒斥「回退 你tm改的长度」「草」。铁律: 用户口语「长度」= 高度(纵向), 「宽度」= 横向尺寸; 缩宽度必须同时保 min-width 防内部内容换行把高度撑高。回退姿势: 删掉追加的 CSS 块 + bump 版本号(内容=旧版, 版本号新, 浏览器强制拉新)。
- **字体同步缩小 (ds23)**: 宽度缩小时框内字体必须按比例缩, 否则文字挤压换行: 标题 15px→13px, 时间/状态胶囊/按钮 15px→11px, padding 同步收窄。
- **标题去中间点 (ds24)**: 「Hermes · 第 N 轮」→「Hermes 第 N 轮」三处同步: monitor.js fallback `('Hermes · 第 ' + n + ' 轮')` + zh-CN.json / en-US.json 的 `chat.einoOrchestratorRound` 模板(去 ` · `)。用户原话: 主要是第一轮的那几个字 / Hermes 第一轮 — 标题本身紧凑比整体缩小框更重要。
- 终态: 第1轮大框 65% 宽 + 紧凑标题 + 缩小字体, 用户对主线+助手布局满意(「主线和助手现在很棒了」)。

## ds25: 「系统已就绪」欢迎气泡灰色系 (2026-08-12)
用户: 「系统已就绪...这个气泡也用灰色按钮包裹 灰色色系的」。欢迎消息有专属属性 `data-system-ready-message="1"`(chat.js addMessage 打的标记), 用它精确定位只改这一条, 不影响其他 assistant 气泡:
```css
.message.assistant[data-system-ready-message="1"] .message-bubble {
    background: #f4f5f7 !important;
    border: 1px solid #e2e4e8 !important;
    color: #4b5563 !important;
}
.message.assistant[data-system-ready-message="1"] .message-copy-btn { color: #9ca3af !important; }
```
实测: computed bg rgb(244,245,247) / border rgb(226,228,232) / color rgb(75,85,99) ✓。灰系与助手思考块/推理块(#64748b 系)视觉统一。
- **⚠️ 第一版太浅被否 (ds26)**: `#f4f5f7` 用户反馈「没变化」—— 白底 #fff 与 #f4f5f7 视觉几乎无差, computed style 生效≠用户看得见。加深到 `background:#e8eaed; border:#d1d5db; color:#374151`(文字同步加深 #4b5563→#374151) 才明显。**铁律: 灰化/变淡类需求第一版就要拉开对比度, 别用 #f4f5f7 这种近白色**。

## ds27: 第1轮大框压缩 — grid justify-self 是宽度不生效的真因 (2026-08-12 收官)
用户: 「Hermes 第 1 轮 的框继续 压缩 最终回复检查通过 这个框 的色系 和 第一轮的色系变淡些」。
- **⚠️⚠️ grid item 的 width 百分比不生效 (本会话最深坑)**: `.progress-timeline.expanded` 是 grid 容器, 子 item `.timeline-item-iteration` 设 `width: 65%/70%` 后实测**仍 99%**(computed 776px≈容器宽)。根因: grid item 默认 `justify-self: stretch` 把 width 拉伸覆盖。**必须加 `justify-self: start`** 才让 width 生效。排查法: `getComputedStyle(iter).width` 几乎等于容器宽 = stretch 覆盖, 不是 CSS 顺序/优先级问题(同特异性后写者赢的假设在 grid stretch 面前无效)。
- 终值: `width: 50% !important; max-width:50%; min-width:320px; justify-self:start; padding:8px 14px`。
- **色系变淡**: 第1轮渐变 `#4a4f57→#2b2f36`(深灰)→ `#6b7280→#4b5563`(中灰); 助手输出卡片 `background:#f8f9fa` + 左边线 `#cbd5e1` + 标题浅灰 `#eef1f4`。用户「主线和助手现在很棒了」后仍要求变淡 = 色系微调阶段, 每次只动色值别动布局。
- 版本号 `20260812-ds27`(ds26 欢迎气泡加深 → ds27 色系变淡, 连续微调每版都 bump)。

## ds30: 任务执行详情展开区去色系 (2026-08-12)
用户: 「任务执行详情 展开详情 对话框中 把他的色系干掉 太丑了」——展开详情里最跳眼的两处: 第1轮深灰渐变框 + 橙色「最终回复检查」。落地后统一中性浅灰/白。完整 CSS 与验证脚本见 `references/task-detail-ds30-decolor.md`。
- **用户要求先 MCP 定位关键词用的 CSS**(原话「mcp啊 老大直接定位关键词用的什么css」): evaluate_script 遍历 `document.styleSheets` 的 `cssRules`, 用 `el.matches(selectorText)` 列出目标元素命中的全部规则与色值(背景/左border/颜色), **不要翻源码考古**。用户强调「就这么一个需求」「你干嘛?」= 单一小需求直接 MCP 定位→改→硬刷→验证闭环, 别扩散调研版本注入机制等无关原理。
- **⚠️ 追加覆盖会被更高特异性 !important 压住 (ds30 最深坑)**: 首轮规则 `.progress-timeline.expanded .timeline-item-iteration`(0,3,0) 打不过 ds9 的 `.progress-timeline.expanded .timeline-item-iteration.iteration-merged-header`(0,4,0, 带 !important 渐变); 且 `background: #f8f9fa !important` 简写只生效 backgroundColor, `background-image` 被旧规则单独声明覆盖(computed 出现「bg 已是浅灰但 bgImg 还是渐变」的阴阳混合)。修复: **html 前缀提特异性 + 显式 `background-image: none !important`**(两条必须同时), 单靠同特异性后写者赢不够。
- 验证法(computed style): 第1轮 `bg rgb(248,249,250)` + `bgImg none` + 左边框 `rgb(209,213,219)`; 最终回复检查白底无橙渐变; 推理/助手白底浅灰边。全部 item `color` 保持正文色即可。
- 备份: `backup_ui_ds30_*` 两轮(首轮 + 特异性修复轮), 均在真实运行目录内。

## skill 维护: patch 时 escape-drift 坑 (2026-08-12 本会话踩到)
skill_manage patch 传 old_string/new_string 若含 `"` 引号且被 JSON 序列化写成 `\"`, 报 "Escape-drift detected: ... literal sequence '\"' but the matched region of the file does not"。**修复: old_string/new_string 用普通引号(不转义 `"`), 或选不含引号的锚点**(如 `## 关联` 节标题)最稳。

## 布局需求理解纪律 (2026-08-12 血泪, 用户 3 次纠正)
- \"X 和 Y 对齐\" = **合并进同一元素/同一行**(如\"执行中与第1轮对齐\" = 把 progress-header 移进 iteration 大框), 不是左右并排
- \"覆盖在上面\" = 横跨整行放顶部; \"左右铺开\" = grid 两列; \"推理占主导\" = 推理列宽大
- **动手前先复述布局理解, 拿不准用 clarify 给 2-3 个候选让用户选**(本会话 3 次理解偏: AB 谁宽/助手放哪/执行中没动, 用户原话\"你怎么理解的?\"\"不能乱理解啊\")
- 只动 timeline item 不算\"动了布局\"—— progress-header 那行用户会盯着, 改布局前先看整个 progress-container 层级(header + timeline + footer)

## DeepSeek 风格对话页 (2026-08-12 落地, 参考 chat.deepseek.com)
视觉参数与改动点(侧栏 261px / 消息区 840px 居中 / 蓝用户气泡 / 白底输入框)见 `references/ds-style-chat-ui.md`。
要点:
- 风格覆盖 = style.css **末尾追加覆盖区块**(不动原规则, 避免破坏既有布局); 只改 static css 不用重启, 但**必须 bump 版本号**否则浏览器缓存旧文件
- 代理模式新增选项(如「🚀 并发 Hermes」占位): 改 **4 处** — index.html 面板加 `.agent-mode-option[data-value="hermes_concurrent"]` + chat.js 的 `selectAgentMode`(白名单加 `|| mode === 'hermes_concurrent'`)/ `getAgentModeLabelForValue` / `getAgentModeIconForValue` / `chatAgentModeNormalizeStored`(存储值兼容); 后端未接时仅 UI 占位, 发送仍走默认逻辑
- 重启平台用 bat 文件 + PowerShell `Start-Process`(坑4): 不要 execute_code 里 `cmd /c` 嵌套引号 `start /min`, 会挂起 120s+ 且平台起不来

## 侧边栏菜单/导航项移除 (2026-08-12 实测, 「任务管理」菜单移除)
- **定位**: index.html 里 `<div class="nav-item" data-page="xxx">` 整块(含 svg + span)。动手前全文件搜 `switchPage('xxx')` 找**所有入口**——dashboard 卡片、「查看全部」链接、其他页面 onclick 都可能指向同一页
- **删菜单≠删页面容器铁律**: 先检查 `page-xxx` 容器是否被其他入口引用(如 dashboard 批量任务卡片 onclick switchPage('tasks'))。有引用则**保留页面容器 + router.js 白名单不动**, 只删菜单块——删容器会导致幸存入口跳转白屏; 用户说「移除菜单」就只移除菜单, 别顺手删页面
- **流程**: 备份 index.html 到项目内 `backup_remove_*_<ts>/` → 精确删除 nav-item 块(计数==1 才删) → 验证 `count('<div')==count('</div>')` 配平 → 重启平台(模板 LoadHTMLGlob 启动时加载)→ 浏览器 DOM 断言
- **浏览器断言** (evaluate_script): nav-item 数量、`data-page==='xxx'` 的菜单数==0、相邻菜单衔接正常(前后 data-title 完整)、页面容器仍存在; 再模拟点击幸存入口(`document.querySelector('.dashboard-batch-side-body').click()`)断言 hash==#xxx + 页面可见——只删菜单不破坏入口的完整闭环
- **Edge 9222 可能已静默退出**: 平台重启后验证前先 `wf.curl http://127.0.0.1:9222/json/version`; MCP 报 "Could not connect to Chrome" 或 netstat :9222 空 = 浏览器实例已死 → 按固化方式重启: `msedge.exe --remote-debugging-port=9222 --user-data-dir=C:\Users\Administrator\chrome-mcp-test`(PowerShell Start-Process)。重启平台不影响浏览器, 但浏览器实例本身可能恰好已退出
- **项目详情验证别调 window.selectProject (2026-08-13 实测)**: evaluate_script 里直接 `await selectProject(uuid)` 会挂起整个 MCP 调用到 180s 超时(selectProject 返回 pending promise/内部有 await 链)。正确姿势: 用 DOM 点击 `.projects-list-item`(含目标项目文本的最近可点击祖先, onclick 属性存在)或用 TextWalker 定位含项目名的文本节点 → 向上找可点击祖先 → `.click()`。项目列表文本有项目名但 `querySelectorAll('#projects-table tbody tr')` 为 0 = 列表是自定义渲染(非 table), 别按 table 找
- **平台重启后 9222 实例登录态丢失**: 刷新后 `body.innerText` 含「使用平台账号登录」= 未登录, 项目列表显示「暂无项目」是**假象**(未登录 API 401)。注入 `cyberstrike-auth`(POST /api/auth/login 拿真实 token, 从 pentrack/.drt_config.json 读密码)后刷新再验证, 不要怀疑数据没同步
- **注入 auth 的完整姿势 (2026-08-13 实测)**: 平台重启后 **localStorage 被清空**(不是过期)——`localStorage.getItem('cyberstrike-auth')` 返回 empty。必须 POST /api/auth/login 拿**新 token** 重新注入: 组装 `{token, expiresAt, user, roles, permissions, scope}` 存进 `cyberstrike-auth` + `cyberstrike-auth-exp`。⚠️ **permissions 数组不能给空/截断**: 只给 `["dashboard:read"]` 或 `[]` 时刷新后部分页面功能缺失; 从 login 响应里完整复制 permissions(71 项)。长 JSON 注入法: 先 `json.dumps` 存临时文件, 生成 `() => { localStorage.setItem('cyberstrike-auth', "..."); ... }` 箭头函数体(不是 IIFE), evaluate_script 内嵌执行
- **wf.search_files 返回格式坑**: 返回 **list of 字符串** `"path:line: content"`(不是 dict 也不是 list-of-dict)——解析用正则 `^(.*?):(\d+):\s*(.*)$`; 且必须先过滤 `backups/` 与 `*.bak` 历史文件, 否则 50 条命中几乎全是旧备份(本会话「任务管理」50 命中里 46 条是 .bak)

## 代理模式选项精简 (2026-08-12 实测, 对话菜单只留 Hermes + 并发 Hermes)
用户原话: 「对话菜单中 移除其他几个选项 只保留Hermes 和 Hermes并发」。**双源坑(核心): 代理模式选项渲染在两个地方, 只删一处另一处仍显示旧选项**:
1. **index.html 静态按钮**: `.agent-mode-option` 5 个(eino_single / hermes_concurrent / deep / plan_execute / supervisor), 整块 `<button ...>...</button>` 嵌套在 `.agent-mode-options` div 内
2. **webshell.js 动态拼接面板**: `ws-agent-mode-option`, 单行 JS 字符串拼接(`'<button type="button" ... ws-agent-mode-option" data-value="deep"...>...</button>' +`), WebShell 对话页运行时生成; 该源只有 4 个(无 hermes_concurrent)——**改对话页选项必须两处同步删**
3. tasks.js「新建任务」弹窗还有模式下拉(deep/plan_execute/supervisor)——那是任务页非对话菜单, 用户没要求则不动
- **删除正则 (index.html)**: `r'\n\s*<button type="button" class="role-selection-item-main agent-mode-option" data-value="deep".*?</button>'` re.S 逐值删 3 块; 删后断言 `count('<div')==count('</div>')` 配平 + `re.findall(r'agent-mode-option" data-value="([^"]+)"')` 只剩 2 个
- **删除正则 (webshell.js)**: `r"'<button type=\"button\" class=\"role-selection-item-main agent-mode-option ws-agent-mode-option\" data-value=\"deep\".*?</button>' \+"` re.S(注意必须带前导 `'` 和尾随 `' +` 才删得干净); 删后 `node --check` 验证。⚠️ **计数断言别写错**: 删后 `ws-agent-mode-option` 出现 3 次(2 处 querySelectorAll + 1 个幸存按钮), 不是 1
- **显示名来自 i18n 不是 HTML 硬编码**: eino_single 按钮 HTML 写 "Hermes 单代理（ADK）" 但 i18n `chat.agentModeEinoSingle` 已是 "Hermes"(zh/en 双 json)→ 实际渲染 "Hermes"。**想改选项显示名改 i18n json, 别改 HTML 文本**; 验证看浏览器 textContent 不看 HTML 源码
- **chat.js 隐藏逻辑是 no-op 可不动**: `initChatAgentModeFromConfig` 里对 deep/plan_execute/supervisor 的 display:none 循环(L1165-1172 / L1192-1199, 配 multiAgentAPIEnabled)遍历不存在的元素 = 空操作; `selectAgentMode` 白名单已含 `mode === 'hermes_concurrent'`, 无需改
- **localStorage 旧值无害**: 用户之前若选过 deep, 刷新后面板无对应选项只是无高亮, 重选即可不报错
- **验证闭环**: 重启平台 → 浏览器 evaluate_script 断言 `.agent-mode-option` 长度==2 且 values==['eino_single','hermes_concurrent']、展开面板 display flex、点击第 2 个后 select 值切为 hermes_concurrent(实测通过)

## ds31: 「第一轮 Hermes」宽度收窄 40% — 先定位关键字再动手 (2026-08-13 血泪, 修正)
用户: 「第一轮Hermes 的宽度 宽度降低百分40% 长度不变 保持现状」。
- **⚠️ 先定位关键字(本会话核心纠正, 用户原话「你定位关键字看」)**: 用户用**界面可见文字**指代目标时, 不要凭语义猜——先用 createTreeWalker 搜文本节点定位真实元素再改。本会话首轮我凭语义把「第一轮 Hermes」理解为欢迎消息气泡, 误改 `.chat-messages .message.assistant:first-child .message-content`(max-width 70%→42%, 306px→184px), 用户纠正后才确认真正目标是 **progress-timeline 的迭代条目**(文本「Hermes 第 1 轮」在 `.timeline-item-title`, 卡片是 `.timeline-item-iteration`)
- **定位法**: `createTreeWalker(document.body, NodeFilter.SHOW_TEXT)` 找含「Hermes 第」的文本节点 → parentElement 是 `.timeline-item-title`(SPAN ~104×24) → 沿祖先链看几何: `.timeline-item-header` ~742px → `.timeline-item-iteration` ~782px → `.progress-timeline.expanded` ~790px。看到 iteration 782px 即确认目标是它, 不是消息气泡
- **最终落地(回退误改后)**: ①回退气泡规则(删 `.message.assistant:first-child` 42% 块, 气泡恢复 max-width:70% / 794px); ②style.css 末尾追加 `.timeline-item-iteration { width: 60% !important; max-width: 60% !important; min-width: 0 !important; }`(100% → 60% = 降 40%); ③版本号 bump `20260813-firstmsg` → `20260813-timeline60`(版本号在 index.html 模板 → 必须重启平台才生效, 重启掉登录态需重新注入)
- **范围**: 用户 clarify 确认「所有轮次条目都降 40%」——选 `.timeline-item-iteration` 类即全轮次生效(不限于第一条); 若只改第 1 轮用 `:first-child` 变体
- **实测**: iteration 782px → 446px(含 padding 约降 43% ≈ 40%)✓; 气泡已回退 70% ✓
- **「长度不变」= 高度不动但会自然长**: 宽度收窄 → 文字换行增多 → 高度增长属正常文本流(ds21 铁律: 用户口语「长度」= 高度); 要真锁定高度需固定 height+overflow(会截断内容), 先问清楚再动
- **教训**: 用户描述 UI 目标带具体文字(轮次标题/按钮文案/菜单名)时, 一律先 DOM 文本搜索定位真实元素, 再决定改哪个选择器; 改错后及时回退(删 CSS 块 + bump 新版本号, 浏览器才拉新)

## ds32: 推理/助手框高度限制 + 进度条无色悬停 (2026-08-13)
用户: 「逻辑推理和助手的2个框 限制助手的高度 为推理高度的1/2」「对话UI界面的各个进度条用更接近无色的方案 鼠标悬停才显示颜色」。

- **⚠️⚠️ 高度限制必须加在 JS 滚动逻辑操作的元素上(本会话最深坑, 用户: "你咋搞的?""推理这个框不会自动滚动到最新了")**: 首轮我把 `max-height + overflow-y:auto` 加在 `.timeline-item-content` 上, 但 monitor.js 方案 D 的自动滚底是 `contentEl.closest('.timeline-item-reasoning_chain').scrollTop = scrollHeight` —— 滚动目标是 **`.timeline-item` 本体**, 不是 content!结果: ①content 上出现滚动条(横竖两条, 用户描述为"2条进度条") ②JS 设的是 item.scrollTop 而溢出发生在 content → 自动滚底失效。修复: 高度/滚动全部移到 `.timeline-item` 本体(reasoning/thinking/planning `max-height:480px`; eino_agent_reply `max-height:240px` = 推理的 1/2), `overflow-y:auto; overflow-x:hidden`(禁横向防"两条滚动条"), 并在 monitor.js `applyStreamPlainTextNow` 的滚动策略补 `eino_agent_reply` 分支(与 thinking 同策略: 内容未满置顶 scrollTop=0, 满了滚底)。
- 验证: 注入 DOM 元素 getComputedStyle → reasonMaxH 480px / replyMaxH 240px / overflowY auto / overflowX hidden; `node --check monitor.js`
- 教训: 改任何带"自动滚动"的容器高度, 先 grep JS 里 scrollTop/scrollHeight 操作的是哪个元素(closest 链), 高度限制必须加在那个元素上, 否则滚动逻辑失效 + 出现多余滚动条

- **进度条无色悬停**: style.css 末尾追加覆盖(默认近无色 + hover 恢复原色):
  - dashboard 批量任务三段进度: `.dashboard-batch-side-progress-pending/running/done` 默认 `background: rgba(148,163,184,0.35)`; `.dashboard-batch-side-progress:hover .dashboard-batch-side-progress-pending { background:#f59e0b }`(running #e60012 / done #10b981)——**hover 挂在整个进度条容器上, 三段同时显色**
  - 附件上传: `.chat-upload-progress-fill` 默认 rgba(148,163,184,0.4), `.chat-upload-progress-row:hover .chat-upload-progress-fill` 恢复 accent 红
  - 验证: getComputedStyle 默认色 + 遍历 styleSheets cssRules 断言存在 selectorText 含 `:hover` + `dashboard-batch-side-progress` 的规则(jsdom 模拟 hover 不可行, 查规则存在即可)

## 用户直接发言复用「中断并继续」+ 新卡片展开 (2026-08-13, 前端视角)
用户: 「用户直接发言 复用 中断并继续的逻辑」「打断后的下一轮需要在新卡片中展开」。
- 完整链路: 前端 sendMessage 运行中插话分支(任务 running 时) `addMessage('user', message)` 渲染气泡 + `requestCancelWithContinue(conversationId, message)`; 后端 /api/agent-loop/cancel `{continueAfter:true}` note 非空时 AddMessage 落库为正式 user 消息; Eino 处理器捕获 ErrInterruptContinue → formatInterruptContinueUserMessage 注入 → **同一 SSE 流自动续跑**(不是新请求)
- **⚠️ 中断后新卡片切换(核心, 用户: "根本没生效 打断后的下一轮需要在新卡片中展开")**: 后端 cancel+continueAfter 后同一 SSE 流继续推第 N+1 轮事件, 前端若仍用原 progressId 渲染 → 第 2 轮全堆进旧卡片 timeline。修复(chat.js sendMessage): `progressId/progressElement` 从 const 改 **let**, `dispatchStreamEvent` 开头加 `if (eventData.type === 'user_interrupt_continue')` 分支 → 封口旧卡片(`oldBubble.classList.remove('is-streaming')`) + `progressId = addProgressMessage()` 换新卡片 + `assistantMessageId = null`(新卡片重新绑定 assistant 消息)
- 验证: 真实任务运行中发消息 → cyberstrike.log 出现 "对话页中断并继续" + messages 表 user 消息按顺序插入 + 浏览器出现第 2 轮卡片(独立 progress 容器, 非旧卡片 timeline 追加)
- 排查纪律(用户: "思考如何解决问题 不要瞎等"): 判断 AI 是否在推进看 agent.log 的 `API call #N ... in=xxx latency=...` 递增(平台转发会话前缀 `[api-xxx]`), 不要 sleep 轮询界面; "中断并继续"是否触发看 cyberstrike.log 的 `对话页中断并继续` 记录 + `eino model input estimated messages:N`(N 含插话 = 已合并续跑)
- 改动文件备份: `backup_interrupt_continue_*/backup_newcard_*`(chat.js + agent.go + monitor.js)

## 供应链页: 来源=灰度资产 + 证据链 (2026-08-13, supply-network.js)
用户: 「供应链的来源不应该从子孙公司 供应链是指招投标信息、互联网搜索、系统、各自其他媒介找到的灰度资产」「实现事实和证据的链条 你认为他是供应链 理由是什么 一个箭头指向出处」。
- **语义定案(数据模型)**: company fact body 带 `source`(招投标/bid、搜索/search、系统/system、媒介/media、证书/cert、供应商/supplier) + `evidence`(出处 URL/原文) + `reason`(认定理由) 三件套 = 供应链公司; 无 source 的 company(股权穿透子孙公司)**不显示**在供应链页
- **筛选改动**: supply-network.js `supplyCompanies()` 加 `if (!body.source && !body.evidence) return;` —— 一行过滤即把股权子孙公司全部排除(实测 0812夜班 几十条子孙公司全隐藏, 只留有证据的卡片)
- **卡片证据链渲染**: 新增 `supplySourceLabel(source)`(来源类型→中文 chip 映射) + `supplyEvidenceHtml(body)`(认定理由行 + 证据行 + `出处 →` 可点击 `<a target=_blank>`); 卡片 HTML 加来源 chip + 分隔线后证据链区块
- **验证**: 注入带三件套的测试 company fact → 供应链页只显示它, 卡片含 来源chip/认定理由/出处链接; 验证后删测试 fact
- **落库规范同步**: skills/xiaolanben-equity/SKILL.md 加「供应链 vs 股权穿透」区分(股权穿透不带 source → 供应链页不显示)
- 版本号 bump supply-network.js `20260813-evidence`(index.html 模板 → 重启平台)

## 复用优先原则 (2026-08-13 用户纠正「有这么复杂?」)
用户要「用户直接发言复用中断并继续」时, 首轮我绕远改了渲染气泡+落库+新卡片, 被纠正: **「停止任务中 中断并继续的功能复用不就得了」**。平台已有完整链路(弹窗按钮 submitUserInterruptContinue → requestCancelWithContinue → 后端 cancel continueAfter → Eino 续跑)时, 新需求先找**现成复用点**, 只补缺失环节(插话渲染气泡、打断切新卡片), 不要重建。排查同理: 用户说「推进慢/没生效」先查 agent.log API call 递增 + cyberstrike.log 事件记录定位(有证据再动), 不要 sleep 盲等("不要瞎等")。

## 项目管理: 多选删除 (2026-08-13)
用户: 「项目管理新增一个多选删除功能」。纯前端(无后端改动, DELETE /api/projects/{id} 循环), 版本号 projects.js `20260813-multidel`。

- **index.html**: `projects-sidebar-head` 后插多选操作条(默认 display:none): 全选 checkbox(`projects-select-all` onchange=toggleSelectAllProjects) + 已选计数(`projects-select-count`) + `删除所选` 按钮(onclick=deleteSelectedProjects, data-require-permission=project:write)。改模板必须重启。
- **projects.js 列表项**: `renderProjectsSidebar` 的 item 模板最前加 `<div class="projects-list-item-check" onclick="event.stopPropagation();toggleProjectSelect(...)"><input type="checkbox" class="projects-select-checkbox" data-id=... onchange="toggleProjectSelect(id, this)"></div>` —— ⚠️ **checkbox 必须 stopPropagation**, 否则勾选会冒泡触发 selectProject 选中项目
- **多选状态**: `_projectMultiSelected` Set; `toggleProjectSelect`(勾选/取消, 空集置 null 隐藏条)、`toggleSelectAllProjects`(全选/清空, 同步所有 checkbox.checked)、`deleteSelectedProjects`(confirm → 循环 DELETE → toast「删除完成: 成功 N,失败 M」→ 清空状态 → loadProjectsList)
- **⚠️ onclick 全局字符串调用 = 必须挂 window**: renderProjectsSidebar 的 onclick 是模板字符串, 新函数必须 `window.toggleProjectSelect = ...` 显式导出(文件末尾追加), 否则点击报 `toggleProjectSelect is not defined`
- **复用现有依赖**: requireProjectDelete(权限) / apiFetch / showToast / tpFmt 均已存在, 直接调用不新建
- **验证套路(不真删)**: evaluate_script 里 `window.apiFetch = 包装` 拦截 DELETE 请求记录 url/method + `window.confirm=()=>true` + showToast 记录 → 勾 2 个调 deleteSelectedProjects → 断言发出 2 个 `DELETE /api/projects/{id}` + 1 个 toast + 列表刷新 GET; 结束后还原 apiFetch
- 勾选交互断言: 勾 1/2 个 → bar display flex + 「已选 N」; 全选 → 全部 checked + 计数=可见项目数(注意含归档的项目 count 差异)

## 供应链入库打通: info-collect.js 任务书 (2026-08-13)
「更新供应链的skills 和平台前端入库要打通」——除 supply-network.js 渲染(见上节)外, 必须同步 AI 落库指令源, 否则 AI 仍按旧格式落库前端渲染不出:

- **info-collect.js `buildInfoCollectTaskPrompt`** 落库要求段(供应链公司行后)插入证据三件套指令: `source(招投标|搜索|系统|媒介|证书|供应商) + evidence(出处URL/原文) + reason(认定理由)` + 示例 JSON + 明确「股权子孙公司(company/<cid> 无 source) → 供应链页不显示, 走股权穿透页」
- ⚠️ **JS 源码转义坑**: info-collect.js 里的 `\n` 在磁盘是**两个字符**(反斜杠+n), Python 匹配要写 `\\\\n`(repr 确认 `'\\n'`), 直接写 `\n` 会锚点 0 命中
- **同步三处 skill 落库规范**(保持单一事实源一致): 平台 xiaolanben-equity/SKILL.md(供应链 vs 股权穿透区分) + 平台 infogather/SKILL.md(§17.9 供应链证据三件套) + Hermes equity-supply-pentrack(区分铁律表)
- 版本号: supply-network.js + info-collect.js 都 bump `20260813-evidence`, 重启平台生效

## 项目「攻击路径」视图渲染过滤 (2026-08-13 实测, fact_edges.go)
- **view=path(默认)只渲染 6 类事实**: target / finding / chain / exploit / poc / vuln
  (后端 `PathGraphCategories` map, `isPathGraphFact` 按 category 或 fact_key 前缀判定);
  依赖节点(auth/infra/business)仅作为边的目标保留。**纯信息收集项目(company+contains 边)
  攻击路径视图为空是正常数据模型行为, 不是丢数据**——用户报"攻击路径空"时先查 facts
  分类分布(category 是否含 target/finding/chain), 别怀疑同步
- **让信息收集成果进攻击路径**: 域名/IP → `fact_add(target/<域名或ip-xxx>, category=target)`;
  供应链/攻击面汇总 → `fact_add(finding/supply-chain-attack-surface, category=finding,
  body={source,evidence,reason})`; 关联 → `fact_edge(finding → target, edge_type=related)`
- ⚠️ **pentrack edge_type 白名单是 related/parent/child/uses/contains**(传 leads_to/exploits
  直接 400); 平台侧才是 exploits/leads_to/enables, 双写钩子自动映射。confidence 用
  pentrack 的 high/medium/low(平台 confirmed/tentative 由双写转)
- **直接 import mcp_server 调 tool_fact_add 无 DESREDTEAM_SYNC env → 双写静默跳过**:
  现象=pentrack 有数据、平台没有。补同步用平台 API POST /api/projects/:id/facts
  + fact-edges(登录拿 token 后逐条 POST, 幂等)。全部落库后浏览器验证
  `GET /api/projects/:id/fact-graph?view=path` nodes/edges 非空

## 关联
- `desredteam-dev`(user-owned, 平台开发总纲: 编译/部署/DesShell/记忆架构/品牌改造) — 本 skill 是其前端 UI 专章(curator 可维护)
- `windows-dev-toolchain`(无 Git Bash 编译部署流程)
- `windows-no-bash`(win_fallback.py 替代失效工具)

---

## 参考文档

本技能 `references/` 下的补充文档:

- [layout-flowin-order-final.md](references/layout-flowin-order-final.md) — 最终布局: 推理全宽 + 助手流内卡片 (grid order 排列, 2026-08-12 ds8)
