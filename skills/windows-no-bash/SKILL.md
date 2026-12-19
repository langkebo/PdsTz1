---
name: windows-no-bash
description: "Linux/Kali 终端/文件工具异常时的标准库兜底说明（历史目录名保留）:execute_code + Python 标准库复刻 read_file/write_file/search_files/patch/terminal 五个工具。"
---

# SKILL: Kali/Linux 工具异常时的 Python 标准库兜底

> 本技能目录名沿用兼容标识（历史名称），内容已适配 Kali/Linux。当前 Kali 环境 bash 与终端工具正常，仅在工具链异常时使用本兜底方案。

## When to Use
- 当 terminal / read_file / write_file / search_files / patch 工具异常或不可用时
- 需要确保命令执行与文件操作仍可继续

## 原则
- **不要因为工具报错就停止任务**：先用 Python 标准库完成等价操作。
- 优先使用 `/usr/bin/python3`；不要依赖未安装的第三方包。
- 所有文件 IO 显式 `encoding="utf-8"`，二进制操作使用 `'rb'`/`'wb'`。
- 路径统一使用 Kali 绝对路径，如 `/root/Desktop/PdsTz`、`/tmp`。

## 等价操作（Python 标准库）
```python
# read_file
open('/root/Desktop/PdsTz/README.md', encoding='utf-8', errors='replace').read()

# write_file
open('/tmp/example.txt', 'w', encoding='utf-8').write('content\n')

# search_files
import os, re
pat = re.compile(r'keyword', re.I)
for root, dirs, files in os.walk('/root/Desktop/PdsTz'):
    dirs[:] = [d for d in dirs if d not in {'.git', 'node_modules', 'output'}]
    for fn in files:
        p = os.path.join(root, fn)
        try:
            for i, line in enumerate(open(p, encoding='utf-8', errors='replace'), 1):
                if pat.search(line):
                    print(f'{p}:{i}:{line.rstrip()}')
        except (UnicodeDecodeError, PermissionError, IsADirectoryError):
            pass

# terminal（带超时）
import subprocess
r = subprocess.run(['bash', '-lc', 'ls -la /root/Desktop/PdsTz'],
                   capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)
print(r.returncode, r.stdout, r.stderr)
```

## 注意
- 需要后台进程时用 `subprocess.Popen(..., start_new_session=True)` 并重定向日志，记录 PID。
- 脚本语法检查：`sh -n script.sh`；Python 语法：`python3 -m py_compile file.py`。
- 权限不足时优先检查文件属主/权限，不直接 `chmod 777`。
- 工具恢复后回到正常工具链，避免长期绕过统一审计日志。
