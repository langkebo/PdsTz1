#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cdp_js_extract.py — CDP 下载 JS → B线工具批量提取 (梭哈管线)
==========================================================
把 CDP/netnav/sweep 落库下载的 JS, 自动喂给 B线现成工具:
  1. desurl_extract.py   10策略: uris/params/domains/ips/baseurl
  2. vue_route_extract.py  Vue Router 路由提取
  3. 附加: 敏感信息扫描 (key/secret/token/password 硬编码)

用法:
  python cdp_js_extract.py <js目录> [--base http://target] [--out outdir]
  例:
    python cdp_js_extract.py D:/tmp/js_<IP>_8886 --base http://<IP>:8886
    python cdp_js_extract.py <APP>.js

输出: outdir/ 下
  baseurl.txt      baseURL/域名
  uris.txt         10策略提取的URI
  params.txt       路由+参数
  routes.txt       Vue Router 完整路由(含子路由拼接)
  sensitive.txt    敏感信息硬编码
"""
import os, sys, re, io, subprocess, json, glob
from urllib.parse import urljoin, urlparse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

TOOLKIT = r'E:\BaiduNetdiskDownload\Ai\AIENV\toolkit'

# ============ 敏感信息扫描 ============
SENSITIVE_PATTERNS = [
    (r'AKIA[0-9A-Z]{16}', 'AWS AccessKey'),
    (r"['\"](sk-[a-zA-Z0-9]{32,})['\"]", 'OpenAI Key'),
    (r"['\"](eyJ[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-]+\.[a-zA-Z0-9_\-]+)['\"]", 'JWT Token'),
    (r"(password|passwd|pwd)\s*[:=]\s*['\"]([^'\"]+)['\"]", '密码硬编码'),
    (r"(secret|token|api[_-]?key|apikey)\s*[:=]\s*['\"]([^'\"]{8,})['\"]", '密钥硬编码'),
    (r"(access[_-]?key|accessKey)\s*[:=]\s*['\"]([^'\"]{8,})['\"]", 'AccessKey'),
    (r'https?://[^\s"\'<]+obs\.[^\s"\'<]+', 'OBS桶地址'),
    (r'jdbc:mysql://[^\s"\'<]+', 'MySQL连接串'),
    (r'mongodb://[^\s"\'<]+', 'MongoDB连接串'),
    (r'redis://[^\s"\'<]+', 'Redis连接串'),
    (r'sk-[A-Za-z0-9]{20,}', 'API Key(sk-)'),
]

def scan_sensitive(js_files, out):
    print('=== 敏感信息扫描 ===')
    seen = set()
    for f in js_files:
        try:
            t = open(f, encoding='utf-8', errors='replace').read()
        except Exception:
            continue
        for pat, name in SENSITIVE_PATTERNS:
            for m in re.finditer(pat, t):
                val = m.group(0)[:100]
                if val in seen: continue
                seen.add(val)
                print(f'  [{name}] {os.path.basename(f)}: {val}')
                with open(out, 'a', encoding='utf-8') as fo:
                    fo.write(f'[{name}] {os.path.basename(f)}: {val}\n')

def main():
    if len(sys.argv) < 2:
        print(__doc__); return
    target = sys.argv[1]
    base = None
    outdir = None
    if '--base' in sys.argv:
        base = sys.argv[sys.argv.index('--base') + 1]
    if '--out' in sys.argv:
        outdir = sys.argv[sys.argv.index('--out') + 1]
    if not outdir:
        name = os.path.basename(target).replace('.js', '')
        outdir = os.path.join(os.path.dirname(os.path.abspath(target)), f'ext_{name}')
    os.makedirs(outdir, exist_ok=True)

    # 收集 JS 文件
    js_files = []
    if os.path.isfile(target):
        js_files = [target] if target.endswith('.js') else []
    else:
        for root, _, fns in os.walk(target):
            for fn in fns:
                if fn.endswith('.js') or fn.endswith('.mjs'):
                    js_files.append(os.path.join(root, fn))
    print(f'JS 文件: {len(js_files)}')

    # 1. desurl 10策略 (用 skill 铁律的 CLI 用法, 禁止手写正则)
    #    python desurl_extract.py uris|params|domains|ips|baseurl <js目录>
    uris_out = os.path.join(outdir, 'uris.txt')
    params_out = os.path.join(outdir, 'params.txt')
    baseurl_out = os.path.join(outdir, 'baseurl.txt')
    domains_out = os.path.join(outdir, 'domains.txt')
    desurl = os.path.join(TOOLKIT, 'desurl_extract.py')

    def run_desurl(subcmd, outfile):
        """调 desurl CLI, 输出重定向写文件"""
        try:
            with open(outfile, 'w', encoding='utf-8') as fo:
                # stdout 重定向到文件, stderr 单独管道 (避免 GBK 解码)
                r = subprocess.run(
                    [sys.executable, desurl, subcmd, target],
                    stdout=fo, stderr=subprocess.PIPE,
                    timeout=120)
                if r.returncode != 0:
                    err = r.stderr.decode('utf-8', errors='replace')[:200] if r.stderr else ''
                    print(f'  desurl {subcmd} rc={r.returncode} {err}')
            n = sum(1 for _ in open(outfile, encoding='utf-8'))
            return n
        except Exception as e:
            print(f'  desurl {subcmd} err: {str(e)[:60]}')
            return 0

    n_uri = run_desurl('uris', uris_out)
    n_param = run_desurl('params', params_out)
    n_base = run_desurl('baseurl', baseurl_out)
    n_dom = run_desurl('domains', domains_out)
    print(f'desurl: {n_uri} URI / {n_param} 参数 / {n_base} baseURL / {n_dom} 域名')

    # 2. vue_route_extract
    routes_out = os.path.join(outdir, 'routes.txt')
    try:
        r = subprocess.run([sys.executable, os.path.join(TOOLKIT, 'vue_route_extract.py'), target, '--out', routes_out],
                           capture_output=True, text=True, timeout=60)
        if os.path.exists(routes_out):
            n = len(open(routes_out, encoding='utf-8').readlines())
            print(f'vue_route 路由: {n} 条 → {routes_out}')
            if base:
                # 拼完整URL
                full = os.path.join(outdir, 'routes_full.txt')
                with open(routes_out, encoding='utf-8') as fi, open(full, 'w', encoding='utf-8') as fo:
                    for line in fi:
                        line = line.strip()
                        if line:
                            fo.write(urljoin(base, line) + '\n')
                print(f'  完整URL: {full}')
        else:
            print('vue_route 无输出(可能非Vue或已提取)')
            print('   stderr:', r.stderr[:200] if r.stderr else '')
    except Exception as e:
        print(f'vue_route err: {str(e)[:100]}')

    # 3. 敏感信息
    sens_out = os.path.join(outdir, 'sensitive.txt')
    scan_sensitive(js_files, sens_out)

    print(f'\n=== 完成 → {outdir} ===')
    for f in sorted(os.listdir(outdir)):
        print(f'  {f}')

if __name__ == '__main__':
    main()
