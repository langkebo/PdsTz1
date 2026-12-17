# 对话页最终布局: 方案 D (2026-08-12 用户拍板, 实测满意)

> 取代早前的「推理|助手左右分栏」(用户已弃, 见 ui-reasoning-sidebar-layout.md 的历史)。
> 目标视觉: 参考 Desktop/信息收集本质解析 - DeepSeek.html 的**浅色** DS 风格(深色主题被否决, 见坑)。

## 最终布局结构(自上而下)

```
.progress-message (整体靠左, 不再 840 居中)
  └ .message-bubble.progress-container
      ├ .progress-timeline.expanded  (grid)
      │   ├ .timeline-item-iteration.iteration-merged-header   ← 第1轮大框 = 状态条
      │   │    左: timeline-item-header(时间 + "Hermes · 第 1 轮")
      │   │    右: progress-header(🔍执行中 + 停止任务 + 收起详情)  ← JS 从容器移入
      │   ├ .timeline-item-reasoning_chain   ← 推理: 全宽靠左, 独立滚动, 自动滚底
      │   └ .timeline-item-thinking          ← 助手输出: position fixed 右下悬浮
      └ .progress-footer (「展开详情」按钮, 与推理左对齐, 作为助手卡片底部分界)
```

## 关键 CSS(追加到 style.css 末尾, 全部 !important 覆盖)

```css
/* 1. 消息整体靠左(头像/对话框/执行中框对齐, 不留空) */
#page-chat .chat-messages { align-items: flex-start !important; }
#page-chat .chat-messages > *, #page-chat .message {
    max-width: 100% !important; margin-left: 0 !important; margin-right: auto !important;
}
#page-chat .message-content { margin-left: 0 !important; }

/* 2. 第1轮大框 = 状态条(flex 一行: 左标题右状态) */
.progress-timeline.expanded .timeline-item-iteration.iteration-merged-header {
    display: flex !important; align-items: center !important;
    justify-content: space-between !important; gap: 12px !important;
    background: linear-gradient(180deg, #4a4f57 0%, #2b2f36 100%) !important;
    border-left: none !important; border-radius: 12px !important;
    padding: 10px 18px !important; margin: 0 0 10px !important; min-height: 44px !important;
}
/* 合并进来的 progress-header 靠右: margin 0 / border none / background transparent;
   按钮白底半透明: background rgba(255,255,255,0.12), 圆角 8px */

/* 3. 推理: 全宽靠左 + 独立滚动 + 灰线 */
.progress-timeline.expanded .timeline-item-reasoning_chain {
    grid-column: 1 / -1 !important; order: 3 !important;
    width: 100% !important; max-width: calc(100vw - 460px) !important;  /* 让出右侧给助手卡片 */
    background: #ffffff !important; border: 1px solid #e5e5e6 !important;
    border-left: 3px solid #64748b !important;   /* 与助手卡片线同色, 用户要求 */
    border-radius: 12px !important; padding: 14px 18px !important;
    max-height: min(60vh, 560px) !important; overflow-y: auto !important;
}

/* 4. 助手输出: 右下悬浮, 底部以「展开详情」按钮为界 */
.progress-timeline.expanded .timeline-item-thinking {
    position: fixed !important; right: 24px !important; bottom: 196px !important;
    width: 380px !important; max-width: 42vw !important; max-height: 55vh !important;
    overflow-y: auto !important; background: #ffffff !important;
    border: 1px solid #e5e5e6 !important; border-left: 3px solid #64748b !important;
    border-radius: 14px !important; box-shadow: 0 8px 28px rgba(0,0,0,0.14) !important;
    padding: 14px 18px !important; z-index: 1000 !important;
}
.progress-timeline.expanded .timeline-item-thinking:has(.timeline-item-content:empty) {
    display: none !important;
}

/* 5. 用户气泡 = 新对话按钮色系(深灰渐变) */
.message.user .message-bubble {
    background: linear-gradient(180deg, #4a4f57 0%, #2b2f36 100%) !important;
    color: #fff !important; border: 1px solid rgba(255,255,255,0.12) !important;
    box-shadow: none !important;
}

/* 6. 侧栏选中项移除红框(保留背景高亮) */
.conversation-item.active { border-color: transparent !important; }

/* 7. 输入区按钮行: 靠左收缩 687px 与推理对齐; textarea 弹性不被挤 */
#page-chat .chat-input-container { justify-content: flex-start !important; padding: 12px 44px 20px !important; }
#page-chat .chat-input-primary-row { max-width: 687px !important; width: 100% !important; margin-left: 0 !important; }
#page-chat .chat-input-leading { flex: 0 1 auto !important; min-width: 0 !important; overflow: visible !important; }
#page-chat .chat-input-field { flex: 1 1 auto !important; min-width: 120px !important; }
#page-chat .chat-input-leading .role-selector-btn, #page-chat .chat-input-leading .agent-mode-btn {
    max-width: 160px !important; overflow: hidden !important; text-overflow: ellipsis !important; white-space: nowrap !important;
}

/* 8. 展开面板(项目/角色/代理)按比例缩小 */
#page-chat .agent-mode-panel, #page-chat .role-selection-panel, #page-chat .chat-project-panel {
    width: 220px !important; padding: 8px !important; border-radius: 12px !important;
}
/* 选项: padding 6px 8px, 图标 22px, 名称 12px, 描述 10px 单行截断 */
```

## JS 改动(monitor.js)

1. **第1轮大框合并执行中**: iteration case 的 `addTimelineItem(timeline, 'iteration', {...})` 之后:
```js
const iterItem = timeline.querySelector('.timeline-item-iteration:last-child');
const bubble = document.getElementById(progressId);
const header = bubble ? bubble.querySelector('.progress-header') : null;
if (iterItem && header && !iterItem.querySelector('.progress-header')) {
    iterItem.appendChild(header);            // 把 progress-header 移进第1轮大框
    iterItem.classList.add('iteration-merged-header');
}
```
2. **推理自动滚底**: `applyStreamPlainTextNow` 开头追加:
```js
requestAnimationFrame(function () {
    const reasoningItem = contentEl.closest('.timeline-item-reasoning_chain');
    const thinkingItem = contentEl.closest('.timeline-item-thinking');
    if (reasoningItem) reasoningItem.scrollTop = reasoningItem.scrollHeight;   // 推理持续滚底
    else if (thinkingItem) {                                                   // 助手: 未满置顶, 满才滚
        thinkingItem.scrollTop = thinkingItem.scrollHeight > thinkingItem.clientHeight + 4
            ? thinkingItem.scrollHeight : 0;
    }
});
```

## 验证断言 (evaluate_script)

```js
// 合并成功: iteration 内含 progress-header 且带 merged 类
!!document.querySelector('.timeline-item-iteration.iteration-merged-header .progress-header')
// 不重叠: 推理 right <= 助手 left
const r = document.querySelector('.timeline-item-reasoning_chain').getBoundingClientRect();
const t = document.querySelector('.timeline-item-thinking').getBoundingClientRect();
r.right <= t.left
// 助手卡片在展开详情按钮上方: think.bottom < toggle.top
// 输入框可见: #chat-input 宽 >= 120
```

## 面板/按钮文案

- 代理按钮: i18n zh-CN.json + en-US.json `chat.agentModeEinoSingle` = "Hermes"(原 "Hermes 单代理（ADK）" 过长挤压输入框)
- 面板 5 选项(Hermes / 并发 Hermes / Deep / Plan-Execute / Supervisor)用户当时未要求删, 只缩小
