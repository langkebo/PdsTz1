#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
merge_4channels.py — 4通道合并 (借鉴 desapi/chkapi process_single_url)
=======================================================================
把 CDP 已有产物合并成 chkapi 的 4 通道结构, 补上缺失的"一级路由×JS路径交叉拼接"

chkapi 4 通道 (process_single_url):
  1. loaded    页面自动加载的 URL (静态资源)      → CDP netnav jsonl
  2. original  从 JS 提取的 API (34前缀正则)      → desurl uris.txt
  3. browser   浏览器动态捕获的 API              → CDP netnav jsonl (过滤静态)
  4. spliced   一级路由 × JS路径 交叉拼接        → 本脚本新增

用法:
  python merge_4channels.py <netnav.jsonl> <desurl_uris.txt> [--out outdir]
  例:
    python merge_4channels.py sweep.jsonl <OUT>3/uris.txt

输出 outdir/:
  channel_loaded.txt    通道1: 页面加载的静态资源 URL
  channel_original.txt  通道2: JS 提取的 API 路径
  channel_browser.txt   通道3: 浏览器动态捕获的 API
  channel_spliced.txt   通道4: 一级路由 × JS路径 交叉拼接 (按风险分级)
  merged_api.txt        4通道合并去重 (供未授权探测/爆破)
"""
import os, sys, re, io, json, argparse
from collections import Counter
from urllib.parse import urlparse, urljoin

# 静态资源扩展名 (判断 loaded vs browser)
STATIC_EXTS = ('.js', '.css', '.png', '.jpg', '.jpeg', '.gif', '.svg', '.ico',
               '.woff', '.woff2', '.ttf', '.eot', '.map', '.json', '.webp')

# 静态目录 (loaded 通道黑名单, 借鉴 desapi BLACKLIST_DIRS)
STATIC_DIRS = [
    'css', 'images', 'js', 'lib', 'static', 'style', 'fonts', 'img', 'assets',
    'media', 'favicon.ico', 'icon', 'themes', 'jslib', 'vendor', 'logo', 'cdn',
    'dist', 'public', 'node_modules', 'source', 'resources', 'upload', 'uploads',
]

# 风险分级 (借鉴 desapi RISK_RULES)
RISK_RULES = [
    (['/login', '/register', '/auth', '/token', '/oauth', '/password', '/captcha'], 'CRITICAL'),
    (['/backup', '/download', '/export', '/db', '/config', '/env', '/git'], 'CRITICAL'),
    (['/upload', '/file/upload', '/avatar'], 'HIGH'),
    (['/admin', '/manage', '/console', '/system', '/menu', '/role', '/user'], 'HIGH'),
    (['/actuator', '/swagger', '/api-docs', '/druid', '/health'], 'HIGH'),
    (['/list', '/page', '/query', '/search', '/detail', '/info'], 'MEDIUM'),
]

def classify_risk(path):
    l = path.lower()
    for kws, risk in RISK_RULES:
        if any(k in l for k in kws):
            return risk
    return 'INFO'

def is_static(url):
    """判断是否静态资源"""
    p = urlparse(url)
    path = p.path.lower()
    if path.endswith(STATIC_EXTS):
        return True
    for d in STATIC_DIRS:
        if f'/{d}/' in f'{path}/':
            return True
    return False

def extract_first_level_path(url):
    """提取一级路由 /level1/"""
    if not url or url.strip() == '/' or url.startswith('data:') or url.startswith('about:'):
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

def is_valid_first_level_path(path):
    """一级路径有效性 (排除静态目录)"""
    if not path:
        return False
    clean = path.strip('/').lower()
    if clean in STATIC_DIRS:
        return False
    if '=' in clean or '?' in clean:
        return False
    if '.' in clean and clean.rsplit('.', 1)[1].isalnum():
        return False
    return True

def load_jsonl(path):
    """读 netnav jsonl → URL 列表"""
    urls = []
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line: continue
                try:
                    j = json.loads(line)
                    u = j.get('url', '')
                    if u: urls.append(u)
                except Exception: pass
    return urls

def load_uris(path):
    """读 desurl uris.txt → 路径列表 (去掉 [router] 标注)"""
    paths = []
    if os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line: continue
                # 去 desurl 标注: /api/x  [router] 或 /api/x  [url_obj]
                p = re.sub(r'\s+\[.*?\]\s*$', '', line).strip()
                if p and not p.startswith('#'):
                    paths.append(p)
    return paths

def main():
    ap = argparse.ArgumentParser(description='4通道合并: CDP jsonl + desurl uris')
    ap.add_argument('jsonl', help='CDP netnav/sweep jsonl')
    ap.add_argument('uris', help='desurl uris.txt')
    ap.add_argument('--base', default='', help='目标 base URL (拼接用, 可选)')
    ap.add_argument('--out', default='', help='输出目录')
    args = ap.parse_args()

    outdir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.jsonl)), '4channels')
    os.makedirs(outdir, exist_ok=True)

    # ========== 加载输入 ==========
    net_urls = load_jsonl(args.jsonl)
    js_paths = load_uris(args.uris)
    print(f'CDP jsonl: {len(net_urls)} URL')
    print(f'desurl uris: {len(js_paths)} 路径')

    # ========== 通道1: loaded (页面加载的静态资源) ==========
    loaded = [u for u in net_urls if is_static(u)]
    # ========== 通道3: browser (浏览器动态捕获的 API, 过滤静态) ==========
    browser = [u for u in net_urls if not is_static(u)]

    # ========== 通道2: original (JS 提取的 API) ==========
    original = js_paths

    # ========== 通道4: 一级路由提取 (仅输出清单, 不交叉fuzz) ==========
    # 从 browser + original 提取一级路由, 过滤前端路由/静态
    FRONT_ROUTES = {'/404/', '/test/', '/wel/', '/info/', '/live/', '/plugin/',
                    '/myiframe/', '/dict-horizontal/', '/dict-vertical/', '/ureport/'}
    all_api = set(browser)
    for p in original:
        if p.startswith('/'):
            all_api.add(p)
    base_routes = set()
    for u in all_api:
        fl = extract_first_level_path(u)
        if fl and is_valid_first_level_path(fl) and fl not in FRONT_ROUTES:
            clean = fl.strip('/').lower()
            if any(k in clean for k in ['api', 'auth', 'user', 'admin', 'system',
                                        'menu', 'role', 'blade', 'prod', 'v1', 'v2',
                                        'workflow', 'monitor', 'log', 'config', 'data']):
                base_routes.add(fl)
    print(f'一级路由(API过滤): {sorted(base_routes)}')

    # ========== 落库 3 通道 ==========
    def save(fn, items):
        fp = os.path.join(outdir, fn)
        with open(fp, 'w', encoding='utf-8') as fo:
            for it in sorted(items):
                fo.write(it + '\n')
        return fp

    f1 = save('channel_loaded.txt', loaded)
    f2 = save('channel_original.txt', original)
    f3 = save('channel_browser.txt', browser)
    # 一级路由清单 (喂 spray 字典)
    fr = save('base_routes.txt', base_routes)

    # ========== 合并 API (去重, 供探测/爆破) ==========
    merged = set(browser)
    for p in original:
        if p.startswith('/'):
            merged.add(p)
    fm = save('merged_api.txt', merged)

    print(f'\n=== 3通道合并完成 → {outdir} ===')
    print(f'  通道1 loaded:   {len(loaded)} 静态资源')
    print(f'  通道2 original: {len(original)} JS提取API')
    print(f'  通道3 browser:  {len(browser)} 动态API')
    print(f'  一级路由:       {len(base_routes)} 条 → base_routes.txt (可喂 spray)')
    print(f'  合并去重:       {len(merged)} 条 → merged_api.txt')

if __name__ == '__main__':
    main()
