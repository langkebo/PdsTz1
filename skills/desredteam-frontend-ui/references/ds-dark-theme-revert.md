# DeepSeek 保存页深色覆盖 — 实测参数与回退 (2026-08-12)

> 背景: 用户要求用 `Desktop/信息收集本质解析 - DeepSeek.html`(chat.deepseek.com 分享页整页保存)
> 替换 DesRedTeam 对话页,"同步接口和按钮即可"。尝试「只换视觉」深色覆盖 → 用户否决("相当糟糕")→ 回退。
> 本文件记录: (a) 从保存页实测的深色视觉参数; (b) 为什么不可行; (c) 回退流程。

## 为什么不可行(教训)

- 保存页是 **dark 主题**(`<body class="zh_CN dark" data-ds-dark-theme="dark">`), 而平台已落地的
  DS 风格是 **浅色**(白底蓝气泡, ds2 版)。用户说"换"指的是在浅色参考上同步接口/按钮,
  不是把整个对话页变深色。
- 深色覆盖让对话页与平台其他页面(浅色)割裂, 用户直接否决。**大幅视觉改造前必须问清: 深色/浅色、替换范围、是否只换视觉。**
- hash 混淆类名(`_27c9245` 等)与 React bundle(`main.4e922c397f.js` 指向 chat.deepseek.com 后端)
  均不可复用; 只能提取视觉参数按现有 DOM 类重写。

## 实测深色参数 (Chrome MCP evaluate_script 在保存页 file:// 上抓 getComputedStyle)

| 项 | 值 |
|---|---|
| body/消息区底色 | #151517 (rgb 21,21,23) |
| 侧栏/顶栏 | #1b1b1c (rgb 27,27,28), 宽 261px |
| 助手消息 | 无气泡透明底, 文字 #f9fafb 16px / line-height 28px, max-width 752px 居中 |
| 用户消息 | 深灰胶囊 #2c2c2e, 圆角 22px, padding 10px 16px, 文字 #f9fafb 16px/24px, max-width calc(100% - 88px) |
| 输入框容器 | #2c2c2e, 圆角 24px, 边框 1px rgba(255,255,255,0.06), 阴影 0 4px 10px rgba(0,0,0,0.02) |
| textarea | 透明底, #f9fafb 16px/24px, padding 12px 12px 0 16px |
| 品牌蓝 | #3964fe (deepseek-500), hover #2f55e0 |

抓取技巧: `mcp__chrome__new_page` 打开 `file:///C:/Users/.../xxx.html` 保存页 →
evaluate_script 里 `getComputedStyle` 抓 `.ds-message` / `.ds-assistant-message-main-content` /
`textarea` / 输入容器, 不要读压缩 CSS(251KB hash 类难定位)。

## 已尝试的覆盖方式(回退前状态)

style.css **末尾追加** `#page-chat` 作用域深色覆盖区块(不动原规则):
`.chat-page-layout`/`.chat-messages` 背景 #151517; `.message.assistant .message-bubble`
无气泡(transparent/无边框/16px/28px); `.message.user .message-bubble` #2c2c2e 圆角22;
`.chat-input-primary-row` #2c2c2e 圆角24; `.chat-send-btn` 圆形 #3964fe;
`.timeline-item-thinking`/`.progress-container` 深色适配; 滚动条深色。
版本 bump: style.css/chat.js/monitor.js 三处 `20260812-ds2 → 20260812-ds3`。
服务端验证全过(HTML 版本号、CSS 含深色区块、页面强刷加载 ds3), 但观感被否决 → 回退。

## 回退流程(已验证)

```python
# 1. 从备份恢复 4 文件 (backup_ui_<时间戳>/)
shutil.copy2(bak + '/index.html', base + '/web/templates/index.html')
shutil.copy2(bak + '/chat.js',    base + '/web/static/js/chat.js')
shutil.copy2(bak + '/monitor.js', base + '/web/static/js/monitor.js')
shutil.copy2(bak + '/style.css',  base + '/web/static/css/style.css')

# 2. 杀平台 + 重启 (bat + PowerShell Start-Process, 勿用 cmd 嵌套引号)
wf.run('taskkill /F /IM desredteam.exe', shell="cmd")
wf.run(r"""Start-Process -FilePath "cmd.exe" -ArgumentList '/c', 'start_ds.bat'
  -WorkingDirectory 'D:\app\Des\desredteam-src-<时间戳>\desredteam' -WindowStyle Minimized""", shell="powershell")

# 3. 轮询 8080 就绪 + 验证版本号回退
#    curl http://127.0.0.1:8080/?nc=1 → style.css?v=20260812-ds2 (回到旧版)
#    浏览器 ?nc=<新时间戳>#chat 强刷 → chatBg == rgb(250,250,250) 浅色恢复
```

要点: 回退后登录态保留在 localStorage(重启只丢 token 注入场景才需重登);
curl 只验证服务端, 浏览器 getComputedStyle 验证才算数。
