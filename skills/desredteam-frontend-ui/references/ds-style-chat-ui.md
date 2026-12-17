# DeepSeek 风格对话页 — 视觉参数与改动点 (2026-08-12 落地)

> 目标: 对话页视觉对齐 chat.deepseek.com。参考文件: `Desktop/信息收集本质解析 - DeepSeek.html`
> (含 `信息收集本质解析 - DeepSeek_files/main.bd14de5203.css`, hash 类名无法直接复用, 按视觉参数重写)。

## 视觉参数 (从 DeepSeek CSS 提取)

| 项 | 值 |
|---|---|
| 侧栏宽 | 261px (`--sider-width`) |
| 消息区 max-width | 840px(窄屏 712px), `--message-list-max-width` |
| 消息区 padding | 24px 44px |
| 页面/消息区底色 | #fafafa |
| 助手气泡 | 白底 #ffffff + 1px #e5e5e6 边框 + 圆角 12px(top-left 4px) + 0 1px 2px 阴影 |
| 用户气泡 | 蓝 #3c6ef0 + 白字 + 圆角 12px(top-right 4px) + 蓝阴影 |
| 输入框 | 白底 + 1px #e5e5e6 + 圆角 14px + focus 蓝 #3c6ef0 3px ring |
| 发送按钮 | 蓝 #3c6ef0 白字, 圆角 10px 胶囊, disabled #c9d4f5 |
| 头像 | 圆形 30px |
| 正文 | 14px / line-height 1.7 |
| 思考过程 | 浅灰底 #f4f6f8 + 左 3px 蓝线 #3c6ef0 + 圆角 10px; 标题 12px #8a94a6 "🧠 深度思考" |

## 改动文件

1. `web/static/css/style.css` — **末尾追加覆盖区块**(不动原规则):
   - 消息区: `.chat-messages { padding: 24px 44px; background: #fafafa; align-items: center }` + 子元素 max-width 840px 居中
   - 气泡: `.message.assistant .message-bubble` / `.message.user .message-bubble` 覆盖
   - 输入框: `.chat-input-primary-row` 圆角白底 + `:focus-within` 蓝 ring
   - 思考过程: `.timeline-item-thinking` 浅灰底蓝线 + `.progress-title::before { content: "🧠 " }`
2. `web/static/js/chat.js` — 代理模式新增分支(见 SKILL.md「代理模式新增选项」4 处)
3. `web/templates/index.html` — 代理模式面板加选项按钮 + bump 版本号

## 生效流程 (必须全做, 缺一用户就说"没变化")

1. bump 版本号: index.html 里 `style.css?v=` / `chat.js?v=` / `monitor.js?v=` 三处同步改
2. 重启平台(模板 LoadHTMLGlob 启动时加载): bat 文件 + PowerShell Start-Process, 勿用 cmd /c 嵌套引号
3. 浏览器强刷(`?nc=<时间戳>#chat` 或 Ctrl+F5)
4. CDP 验证前先确认登录态(login-overlay 非 flex)

## 验证断言 (evaluate_script)

```js
// 版本号已更新
document.querySelector('link[href*="style.css"]').href.includes('v=新版本')
// 新选项存在
!!document.querySelector('.agent-mode-option[data-value="hermes_concurrent"]')
// 面板展开后选项数
document.getElementById('agent-mode-panel').querySelectorAll('.agent-mode-option').length
// 样式生效
getComputedStyle(document.querySelector('.chat-messages')).backgroundColor === 'rgb(250, 250, 250)'
getComputedStyle(document.querySelector('.conversation-sidebar')).width === '261px'
```

## 服务端文件验证(不依赖浏览器)

```python
urllib.request.urlopen("http://127.0.0.1:8080/static/css/style.css?v=新版本").read()  # 含新区块字符串
urllib.request.urlopen("http://127.0.0.1:8080/?nc=1").read()  # 版本号已替换
```
