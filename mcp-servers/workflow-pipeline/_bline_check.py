#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
_bline_check.py - B线增量检查工具
AI在渗透间隙随时调，看B线后台有什么新发现。

用法:
  python _bline_check.py --new      查看增量（显示后自动删除）
  python _bline_check.py --status   查看waiter状态
  python _bline_check.py --watch    持续监控（5秒刷新）
  python _bline_check.py --clear    清空全部状态
"""
import os, sys, json, time
from datetime import datetime

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(WORK_DIR, "_waiter_state.json")
FINDING_FILE = os.path.join(WORK_DIR, "_new_finding.json")
STATUS_FILE = os.path.join(WORK_DIR, "_bline_status.json")

def p(msg):
    msg = msg.encode('ascii', errors='replace').decode('ascii')
    print(msg, flush=True)

def show_new():
    if not os.path.exists(FINDING_FILE):
        p("[check] no new findings")
        return
    try:
        with open(FINDING_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except:
        p("[check] read error")
        return
    ts = data.get("time", "?")
    triggered = data.get("triggered_by", "?")
    completions = data.get("new_completions", [])
    details = data.get("details", "")
    p("[check] NEW! (" + ts + ")")
    p("[check] trigger: " + triggered)
    if completions:
        p("[check] new completions:")
        for c in completions[:10]:
            p("  - " + c)
    if details:
        p("[check] details: " + details[:300])
    os.remove(FINDING_FILE)
    p("[check] consumed (deleted)")

def show_status():
    s = {}
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r', encoding='utf-8') as f:
                s = json.load(f)
        except: pass
    # 用实时检测状态，不是静态文件
    import subprocess as _sp
    total_count = 0
    done_count = 0
    try:
        r = _sp.run([sys.executable, '_bline_status.py', '--json'], capture_output=True, text=True, timeout=10, cwd=WORK_DIR)
        if r.returncode == 0 and r.stdout.strip():
            realtime = json.loads(r.stdout)
            summary = realtime.get('summary', {})
            total_count = summary.get('total', 0)
            done_count = summary.get('done', 0)
    except: pass
    p("[check] B-line status:")
    p("  tools: " + str(done_count) + "/" + str(total_count) + " done")
    processed = s.get("processed_tools", [])
    if processed:
        p("  processed: " + str(len(processed)) + " tools")
        for pp in processed[-5:]:
            p("    - " + pp)
    desjs = s.get("processed_desjs", [])
    if desjs:
        p("  DesJsFinder: " + str(len(desjs)) + " files processed")
    fetch = s.get("fetch_done_targets", [])
    route = s.get("route_done_targets", [])
    jj = s.get("jjjjjjs_done_targets", [])
    p("  fetch-js: " + str(len(fetch)) + " | route-scan: " + str(len(route)) + " | jjjjjjs: " + str(len(jj)))
    if s.get("all_done"):
        p("  [ALL DONE]")

def watch_loop():
    seen = set()
    if os.path.exists(FINDING_FILE):
        try:
            with open(FINDING_FILE) as f:
                d = json.load(f)
            seen.add(d.get("triggered_by", ""))
        except: pass
    p("[check] watching (5s, Ctrl+C to stop)...")
    try:
        while True:
            if os.path.exists(FINDING_FILE):
                try:
                    with open(FINDING_FILE) as f:
                        d = json.load(f)
                    t = d.get("triggered_by", "")
                    if t not in seen:
                        seen.add(t)
                        p("\n[" + datetime.now().strftime('%H:%M:%S') + "] NEW: " + t)
                        for c in d.get("new_completions", []):
                            p("  - " + c)
                        os.remove(FINDING_FILE)
                except: pass
            time.sleep(5)
    except KeyboardInterrupt:
        p("\n[check] stopped")

def clear_all():
    for f in [FINDING_FILE, STATE_FILE]:
        if os.path.exists(f):
            os.remove(f)
            p("[check] deleted: " + f)
    p("[check] cleared")

def main():
    if "--new" in sys.argv:
        show_new()
    elif "--status" in sys.argv:
        show_status()
    elif "--watch" in sys.argv:
        watch_loop()
    elif "--clear" in sys.argv:
        clear_all()
    else:
        if os.path.exists(FINDING_FILE):
            show_new()
        else:
            show_status()

if __name__ == '__main__':
    main()
