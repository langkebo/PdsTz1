# -*- coding: utf-8 -*-
"""
win_fallback.py — Windows 无 Git Bash 环境下的 Hermes 工具替代模块（Linux/macOS 同样可用）
====================================================================
替代工具: terminal / read_file / write_file / search_files / patch

背景: Hermes 的这 5 个工具在 Windows 上依赖 Git Bash (MSYS) 子进程。
本机未安装 Git for Windows, 且用户明确不安装。此模块用纯 Python
(stdlib only) 复刻同等功能, 通过 execute_code 调用。
Linux/macOS 上行为一致：run() 默认使用系统 shell，路径统一交给 os.path 处理。

用法 (每个 execute_code 块开头):
    # Windows:
    import sys; sys.path.insert(0, r"C:\\Users\\Administrator\\AppData\\Local\\hermes\\skills\\windows-no-bash\\scripts")
    # Linux/macOS:
    import sys; sys.path.insert(0, "/path/to/skills/windows-no-bash/scripts")
    import win_fallback as wf
    wf.read_file(path) / wf.write_file(path, content) / wf.search_files(...) ...

注意:
- Windows 接受反斜杠 / 正斜杠；Linux/macOS 使用 POSIX 路径
- 文本读写默认 utf-8, 读取时 errors="replace" 兜底
- execute_code stdout 上限 50KB, 大输出自己截断
"""

import os, re, sys, json, subprocess, glob as _glob
from datetime import datetime

# ---------------------------------------------------------------- 路径

def norm(path):
    """统一路径分隔符, 展开 ~"""
    if path.startswith("~"):
        path = os.path.expanduser(path)
    if os.sep == "\\":
        return path.replace("/", os.sep)
    return path

# ---------------------------------------------------------------- read_file

def read_file(path, offset=1, limit=2000):
    """读文本文件, 返回 {"content": 带行号文本, "total_lines": N}
    offset/limit 为 1 起始行号, 与 Hermes read_file 一致。"""
    path = norm(path)
    if not os.path.isfile(path):
        d, base = os.path.dirname(path) or ".", os.path.basename(path)
        similar = [f for f in os.listdir(d) if base.lower() in f.lower()][:5] if os.path.isdir(d) else []
        return {"content": f"[win_fallback] 文件不存在: {path}", "total_lines": 0, "similar": similar}
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception as e:
        return {"content": f"[win_fallback] 读取失败: {e}", "total_lines": 0}
    total = len(lines)
    start = max(1, offset)
    end = min(total, offset + limit - 1)
    sel = lines[start-1:end]
    out = "".join(f"{i}|{ln}" for i, ln in enumerate(sel, start))
    return {"content": out, "total_lines": total, "offset": start, "end": end}

# ---------------------------------------------------------------- write_file

def write_file(path, content):
    """覆盖写文件 (自动建目录), 返回写入字节数。"""
    path = norm(path)
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    return os.path.getsize(path)

def append_file(path, content):
    """追加写文件。"""
    path = norm(path)
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="") as f:
        f.write(content)
    return os.path.getsize(path)

# ---------------------------------------------------------------- search_files

def _iter_text(path):
    """按行迭代文件文本, 处理编码。"""
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            with open(path, "r", encoding=enc) as f:
                for ln in f:
                    yield ln
            return
        except (UnicodeDecodeError, PermissionError):
            continue

def search_files(pattern, path=".", file_glob=None, output_mode="content", limit=50, context=0):
    """内容搜索 (regex) 或文件名搜索。
    pattern: 正则 (content) 或 glob (files)
    file_glob: 仅匹配该 glob 的文件 (如 '*.py')
    output_mode: content=匹配行+行号 / files_only=仅文件 / count=每文件计数 / files=按文件名找
    """
    path = norm(path)
    results = []
    if output_mode == "files":
        full = os.path.join(path, pattern) if not os.path.isabs(pattern) else pattern
        for p in _glob.glob(full, recursive=True):
            if os.path.isfile(p):
                results.append(p)
        return results[:limit]

    rx = re.compile(pattern)
    if os.path.isfile(path):
        targets = [path]
    else:
        targets = []
        for root, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in (".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", "dist", "build")]
            for fn in files:
                if file_glob and not _glob.fnmatch.fnmatch(fn, file_glob):
                    continue
                targets.append(os.path.join(root, fn))
            if len(targets) > 20000:
                break

    for p in targets:
        if len(results) >= limit:
            break
        if output_mode == "count":
            n = sum(1 for ln in _iter_text(p) if rx.search(ln))
            if n:
                results.append(f"{p}: {n}")
        elif output_mode == "files_only":
            if any(rx.search(ln) for ln in _iter_text(p)):
                results.append(p)
        else:
            for i, ln in enumerate(_iter_text(p), 1):
                if rx.search(ln):
                    results.append(f"{p}:{i}: {ln.rstrip()}")
                    if len(results) >= limit:
                        break
    return results[:limit]

def find_files(name_glob, path="."):
    """按文件名查找 (别名)。"""
    return search_files(name_glob, path=path, output_mode="files")

# ---------------------------------------------------------------- patch

def patch(path, old_string, new_string, replace_all=False, count=1):
    """文本替换。返回替换次数。"""
    path = norm(path)
    if not os.path.isfile(path):
        return {"error": f"文件不存在: {path}", "replaced": 0}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    if replace_all:
        n = text.count(old_string)
        text = text.replace(old_string, new_string)
    else:
        n = text.count(old_string)
        if n == 0:
            return {"error": f"未找到目标文本: {old_string[:40]!r}", "replaced": 0}
        text = text.replace(old_string, new_string, count)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return {"replaced": n, "path": path}

# ---------------------------------------------------------------- terminal 替代

def run(command, timeout=120, shell=None):
    """执行命令。shell: None (默认: Windows=cmd / Linux/macOS=sh) / 'cmd' / 'sh' / 'powershell' / 'python'。
    返回 {"exit_code", "output", "error"}"""
    try:
        if shell is None:
            shell = "cmd" if sys.platform == "win32" else "sh"
        if shell == "python":
            import io, contextlib
            buf = io.StringIO()
            code = compile(command, "<cmd>", "exec")
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
                exec(code, {"__name__": "__main__"})
            return {"exit_code": 0, "output": buf.getvalue()}
        if shell == "powershell":
            ps_exe = "powershell" if sys.platform == "win32" else "pwsh"
            proc = subprocess.run([ps_exe, "-NoProfile", "-Command", command],
                                  capture_output=True, timeout=timeout)
        else:
            proc = subprocess.run(command, capture_output=True, timeout=timeout, shell=True)
        out = (proc.stdout or b"").decode("utf-8", "replace")
        err = (proc.stderr or b"").decode("utf-8", "replace")
        return {"exit_code": proc.returncode, "output": out, "error": err}
    except subprocess.TimeoutExpired:
        return {"exit_code": -1, "output": "", "error": f"超时 ({timeout}s)"}
    except Exception as e:
        return {"exit_code": -1, "output": "", "error": str(e)}

def curl(url, method="GET", data=None, headers=None, timeout=30, raw=False):
    """HTTP 请求 (urllib 封装, 替代 curl)。返回 {"status", "headers", "body"}"""
    import urllib.request, urllib.error
    r = urllib.request.Request(url, method=method)
    r.add_header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64)")
    if headers:
        for k, v in headers.items():
            r.add_header(k, v)
    if data is not None:
        r.add_header("Content-Type", "application/json")
        if isinstance(data, (dict, list)):
            r.data = json.dumps(data).encode()
        else:
            r.data = data.encode() if isinstance(data, str) else data
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            body = resp.read()
            return {"status": resp.status, "headers": dict(resp.headers),
                    "body": body if raw else body.decode("utf-8", "replace")}
    except urllib.error.HTTPError as e:
        return {"status": e.code, "headers": dict(e.headers),
                "body": e.read().decode("utf-8", "replace")}
    except Exception as e:
        return {"status": "ERR", "headers": {}, "body": str(e)}

# ---------------------------------------------------------------- 文件系统辅助

def ls(path=".", detail=True):
    """列目录, 带大小/修改时间。"""
    path = norm(path)
    if not os.path.isdir(path):
        return [f"[win_fallback] 目录不存在: {path}"]
    out = []
    for name in sorted(os.listdir(path)):
        p = os.path.join(path, name)
        if detail:
            try:
                st = os.stat(p)
                mt = datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M:%S")
                kind = "DIR " if os.path.isdir(p) else f"{st.st_size:>9}B"
                out.append(f"{kind}  {mt}  {name}")
            except OSError:
                out.append(f"????  {name}")
        else:
            out.append(name)
    return out

def stat(path):
    """文件信息。"""
    path = norm(path)
    if not os.path.exists(path):
        return {"exists": False, "path": path}
    st = os.stat(path)
    return {
        "exists": True, "path": path,
        "size": st.st_size, "is_dir": os.path.isdir(path),
        "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
    }

def mtime(path):
    """返回文件修改时间戳与格式化。"""
    path = norm(path)
    if not os.path.isfile(path):
        return None
    ts = os.path.getmtime(path)
    return {"ts": ts, "fmt": datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")}

def newest(path=".", pattern="*", limit=10):
    """按修改时间找最新文件。"""
    path = norm(path)
    files = []
    for root, dirs, fs in os.walk(path):
        for fn in fs:
            if _glob.fnmatch.fnmatch(fn, pattern):
                p = os.path.join(root, fn)
                files.append((os.path.getmtime(p), p))
    files.sort(reverse=True)
    return [p for _, p in files[:limit]]

if __name__ == "__main__":
    print("win_fallback 自检:")
    print("  read_file:", "ok" if read_file(__file__)["total_lines"] > 0 else "fail")
    print("  search_files:", len(search_files("def ", __file__)), "hits")
    print("  stat:", stat(__file__)["size"], "B")
