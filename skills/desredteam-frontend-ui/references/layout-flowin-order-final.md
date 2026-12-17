# 最终布局: 推理全宽 + 助手流内卡片 (grid order 排列, 2026-08-12 ds8)

> 用户需求演进: 深色整页(被拒) → AB 左右 grid(v3, 空间压缩被弃) → 方案D 悬浮卡片(重叠被弃)
> → **全流内 + grid order**(最终)。本文是最终可复现形态。

## 目标 DOM 顺序(自上而下)
```
.message.progress-message
  └ .message-content
      └ .message-bubble.progress-container
          ├ .progress-header            (🔍 执行中 | 停止任务 | 收起详情)
          └ .progress-timeline.expanded (display: grid)
              ├ .timeline-item-iteration        order:1  第1轮大框(横跨, 深灰渐变)
              ├ .timeline-item-thinking         order:2  助手输出(流内白卡片)
              └ .timeline-item-reasoning_chain  order:3  推理(全宽, 独立滚动自动滚底)
```

## CSS 核心规则(style.css 末尾追加, 必须 !important 压过 v2/v3 残留)
```css
/* 用户气泡 = 新对话按钮色系(深灰渐变) */
.message.user .message-bubble {
    background: linear-gradient(180deg, #4a4f57 0%, #2b2f36 100%) !important;
    color: #ffffff !important;
    border: 1px solid rgba(255,255,255,0.12) !important;
    box-shadow: none !important;
}

/* 容器保持 grid, 但所有 item 横跨单列 */
.progress-timeline.expanded {
    display: grid !important;
    grid-template-columns: minmax(0, 1fr) !important;
    gap: 10px !important;
    align-items: start !important;
}
.progress-timeline.expanded .timeline-item {
    grid-column: 1 / -1 !important;
}

/* 第1轮大框 */
.progress-timeline.expanded .timeline-item-iteration {
    grid-column: 1 / -1 !important;
    order: 1 !important;
    background: linear-gradient(180deg, #4a4f57 0%, #2b2f36 100%) !important;
    border-radius: 12px !important;
    padding: 16px 20px !important;
    margin: 0 0 4px !important;
}
.progress-timeline.expanded .timeline-item-iteration .timeline-item-title {
    background: transparent !important;
    color: #fff !important;
    font-size: 15px !important;
    font-weight: 600 !important;
}
.progress-timeline.expanded .timeline-item-iteration .timeline-item-time {
    color: rgba(255,255,255,0.55) !important;
}

/* 助手输出: 流内卡片(关键: 不要 position:fixed!) */
.progress-timeline.expanded .timeline-item-thinking {
    position: static !important;
    grid-column: 1 / -1 !important;
    order: 2 !important;
    width: 100% !important;
    max-width: 720px !important;
    background: #ffffff !important;
    border: 1px solid #e5e5e6 !important;
    border-left: 3px solid #64748b !important;
    border-radius: 14px !important;
    padding: 14px 18px !important;
    margin: 0 0 10px !important;
    box-shadow: 0 2px 10px rgba(0,0,0,0.06) !important;
}
.progress-timeline.expanded .timeline-item-thinking:has(.timeline-item-content:empty) {
    display: none !important;  /* 空内容不显示 */
}

/* 推理: 全宽 + 独立滚动 */
.progress-timeline.expanded .timeline-item-reasoning_chain {
    grid-column: 1 / -1 !important;
    order: 3 !important;
    width: 100% !important;
    max-width: 720px !important;
    max-height: min(60vh, 560px) !important;
    overflow-y: auto !important;
    background: #ffffff !important;
    border: 1px solid #e5e5e6 !important;
    border-left: 3px solid var(--accent-color, #e60012) !important;  /* 主题红 */
    border-radius: 12px !important;
    padding: 14px 18px !important;
    margin: 0 !important;
}

/* 左侧空白: progress 消息靠左, 不居中 */
#page-chat .message.progress-message {
    margin-left: 0 !important;
    margin-right: auto !important;
}
#page-chat .message.progress-message .message-content {
    max-width: 720px !important;
    min-width: 480px !important;
}
```

## monitor.js 滚动注入(applyStreamPlainTextNow 函数开头)
```js
// 方案 D 滚动策略: 推理自动滚底; 助手(回合输出)不满置顶, 满后才滚底
requestAnimationFrame(function () {
    const reasoningItem = contentEl.closest('.timeline-item-reasoning_chain');
    const thinkingItem = contentEl.closest('.timeline-item-thinking');
    if (reasoningItem) {
        reasoningItem.scrollTop = reasoningItem.scrollHeight;
    } else if (thinkingItem) {
        const isFull = thinkingItem.scrollHeight > thinkingItem.clientHeight + 4;
        thinkingItem.scrollTop = isFull ? thinkingItem.scrollHeight : 0;
    }
});
```

## 关键教训
1. **fixed 悬浮卡片与全宽流式内容必重叠**: 流式容器宽度由 grid 决定, 子级 max-width 限不住
   (`grid-column: 1 / -1` 强制横跨), 靠左+限宽救不了 fixed 重叠, 只能弃 fixed 改流内。
2. **grid order 是纵向重排的正解**: 不改 JS DOM 顺序, 纯 CSS 即可把 iteration/thinking/reasoning 排成想要的上下次序。
3. **v3/v4 残留规则会干扰**: 同选择器旧规则(`grid-column: 2 !important` 等)仍在文件里, 靠新规则位于文件末尾
   (同特异性后者赢)覆盖; 验证用 getComputedStyle 断言最终值, 别只 grep 文件。
4. **主题红**: `--accent-color: #e60012` 是平台品牌红; 蓝线(#3c6ef0)统一替换用 replace_all。
5. **版本号节奏**: ds2(浅色) → ds3(v3 AB) → ds4(方案D) → ds5(蓝线→红) → ds6/7(靠左+限宽无效) → ds8(流内 order 最终)。
   每版必须: bump 三处版本号 + 重启平台 + 浏览器强刷(?nc=时间戳), 缺一用户就说"没变化"。
