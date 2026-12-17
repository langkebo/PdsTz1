#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
_bline_waiter.py — B线后台轮询处理器（独立进程）

启动方式（由 _launch_b.py 自动后台启动）:
  不弹窗，不阻塞AI。在后台每隔5秒检查一次。

功能:
  1. 每5秒 poll _bline_status.json 看工具有没有新完成
  2. fetch-js 完成 → 自动 uri-extract.py scan 提取 API
  3. 三路都完成（某目标）→ 自动 merge_routes.py 合并
  4. DesJsFinder 新产出 → 自动 read_desjs.py 读入
  5. 以上任何新发现 → 写 _new_finding.json（增量，非全量）
  6. 全部完成后自动 _attack_plan.py 出攻击面
  7. 完成后自动退出，也可以 --keep 持续监控DesJsFinder

用法:
  python _bline_waiter.py              ← 跑完自动退出
  python _bline_waiter.py --keep       ← 持续监控DesJsFinder
"""

import os, sys, json, time, subprocess, glob, re
from datetime import datetime

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOADS = os.environ.get("DESJS_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "desjs_auto")
STATE_FILE = os.path.join(WORK_DIR, "_waiter_state.json")
FINDING_FILE = os.path.join(WORK_DIR, "_new_finding.json")
LOG_FILE = os.path.join(WORK_DIR, "results", "logs", "_waiter.log")
POLL_INTERVAL = 5  # 5秒轮询
MAX_WAIT = 300      # 最多等5分钟

def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    try:
        with open(LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except: pass

def load_state():
    default = {
        "processed_tools": [],      # 已处理的 tool 列表
        "processed_desjs": [],      # 已处理的 desjs hits 文件
        "all_done": False,
        "fetch_done_targets": [],   # fetch-js 已完成的目标
        "route_done_targets": [],
        "jjjjjjs_done_targets": [],
    }
    try:
        with open(STATE_FILE, 'r', encoding='utf-8') as f:
            return {**default, **json.load(f)}
    except:
        return default

def save_state(state):
    with open(STATE_FILE, 'w', encoding='utf-8') as f:
        json.dump(state, f, indent=2, ensure_ascii=False)

def write_finding(triggered_by, new_completions, details=""):
    finding = {
        "ts": time.time(),
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "triggered_by": triggered_by,
        "new_completions": new_completions[:10],
        "details": details[:500],
    }
    with open(FINDING_FILE, 'w', encoding='utf-8') as f:
        json.dump(finding, f, indent=2, ensure_ascii=False)
    log(f"NEW_FINDING: {triggered_by}")

def get_tool_status():
    """从 _bline_status.py --json 实时检测（不是读静态文件）"""
    try:
        r = subprocess.run(
            [sys.executable, '_bline_status.py', '--json'],
            capture_output=True, text=True, timeout=10,
            cwd=WORK_DIR
        )
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout)
    except Exception as e:
        log(f"get_tool_status error: {e}")
    return {"targets": [], "tools": {}, "summary": {"total": 0, "done": 0, "running": 0, "waiting": 0}}

def get_safe_name_from_url(url):
    """从 URL 提取 safe_name"""
    from urllib.parse import urlparse
    u = urlparse(url)
    return f"{u.hostname}_{u.port}" if u.port else u.hostname

def to_tool_id(url, tool_name):
    safe = get_safe_name_from_url(url).replace('.', '_')
    return f"{safe}_{tool_name}"

def auto_uri_extract(safe_name, url):
    """fetch-js 完成后自动 uri-extract.py scan"""
    js_dir = os.path.join(WORK_DIR, f"js_{safe_name.replace('_', '.')}")
    # 也试试带端口格式
    js_dir_alt = os.path.join(WORK_DIR, f"js_{safe_name.replace('_', '_')}")
    for d in [js_dir, js_dir_alt]:
        if os.path.isdir(d):
            js_files = [f for f in os.listdir(d) if f.endswith('.js')]
            if js_files:
                log(f"  uri-extract: {d} ({len(js_files)} JS files)")
                try:
                    r = subprocess.run(
                        [sys.executable, "uri-extract.py", "scan", d],
                        capture_output=True, text=True, timeout=30,
                        cwd=WORK_DIR
                    )
                    if r.stdout:
                        return r.stdout[:300]
                except: pass
    return ""

def auto_merge(safe_name, url):
    """三路都完成后自动 merge_routes.py"""
    log(f"  merge: {url}")
    try:
        r = subprocess.run(
            [sys.executable, "merge_routes.py", url],
            capture_output=True, text=True, timeout=30,
            cwd=WORK_DIR
        )
        return r.stdout[:300] if r.stdout else ""
    except Exception as e:
        return str(e)

def check_desjs(state):
    """检查 DesJsFinder 新产出"""
    if not os.path.isdir(DOWNLOADS):
        return None

    new_findings = []
    for f in os.listdir(DOWNLOADS):
        if not f.endswith('_hits.txt'):
            continue
        if f in state.get("processed_desjs", []):
            continue
        hits_path = os.path.join(DOWNLOADS, f)
        try:
            with open(hits_path, 'r', encoding='utf-8', errors='ignore') as hf:
                lines = hf.readlines()
            hits = [l.strip() for l in lines if l.strip()]
            if hits:
                new_findings.append({"file": f, "hits": len(hits), "path": hits_path})
        except: pass

    return new_findings

def main():
    keep = "--keep" in sys.argv
    log("WAITER STARTED (poll=5s, keep=" + str(keep) + ")")

    state = load_state()
    start_time = time.time()

    while True:
        elapsed = time.time() - start_time

        # 用实时检测，不是读静态文件
        status = get_tool_status()
        targets_arr = status.get("targets", [])
        summary = status.get("summary", {})
        total = summary.get("total", 0)
        done = summary.get("done", 0)
        running = summary.get("running", 0)

        # ===== 检查三路工具完成情况 =====
        for t in targets_arr:
            url = t.get("target", "")
            tools = t.get("tools", {})
            for tool_name, tool_status in tools.items():
                if tool_status not in ("DONE", "DONE-NOOP"):
                    continue
                safe_flat = get_safe_name_from_url(url).replace('.', '_')
                tid = f"{safe_flat}_{tool_name}"
                if tid in state.get("processed_tools", []):
                    continue

                log(f"DETECTED: {tool_name} done for {url}")

                new_items = [f"{url}/{tool_name}"]
                details = ""

                if tool_name == "fetch-js":
                    details = auto_uri_extract(safe_flat, url)

                state.setdefault("processed_tools", []).append(tid)
                for key in ["fetch_done_targets", "route_done_targets", "jjjjjjs_done_targets"]:
                    state.setdefault(key, [])
                if tool_name == "fetch-js":
                    state["fetch_done_targets"].append(safe_flat)
                elif tool_name == "route-scan":
                    state["route_done_targets"].append(safe_flat)
                elif tool_name == "jjjjjjs":
                    state["jjjjjjs_done_targets"].append(safe_flat)

                # 三路齐了?
                if (safe_flat in state["fetch_done_targets"] and
                    safe_flat in state["route_done_targets"] and
                    safe_flat in state["jjjjjjs_done_targets"]):
                    log(f"ALL DONE for {url}, merging...")
                    merge_result = auto_merge(safe_flat, url)
                    details += "\n" + merge_result
                    new_items.append(f"{url}/merged")

                write_finding(f"{url}/{tool_name}", new_items, details)

        # ===== DesJsFinder =====
        new_desjs = check_desjs(state)
        if new_desjs:
            log(f"DESJS: {len(new_desjs)} new hit files")
            files_list = [d["path"] for d in new_desjs]
            try:
                target_ip = None
                for d in new_desjs:
                    m = re.search(r'(\d+\.\d+\.\d+\.\d+)', d["file"])
                    if m:
                        target_ip = m.group(1)
                        break
                if target_ip:
                    subprocess.run([sys.executable, "read_desjs.py", "--target", target_ip],
                        capture_output=True, text=True, timeout=30, cwd=WORK_DIR)
            except: pass
            write_finding("desjs", files_list, f"{len(new_desjs)} new hit files")
            for d in new_desjs:
                state.setdefault("processed_desjs", []).append(d["file"])

        save_state(state)

        # ===== 全部完成? =====
        if running == 0 and total > 0 and done >= total and not keep:
            log("ALL TOOLS COMPLETE, running _attack_plan.py...")
            try:
                for t in targets_arr:
                    url = t.get("target", "")
                    if url:
                        subprocess.run([sys.executable, "_attack_plan.py", "--target", url],
                            capture_output=True, text=True, timeout=30, cwd=WORK_DIR)
            except: pass

            # 🆕 自动跑 feeder 生成全量结构化数据（给 AI 一次 harvest 读完）
            log("Auto-running _bline_feeder.py --all...")
            try:
                subprocess.run(
                    [sys.executable, "_bline_feeder.py", "--all"],
                    capture_output=True, text=True, timeout=120,
                    cwd=WORK_DIR,
                )
            except: pass

            # 桌面通知：Windows 闪一个最小化窗口；POSIX 仅打印
            title = "=== B线已全部完成 ==="
            if os.name == 'nt':
                os.system(f'start "{title}" /MIN cmd /c timeout /t 3 /nobreak >nul')
            else:
                try:
                    print(title, flush=True)
                except Exception:
                    pass

            state["all_done"] = True
            save_state(state)
            # 刷新轮询文件（修复：之前不刷导致 _bline_polling.txt 永远卡在初始状态）
            _poll_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_bline_poll.py")
            try:
                if os.name == 'nt':
                    os.system(f'start /B python "{_poll_py}"')
                else:
                    subprocess.Popen([sys.executable, _poll_py],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True)
            except Exception:
                pass
            write_finding("waiter/complete", ["_bline_feeder --all done"], "ALL DONE, _bline_feeds.json ready")
            log("WAITER COMPLETE, exiting")
            return

        if elapsed > MAX_WAIT and not keep:
            log(f"WAITER TIMEOUT ({MAX_WAIT}s), exiting")
            return

        time.sleep(POLL_INTERVAL)

if __name__ == '__main__':
    main()
