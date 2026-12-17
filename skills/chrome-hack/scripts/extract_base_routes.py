#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
extract_base_routes.py — CDP netnav jsonl → 一级路由提取 (借鉴 desapi/chkapi)
================================================================================
需求(2026-08-03): 一级路由从哪里搞? → 从 CDP 运行时捕获的真实 URL 统计提取
借鉴 desapi 的 extract_first_level_path + is_valid_first_level_path + extract_valid_base_routes

用法:
  python extract_base_routes.py <netnav.jsonl> [--min-freq 1] [--out routes.txt]
  例:
    python extract_base_routes.py E:/tmp/sweep_http___<IP>_8886.jsonl

输入: cdppro netnav/sweep 落库的 jsonl (每行 {"url","method","status","body"})
输出: 一级路由清单 (每行 /api/blade-auth/), 追加到 spray 字典用
"""
import os, sys, re, io, json, argparse
from collections import Counter
from urllib.parse import urlparse

# 借鉴 desapi BLACKLIST_DIRS (静态资源目录)
BLACKLIST_DIRS = [
    '_css', '_js', '_visitcount',
    'css', 'images', 'js', 'lib',
    'static', 'style', 'Template',
    'fonts', 'img', 'assets', 'media',
    'favicon.ico', 'icon', 'themes',
    'fonts', 'jslib', 'vendor', 'logo',
    'cdn', 'upload', 'uploads', 'file', 'files',
    'static_resource', 'public', 'dist',
    'node_modules', 'source', 'resources',
]

# 借鉴 desapi api_patterns 常见一级前缀 (已知框架前缀, 用于命中判定)
KNOWN_API_PREFIXES = [
    '/api', '/prod-api', '/dev-api', '/admin-api', '/blade-', '/jeecg-boot',
    '/hb2', '/portal', '/webroot', '/arcgis', '/rest', '/service', '/v1',
    '/v2', '/v3', '/data', '/json', '/ajax', '/order', '/product', '/pay',
    '/message', '/query', '/action', '/rpc', '/graphql', '/webhook',
    '/callback', '/admin', '/app', '/sync', '/download', '/search',
    '/config', '/log', '/auth', '/notify', '/bp', '/base', '/risk',
    '/mh', '/wwyt', '/workflow', '/monitoring', '/alarm', '/common',
    '/association', '/system', '/user', '/menu', '/role', '/tenant',
]

def extract_first_level_path(url: str) -> str:
    """提取URL的一级路径, 返回 /level1/ 或 None (借鉴 desapi)"""
    if not url or url.strip() == '/':
        return None
    if '://' in url:
        path_part = url.split('://')[1].split('/', 1)[-1]
    else:
        path_part = url
    parts = path_part.split('/')
    for part in parts:
        if part:
            return f"/{part}/"
    return None

def is_valid_first_level_path(path: str) -> bool:
    """一级路径有效性: 非黑名单/非参数/非文件 (借鉴 desapi)"""
    if not path:
        return False
    clean = path.strip('/').lower()
    if clean in BLACKLIST_DIRS:
        return False
    if '=' in clean or '?' in clean:
        return False
    if '.' in clean and clean.rsplit('.', 1)[1].isalnum():
        # 排除 .js .png .css 等, 但保留带 . 的服务名? 保守排除
        return False
    return True

def is_api_like(path: str) -> bool:
    """是否像 API 一级路由 (含已知前缀或非纯资源名)"""
    clean = path.strip('/').lower()
    for pfx in KNOWN_API_PREFIXES:
        if clean.startswith(pfx.strip('/')):
            return True
    return False

def extract_from_urls(urls, min_freq=1, api_only=False, source='url'):
    """从 URL/路径列表提取一级路由"""
    path_counter = Counter()
    url_count = 0
    for u in urls:
        u = u.strip()
        if not u:
            continue
        # 兼容纯路径(/api/user)和完整URL
        if u.startswith('data:') or u.startswith('about:'):
            continue
        url_count += 1
        fl = extract_first_level_path(u)
        if fl and is_valid_first_level_path(fl):
            if api_only and not is_api_like(fl):
                continue
            path_counter[fl] += 1
    print(f'[{source}] 输入: {url_count} 条')
    print(f'[{source}] 提取一级路由: {len(path_counter)} 个候选')
    return [r for r, c in path_counter.items() if c >= min_freq]

def extract_base_routes_from_jsonl(jsonl_path, min_freq=1, api_only=False):
    """从 netnav jsonl 提取所有一级路由"""
    urls = []
    if not os.path.exists(jsonl_path):
        print(f'文件不存在: {jsonl_path}')
        return []
    with open(jsonl_path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                j = json.loads(line)
            except Exception:
                continue
            url = j.get('url', '')
            if url:
                urls.append(url)
    return extract_from_urls(urls, min_freq, api_only, source='jsonl')

def extract_from_uris_txt(txt_path, min_freq=1, api_only=False):
    """从 desurl uris.txt (JS静态提取的API路径) 提取一级路由"""
    if not os.path.exists(txt_path):
        print(f'文件不存在: {txt_path}')
        return []
    with open(txt_path, encoding='utf-8') as f:
        lines = f.readlines()
    return extract_from_urls(lines, min_freq, api_only, source='uris.txt')

def main():
    ap = argparse.ArgumentParser(description='CDP jsonl / desurl uris.txt → 一级路由')
    ap.add_argument('input', help='netnav jsonl 或 desurl uris.txt')
    ap.add_argument('--min-freq', type=int, default=1, help='最小频率 (默认1)')
    ap.add_argument('--api-only', action='store_true', help='只保留API-like前缀')
    ap.add_argument('--out', default='', help='输出文件 (默认 base_routes.txt)')
    args = ap.parse_args()

    # 自动判断类型: .jsonl 走 jsonl, 否则按文本行
    routes = []
    if args.input.endswith('.jsonl'):
        routes = extract_base_routes_from_jsonl(args.input, args.min_freq, args.api_only)
    else:
        routes = extract_from_uris_txt(args.input, args.min_freq, args.api_only)
    if not routes:
        print('无有效一级路由')
        return

    print(f'\n=== 一级路由 ({len(routes)}) ===')
    for r in routes:
        print(f'  {r}')

    out = args.out or os.path.join(os.path.dirname(os.path.abspath(args.input)), 'base_routes.txt')
    with open(out, 'w', encoding='utf-8') as fo:
        for r in routes:
            fo.write(r + '\n')
    print(f'\n已保存 → {out}')

if __name__ == '__main__':
    main()
