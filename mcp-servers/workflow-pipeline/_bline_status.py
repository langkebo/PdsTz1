#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
_bline_status.py — B线管线状态查看器 (v3 实战检查版)

用法:
  python _bline_status.py           显示当前状态（DONE/RUNNING）
  python _bline_status.py --check   ★ 关键命令：显示每个目标找到了什么
  python _bline_status.py --watch   每 5 秒刷新
  python _bline_status.py --clear   清空状态文件

--check 模式读实际产出文件内容，显示：
  ✓ jjjjjjs 发现了哪些 API 路径
  ✓ route-scan 发现了哪些敏感路径
  ✓ fetch-js 下载了多少 JS 文件
"""

import os, sys, json, time, glob, subprocess
from datetime import datetime
from collections import defaultdict
from urllib.parse import urlparse

STATUS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '_bline_status.json')
WORK_DIR = os.path.dirname(os.path.abspath(__file__))
TOOLS = ['fetch-js', 'route-scan', 'jjjjjjs']


def load():
    try:
        with open(STATUS_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except:
        return {'batch_id': '', 'started_at': '', 'targets': [], 'tools': {}}


def save(data):
    with open(STATUS_FILE, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def check_real_status(target_url, tool_name):
    """实时检测一个 (目标, 工具) 的真实状态。返回: DONE | DONE-NOOP | RUNNING | WAITING"""
    u = urlparse(target_url)
    safe_raw = f"{u.hostname}_{u.port}" if u.port else u.hostname
    safe = safe_raw.replace('.', '_')
    results_dir = os.path.join(WORK_DIR, 'results')
    log_path = os.path.join(results_dir, 'logs', f'{safe}_{tool_name}.log')

    # 1. 检查产出文件
    if tool_name == 'route-scan':
        p = os.path.join(results_dir, f'{safe}_route.txt')
        if os.path.exists(p) and os.path.getsize(p) > 0:
            return 'DONE'

    elif tool_name == 'jjjjjjs':
        for d in [safe, safe_raw]:
            p = os.path.join(results_dir, d, '_jjjjjs_apis.txt')
            if os.path.exists(p):
                return 'DONE'

    elif tool_name == 'fetch-js':
        js_dir = os.path.join(WORK_DIR, f'js_{safe}')
        if os.path.isdir(js_dir):
            html_files = [f for f in os.listdir(js_dir) if f.endswith('.html')]
            if html_files:
                return 'DONE'
        if os.path.exists(log_path):
            with open(log_path, 'r', encoding='utf-8', errors='replace') as f:
                c = f.read()
            if u'未发现任何 JS' in c or 'ERROR' in c:
                return 'DONE-NOOP'

    # 2. 检查日志末行
    if os.path.exists(log_path):
        try:
            with open(log_path, 'rb') as f:
                f.seek(-200, 2)
                tail = f.read().decode('utf-8', errors='replace')
            for kw in [u'完成', 'DONE', 'FINISH', u'退出', u'扫描完成']:
                if kw in tail:
                    return 'DONE'
        except:
            pass

    # 3. 有日志文件但无进程 = 已退出
    if os.path.exists(log_path):
        return 'DONE-NOOP'

    return 'WAITING'


def show_json():
    """输出 JSON 格式状态到 stdout，供程序消费"""
    data = load()
    result = {
        'batch_id': data.get('batch_id', ''),
        'started_at': data.get('started_at', ''),
        'targets': [],
        'summary': {'total': 0, 'done': 0, 'running': 0, 'waiting': 0}
    }
    if not data.get('targets'):
        print(json.dumps(result))
        return

    total = len(data['targets']) * 3
    done = running = waiting = 0

    by_target = defaultdict(dict)
    for tool_id, info in data.get('tools', {}).items():
        by_target[info.get('target', '?')][tool_id] = info

    for target in data['targets']:
        tools = by_target.get(target, {})
        target_status = {'target': target, 'tools': {}}
        for name in TOOLS:
            s = check_real_status(target, name)
            target_status['tools'][name] = s
            if s == 'DONE' or s == 'DONE-NOOP':
                done += 1
            elif s == 'RUNNING':
                running += 1
            else:
                waiting += 1
        result['targets'].append(target_status)

    result['summary'] = {'total': total, 'done': done, 'running': running, 'waiting': waiting}
    print(json.dumps(result))


def show():
    data = load()

    if not data.get('targets'):
        print('B线 状态: 无活动管线')
        print('用法: python bline.py <url1> <url2> ...')
        return

    print('B线 管线状态 (实时检测)')
    print('批次: %s' % data.get('batch_id', '?'))
    print('启动: %s' % data.get('started_at', '?'))
    print('目标: %d 个' % len(data['targets']))
    print()

    by_target = defaultdict(dict)
    for tool_id, info in data.get('tools', {}).items():
        by_target[info.get('target', '?')][tool_id] = info

    total = len(data['targets']) * 3
    done = 0
    running = 0
    waiting = 0

    for target in data['targets']:
        print('  [%s]' % target)
        for name in TOOLS:
            status = check_real_status(target, name)
            if status == 'DONE':
                done += 1
                print('    %-12s [OK] DONE' % name)
            elif status == 'DONE-NOOP':
                done += 1
                print('    %-12s [OK] DONE(无产出)' % name)
            elif status == 'RUNNING':
                running += 1
                print('    %-12s [..] RUNNING' % name)
            else:
                waiting += 1
                print('    %-12s [--] WAITING' % name)

    pct = int(done / total * 100) if total else 0
    print()
    print('总计: %d/%d 完成 (%d%%) | 运行中: %d | 等待: %d' % (done, total, pct, running, waiting))


# ===== --check 模式：读实际产出内容 =====

def check():
    """
    --check 模式：读实际产出文件，展示每个目标发现了什么。
    不只是 DONE/RUNNING，而是具体路径和数量。
    """
    data = load()
    if not data.get('targets'):
        print('B线 状态: 无活动管线')
        return

    print('=' * 60)
    print('  B线 产出检查 %s' % datetime.now().strftime('%H:%M:%S'))
    print('  批次: %s | 启动: %s | %d 个目标' % (data.get('batch_id','?'), data.get('started_at','?'), len(data['targets'])))
    print('=' * 60)

    has_any_output = False
    for target in data['targets']:
        u = urlparse(target)
        safe_raw = f"{u.hostname}_{u.port}" if u.port else u.hostname
        safe = safe_raw.replace('.', '_')
        results_dir = os.path.join(WORK_DIR, 'results')

        print('\n  [%s]' % target)

        # jjjjjjs 产出
        jjjjjs_path = None
        for d in [safe, safe_raw]:
            p = os.path.join(results_dir, d, '_jjjjjs_apis.txt')
            if os.path.exists(p):
                jjjjjs_path = p
                break
        if jjjjjs_path and os.path.getsize(jjjjjs_path) > 50:
            has_any_output = True
            with open(jjjjjs_path, 'r', encoding='utf-8') as f:
                lines = f.readlines()
            valids = [l.strip() for l in lines if l.startswith('[VALID]')]
            paths = [l.strip() for l in lines if l.startswith('[PATH]')]
            print('    ── jjjjjjs API检测 ──')
            if valids:
                for v in valids:
                    print('      ★ %s' % v.replace('[VALID] ', ''))
            if paths:
                for p in paths[:15]:  # 最多显示15条
                    print('      · %s' % p.replace('[PATH] ', ''))
                if len(paths) > 15:
                    print('      ... 还有 %d 条 (看文件 %s)' % (len(paths)-15, jjjjjs_path))
        elif jjjjjs_path:
            print('    ── jjjjjjs: 无API发现')

        # route-scan 产出
        route_path = os.path.join(results_dir, '%s_route.txt' % safe)
        if os.path.exists(route_path) and os.path.getsize(route_path) > 30:
            has_any_output = True
            with open(route_path, 'r', encoding='utf-8') as f:
                routes = [l.strip() for l in f.readlines() if l.strip() and not l.startswith('Route Scan') and not l.startswith('Framework') and not l.startswith('Found')]
            n_routes = len(routes) - 1 if routes and 'Found' in routes[0] else len(routes)  # rough count

            # 提取高价值路径
            high_sigs = ['backup', 'config', '.env', 'sql', 'dump', 'admin', 'phpinfo', 'swagger', 'dashboard', 'api.js', 'app.js', 'main.js', '.git', 'WEB-INF', '.ht']
            high_value = [r for r in routes if any(s in r.lower() for s in high_sigs)]

            print('    ── route-scan 路径扫描 (%d 条) ──' % len(routes))
            if high_value:
                for r in high_value[:8]:
                    print('      ★ %s' % r)
                if len(high_value) > 8:
                    print('      ... 还有 %d 条高价值路径' % (len(high_value)-8))
            print('      (共 %d 条路径, 看 %s)' % (len(routes), route_path))
        else:
            print('    ── route-scan: 无产出')

        # fetch-js 产出
        js_dir = os.path.join(WORK_DIR, 'js_%s' % safe)
        if os.path.isdir(js_dir):
            files = [f for f in os.listdir(js_dir) if os.path.isfile(os.path.join(js_dir, f))]
            html_files = [f for f in files if f.endswith('.html')]
            js_files = [f for f in files if f.endswith('.js')]
            if files:
                has_any_output = True
                print('    ── fetch-js JS下载 (%d 文件) ──' % len(files))
                print('      HTML: %d  JS: %d  其他: %d' % (len(html_files), len(js_files), len(files)-len(html_files)-len(js_files)))
                # 提取JS中的API路径
                api_params_found = []
                for jf in js_files[:3]:  # 只看前3个JS
                    jp = os.path.join(js_dir, jf)
                    try:
                        with open(jp, 'r', encoding='utf-8', errors='replace') as fh:
                            content = fh.read(50000)  # 前50KB
                        import re
                        apis = re.findall(r'["\'](/api/[^"\'\s]+)["\']', content)
                        if apis:
                            api_params_found.extend(apis[:10])
                    except:
                        pass
                if api_params_found:
                    print('      JS中发现API: %s' % ', '.join(sorted(set(api_params_found))[:8]))
                print('      (目录: %s)' % js_dir)
        else:
            print('    ── fetch-js: 无产出')

        # 建议
        print('    >> 建议: 用curl验证以上API')
        print()

    if not has_any_output:
        print('  (尚无任何B线产出)')


# ===== Entry =====

def mark_launched(target, tool_name, pid=None):
    data = load()
    tool_id = '%s_%s' % (target, tool_name)
    data['tools'][tool_id] = {
        'target': target, 'name': tool_name,
        'pid': pid or os.getpid(),
        'started_at': datetime.now().strftime('%H:%M:%S'),
        'completed': False
    }
    save(data)


def mark_completed(target, tool_name, elapsed=None):
    data = load()
    tool_id = '%s_%s' % (target, tool_name)
    if tool_id in data['tools']:
        data['tools'][tool_id]['completed'] = True
        data['tools'][tool_id]['elapsed'] = elapsed or 0
        data['tools'][tool_id]['finished_at'] = datetime.now().strftime('%H:%M:%S')
    save(data)


def init_batch(targets, batch_id=None):
    data = {
        'batch_id': batch_id or datetime.now().strftime('%H%M%S'),
        'started_at': datetime.now().strftime('%m-%d %H:%M:%S'),
        'targets': targets,
        'tools': {}
    }
    save(data)


if __name__ == '__main__':
    if '--init' in sys.argv:
        idx = sys.argv.index('--init') + 1
        init_batch(sys.argv[idx:])
        print('状态已初始化: %d 个目标' % (len(sys.argv) - idx))
    elif '--mark' in sys.argv:
        idx = sys.argv.index('--mark') + 1
        if len(sys.argv) > idx + 1:
            mark_completed(sys.argv[idx], sys.argv[idx+1])
    elif '--clear' in sys.argv:
        save({'batch_id': '', 'started_at': '', 'targets': [], 'tools': {}})
        print('状态已清空')
    elif '--check' in sys.argv:
        check()
    elif '--json' in sys.argv:
        show_json()
    elif '--watch' in sys.argv:
        try:
            while True:
                os.system('cls' if os.name == 'nt' else 'clear')
                show()
                time.sleep(5)
        except KeyboardInterrupt:
            print()
    else:
        show()
