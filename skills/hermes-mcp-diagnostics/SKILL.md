---
name: hermes-mcp-diagnostics
description: "Hermes MCP 工具调不动时用:stdio 直连探测、工具注册验证、网关重载,以及 Chrome MCP 连不上时的 Edge 调试实例拉起。"
---

# Hermes MCP 故障诊断 (stdio 直连探测 + 工具注册)

## 触发条件
- Hermes 工具列表里 MCP 工具缺失 / 调用报 `'mcp__xxx__tool' is not a deferrable tool`
- gateway 重启 / MCP 重载后工具调不了
- MCP server 启动失败(SyntaxError/EOF), 想区分"server 健康" vs "工具注册断裂" vs "脚本坏了"
- chrome MCP 调用报 `Could not connect to Chrome ... http://localhost:9222/json/version: fetch failed`(见下节)

## 核心结论 (2026-08-15 实测)
- **`not a deferrable tool` ≠ 工具没了**。它表示该工具已注册为直接工具, 不在 deferred 目录。
  MCP 重载完成(reload 提示, 如 "86 MCP tool(s) now available")后, `tool_call` 直接调用即成功,
  **不用开新会话**。若 reload 提示后仍调不了, 才开新会话或 stdio 直连。
- 工具列表是会话启动时的快照: gateway 重启后旧会话可能短暂调不了, reload 消息到达即同步。

## Chrome MCP 连不上: 手动拉起 Edge 调试实例 (2026-08-15 实测)

**报错**: `Could not connect to Chrome. Check if Chrome is running. Cause: Failed to fetch browser webSocket URL from http://localhost:9222/json/version`

**语义**: chrome-devtools-mcp 以 `--browser-url=http://localhost:9222` 模式连**已存在**的调试实例, 不自动拉起浏览器。9222 没监听时所有 chrome MCP 工具都报这个错, 不是工具坏了。

**本机事实 (Claude Code 同款配置, 用户认可"沿用")**:
- 无 Chrome, 浏览器是 **Edge**: `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe` (注册表 `HKLM\...\App Paths\msedge.exe` 可查)
- Claude Code 的 chrome-devtools 配置: `C:\Users\Administrator\.claude\mcp.json` = `npx -y chrome-devtools-mcp@latest --browser-url=http://localhost:9222`, 浏览器 profile 在 `.claude\edge-profile`

**拉起命令** (execute_code, Popen 秒回; Git Bash 缺失时不要用 terminal):
```python
import subprocess, os, time, urllib.request
edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
profile = r"C:\Users\Administrator\.hermes-edge-debug"   # ⚠️ 独立 profile, 勿复用 .claude\edge-profile
subprocess.Popen([edge, "--remote-debugging-port=9222", f"--user-data-dir={profile}",
                  "--no-first-run", "--no-default-browser-check", "<url>"],
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(15):          # 就绪轮询 ≤15s
    time.sleep(1)
    try:
        urllib.request.urlopen("http://localhost:9222/json/version", timeout=2); print("READY"); break
    except Exception: pass
```
就绪后直接 `tool_call` chrome MCP (navigate_page 等) 即成功。

**铁律**:
1. **独立 user-data-dir** (如 `C:\Users\Administrator\.hermes-edge-debug`), 禁止复用 Claude Code 的 edge-profile —— 同 profile 会被另一实例锁, 且污染 Claude 登录态/扩展
2. 起进程后**必须轮询 /json/version 就绪**再调 MCP, 直接调仍会报连不上
3. 9222 已在监听时直接调 MCP, 勿重复拉起; 调试实例留后台供 MCP 复用

## 诊断三步
1. **看 mcp-stderr.log** (`~/AppData/Local/hermes/logs/mcp-stderr.log`):
   `starting MCP server '<name>'` 块后是否跟 `SyntaxError` / `unable to open database file` /
   `failed initial connection after 3 attempts, parking`。中文路径显示 GBK 乱码是显示层问题, 非故障。
2. **stdio 直连探测** (区分 server 健康 / 注册断裂 / 脚本坏):
   `scripts/mcp_stdio_probe.py` (本 skill 支持文件):
   ```
   python scripts/mcp_stdio_probe.py <python_exe> <mcp_server.py> '{"name":"project_list","arguments":{}}'
   ```
   判读: initialize 成功 + tools/call 成功 = server 健康, 问题在 Hermes 会话工具列表;
   initialize 报 SyntaxError = 脚本/路径坏; tools/list 无目标工具 = 未注册。
3. **gateway 重启** (改 config.yaml 的 mcp_servers / MCP 脚本后):
   ```
   C:\app\hermes-venv\Scripts\hermes.exe gateway restart   # 后台 ~12s, 输出 PID
   ```
   等 reload 提示 → 直接 tool_call 验证。

## 修复三件套 (MCP 指向的脚本启动失败时)
1. config.yaml `mcp_servers.<name>.args` 改到实际存在的脚本路径(改前备份 .bak_<ts>)
2. 杀旧 MCP 进程: `wmic process where "commandline like '%<name>%' and name='python.exe'" get processid /value` → taskkill /F /PID
3. `hermes gateway restart` → reload → tool_call 验证

## 坑
- **反斜杠替换静默失败**: Python 源码 raw string 是单反斜杠(`r"D:\app\..."`), 用双反斜杠字符串
  replace 匹配不上且不报错。修法: readlines 拿目标行 repr 确认转义形态 → 正则
  `re.compile(r'    r".*?conversations\.db",\r?\n')` → import 测试打印确认。
- **改 mcp_server.py 后必须重启 gateway**(stdio 子进程由 gateway 拉起, 不重载旧实例)。
- 铁律: 单次 execute_code ≤30s; 长任务后台 + 轮询; 改配置前备份。

## 关联
- 环境专属路径/双写钩子细节: 用户自有 skill `desredteam-dev`(35.5 节) / `pentrack-drt-dualwrite` /
  `gsl5-mcp-webshell`(无法自主编辑, 需 `hermes curator adopt` 才可维护)
- 便携包权威路径: 见 Hermes 记忆(DRT 便携迁移包 06-MCP)

---

## 参考文档

本技能 `references/` 下的补充文档:

- [edge-debug-cycle.md](references/edge-debug-cycle.md) — Edge 调试实例: 关闭/重启循环 (close→reopen)
