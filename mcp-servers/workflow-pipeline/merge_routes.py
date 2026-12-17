#!/usr/bin/env python3
"""
merge_routes.py — 多来源 API 路由合并去重

合并来源:
  1. route-scan 输出 (xxx_route.txt) — 框架路径/actuator/swagger/管理路径
  2. jjjjjjs 输出 (_jjjjjs_apis.txt) — JS 提取路径 + API 根检测
  3. mcp_collector 输出 (.mcp_collector.json 可选) — Vue Router + Performance API

输出:
  results/{target}/_merged_apis.txt — 去重后的统一 API 列表
  results/{target}/_api_roots.txt — 检测到的 API 根

用法:
  python merge_routes.py http://target:port [--route-file route.txt] [--jjjjjs-file apis.txt]
"""

import os, sys, json, re
from urllib.parse import urlparse
from datetime import datetime

WORK_DIR = os.path.dirname(os.path.abspath(__file__))


def parse_route_scan(path):
    """解析 route-scan 输出"""
    apis = set()
    if not path or not os.path.exists(path):
        return apis

    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            # 提取 URL 路径
            # route-scan 格式: [200] http://host/path (size) FW:xxx desc
            m = re.match(r'\[\d+\]\s+(https?://[^\s(]+)', line)
            if m:
                try:
                    path_only = urlparse(m.group(1)).path
                    if path_only and path_only != '/':
                        apis.add(path_only)
                except:
                    pass
            # 也支持纯路径格式
            elif line.startswith('/') and ' ' not in line:
                apis.add(line)

    print(f'  [merge] route-scan: {len(apis)} 条')
    return apis


def parse_jjjjjjs(path):
    """解析 jjjjjjs 输出"""
    roots = set()
    paths = set()
    if not path or not os.path.exists(path):
        return roots, paths

    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            if line.startswith('[VALID]'):
                api = line.replace('[VALID]', '').strip()
                if api: roots.add(api)
            elif line.startswith('[PATH]'):
                api = line.replace('[PATH]', '').strip()
                if api: paths.add(api)

    print(f'  [merge] jjjjjjs: {len(roots)} 个根, {len(paths)} 条路径')
    return roots, paths


def parse_mcp_collector(path):
    """解析 mcp_collector JSON 输出（可选）"""
    apis = set()
    roots = set()
    if not path or not os.path.exists(path):
        return roots, apis

    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # Vue Router 路由
        for route in data.get('routes', []):
            p = route.get('path', '')
            if p and p != '/' and '*' not in p:
                apis.add(p)
            for child in route.get('children', []):
                cp = child.get('path', '')
                if cp and cp != '/' and '*' not in cp:
                    apis.add(p.rstrip('/') + '/' + cp.lstrip('/'))

        # axios baseURL
        axios = data.get('axios')
        if axios and axios.get('baseURL'):
            roots.add(axios['baseURL'])

        # API calls from performance API
        for call in data.get('apiCalls', []):
            try:
                path_only = urlparse(call.get('url', '')).path
                if path_only:
                    apis.add(path_only)
            except:
                pass

        print(f'  [merge] mcp_collector: {len(roots)} 个根, {len(apis)} 条路由/api')
    except Exception as e:
        print(f'  [merge] mcp_collector 解析失败: {e}')

    return roots, apis


def get_target_name(url):
    parsed = urlparse(url)
    host = parsed.hostname or 'unknown'
    port = parsed.port or ''
    return f"{host}_{port}" if port else host


def group_by_root(paths, roots):
    """按 API 根对路径分组"""
    # 先排序：长的根优先匹配
    sorted_roots = sorted(roots, key=len, reverse=True)

    grouped = {}
    orphan = []  # 未能归入任何根的路径

    for p in paths:
        matched = False
        for root in sorted_roots:
            if p.startswith(root):
                if root not in grouped:
                    grouped[root] = []
                grouped[root].append(p)
                matched = True
                break
        if not matched:
            orphan.append(p)

    return grouped, orphan


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    url = sys.argv[1]
    target_name = get_target_name(url)
    results_dir = os.path.join(WORK_DIR, 'results', target_name)
    os.makedirs(results_dir, exist_ok=True)

    # ===== 自动发现各来源文件 =====
    route_file = None
    jjjjjs_file = None
    mcp_file = None

    # 从参数指定
    for i, arg in enumerate(sys.argv):
        if arg == '--route-file' and i+1 < len(sys.argv):
            route_file = sys.argv[i+1]
        elif arg == '--jjjjjs-file' and i+1 < len(sys.argv):
            jjjjjs_file = sys.argv[i+1]

    # 自动查找
    if not route_file:
        candidates = [
            os.path.join(results_dir, f'{target_name}_route.txt'),
            os.path.join(results_dir, f'{urlparse(url).hostname}_route.txt'),
        ]
        for c in candidates:
            if os.path.exists(c):
                route_file = c
                break

    if not jjjjjs_file:
        jjjjjs_file = os.path.join(results_dir, '_jjjjjs_apis.txt')
        if not os.path.exists(jjjjjs_file):
            jjjjjs_file = os.path.join(WORK_DIR, '_jjjjjs_valid_apis.txt')

    mcp_file = os.path.join(results_dir, '.mcp_collector.json')

    print(f'[merge] 目标: {url}')
    print(f'[merge] 来源: route-scan={route_file and os.path.exists(route_file)}, '
          f'jjjjjjs={jjjjjs_file and os.path.exists(jjjjjs_file)}, '
          f'mcp={os.path.exists(mcp_file)}')

    # ===== 解析各来源 =====
    route_apis = parse_route_scan(route_file)
    jj_roots, jj_paths = parse_jjjjjjs(jjjjjs_file)
    mcp_roots, mcp_apis = parse_mcp_collector(mcp_file)

    # ===== 合并 =====
    all_roots = set()
    all_roots.update(jj_roots)
    all_roots.update(mcp_roots)

    all_paths = set()
    all_paths.update(route_apis)
    all_paths.update(jj_paths)
    all_paths.update(mcp_apis)

    # 过滤空/无关路径
    skip_patterns = [
        r'^/$', r'^\s*$',
        r'\.(png|jpg|jpeg|gif|svg|ico|css|woff2?|ttf|eot|map)$',
    ]
    skip_re = re.compile('|'.join(skip_patterns), re.I)
    all_paths = {p for p in all_paths if not skip_re.match(p)}

    # 按根分组
    grouped, orphan = group_by_root(all_paths, all_roots)

    # ===== 写入合并输出 =====
    out_path = os.path.join(results_dir, '_merged_apis.txt')
    roots_path = os.path.join(results_dir, '_api_roots.txt')

    lines = []
    lines.append(f'# 合并路由 ({datetime.now().strftime("%Y-%m-%d %H:%M:%S")})')
    lines.append(f'# 来源: route-scan({len(route_apis)}) + jjjjjjs({len(jj_roots)}根/{len(jj_paths)}路径) + mcp({len(mcp_roots)}根/{len(mcp_apis)}路径)')
    lines.append(f'# 去重后: {len(all_roots)}个根 + {len(all_paths)}条路径')
    lines.append('')

    # API 根（最重要）
    if all_roots:
        lines.append('# === API 根 ===')
        for root in sorted(all_roots, key=len):
            lines.append(f'[ROOT] {root}')
        lines.append('')

    # 按根分组的路径
    for root in sorted(grouped.keys(), key=len):
        paths = sorted(grouped[root])
        lines.append(f'# === 根: {root} ({len(paths)}条) ===')
        for p in paths:
            lines.append(f'[API] {root.rstrip("/")}/{p.lstrip("/").lstrip(root.strip("/"))}')

    # 孤儿路径
    if orphan:
        lines.append(f'')
        lines.append(f'# === 未归入根的路径 ({len(orphan)}条) ===')
        for p in sorted(orphan):
            lines.append(f'[API] {p}')

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    # 单独写 API 根
    with open(roots_path, 'w', encoding='utf-8') as f:
        for root in sorted(all_roots, key=len):
            f.write(root + '\n')

    print(f'[merge] 输出: {out_path}')
    print(f'[merge] 根: {roots_path}')
    print(f'[merge] 汇总: {len(all_roots)} 个根, {len(all_paths)} 条路径')
    print(f'[merge] 完成')


if __name__ == '__main__':
    main()
