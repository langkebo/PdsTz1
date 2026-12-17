# 方案 D: 推理全宽自动滚动 + 助手输出悬浮右下角卡片 (2026-08-12 用户拍板)

> 用户原话: "方案D:推理全宽自动滚动,助手输出固定悬浮在右下角卡片"。
> 背景: v3 左右分栏(推理 359px | 助手 216px)暴露两个痛点被用户否决:
> ①AB 并排压缩整体对话空间、左侧空白大; ②A(推理)持续增长要自动滚底、B(助手)回合输出要置顶满后再滚、不能同步滚动。

## 最终 DOM/CSS 形态

```
.progress-timeline.expanded          (display: grid 保留, 但 A 全宽、B 脱离文档流)
  ├ .timeline-item-iteration        (grid-column: 1/-1 深灰渐变大框, 同 v3)
  ├ .timeline-item-reasoning_chain  (grid-column: 1/-1 全宽 + 独立滚动 + 自动滚底)
  └ .timeline-item-thinking         (position: fixed 悬浮右下角, 脱离 grid 流)
```

## CSS 关键规则 (style.css 末尾追加, 版本号 20260812-ds4)

```css
/* 推理: 全宽 + 独立滚动容器 */
.progress-timeline.expanded .timeline-item-reasoning_chain {
    grid-column: 1 / -1 !important;
    width: 100% !important;
    background: #ffffff !important;
    border: 1px solid #e5e5e6 !important;
    border-left: 3px solid #3c6ef0 !important;
    border-radius: 12px !important;
    padding: 14px 18px !important;
    margin: 0 0 10px !important;
    max-height: min(60vh, 560px) !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
}
/* 助手输出: 固定悬浮右下角卡片 */
.progress-timeline.expanded .timeline-item-thinking {
    position: fixed !important;
    right: 24px !important;
    bottom: 150px !important;      /* 避让底部输入区 */
    width: 380px !important;
    max-width: 42vw !important;
    max-height: 55vh !important;
    overflow-y: auto !important;
    overflow-x: hidden !important;
    background: #ffffff !important;
    border: 1px solid #e5e5e6 !important;
    border-left: 3px solid #64748b !important;
    border-radius: 14px !important;
    box-shadow: 0 8px 28px rgba(0,0,0,0.14) !important;
    padding: 14px 18px !important;
    margin: 0 !important;
    z-index: 1000 !important;
}
/* 空内容时隐藏悬浮卡片(否则进度早期出现空白卡片) */
.progress-timeline.expanded .timeline-item-thinking:has(.timeline-item-content:empty) {
    display: none !important;
}
/* 窄屏收窄 */
@media (max-width: 1100px) {
    .progress-timeline.expanded .timeline-item-thinking {
        width: 300px !important;
        right: 12px !important;
    }
}
```

## JS 滚动注入 (monitor.js, applyStreamPlainTextNow 开头)

推理内容流式更新走 `applyStreamPlainTextNow(contentEl, text, state)`(scheduleStreamPlainTextUpdate 的 rAF 回调内), 在其函数体开头加:

```js
// ── 方案 D 滚动策略: 推理自动滚底; 助手悬浮卡片置顶, 内容满后才滚 ──
requestAnimationFrame(function () {
    const reasoningItem = contentEl.closest('.timeline-item-reasoning_chain');
    const thinkingItem = contentEl.closest('.timeline-item-thinking');
    if (reasoningItem) {
        reasoningItem.scrollTop = reasoningItem.scrollHeight;      // 推理: 始终跟底部
    } else if (thinkingItem) {
        const isFull = thinkingItem.scrollHeight > thinkingItem.clientHeight + 4;
        thinkingItem.scrollTop = isFull ? thinkingItem.scrollHeight : 0;  // 助手: 未满置顶
    }
});
```

要点:
- 注入点选 `applyStreamPlainTextNow`(内容真正落地处), 不是 scheduleStreamPlainTextUpdate(只排队)
- 用 requestAnimationFrame 包一层等布局算完再滚
- +4px 容差避免整数舍入导致"满不满"判断抖动
- A/B 是不同 DOM 节点, 各自 scrollTop 独立 → 天然不同步滚动, 无需额外状态

## 验证清单 (evaluate_script, 必须发真实消息触发流式)

```js
// 1) 推理容器可滚动且滚到底
const r = document.querySelector('.timeline-item-reasoning_chain');
r.scrollHeight > r.clientHeight && Math.abs(r.scrollTop + r.clientHeight - r.scrollHeight) < 30
// 2) 助手卡片 fixed 定位 + 右下区域
const t = document.querySelector('.timeline-item-thinking');
getComputedStyle(t).position === 'fixed' &&
  t.getBoundingClientRect().left > window.innerWidth * 0.5 &&   // 在右半
  t.getBoundingClientRect().bottom < window.innerHeight        // 未超出视口
// 3) 版本号 ds4 已加载
document.querySelector('link[href*="style.css"]').href.includes('v=20260812-ds4')
```

## 终版修正 (2026-08-12 ds8→ds9, 用户 3 次纠正后真正最终)

ds4 悬浮方案落地后用户反馈重叠: thinking(fixed left 1295) 与推理(全宽 right 1352) 水平重叠 57px。**中途试错**: ①progress 消息靠左 + 推理 max-width 720px → 无效(grid-column:1/-1 强制横跨, 子级 max-width 限不住, computed width 仍 807px); ②thinking 改全流内 + grid order(ds8)→ 被否定(\"助手跑到上面去了\")。**最终 ds9**:

1. **执行中合并进第1轮大框**(monitor.js iteration case, addTimelineItem 后):
```js
const iterItem = timeline.querySelector('.timeline-item-iteration:last-child');
const header = document.getElementById(progressId).querySelector('.progress-header');
if (iterItem && header && !iterItem.querySelector('.progress-header')) {
    iterItem.appendChild(header);                    // DOM 移动即可, 事件/查询不受影响
    iterItem.classList.add('iteration-merged-header');
}
```
CSS: `.iteration-merged-header { display:flex; justify-content:space-between; align-items:center; gap:12px; min-height:44px }`, 左侧 `.timeline-item-header`(时间+第1轮标题), 右侧 `.progress-header` 内联化(🔍执行中胶囊 + 白字停止/收起按钮)

2. **推理限宽防重叠**(关键: 必须限 item 自身, 不只父容器):
```css
.progress-timeline.expanded .timeline-item-reasoning_chain {
    grid-column: 1 / -1 !important;
    max-width: calc(100vw - 460px) !important;   /* 推理 right ≈1292 < 助手 left 1295 */
    max-height: min(60vh, 560px) !important;
    overflow-y: auto !important;
}
```

3. **助手回 fixed 悬浮**(同 ds4 规则, 见上方 CSS 块); 推理/思考左边线 `#3c6ef0` → `var(--accent-color, #e60012)`(平台主题红, replace_all 三处)

4. **版本号演进**: ds4(方案D首版)→ ds7(限宽尝试)→ ds8(全流内 order, 被否)→ **ds9(终版: 执行中合并 + 助手回 fixed + 推理限宽)**

验证(终版): iter 含 `iteration-merged-header` class + `iter.querySelector('.progress-header')` 非空; thinking position fixed; overlap = !(think.left < rchain.right && 垂直相交) 为 false。

## ds10/ds11 收尾微调 (2026-08-12, 用户最后三点, 全 CSS 追加)

用户原话: "把对话框和执行中的那个框直接左对齐 不留空" / "头像也要左对齐" / "右边助手输出稍微上移一点点 和展开详情作为分界"。版本号 `20260812-ds10` → `ds11`。

```css
/* ① progress 卡片左对齐不留空 */
#page-chat .message.progress-message {
    justify-content: flex-start !important;
    margin-left: 0 !important;
    margin-right: auto !important;
}
#page-chat .message.progress-message .message-content {
    margin-left: 0 !important;
    justify-content: flex-start !important;
}
/* ② 消息整体靠左(含头像): 不要 840px 居中 */
#page-chat .chat-messages { align-items: flex-start !important; }
#page-chat .chat-messages > *,
#page-chat .message {
    max-width: 100% !important;
    margin-left: 0 !important;
    margin-right: auto !important;
}
#page-chat .message-content { margin-left: 0 !important; }
#page-chat .message.progress-message { width: 100% !important; }
/* ③ 助手卡片上移, 底部以「展开/收起详情」按钮行为界 */
.progress-timeline.expanded .timeline-item-thinking {
    bottom: 196px !important;   /* 实测 think bottom 729 < toggle top 752 */
}
```

实测数值(1699px 视口): pm/pc 左缘 529 与消息区 padding 平齐; assistant 头像 left 529 贴左(user 头像右对齐属正常); think bottom 729 vs .progress-toggle-bottom top 752 → 不重叠, 展开详情按钮成为悬浮卡片的分界线。
注意: 「展开详情作为分界」= 悬浮卡片底部与 progress-footer 的展开/收起详情按钮行对齐, 不是避让输入区(bottom:150px 的旧注释已过时)。

## ds12 收尾: 按钮框收缩 + 推理/思考边线改灰 (2026-08-12, 版本号 `20260812-ds12`)

用户原话: "下面的按钮框 整体收缩与主线的推理一致对齐" / "主线推理的红线也移除 和右边的用灰色线"。纯 CSS 追加:

```css
/* footer 按钮框: 收缩到与推理同宽同左缘, 按钮靠右 */
#page-chat .progress-footer {
    justify-content: flex-end !important;
    padding-left: 0 !important;
    max-width: 687px !important;
    margin-left: 0 !important;
}
/* 推理主线红线 → 灰 */
.progress-timeline.expanded .timeline-item-reasoning_chain {
    border-left: 3px solid #d1d5db !important;
}
.progress-timeline .timeline-item-thinking,
.timeline-item-thinking {
    border-left: 3px solid #d1d5db !important;
}
```

实测: rchainBorder rgb(209,213,219) ✓、footer 左缘 546 = 推理左缘、footerAligned true。坑: `.timeline-item-thinking` 实际命中的 border-left 是 #64748b(slate 旧规则优先级更高), 灰系视觉一致未追平——改边线时用 `evaluate_script` 查 computed borderLeftColor 确认哪条规则赢, 别只看追加块。

## ds13/ds14: 输入区按钮行收缩 + 面板缩小 + 输入框防挤 (2026-08-12 终版, 版本号 `20260812-ds14`)

⚠️ **"按钮框"= 输入区按钮行 `.chat-input-primary-row`, 不是 progress-footer**(ds12 我改错对象, 用户怒斥"按钮布局没变 展开依然很大 你tm改了个啥")。

```css
/* 按钮行收缩对齐推理(687px 靠左) */
#page-chat .chat-input-container { justify-content: flex-start !important; }
#page-chat .chat-input-primary-row { max-width: 687px !important; width: 100% !important; margin-left: 0 !important; margin-right: auto !important; }
/* ⚠️ 防输入框被挤没: leading 必须允许收缩 + field 保最小宽 */
#page-chat .chat-input-leading { flex: 0 1 auto !important; min-width: 0 !important; overflow: hidden !important; }
#page-chat .chat-input-field { flex: 1 1 auto !important; min-width: 120px !important; }
#page-chat .chat-input-leading .role-selector-btn,
#page-chat .chat-input-leading .agent-mode-btn { max-width: 160px !important; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* 面板缩小三件套 */
#page-chat .agent-mode-panel { width: 260px !important; padding: 8px !important; }
#page-chat .agent-mode-panel .role-selection-item-main { padding: 8px 10px !important; gap: 8px !important; }
#page-chat .agent-mode-panel .role-selection-item-description-main {
    -webkit-line-clamp: 1 !important; line-clamp: 1 !important; font-size: 11px !important;
    white-space: nowrap !important; overflow: hidden !important; text-overflow: ellipsis !important;
}
```

- **输入框被挤压不可见(用户两次报"输入框没了")**: 5 个按钮(项目177+角色97+代理221+上传40+历史40+发送92≈667px)把 `#chat-input` 挤到 29px。只缩 leading 不设 field 弹性 = 输入框消失。修复后实测 input 120px 可见。
- **代理按钮文案**: i18n zh-CN.json + en-US.json `chat.agentModeEinoSingle` = "Hermes"(原「Hermes 单代理（ADK）」太长)。实测按钮 "⚡ Hermes"。
- **面板实测**: 260px 宽、5 选项各 70px 高、描述 1 行截断。
- **遗留未决**: ①用户问"只保留 Hermes 是否删面板其他 4 选项"——未删待确认; ②"锁定对话不要红框"——未找到锁定对话 DOM/样式来源(workflow-meta-id-locked 非对话锁定), 待续。

## 待办线索: 代理模式面板太大 (已完成, 见上节 ds14)

## 踩坑/前提
- 验证前必须登录(CDP 实例登录态独立; 重启后注入真实完整 token, 见 SKILL.md 踩坑)
- thinking 卡片 fixed 后从 grid 流脱离, timeline 里只剩推理一行 → 推理全宽自然成立, 无需改 grid 列定义
- bottom:150px 避让输入区高度; 若输入区更高需调
- 流式未开始时 reasoning item 可能不存在(closest 返回 null, rAF 里判空即可)
