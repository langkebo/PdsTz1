#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
_attack_plan.py — B线三路融合 + 攻击决策生成器

读取 route-scan / fetch-js / desjs_auto 三路产出，
合并→分析→输出 attack_plan.json，AI直接读这个文件继续打。

用法:
  python _attack_plan.py --target target.com
  python _attack_plan.py --target target.com --watch   # 实时监控
"""

import os, sys, json, re, glob
from datetime import datetime
from urllib.parse import urlparse

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(WORK_DIR, 'results')
DESJS_DIR = os.environ.get("DESJS_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "desjs_auto")
def load_routes(target_filter=None):
    """读取 route-scan 产出"""
    routes = {}
    for f in glob.glob(os.path.join(RESULTS_DIR, '*_route.txt')):
        raw = os.path.basename(f).replace('_route.txt', '')
        # 直接做域名映射: fdd_target_com → fdd.target.com
        # 规则: 把_com/.com/.cn/端口/通通还原
        domain = raw
        # 先处理带端口的格式 like 192_168_80_133_8003
        m = re.match(r'(\d+_\d+_\d+_\d+)_(\d+)$', domain)
        if m:
            domain = m.group(1).replace('_', '.') + ':' + m.group(2)
        else:
            # 常规域名: 按最后一个_tld拆分
            tld = None
            for t in ['_com', '_cn', '_net', '_org']:
                if t in domain:
                    tld = t
                    break
            if tld:
                parts = domain.rsplit(tld, 1)
                # 把下划线还原为点号
                parts[0] = parts[0].replace('_', '.')
                domain = parts[0] + tld.replace('_', '.') + parts[1]
            else:
                domain = domain.replace('_', '.')  # 保底

        if target_filter and target_filter not in domain:
            continue
        with open(f, 'r', encoding='utf-8', errors='replace') as fh:
            content = fh.read()
        paths = re.findall(r'^/(\S+)', content, re.M)
        if paths:
            routes[domain] = paths
    return routes

def load_desjs_hits(target_filter=None):
    """读取 desjs_auto 响应文件，提取真实API响应"""
    hits = []
    for d in os.listdir(DESJS_DIR):
        if target_filter and target_filter not in d:
            continue
        dirpath = os.path.join(DESJS_DIR, d)
        if not os.path.isdir(dirpath):
            continue
        # 读 hits.txt
        hits_file = os.path.join(dirpath, d + '_hits.txt') if d.endswith('_hits') else None
        for f in os.listdir(dirpath):
            if f.endswith('_hits.txt'):
                hits_file = os.path.join(dirpath, f)
                break
        if hits_file and os.path.exists(hits_file):
            with open(hits_file, 'r', encoding='utf-8', errors='replace') as fh:
                for line in fh:
                    line = line.strip()
                    m = re.match(r'(\d+)\s+(GET|POST|PUT|DELETE|OPTIONS)\s+(https?://\S+)', line)
                    if m:
                        hits.append({
                            'status': int(m.group(1)),
                            'method': m.group(2),
                            'url': m.group(3)
                        })
        # 读响应txt内容
        for f in os.listdir(dirpath):
            if f.endswith('.txt') and not f.endswith('_hits.txt'):
                filepath = os.path.join(dirpath, f)
                with open(filepath, 'r', encoding='utf-8', errors='replace') as fh:
                    content = fh.read()
                # 从文件名解析
                m = re.match(r'(\d+)_(.+?)\.txt', f)
                if m:
                    status = int(m.group(1))
                    url_part = m.group(2)
                    url = 'https://' + url_part.replace('_', '/', 1) if '/' not in url_part else 'https://' + url_part
                    # 读响应体摘要
                    body = content.split('\n\n', 1)[1] if '\n\n' in content else content
                    hits.append({
                        'status': status,
                        'method': 'GET',
                        'url': url,
                        'body_preview': body[:200]
                    })
    return hits

def analyze_apis(routes, desjs_hits):
    """三路合并分析，输出攻击决策"""
    plan = {
        'generated_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'target_filter': '',
        'summary': {},
        'critical': [],
        'high_value': [],
        'info_gathering': [],
        'attack_plan': [],
    }

    # 统计
    plan['summary']['route_scan_domains'] = len(routes)
    plan['summary']['desjs_real_hits'] = len(desjs_hits)

    # ---- 分类所有API ----
    all_apis = {}

    # 1) 从routes知道的路径
    for domain, paths in routes.items():
        for p in paths:
            key = f'//{domain}/{p}'
            if key not in all_apis:
                all_apis[key] = {'domain': domain, 'path': p, 'from_route': True, 'from_desjs': False, 'status': None}

    # 2) 从desjs知道的真实响应
    for h in desjs_hits:
        parsed = urlparse(h['url'])
        domain = parsed.netloc
        path = parsed.path
        key = f'{domain}{path}'
        if key not in all_apis:
            all_apis[key] = {'domain': domain, 'path': path, 'from_route': False, 'from_desjs': True}
        all_apis[key]['status'] = h['status']
        all_apis[key]['method'] = h.get('method', 'GET')
        all_apis[key]['desjs_verified'] = True
        if 'body_preview' in h:
            all_apis[key]['body_preview'] = h['body_preview']

    # ---- 攻击面评分 + 分类 ----
    for key, info in all_apis.items():
        score = 0
        path = info['path'].lower()
        domain = info['domain']

        # 高价值特征评分
        if any(k in path for k in ['login', 'auth', 'token', 'oauth']):
            score += 10
            found = True
            info['tag'] = '认证接口'
        if any(k in path for k in ['admin', 'manage', 'console', 'manager']):
            score += 8
            info['tag'] = '管理后台'
        if any(k in path for k in ['upload', 'file', 'import', 'download']):
            score += 8
            info['tag'] = '文件操作'
        if any(k in path for k in ['api', 'swagger', 'docs', 'openapi']):
            score += 7
            info['tag'] = 'API文档'
        if any(k in path for k in ['sql', 'query', 'search', 'export', 'data']):
            score += 6
            info['tag'] = '数据接口'
        if any(k in path for k in ['.ashx', '.do', '.action', '.php']):
            score += 3
            info['tag'] = info.get('tag', '后端Handler')
        if any(k in path for k in ['config', '.env', '.git', 'backup', 'dump']):
            score += 9
            info['tag'] = '敏感泄露'
        if any(k in path for k in ['debug', 'test', 'dev', 'uat', 'phpinfo']):
            score += 6
            info['tag'] = '调试接口'
        if info.get('status') == 200:
            score += 5
        if info.get('status') == 500:
            score += 3
            info['tag'] = info.get('tag', '异常接口(注入候选)')

        info['score'] = score

        # 分类
        if score >= 15:
            plan['critical'].append(info)
        elif score >= 8:
            plan['high_value'].append(info)
        else:
            plan['info_gathering'].append(info)

    # ---- 排序 ----
    plan['critical'].sort(key=lambda x: -x['score'])
    plan['high_value'].sort(key=lambda x: -x['score'])

    # ---- 生成攻击路线 ----
    for info in plan['critical'][:10]:
        domain = info['domain']
        path = info['path']
        tag = info.get('tag', '')
        status = info.get('status', '未知')

        if '认证接口' in tag:
            plan['attack_plan'].append({
                'priority': '3',
                'target': f'https://{domain}/{path}',
                'type': '登录爆破/绕过',
                'detail': f'{status} | 尝试弱口令/默认凭证/SM2绕过'
            })
        elif '敏感泄露' in tag:
            plan['attack_plan'].append({
                'priority': '3',
                'target': f'https://{domain}/{path}',
                'type': '敏感信息提取',
                'detail': f'{status} | curl下载检查泄露内容'
            })
        elif '文件操作' in tag:
            plan['attack_plan'].append({
                'priority': '3',
                'target': f'https://{domain}/{path}',
                'type': '文件上传/RCE',
                'detail': f'{status} | 尝试上传webshell/检查文件遍历'
            })
        elif '管理后台' in tag:
            plan['attack_plan'].append({
                'priority': '2',
                'target': f'https://{domain}/{path}',
                'type': '后台渗透',
                'detail': f'{status} | 弱口令/验证码绕过/越权'
            })
        elif 'API文档' in tag:
            plan['attack_plan'].append({
                'priority': '3',
                'target': f'https://{domain}/{path}',
                'type': '全量API提取',
                'detail': f'{status} | 读Swagger/OpenAPI文档提取所有端点'
            })
        elif '注入候选' in tag:
            plan['attack_plan'].append({
                'priority': '2',
                'target': f'https://{domain}/{path}',
                'type': '注入测试',
                'detail': f'{status} | 500异常端点,测试SQLi/SSRF/CMD'
            })

    # ---- 未验证的高价值路由 建议浏览器导航 ----
    unverified = [info for info in plan['high_value'] if not info.get('desjs_verified')]
    if unverified:
        plan['attack_plan'].append({
            'priority': '信息补充',
            'target': f'{len(unverified)}条未验证路由',
            'type': '浏览器导航采集',
            'detail': '建议用Chrome导航到这些路径触发desjs插件采集真实响应'
        })

    return plan

def main():
    target = None
    if '--target' in sys.argv:
        idx = sys.argv.index('--target')
        if idx + 1 < len(sys.argv):
            target = sys.argv[idx + 1]

    print(f'[_attack_plan] 正在分析 target={target or "all"}...')

    routes = load_routes(target)
    desjs = load_desjs_hits(target)

    print(f'  route-scan: {len(routes)} 个域名')
    route_count = sum(len(v) for v in routes.values())
    print(f'  路径总计: {route_count} 条')
    print(f'  desjs采集: {len(desjs)} 条真实响应')

    plan = analyze_apis(routes, desjs)
    plan['target_filter'] = target or 'all'

    # 输出
    out_path = os.path.join(WORK_DIR, 'attack_plan.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(plan, f, indent=2, ensure_ascii=False)

    print(f'\n[输出] {out_path}')
    print(f'  Critical: {len(plan["critical"])} 条')
    print(f'  HighValue: {len(plan["high_value"])} 条')
    print(f'  AttackPlan: {len(plan["attack_plan"])} 步')
    print()
    print('═══ 攻击路线(前10步) ═══')
    for step in plan['attack_plan'][:10]:
        pri = {'3':'P0','2':'P1','1':'P2'}.get(step['priority'], 'P?')
        print(f'  [{pri}][{step["type"]}] {step["target"]}')
        print(f'    {step["detail"]}')

    if '--watch' not in sys.argv:
        return

    # --watch 模式: 循环检测新文件
    import time
    last_route_mtime = max((os.path.getmtime(f) for f in glob.glob(os.path.join(RESULTS_DIR, '*_route.txt'))), default=0)
    last_desjs_mtime = max((os.path.getmtime(os.path.join(DESJS_DIR, f)) for f in os.listdir(DESJS_DIR) if target in f), default=0) if target else 0

    try:
        while True:
            time.sleep(5)
            new_route = max((os.path.getmtime(f) for f in glob.glob(os.path.join(RESULTS_DIR, '*_route.txt'))), default=0)
            new_desjs = max((os.path.getmtime(os.path.join(DESJS_DIR, f)) for f in os.listdir(DESJS_DIR) if not target or target in f), default=0)
            if new_route > last_route_mtime or new_desjs > last_desjs_mtime:
                print(f'\n[{datetime.now().strftime("%H:%M:%S")}] 检测到新文件, 重新分析...')
                routes = load_routes(target)
                desjs = load_desjs_hits(target)
                plan = analyze_apis(routes, desjs)
                plan['target_filter'] = target or 'all'
                with open(out_path, 'w', encoding='utf-8') as f:
                    json.dump(plan, f, indent=2, ensure_ascii=False)
                print(f'  已更新 attack_plan.json')
                last_route_mtime = new_route
                last_desjs_mtime = new_desjs
    except KeyboardInterrupt:
        pass

if __name__ == '__main__':
    main()
