# DesRedTeam 对话页: 推理 + 助手输出左右分栏 (2026-08-12 落地实测)

## 需求
平台对话框把「推理过程」和「助手输出」**左右并排**(推理左、正文右), 整条回复占满宽度, 视觉行数更多; 「📋 任务执行详情/MCP调用」区块独占一行放消息下方; progress 区域不再重复显示「助手输出」。

## 最终 DOM 结构
```
.message.assistant.has-reasoning-pane
  └ .message-content            (display: grid; grid-template-columns: minmax(0,42%) minmax(0,1fr))
      ├ .message-reasoning-pane (grid-column: 1; 推理 timeline item 挂这里, 默认 display:none)
      ├ .message-bubble         (grid-column: 2; 正文)
      └ .mcp-call-section       (grid-column: 1 / -1; 任务执行详情, 独占下方整行)
```

## 关键实现(3 个文件)
1. **chat.js `addMessage`**: assistant 角色时在 `.message-content` 预建 `<div class="message-reasoning-pane" style="display:none">`(append 在 bubble 之前)。
2. **monitor.js `resolveReasoningPane(getAssistantId, setAssistantId, progressId)`**(模块级函数, 放在 resolveStreamTimeline 旁):
   - 从 getAssistantId() 拿当前 assistant 消息 → 找/建 `.message-reasoning-pane` → `display:block` + 消息加 `has-reasoning-pane` 类
   - **assistant 不存在时(推理流先于正文到达)**: `addMessage('assistant', '', null, progressId)` 建骨架消息 + `setAssistantId(aid)` —— response 完成时 `upsertTerminalAssistantMessage` 会复用此消息(它优先 existingAssistantId/preferredMessageId)
   - 返回 pane 作为推理 timeline 挂载点; 失败返回 null
3. **monitor.js `handleStreamEvent` switch 前**(原 `const timeline = resolveStreamTimeline(progressId)`):
   - 定义 `reasoningEventTypes = ['thinking_stream_start','thinking_stream_delta','thinking_stream_end','reasoning_chain_stream_start','reasoning_chain_stream_delta','reasoning_chain_stream_end','thinking','reasoning_chain']`
   - `isReasoningEvent` 时 `timeline = resolveReasoningPane(getAssistantId, setAssistantId, progressId) || resolveStreamTimeline(progressId)`; 其他事件仍走 progress timeline
4. **monitor.js `response_start`/`response_delta`**: 单代理(eino_single, `!streamOrch`)时正文**流式直接写 assistant 消息 bubble**(response_start 确保骨架存在并把 `.message-bubble` 存进 `responseStreamStateByProgressId` 的 `bubbleEl`; response_delta 有 bubbleEl 就 `bubbleEl.textContent = buffer`), 不再创建 progress 的「📝 助手输出」timeline item; 多代理(orchestration 非空)保持原 timeline 行为。

## CSS(style.css, 追加块)
- **必须用 grid, 不要用 flex+wrap**: flex-wrap 在正文含长内容(pre/table)时把 bubble 挤到下一行(用户反馈"助手输出跑到上面去了")。grid 两列强制并排, `minmax(0,42%) minmax(0,1fr)` 保证 min-width:0 不撑破。
- `.message-reasoning-pane`: border-right 分隔线 + max-height 520px + overflow-y auto + 0.85rem 次级色
- `.message-bubble:empty { display:none }` 隐藏骨架空气泡(正文到达后自动显示)
- 媒体查询 ≤768px: grid 单列, 推理栏在上(border-bottom), 正文在下
- `.mcp-call-section { grid-column: 1 / -1 }` 独占下方整行(否则被 grid/flex 挤到最右侧)

## 踩坑速查
1. **浏览器缓存是"没变化"的第一真因**: 服务器 HTML/JS 已更新, 但浏览器导航用缓存旧文档 → 页面里 script src 还是旧 `?v=`, 新函数不存在。验证: `evaluate_script` 查 `document.querySelectorAll('script[src]')` 的 src + `typeof resolveReasoningPane === 'function'` / `resolveReasoningPane.toString().slice(0,80)` 看签名。修复: index.html bump `?v=` 版本号(chat.js/monitor.js/style.css 三处同步)+ 重启平台(模板启动时加载)+ 导航用 `/?nc=<时间戳>#chat` 强制新文档。
2. **推理事件先于 assistant 消息**: 平台 eino_single 的 assistant 消息在 `response`(完成)事件才创建, `reasoning_chain_stream_start` 时 getAssistantId() 为 null → 不建骨架则推理静默回退 progress timeline, 左右分栏永远不出现。
3. **正文流式默认在 progress timeline**(`response_delta` 更新「助手输出」item), 完成时才写 assistant 消息 → 不改造的话 progress 区域重复显示正文。
4. **版本号必须 bump 且重启**: static js/css 磁盘实时读取, 但 index.html 是 LoadHTMLGlob 启动时加载; 只改 js 不 bump 版本 → 浏览器永远缓存旧文件。
5. 验证清单(evaluate_script 断言): `getComputedStyle(.message-content).gridTemplateColumns` 为两列、pane 与 bubble `getBoundingClientRect()` 的 `top` 差 < 40(sameRow)、`bubble.left >= pane.left+pane.width-10`(右侧)、`.progress-timeline .timeline-item` 中「助手输出」计数 == 0。

## 会话复盘(为什么迭代了 4 版)
- v1 flex row: 推理 timeline 挂不上(assistant 未创建)→ 无效果
- v2 +骨架消息: 推理栏出现但内容空(浏览器缓存旧 JS, 实际 v2 没加载)
- v3 flex+wrap + mcp 换行: 推理/正文被 wrap 拆行, "助手输出跑到上面"; 任务详情位置修正
- v4 grid 两列: 推理|正文强制并排 ✓
- v5 response_start/delta 直写 bubble: progress 不再重复显示「助手输出」✓
教训: 每版都先验证"新代码真的加载了"(script src + 函数签名), 再排查逻辑。
