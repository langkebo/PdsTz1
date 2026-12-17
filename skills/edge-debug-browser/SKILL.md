---
name: edge-debug-browser
description: "Chrome MCP 连不上 9222、或需要打开/重启浏览器时用:Edge 调试实例的启动、停止、重启与标签页清理。"
---

# SKILL: Chrome MCP 调试浏览器实例管理 (Edge 替代 Chrome)

## 何时用

- 任何 `mcp__chrome__*` 工具调用报
  `Could not connect to Chrome ... http://localhost:9222/json/version: fetch failed`
- 用户要求"打开浏览器 / 打开 XX 网站 / 用浏览器看 XX"
- 本机 (C:\Users\Administrator) 无 Google Chrome (标准路径与注册表 App Paths 均无),
  Edge 是唯一 Chromium 内核浏览器; Hermes Chrome MCP 固定连 `http://localhost:9222`,
  所以一切浏览器操作前先确保 9222 上有一个调试实例。

## 环境事实

- Edge 路径: `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`
  (注册表 `HKLM\...\App Paths\msedge.exe` 可查; 别只搜 Program Files 顶层)
- 调试实例专用 profile: `C:\Users\Administrator\.hermes-edge-debug`
  (独立于 Claude Code 的 `.claude\edge-profile`, 后者不要碰)
- Claude Code 约定同源: `.claude\mcp.json` 里 chrome-devtools 也是
  `npx -y chrome-devtools-mcp@latest --browser-url=http://localhost:9222`

## 操作步骤 (全部走 execute_code, 本机无 Git Bash)

**启动**: `python scripts/start_edge_debug.py [url]` (默认打开百度)。
等价手工命令:
```
msedge.exe --remote-debugging-port=9222 --user-data-dir=C:\Users\Administrator\.hermes-edge-debug \
  --no-first-run --no-default-browser-check --disable-features=msEdgeSidebarV2 <url>
```
subprocess.Popen 立即返回, 再轮询 `http://localhost:9222/json/version` 直到返回
`Edg/15x` 就绪 (约 3s)。就绪后 Chrome MCP 工具直接可用。

**关闭**: `python scripts/stop_edge_debug.py` — 只杀调试 profile 的进程树。
识别方法: PowerShell `Get-CimInstance Win32_Process -Filter "Name='msedge.exe'"`
拿 CommandLine, 含 `.hermes-edge-debug` 的进程里, 父进程不是 msedge 的那个是根,
`taskkill /T /F /PID <根>` 整树杀。**绝不可 taskkill 全部 msedge** —
用户正常浏览器可能同时开着 (本机常见 20+ 个 msedge 进程 = 两个实例组)。

**重开**: 先 stop 确认 9222 已释放, 再 start, 再 `mcp__chrome__navigate_page`。
导航成功但提示 "browser was restarted or reconnected... call list_pages" 是正常现象。

## 踩坑

- **实例会静默消失** (用户手动关窗 / 崩溃): MCP 报 fetch failed = 实例已死,
  直接重启, 不要反复重试 MCP 调用。每次操作前可用 1s 探测 9222。
- **profile 会恢复旧标签页**: 重启后出现多个重复页 + `edge://extensions/` 残留 tab,
  用 `mcp__chrome__list_pages` 看, `mcp__chrome__close_page(pageId=N)` 清理
  (参数是 pageId 数字, 不是 index; 传错名会报 missing required argument)。
- 重开后所有 page id 失效, 必须先 list_pages 再操作。
- 用户正常浏览器的 msedge 进程组: 命令行不含 `.hermes-edge-debug`, 一律不碰。

## 支持脚本

- `scripts/start_edge_debug.py` — 启动调试实例并轮询就绪 (幂等, 已就绪直接退出)
- `scripts/stop_edge_debug.py` — 按 profile 标记识别并整树关闭, 确认 9222 释放
