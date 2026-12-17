"""关闭浏览器调试实例: 只杀调试 profile (.hermes-edge-debug) 的进程树,
保留用户正常打开的浏览器 (可能同时有 20+ 个 msedge 进程, 必须按 CommandLine 区分)。

跨平台: Windows (PowerShell CIM + taskkill) / Linux、macOS (ps + SIGTERM/SIGKILL)。

用法: python stop_edge_debug.py
"""
import json, os, re, signal, subprocess, sys, time, urllib.request

MARKER = ".hermes-edge-debug"
PORT = 9222


def _get_edge_procs_windows():
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" "
         "| Select-Object ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress"],
        capture_output=True, timeout=20)
    txt = ps.stdout.decode("utf-8", "replace")
    try:
        procs = json.loads(txt)
        return [procs] if isinstance(procs, dict) else procs
    except Exception:
        return []


def _get_edge_procs_posix():
    ps = subprocess.run(["ps", "-eo", "pid=,ppid=,args="], capture_output=True, timeout=20)
    procs = []
    for line in ps.stdout.decode("utf-8", "replace").splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3:
            continue
        pid, ppid, args = parts
        if not pid.isdigit() or not ppid.isdigit():
            continue
        if not re.search(r"(msedge|microsoft-edge|chrome|chromium)", args, re.I):
            continue
        procs.append({"ProcessId": int(pid), "ParentProcessId": int(ppid), "CommandLine": args})
    return procs


def get_edge_procs():
    if sys.platform == "win32":
        return _get_edge_procs_windows()
    return _get_edge_procs_posix()


def _descendants(root_pid, procs):
    by_parent = {}
    for p in procs:
        by_parent.setdefault(p["ParentProcessId"], []).append(p["ProcessId"])
    out, stack, seen = [], [root_pid], set()
    while stack:
        cur = stack.pop()
        for cid in by_parent.get(cur, []):
            if cid not in seen:
                seen.add(cid)
                out.append(cid)
                stack.append(cid)
    return out


def _kill_tree_windows(pid):
    r = subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)],
                       capture_output=True, timeout=15)
    return r.stdout.decode("gbk", "replace").strip() or r.stderr.decode("gbk", "replace").strip()


def _kill_tree_posix(root_pid, procs):
    msgs = []
    targets = _descendants(root_pid, procs) + [root_pid]
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in targets:
            try:
                os.kill(pid, sig)
            except ProcessLookupError:
                pass
            except PermissionError as e:
                msgs.append(f"no permission {pid}: {e}")
        if sig == signal.SIGTERM:
            time.sleep(1)
    return f"sent SIGTERM/SIGKILL to {sorted(set(targets))}" + (f" {'; '.join(msgs)}" if msgs else "")


def main():
    procs = get_edge_procs()
    pids = {p["ProcessId"] for p in procs}
    # 根进程 = 命令行含标记 且 父进程不是浏览器进程的那个; Windows 由 taskkill /T 连带处理子进程
    roots = [p for p in procs
             if MARKER in (p.get("CommandLine") or "") and p["ParentProcessId"] not in pids]
    if not roots:
        print("no debug instance running")
        return 0
    for p in roots:
        if sys.platform == "win32":
            msg = _kill_tree_windows(p["ProcessId"])
        else:
            msg = _kill_tree_posix(p["ProcessId"], procs)
        print(f"killed tree {p['ProcessId']}:", str(msg)[:200])
    time.sleep(2)
    try:
        urllib.request.urlopen(f"http://localhost:{PORT}/json/version", timeout=2)
        print(f"port {PORT} STILL UP")
    except Exception:
        print(f"port {PORT} released")
    return 0


if __name__ == "__main__":
    sys.exit(main())
