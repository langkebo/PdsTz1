---
name: windows-no-bash
description: "Windows 上没有 Git Bash、工具报『Git Bash 不可用』时用:execute_code + win_fallback.py 复刻 read_file/write_file/search_files/patch/terminal 五个被卡死的工具。"
---

# SKILL: Windows 无 Git Bash 工具替代


## 何时使用

- 任何工具报 `Git Bash not found`(`read_file` / `search_files` / `terminal` / `patch` 失效)
- Windows 上需要文件读写或执行命令,但本机无 Git Bash

**铁律**: 本机最高优先级。不要试图绕过或假装工具可用,一律走 `execute_code` + `win_fallback.py`。

## ⚠️ 铁律 (本机最高优先级, 违反即返工)

> **本机 Git for Windows 缺失且用户拒绝安装。任何操作——无论看起来多简单——**
> **禁止首选或先试 `terminal` / `read_file` / `write_file` / `search_files` / `patch` 五个原生工具。**
> **它们在本机 100% 报 `Git Bash not found`, 不存在"试试看"的余地。**
>
> **正确路径 (唯一): 直接 `execute_code` + `win_fallback` (本 skill 脚本)。**
> 文件读写/搜索/替换/跑命令/HTTP 全部走 execute_code; 其余可用工具
> (chrome MCP / pentrack / memory / skill 等) 正常使用, 不受影响。
>
> 检查清单 (每次动手前 1 秒过一遍):
> 1. 要碰文件? → execute_code + wf.read_file/write_file/search_files/patch
> 2. 要跑命令/网络请求? → execute_code + wf.run / wf.curl
> 3. 只有一个工具能用原生? → 没有。原生五个一律跳过, 不许先试后失败。
>
> 记忆同款铁律: "Windows机: ⚠️Git Bash缺失: 任何操作禁先试terminal/search/write/patch"

> **触发条件**: 任何工具报错 `Git Bash not found` (terminal / read_file /
> write_file / search_files / patch 在 Windows 上依赖 Git Bash 子进程)。
> 本机未安装 Git for Windows, 且用户明确**不安装**。用本 skill 的替代方案。

## 核心: win_fallback.py 工具模块

**路径**: `C:\Users\Administrator\AppData\Local\hermes\skills\windows-no-bash\scripts\win_fallback.py`
**原理**: 纯 Python (stdlib only), 通过 `execute_code` 执行, 不依赖任何 shell。

**每个 execute_code 块开头固定两行**:
```python
import sys; sys.path.insert(0, r"C:\Users\Administrator\AppData\Local\hermes\skills\windows-no-bash\scripts")
import win_fallback as wf
```

## 工具映射表

| Hermes 工具 (失效) | win_fallback 替代 | 签名 |
|:---|:---|:---|
| `read_file(path, offset, limit)` | `wf.read_file(path, offset=1, limit=2000)` | 返回 `{"content": 带行号, "total_lines"}` |
| `write_file(path, content)` | `wf.write_file(path, content)` | 自动建目录, 返回字节数 |
| `patch(path, old, new)` | `wf.patch(path, old, new, replace_all=False)` | 返回 `{"replaced": n}` |
| `search_files(pattern, path)` | `wf.search_files(pattern, path, file_glob=None, output_mode="content"|"files_only"|"count"|"files")` | 内容正则/文件名 glob |
| `terminal(command)` | `wf.run(command, shell="cmd"\|"powershell"\|"python")` | cmd 默认; python=直接执行代码 |
| curl | `wf.curl(url, method, data, headers)` | urllib 封装, 返回 status/headers/body |

**辅助函数**: `wf.ls(path)` `wf.stat(path)` `wf.mtime(path)` `wf.newest(path, pattern)`
`wf.find_files(glob, path)` `wf.append_file(path, content)`

## 使用规范

1. **文件读写** — 一律 `wf.read_file` / `wf.write_file`, 不再用原生工具
2. **文本替换** — 一律 `wf.patch` (精确匹配; replace_all=True 全替换)
3. **跑命令** — 优先 `wf.run(..., shell="python")` 纯 Python; 需要系统命令用 `shell="cmd"`;
   PowerShell 语法用 `shell="powershell"` (注意引号转义)
4. **HTTP 探测** — 用 `wf.curl` (替代 curl/requests)
5. **搜索** — `wf.search_files` 默认跳过 .git/node_modules/__pycache__ 等
6. **输出限制** — execute_code stdout 上限 50KB, 大数据自己截断/聚合

## 踩坑

- `wf.run(shell="cmd")` 用 cmd.exe; 中文输出可能乱码 → 优先 shell="python"
- 路径统一: 模块内部自动处理正/反斜杠, 传原生 Windows 路径即可
- 读二进制文件: 用 `wf.curl(raw=True)` 或自己 open("rb")
- 编码: 读取默认 utf-8, 失败自动降级 gbk/latin-1
- **自检**: `python win_fallback.py` 直接跑会输出自检结果

## 关联

- 本 skill 是 `chrome-hack` skill 的配套 (该 skill 的 cdppro.py/captcha_ocr.py 也要
  通过 execute_code 调用, 因为 terminal 不可用)
- 环境事实记录在 memory: "Git Bash 缺失, 5 工具失效, execute_code 可用"
