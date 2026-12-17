"""分析 spray res.json 中 code200 的返回长度分布，识别泛解析"""
import json
from urllib.parse import urlparse
from collections import defaultdict

grp = defaultdict(list)
with open('res.json', 'r', encoding='utf-8') as f:
    for line in f:
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
        except Exception:
            continue
        if r.get('status') == 200 and r.get('valid'):
            u = r.get('url', '')
            if not u:
                continue
            p = urlparse(u)
            hp = f'{p.hostname}:{p.port or 80}'
            grp[hp].append({'path': p.path or '/', 'len': r.get('body_length', 0),
                            'title': r.get('title', ''), 'url': u})

for hp in sorted(grp):
    items = grp[hp]
    if len(items) <= 1:
        print(f'{hp}: {len(items)}条 (单路径跳过)')
        continue
    lens = sorted(set(i['len'] for i in items))
    print(f'\n{hp}: {len(items)}条, 长度集合{len(lens)}个: {lens[:10]}')
    if len(lens) <= 1:
        print(f'  ⚠️ 疑似泛解析: 所有路径长度相同 = {lens[0]}')
    for i in items[:10]:
        print(f'    L:{i["len"]:6} {i["path"]}')
