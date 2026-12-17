#!/usr/bin/env python3
"""
run_jjjjjjs.py — jjjjjjjjjjjjjs nofuzz 模式封装器

功能:
  1. 子进程调用 jjjjjjs fuzz nofuzz（JS下载+API根检测+有效性验证）
  2. 读取 jsproject.json 提取 validApis + 全量 API 路径
  3. 输出统一格式到 results/{target}/_jjjjjs_apis.txt

用法:
  python run_jjjjjjs.py http://target:port

输出格式（_jjjjjs_apis.txt）:
  [VALID] /api                     # 验证为有效的 API 根
  [VALID] /webapi/v2               # 验证为有效的 API 根
  [PATH]  /api/user/list           # 发现的 API 路径
  [PATH]  /swagger.json
  来源: jjjjjjs | 时间戳
"""

import os, sys, json, subprocess, time
from urllib.parse import urlparse
from datetime import datetime

# jjjjjjs 路径 — 直接指向工作目录下的脚本
_JJJS_DIR = os.path.dirname(os.path.abspath(__file__))
JJJS_PATH = os.path.join(_JJJS_DIR, 'jjjjjjjjjjjjjs.py')

# jjjjjjs 输出目录
BASE_DIR = os.path.join(os.environ.get('LOCALAPPDATA', os.path.expanduser('~')), 'jjjjjjjjjjjjjs', 'output')

# 工作目录
WORK_DIR = os.path.dirname(os.path.abspath(__file__))


def get_project_dir(url):
    """复刻 jjjjjjs 的项目目录命名逻辑"""
    parsed = urlparse(url)
    parts = []
    if parsed.scheme: parts.append(parsed.scheme)
    if parsed.hostname: parts.append(parsed.hostname)
    if parsed.port: parts.append(str(parsed.port))
    if parsed.path: parts.append(parsed.path)
    import re
    name = "_".join(parts)
    name = re.sub(r'[<>:"/\\|?*]', '_', name)
    name = re.sub(r'_{2,}', '_', name).strip("_")
    return os.path.join(BASE_DIR, name)


def run_jjjjjjs(url, timeout=60, threads=20):
    """调用 jjjjjjs fuzz nofuzz 模式（限速版，默认20线程防WAF）"""
    print(f'[jjjjjjs] 目标: {url}')
    print(f'[jjjjjjs] 模式: fuzz nofuzz, threads={threads}')

    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'utf-8'
    cmd = [sys.executable, JJJS_PATH, url, 'fuzz', 'nofuzz', f'thread={threads}']
    print(f'[jjjjjjs] 执行: {" ".join(cmd)}')

    start = time.time()
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        encoding='utf-8',
        errors='replace',
    )
    elapsed = time.time() - start
    print(f'[jjjjjjs] 完成: {elapsed:.1f}s, 返回码: {proc.returncode}')

    # 输出日志（只显示最后20行，避免刷屏）
    lines = (proc.stdout or '').strip().split('\n')
    # 过滤非空/非进度条行
    useful = [l for l in lines if l.strip() and '%|' not in l and 'threads' not in l]
    for l in useful[-20:]:
        try:
            # 尝试解码 GBK (jjjjjjs 输出可能乱码)
            print(f'  [jjj] {l}')
        except:
            pass

    return proc.returncode == 0


def read_jjjjjjs_output(url):
    """读取 jjjjjjs 的 jsproject.json，提取 API 信息"""
    proj_dir = get_project_dir(url)
    json_path = os.path.join(proj_dir, 'jsproject.json')

    if not os.path.exists(json_path):
        print(f'[jjjjjjs] 未找到输出: {json_path}')
        return None

    with open(json_path, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # 提取全量 API 路径
    all_apis = data.get('api', [])

    # 从 fuzzApiResult 提取 validApis
    valid_apis = []
    fuzz_results = data.get('fuzzApiResult', [])
    for r in fuzz_results:
        info = r.get('info', {})
        api_fig = info.get('apiFigureout', {})
        valid_apis.extend(api_fig.get('validApis', []))

    return {
        'url': url,
        'all_apis': all_apis,
        'valid_apis': sorted(set(valid_apis)),
        'fingerprints': [],
    }


def write_output(data, results_dir=None):
    """写入统一格式的输出文件"""
    if results_dir is None:
        # 从 URL 提取目标名
        parsed = urlparse(data['url'])
        host = parsed.hostname or 'unknown'
        port = parsed.port or ''
        target_name = f"{host}_{port}" if port else host
        results_dir = os.path.join(WORK_DIR, 'results', target_name)

    os.makedirs(results_dir, exist_ok=True)
    out_path = os.path.join(results_dir, '_jjjjjs_apis.txt')

    lines = []
    lines.append(f'# jjjjjjs 输出 ({datetime.now().strftime("%Y-%m-%d %H:%M:%S")})')
    lines.append(f'# 来源: {data["url"]}')
    lines.append(f'# 全量API: {len(data["all_apis"])} 条 | 有效API根: {len(data["valid_apis"])} 条')
    lines.append('')

    # 先写有效 API 根
    if data['valid_apis']:
        lines.append('# === 有效 API 根 ===')
        for api in data['valid_apis']:
            lines.append(f'[VALID] {api}')
        lines.append('')

    # 写全量 API 路径（排除空的）
    if data['all_apis']:
        lines.append('# === 全量 API 路径 ===')
        for api in data['all_apis']:
            if api.strip():
                lines.append(f'[PATH] {api}')

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    print(f'[jjjjjjs] 输出: {out_path}')
    print(f'[jjjjjjs]   有效API根: {data["valid_apis"]}')
    print(f'[jjjjjjs]   全量API: {len(data["all_apis"])} 条')

    return out_path


def main():
    if len(sys.argv) < 2:
        print('用法: python run_jjjjjjs.py http://target:port [--threads N]')
        sys.exit(1)

    url = sys.argv[1]
    if not url.startswith('http'):
        url = 'http://' + url

    threads = 20
    if '--threads' in sys.argv:
        idx = sys.argv.index('--threads')
        if idx + 1 < len(sys.argv):
            threads = int(sys.argv[idx + 1])

    # 执行 jjjjjjs
    if not run_jjjjjjs(url, threads=threads):
        print('[jjjjjjs] 执行失败')
        sys.exit(1)

    # 读取输出
    data = read_jjjjjjs_output(url)
    if not data:
        print('[jjjjjjs] 读取输出失败')
        sys.exit(1)

    # 写入统一格式
    out_path = write_output(data)

    # 同样写入到工作目录的临时文件供 merge 使用
    merge_path = os.path.join(WORK_DIR, '_jjjjjs_valid_apis.txt')
    with open(merge_path, 'w', encoding='utf-8') as f:
        for api in data['valid_apis']:
            f.write(api + '\n')

    print(f'[jjjjjjs] 合并输入: {merge_path}')
    print(f'[jjjjjjs] 完成')

    # 标记状态完成
    try:
        import subprocess
        subprocess.run([sys.executable, os.path.join(WORK_DIR, '_bline_status.py'),
                       '--mark', url, 'jjjjjjs'], capture_output=True, timeout=5)
    except:
        pass


if __name__ == '__main__':
    main()
