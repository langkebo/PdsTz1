# Edge 调试实例: 关闭/重启循环 (close→reopen)

2026-08-15 实测。适用于 Chrome MCP 连不上后的"拉起→关闭→再拉起"全周期管理。
配合 SKILL.md 正文的"手动拉起 Edge 调试实例"一节使用。

## 场景
- 用户要求"关掉再打开"验证(本机已发生一次)
- 调试实例异常需重启(端口占死 / 页面全挂 / profile 锁)

## 步骤

### 1. 只杀自己的进程树 —— 绝不杀全部 msedge
用户的正常浏览器和调试实例是**同一个 msedge.exe**!
实测: 22 个 msedge 进程 = 用户浏览器树(无调试参数, 如 PID 8752 组) +
我们的调试树(含调试参数, 如 PID 2968 组)两组并存。

用 PowerShell 按命令行过滤识别自己的树(execute_code, stdout UTF-8 解码):
```python
import subprocess, json
ps = subprocess.run(['powershell', '-NoProfile', '-Command',
    "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
    "Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress"],
    capture_output=True, timeout=20)
procs = json.loads(ps.stdout.decode('utf-8', errors='replace'))
if isinstance(procs, dict): procs = [procs]
# 标记 = CommandLine 含 remote-debugging-port=9222 或 user-data-dir
# 根 PID = 无调试参数的父进程 (子进程的 ParentProcessId 都指向它)
```
识别出根 PID 后:
```
taskkill /T /F /PID <根PID>     # /T = 杀整棵树, /F = 强制
```
杀完剩余 msedge 进程 = 用户正常浏览器, 属正常, 不要继续动。

### 2. 确认 9222 已释放
```python
import urllib.request, time
time.sleep(2)
try:
    urllib.request.urlopen("http://localhost:9222/json/version", timeout=2)
    print("9222 still up")   # 没释放, 继续排查
except Exception:
    print("9222 released")   # 可以重启了
```

### 3. 重启
同"拉起"命令(--remote-debugging-port=9222 + 同一 user-data-dir)
→ 轮询 /json/version 就绪 → 直接 navigate_page。
MCP 会提示 "browser was restarted or reconnected, page ids have changed"
→ **先 list_pages 再操作**, 旧 pageId 全部失效。

### 4. 重复标签页清理
同一 user-data-dir 重启会**恢复上次的标签页**, 叠加启动参数又开一个
→ 出现多个同 URL 页面(实测 3 个百度 tab)。
用 `mcp__chrome__close_page` 清理:
- ⚠️ 参数是 **pageId** (list_pages 里的数字 id, 如 4/5), **不是** `index`/`page_id`
  —— 传错参数名直接报: "missing required argument(s): pageId"
- 逐个关到只剩 1 个即可

## 要点
- 起/重启都用 Popen 秒回 + 就绪轮询, 遵守单次 execute_code ≤30s 铁律
- 用户正常浏览器组永远不动; 只动命令行含调试标记的那组
