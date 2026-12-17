#!/usr/bin/env python3
"""
desjs_analyze.py — DesJsFinder + B线 综合分析引擎

用法:
  python desjs_analyze.py           分析最新产出（分类+摘要）
  python desjs_analyze.py --deep    深度分析（读下载的响应体）
  python desjs_analyze.py --all     全量历史按目标汇总
  python desjs_analyze.py --target x 按目标过滤
"""

import os, sys, re, json, glob
from datetime import datetime
from collections import Counter, defaultdict
from urllib.parse import urlparse

DESJS_DIR = os.environ.get("DESJS_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "desjs_auto")
WORK_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(WORK_DIR, 'results')


def load_latest_hits():
    hits_files = sorted(glob.glob(os.path.join(DESJS_DIR, '*_hits.txt')), key=os.path.getmtime, reverse=True)
    if not hits_files:
        return None, []
    latest = hits_files[0]
    hits = []
    with open(latest, encoding='utf-8', errors='ignore') as f:
        for line in f:
            parts = line.strip().split('\t')
            if len(parts) >= 3:
                hits.append({'code': parts[0], 'method': parts[1], 'url': parts[2]})
    return latest, hits


def classify_url(url):
    path = urlparse(url).path.lower()
    if 'captcha' in path or 'code' in path: return 'CAPTCHA'
    if path.endswith(('.env', '.git', '.svn')) or '.git/' in path: return 'SENSITIVE_FILE'
    if '/api/' in path or path.startswith('/api') or path.startswith('/swagger') or \
       path.startswith('/actuator') or path.startswith('/auth/'): return 'API'
    return 'OTHER'


def cross_bline(target_host):
    findings = {}
    for d in os.listdir(RESULTS_DIR):
        key = target_host.replace(':', '_').replace('.', '_')
        if key in d:
            jj = os.path.join(RESULTS_DIR, d, '_jjjjjs_apis.txt')
            if os.path.exists(jj):
                with open(jj, encoding='utf-8', errors='ignore') as f:
                    paths = [l.strip() for l in f if l.startswith('[PATH]') or l.startswith('[VALID]')]
                findings['jjjjjjs'] = paths
    return findings


def find_resp_dir(latest_path):
    base = latest_path.replace('_hits.txt', '')
    for suffix in ['', '_r1']:
        d = base + suffix
        if os.path.isdir(d): return d
    return None


def parse_resp_file(path):
    """解析一个 DesJsFinder 下载的响应体，返回关键信息"""
    with open(path, 'rb') as fh:
        raw = fh.read()
    text = raw.decode('utf-8', errors='replace')
    lines = text.split('\n')

    meta = {'status': '?', 'ctype': '?', 'url': ''}
    for line in lines[:6]:
        if ':' in line:
            k, v = line.split(':', 1)
            k = k.lstrip('# ').strip()
            v = v.strip()
            if k == 'Status': meta['status'] = v
            elif k == 'Content-Type': meta['type'] = v

    # URL：找包含 http 的行
    for line in lines[:6]:
        if 'http://' in line or 'https://' in line:
            meta['url'] = line.lstrip('#').strip()
            break

    # body（去掉 # 开头的行）
    body_lines = [l for l in lines if not l.startswith('#')]
    body = '\n'.join(body_lines).strip()

    info = []

    # JSON 解析
    if body.startswith('{'):
        try:
            data = json.loads(body[:body.rfind('}')+1] if '}' in body else body)
            meta['ctype'] = 'JSON'
            if 'version' in data and data['version']:
                info.append('v' + data['version'])
            if 'code' in data:
                info.append('code=' + str(data['code']))
            msg = data.get('msg', data.get('message', data.get('error', '')))
            if msg:
                info.append('msg=' + msg[:40])
            hint = data.get('hint', '')
            if hint: info.append('hint=' + hint[:40])
            note = data.get('note', '')
            if note: info.append('note=' + note[:40])
        except:
            meta['ctype'] = 'JSON?'
    elif '<!DOCTYPE' in body or '<html' in body.lower()[:100]:
        nv = re.search(r'nginx/([\d.]+)', body)
        if nv: info.append('nginx/' + nv.group(1))
        meta['ctype'] = 'SPA' if ('app.' in body[:1000] or 'vue' in body[:1000].lower()) else 'HTML'
    elif body.startswith('[') or body.startswith('{'):
        meta['ctype'] = 'JSON?'
    else:
        meta['ctype'] = 'TEXT'
        if body:
            info.append('body=' + body[:60].replace('\n', ' '))

    return meta, info


def report():
    print('=' * 70)
    print('  DesJsFinder + B线 综合分析')
    print('=' * 70)

    latest_path, hits = load_latest_hits()
    if not hits:
        print('\n[!] 无 DesJsFinder 产出')
        return

    print(f'\n[1] 报告: {os.path.basename(latest_path) if latest_path else "N/A"}')
    print(f'    总命中: {len(hits)} 条')

    groups = defaultdict(list)
    for h in hits:
        groups[int(h['code'])].append(h)

    # 200 分类
    if 200 in groups:
        print(f'\n[2] 200 页面分类 ({len(groups[200])} 条):')
        by_type = defaultdict(list)
        for h in groups[200]:
            by_type[classify_url(h['url'])].append(h['url'])
        for t in ['API', 'CAPTCHA', 'SENSITIVE_FILE', 'OTHER']:
            items = by_type.get(t, [])
            if items:
                print(f'    [{t}] {len(items)} 条')
                for u in items[:5]:
                    print(f'      {u}')
                if len(items) > 5:
                    print(f'      ... +{len(items)-5}')

    # 非200
    others = {k: v for k, v in groups.items() if k != 200}
    if others:
        print(f'\n[3] 非 200:')
        for code in sorted(others.keys()):
            urls = sorted(set(h['url'] for h in others[code]))
            print(f'    [{code}] {len(urls)} 个路径')
            if code in (500, 502):
                for u in urls[:3]:
                    print(f'      → {u}')

    # B线交叉
    print(f'\n[4] B线交叉:')
    hosts = set(urlparse(h['url']).hostname for h in hits if h['url'])
    for host in sorted(hosts):
        bline = cross_bline(host)
        if bline:
            print(f'    {host}: {len(bline.get("jjjjjjs", []))} 条 jjjjjjs 路径')

    # 响应体分析（自动跑，但只给摘要）
    if latest_path:
        resp_dir = find_resp_dir(latest_path)
        if resp_dir:
            files = [f for f in os.listdir(resp_dir) if f.endswith('.txt')]
            versions = set()
            codes_found = set()
            nginx_v = set()
            for f in files:
                meta, info = parse_resp_file(os.path.join(resp_dir, f))
                for item in info:
                    if item.startswith('v'): versions.add(item)
                    if item.startswith('nginx'): nginx_v.add(item)
                if meta.get('status'): codes_found.add(meta['status'])
            print(f'\n[5] 响应体摘要 ({len(files)} 个文件):')
            if versions: print(f'    版本: {", ".join(sorted(versions))}')
            if nginx_v: print(f'    服务: {", ".join(sorted(nginx_v))}')

    # 攻击建议
    print(f'\n[6] 攻击建议:')
    print(f'    python desjs_analyze.py --deep    # 查看完整响应体内容')
    print(f'    python desjs_analyze.py --target x # 按目标过滤')
    print()


def deep_analyze():
    latest_path, hits = load_latest_hits()
    if not latest_path:
        print('[!] 无产出')
        return
    resp_dir = find_resp_dir(latest_path)
    if not resp_dir:
        print('[!] 无下载响应体')
        return
    files = sorted(f for f in os.listdir(resp_dir) if f.endswith('.txt'))
    print(f'深度分析: {len(files)} 个响应体\n')
    print(f'  {"状态":5s} {"类型":6s} {"文件名":55s} {"关键信息"}')
    print(f'  {"-"*5} {"-"*6} {"-"*55} {"-"*40}')
    for f in files:
        meta, info = parse_resp_file(os.path.join(resp_dir, f))
        info_str = ' | '.join(info) if info else '(无额外信息)'
        print(f'  [{meta["status"]}] {meta["ctype"]:6s} {os.path.basename(f):55s} {info_str}')
    print()
    print('  python desjs_analyze.py 查看分类摘要')


if __name__ == '__main__':
    if '--deep' in sys.argv:
        deep_analyze()
    elif '--all' in sys.argv:
        by_target = defaultdict(lambda: defaultdict(int))
        for hf in sorted(glob.glob(os.path.join(DESJS_DIR, '*_hits.txt')), key=os.path.getmtime, reverse=True):
            with open(hf, encoding='utf-8', errors='ignore') as f:
                for line in f:
                    parts = line.strip().split('\t')
                    if len(parts) >= 3:
                        host = urlparse(parts[2]).hostname or 'unknown'
                        by_target[host][parts[0]] += 1
        print('=== 全量历史 (按目标) ===')
        for host, codes in sorted(by_target.items()):
            codes_str = ', '.join(f'{c}:{n}' for c, n in sorted(codes.items()))
            print(f'  {host}: 共{sum(codes.values())}条 ({codes_str})')
    elif '--target' in sys.argv:
        target = sys.argv[2]
        latest_path, hits = load_latest_hits()
        if hits:
            filtered = [h for h in hits if target in h['url']]
            print(f'=== {target}: {len(filtered)} 条 ===')
            for h in filtered[:30]:
                print(f'  {h["code"]} {h["url"]}')
    else:
        report()
