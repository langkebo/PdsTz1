#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
_bline_wrapper.py — B线工具完成包装器

每个 B 线工具退出后自动执行：
  1. 调 _bline_status.py --json 拿当前状态
  2. 有新的 DONE 就写 _new_finding.json
  3. AI 通过 ScheduleWakeup 读 _new_finding.json

用法（由 bline.py 自动调用）:
  python _bline_wrapper.py <safe_name> <tool_name>
"""

import os, sys, json, subprocess, time

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
NEW_FINDING_FILE = os.path.join(WORK_DIR, '_new_finding.json')
HISTORY_FILE = os.path.join(WORK_DIR, '_finding_history.json')


def get_status_json():
    """调用 _bline_status.py --json 获取状态"""
    try:
        r = subprocess.run(
            [sys.executable, '_bline_status.py', '--json'],
            capture_output=True, text=True, timeout=10,
            cwd=WORK_DIR
        )
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout)
    except Exception:
        pass
    return None


def load_history():
    try:
        with open(HISTORY_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {'last_done_count': 0, 'last_seen': []}


def save_history(data):
    with open(HISTORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2)


def main():
    safe_name = sys.argv[1] if len(sys.argv) > 1 else '?'
    tool_name = sys.argv[2] if len(sys.argv) > 2 else '?'

    status = get_status_json()
    if not status:
        return

    summary = status.get('summary', {})
    done_count = summary.get('done', 0)

    history = load_history()

    # 检查是否有新增完成
    new_done = done_count - history.get('last_done_count', 0)
    if new_done <= 0:
        # 没有新完成，不写文件
        return

    # 收集最近完成的工具列表
    new_completions = []
    for t in status.get('targets', []):
        for tool, s in t.get('tools', {}).items():
            if s == 'DONE':
                key = f"{t['target']}/{tool}"
                if key not in history.get('last_seen', []):
                    new_completions.append(key)

    # 写 _new_finding.json
    finding = {
        'ts': time.time(),
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'triggered_by': f'{safe_name}/{tool_name}',
        'done_count': done_count,
        'new_done': new_done,
        'new_completions': new_completions[:10],
        'status': summary,
    }
    with open(NEW_FINDING_FILE, 'w', encoding='utf-8') as f:
        json.dump(finding, f, indent=2)

    # 更新历史
    all_seen = set(history.get('last_seen', []))
    for t in status.get('targets', []):
        for tool, s in t.get('tools', {}).items():
            if s == 'DONE':
                all_seen.add(f"{t['target']}/{tool}")
    history['last_done_count'] = done_count
    history['last_seen'] = list(all_seen)
    save_history(history)

    print(f'[wrapper] {safe_name}/{tool_name} DONE → _new_finding.json ({new_done} new)')


if __name__ == '__main__':
    main()
