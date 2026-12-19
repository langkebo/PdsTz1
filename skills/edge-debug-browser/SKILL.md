---
name: edge-debug-browser
description: "Chrome MCP 连不上 9222、或需要打开/重启浏览器时用:Kali 下 Chromium/Google Chrome 调试实例的启动、停止、重启与标签页清理。"
---

# SKILL: Chrome MCP 调试浏览器实例管理 (Kali/Linux Chromium/Chrome)

## 何时用
- `mcp__chrome__*` 调用报 `Could not connect to Chrome ... http://localhost:9222/json/version: fetch failed`
- 需要打开/重启浏览器调试实例或清理残留标签页

## 浏览器与路径(Kali)
- Chromium：`/usr/bin/chromium`
- Google Chrome：`/usr/bin/google-chrome`（或 `/usr/bin/google-chrome-stable`）
- 调试端口固定：`http://127.0.0.1:9222`
- 独立 profile：`/root/.chromium-debug`（勿复用 Claude/Hermes 默认 profile，避免锁冲突和登录态污染）

## 启动
```bash
# 优先 Chromium；无则用 google-chrome
nohup /usr/bin/chromium --remote-debugging-port=9222   --user-data-dir=/root/.chromium-debug --no-first-run --no-default-browser-check   about:blank >/tmp/chromium-debug.log 2>&1 &
```

## 验证
```bash
curl -s http://127.0.0.1:9222/json/version
ss -ltnp | grep 9222
```

## 停止/重启
```bash
# 仅杀调试 profile 对应进程，避免误杀用户浏览器
ps -ef | grep '[r]emote-debugging-port=9222' | awk '{print $2}' | xargs -r kill
# 再按启动命令重新拉起；确认 /json/version 正常后再调用 Chrome MCP
```

## 注意
- 需在有图形环境（DISPLAY / X11 转发或桌面会话）中运行；无显示时设置 `DISPLAY` 或使用 headless 方案。
- 清理标签页：`curl -s http://127.0.0.1:9222/json/list`，必要时关闭旧页面后重连。
