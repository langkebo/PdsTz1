#!/usr/bin/env python3
"""filter_results.py - SPRAY res.json 智能筛选器
用法:
  python filter_results.py                                 # 从 res.json 筛
  python filter_results.py --extra extras.txt               # 补充外部发现的 URL
  python filter_results.py --extra extras.txt --json res.json
"""

import json, sys, os, re
from collections import defaultdict

BASE = os.path.dirname(os.path.abspath(__file__))

def load_args():
    args = {
        'json': os.path.join(BASE, 'res.json'),
        'extra': '',
        'ehole': os.path.join(BASE, 'ehole_result.txt'),
    }
    for i, a in enumerate(sys.argv[1:]):
        if a == '--extra' and i+2 < len(sys.argv):
            args['extra'] = sys.argv[i+2]
        if a == '--json' and i+2 < len(sys.argv):
            args['json'] = sys.argv[i+2]
    return args


def load_ehole_txt(path):
    """解析 ehole txt 输出: URL<TAB>[app] → dict"""
    if not os.path.exists(path):
        return {}
    result = {}
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            # 格式: URL<TAB>[app 名称 版本]  或 URL<TAB>[app]
            parts = line.split('\t', 1)
            if len(parts) == 2:
                url, app = parts[0], parts[1].strip('[]')
                result[url] = app
    return result

def _detect_wildcard(records):
    """泛解析检测：同 host 下，多条路径返回长度高度一致 → 判为泛解析。

    原理：泛解析（SPA fallback / catch-all）会让不存在的路径返回同一页面，
    各路径 body_length 变化率极低。真实路径（如 actuator/*、api-docs）长度各不相同。

    返回: 应保留的 records 列表
    """
    from urllib.parse import urlparse

    # 按 host:port 分组
    by_host = defaultdict(list)
    for r in records:
        u = r.get('url', '')
        p = urlparse(u)
        hp = f'{p.hostname}:{p.port or 80}'
        by_host[hp].append(r)

    keep = []
    removed = 0
    for hp, recs in by_host.items():
        if len(recs) <= 2:
            # 单/双路径无法判定，保留（双路径同长已由全局去重处理）
            keep.extend(recs)
            continue
        lens = [r.get('body_length', 0) for r in recs]
        min_l = min(lens)
        max_l = max(lens)
        if min_l == 0:
            # 有 0 长度（如 heapdump 二进制），不能判泛解析
            keep.extend(recs)
            continue
        # 变化率 = (max-min) / min。阈值 10% 以下判为泛解析
        change_ratio = (max_l - min_l) / min_l
        if change_ratio < 0.10:
            removed += len(recs)
            print(f'    [WILDCARD] {hp}: {len(recs)}条长度变化率{change_ratio:.1%} <10% → 泛解析剔除')
            for r in recs:
                print(f'      L:{r.get("body_length", 0):6} {r.get("url", "")}')
        else:
            keep.extend(recs)
    print(f'[+] Wildcard filtered: {removed} removed')
    return keep


def main():
    args = load_args()
    json_path = args['json']
    extra_path = args['extra']
    ehole_path = args['ehole']
    out_path = os.path.join(BASE, 'filtered_targets.txt')

    # high-value keywords
    high_kws = ['admin','manage','login','api/','upload','handler','ashx','asmx',
        'config','backup','console','jmreport','nacos','actuator','swagger',
        'api-docs','jenkins','xxl','geoserver','minio','harbor','phpmyadmin',
        'zabbix','jolokia','solr','webroot','decision','ReportServer',
        '.git','.svn','upload','download','file','shell','cmd','exec',
        'database','sql','db','backup','dump','report','export','import',
        'debug','test','dev','uat','graphql','wsdl','soap']
    title_high = ['login','signin','admin','upload','api','console','dashboard',
        'error','debug','test','config','phpinfo','health','status','swagger']
    subdomain_kws = ['user','admin','manage','login','api','log','service',
        'customer','console','dashboard','report','upload','file','backup',
        'config','dev','test','git','jenkins','nacos','swagger','minio','harbor']

    # 1. Read JSON lines
    records = []
    with open(json_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line.startswith('{'):
                records.append(json.loads(line))
    print(f'[*] res.json: {len(records)} records')

    # 2. Filter status=200
    s200 = [r for r in records if r.get('status') == 200]
    print(f'[+] status=200: {len(s200)}')

    # 3. Dedup by body_length
    by_len = defaultdict(list)
    for r in s200:
        by_len[r.get('body_length', 0)].append(r)
    unique = [g[0] for g in by_len.values()]
    print(f'[+] After dedup: {len(unique)}')

    # 3a. 泛解析过滤：同 host 下返回长度高度一致的路径剔除
    unique = _detect_wildcard(unique)
    print(f'[+] After wildcard filter: {len(unique)}')

    # 3b. Merge extra URLs
    if extra_path and os.path.exists(extra_path):
        existing = {u['url'] for u in unique}
        with open(extra_path, 'r', encoding='utf-8') as f:
            for line in f:
                url = line.strip()
                if not url.startswith('http'):
                    continue
                if url in existing:
                    continue
                existing.add(url)
                score = 0
                ul = url.lower()
                for kw in high_kws:
                    if kw in ul:
                        score += 3
                for kw in subdomain_kws:
                    p = re.compile(re.escape(kw) + r'\.')
                    if p.search(ul):
                        score += 5
                        break
                unique.append({
                    'url': url, 'body_length': -1, 'title': '',
                    '_score': score, '_fw': 'EXTRA', '_extra': True
                })
        extras = sum(1 for u in unique if u.get('_extra'))
        print(f'[+] Extra URLs merged: {extras}')
        print(f'[+] Total unique: {len(unique)}')

    # 3c. Merge EHole fingerprints
    ehole_data = load_ehole_txt(ehole_path)
    if ehole_data:
        ehole_matched = 0
        ehole_new = 0
        existing = {u['url'] for u in unique}
        for url, app in ehole_data.items():
            if url in existing:
                ehole_matched += 1
                # 给已有记录打 fingerprint 标记
                for u in unique:
                    if u['url'] == url:
                        u['_fingerprint'] = app
                        u['_score'] = u.get('_score', 0) + 5  # 有指纹 +5
                        break
            else:
                ehole_new += 1
                unique.append({
                    'url': url, 'body_length': -1, 'title': '',
                    '_score': 7, '_fw': f'EHOLE:{app}', '_ehole': True,
                    '_fingerprint': app,
                })
        print(f'[+] EHole: {ehole_matched} matched, {ehole_new} new = {len(ehole_data)} total')
        print(f'[+] Total unique: {len(unique)}')

    # 4. Score each target
    cats = {'CRITICAL': [], 'HIGH': [], 'MEDIUM': [], 'LOW': [], 'INFO': []}
    for r in unique:
        score = r.get('_score', 0)
        url = r.get('url', '')
        title = r.get('title', '') or ''
        body_len = r.get('body_length', -1)
        fw = r.get('_fw', '')

        if not r.get('_extra'):
            # Normal SPRAY record - calculate score
            tl = title.lower()
            for kw in title_high:
                if kw in tl:
                    score += 10
                    break

            ul = url.lower()
            for kw in high_kws:
                if kw in ul:
                    score += 3

            for kw in subdomain_kws:
                p = re.compile(re.escape(kw) + r'\.')
                if p.search(ul):
                    score += 5
                    break

            # Frameworks
            fws = r.get('frameworks', {})
            if fws and isinstance(fws, dict):
                names = list(fws.keys())
                if names:
                    fw = ' | FW:' + ','.join(names)
                    score += 2

        if score >= 15:
            cat = 'CRITICAL'
        elif score >= 10:
            cat = 'HIGH'
        elif score >= 5:
            cat = 'MEDIUM'
        elif score >= 2:
            cat = 'LOW'
        else:
            cat = 'INFO'

        t = f' | {title[:40]}' if title else ''
        extra_tag = ' [EXTRA]' if r.get('_extra') else ''
        ehole_tag = f' [{r["_fingerprint"]}]' if r.get('_fingerprint') else ''
        cats[cat].append({
            'line': f'  S:{score} L:{body_len} {url}{t}{fw}{extra_tag}{ehole_tag}',
            'score': score
        })

    # 5. Write report
    lines = []
    lines.append('=' * 70)
    lines.append('SPRAY RESULT FILTER REPORT')
    lines.append(f'Total: {len(records)} | 200: {len(s200)} | Dedup: {len(unique)}')
    lines.append('=' * 70)

    for cat in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO']:
        items = cats[cat]
        if not items:
            continue
        # Sort by score descending
        items.sort(key=lambda x: -x['score'])
        lines.append(f'\n[{cat}] - {len(items)} items')
        lines.append('-' * 60)
        for item in items:
            lines.append(item['line'])

    lines.append(f'\n={"=" * 70}')
    lines.append(f'Total unique targets: {len(unique)}')
    lines.append('')

    # Length distribution
    if by_len:
        lines.append('[Body Length Distribution - Top 10]')
        lines.append('-' * 60)
        sorted_len = sorted(by_len.items(), key=lambda x: -len(x[1]))[:10]
        for bl, items in sorted_len:
            pct = len(items) / len(s200) * 100
            lines.append(f'  len={bl} : {len(items)} ({pct:.1f}%)')

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))

    print(f'[+] Report: {out_path}')

    # Summary
    print('\n=== SUMMARY ===')
    print(f'  Total: {len(records)}')
    print(f'  200:   {len(s200)}')
    print(f'  Dedup: {len(unique)}')
    for cat in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW', 'INFO']:
        if cats[cat]:
            print(f'  [{cat}] {len(cats[cat])} targets')
    print('=================')

if __name__ == '__main__':
    main()
