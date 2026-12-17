#!/usr/bin/env python3
"""
bline.py — B线 后台启动器

不弹窗口，每个工具写独立日志文件到 results/logs/。
运行 python _bline_status.py 或 --watch 看进度。

用法:
  python bline.py http://target1 http://target2 ...
  python bline.py                         从 bline_targets.txt 读取
  python _bline_status.py                 查看状态
  python _bline_status.py --watch         实时监控
"""

import os, sys, subprocess, json, time
from datetime import datetime
from urllib.parse import urlparse

WORK_DIR = os.path.dirname(os.path.abspath(__file__))

def launch(url):
    """启动三个工具，后台运行，输出到日志文件"""
    u = urlparse(url)
    safe = f"{u.hostname}_{u.port}" if u.port else u.hostname
    safe = safe.replace('.', '_')

    log_dir = os.path.join(WORK_DIR, 'results', 'logs')
    os.makedirs(log_dir, exist_ok=True)

    # 全量工具集: 传统站(旧两件套) + 新框架(新工具) 都覆盖, 轻量并行
    cmds = [
        # 传统站点工具 (Spring/PHP/ASP.NET 固定路径, CDP提取已退役由CDP提取替代)
        ('fetch-js', f'python fetch-js.py "{url}" --recurse 2 --crawl 1'),
        ('route-scan', f'python route-scan.py "{url}" --output results/{safe}_route.txt'),
        # CDP 内存全量 JS 提取 (0.7b: 浏览器已开页面时比 fetch-js 更全, 未开自动跳过)
        ('cdp-dump', f'python C:\\Users\\Administrator\\AppData\\Local\\hermes\\skills\\chrome-hack\\scripts\\cdp_dump_scripts.py {safe} results/js_dump_{safe}'),
        # 新框架工具 (openapi / 登录面 / desjs fuzz筛选) — AIENV toolkit 在本机 E: 盘存在, 路径有效
        ('api-docs', f'python E:\\BaiduNetdiskDownload\\Ai\\AIENV\\toolkit\\api_docs_probe.py --target "{url}"'),
        ('login-surface', f'python E:\\BaiduNetdiskDownload\\Ai\\AIENV\\toolkit\\login_surface.py --targets "{url}"'),
    ]

    # 每个工具退出后检查新产出，写 _new_finding.json 供 AI 轮询
    wrapper = f'python _bline_wrapper.py {safe}'
    cmds = [(n, f'{c} && {wrapper} {n}') for n, c in cmds]

    procs = []
    for name, cmd in cmds:
        log = os.path.join(log_dir, f'{safe}_{name}.log')
        with open(log, 'w') as lf:
            lf.write(f'[{datetime.now().strftime("%H:%M:%S")}] START {name} {url}\n')
            lf.flush()
            p = subprocess.Popen(
                cmd,
                shell=True,
                stdout=lf,
                stderr=subprocess.STDOUT,
                cwd=WORK_DIR
            )
        procs.append((name, p, log))
        print(f'  [{name}] {url} (pid:{p.pid}, log:{os.path.basename(log)})')

    return procs


def write_status(targets, tools_data):
    """写状态文件"""
    data = {
        'batch_id': datetime.now().strftime('%H%M%S'),
        'started_at': datetime.now().strftime('%m-%d %H:%M:%S'),
        'targets': targets,
        'tools': {}
    }
    for tid, info in tools_data.items():
        data['tools'][tid] = info
    with open(os.path.join(WORK_DIR, '_bline_status.json'), 'w') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def cleanup():
    """清理之前的临时文件"""
    for f in os.listdir(WORK_DIR):
        if f.startswith('_run_') and f.endswith('.bat'):
            try: os.remove(os.path.join(WORK_DIR, f))
            except: pass


def main():
    cleanup()

    # 读取目标
    if len(sys.argv) > 1:
        targets = [a for a in sys.argv[1:] if a.startswith('http')]
    else:
        txt = os.path.join(WORK_DIR, 'bline_targets.txt')
        if not os.path.exists(txt):
            print('[ERROR] 用法: python bline.py http://target1 http://target2 ...')
            print('   或写 bline_targets.txt 每行一个目标')
            sys.exit(1)
        with open(txt, 'r') as f:
            targets = [l.strip() for l in f if l.strip() and not l.startswith('#')]
        targets = [t if t.startswith('http') else 'http://' + t for t in targets]

    if not targets:
        print('[ERROR] 没有目标')
        sys.exit(1)

    print(f'B线 启动: {len(targets)} 个目标')
    print(f'  日志: results/logs/')
    print(f'  python _bline_status.py      查看进度')
    print(f'  python _bline_status.py --watch  实时监控')
    print(f'  type results\\logs\\*.log      查看详情')
    print('=' * 50)

    # 初始化状态
    tools_data = {}
    for url in targets:
        u = urlparse(url)
        safe = f"{u.hostname}_{u.port}" if u.port else u.hostname
        safe = safe.replace('.', '_')
        for name in ['fetch-js', 'route-scan', 'cdp-dump', 'api-docs', 'login-surface']:
            tid = f'{safe}_{name}'
            log = os.path.join(WORK_DIR, 'results', 'logs', f'{safe}_{name}.log')
            tools_data[tid] = {
                'target': url, 'name': name,
                'started_at': datetime.now().strftime('%H:%M:%S'),
                'completed': False, 'log': str(log)
            }
    write_status(targets, tools_data)

    # 启动
    all_procs = []
    for url in targets:
        print(f'\n[目标] {url}')
        procs = launch(url)
        all_procs.extend(procs)

    time.sleep(2)
    still_running = 0
    for name, p, log in all_procs:
        if p.poll() is None:
            still_running += 1

    print(f'\n全部启动: {len(all_procs)} 个任务, {still_running} 个运行中')
    print(f'查看进度: python _bline_status.py')


if __name__ == '__main__':
    main()
