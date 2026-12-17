#!/usr/bin/env python3
"""read_desjs.py -- 读取 DesJsFinder 产出，合并到 B 线结果"""

import os, sys, re, glob, json
from datetime import datetime

DESJS_DIR = os.environ.get("DESJS_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "desjs_auto")
WORK_DIR = os.path.dirname(os.path.abspath(__file__))


def list_reports():
    reports = []
    for f in os.listdir(DESJS_DIR):
        if f.endswith('_hits.txt') or (f.endswith('.md') and not f.endswith('_hits.txt')):
            reports.append(f)
    reports.sort(reverse=True)
    return reports


def parse_hits(path):
    hits = []
    if not os.path.exists(path):
        return hits
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            parts = line.split('\t')
            if len(parts) >= 3 and parts[0].isdigit():
                hits.append({'status': int(parts[0]), 'method': parts[1], 'url': parts[2]})
    return hits


def parse_report(path):
    fingerprints = []
    if not os.path.exists(path):
        return fingerprints
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            if '指纹:' in line or chr(0x1F6A8) in line:
                fingerprints.append(line.strip())
    return fingerprints


def parse_md_report(path):
    """解析 desjs .md 报告，提取每个命中的完整情报：
    [method, url, contentType, size, body, fingerprint]

    格式:
    ### [200] GET http://...
    Size: 123B | application/json
    Fingerprint: xxx (risk)
    ```\n<body>\n```
    """
    entries = []
    if not os.path.exists(path):
        return entries
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        content = f.read()

    # 按 ### 分块
    blocks = re.split(r'\n### ', '\n' + content)
    for block in blocks:
        m = re.match(r'\[(\d+)\]\s+(\w+)\s+(\S+)', block)
        if not m:
            continue
        status, method, url = m.group(1), m.group(2), m.group(3)
        entry = {
            'status': status, 'method': method, 'url': url,
            'content_type': '', 'size': '', 'body': '', 'fingerprint': ''
        }
        # Size / contentType
        sm = re.search(r'Size:\s*([^\|]+)\|\s*(\S+)', block)
        if sm:
            entry['size'] = sm.group(1).strip()
            entry['content_type'] = sm.group(2).strip()
        # Fingerprint
        fm = re.search(r'Fingerprint:\s*(.+)', block)
        if fm:
            entry['fingerprint'] = fm.group(1).strip()
        # Body (```...``` 块)
        bm = re.search(r'```\n(.*?)\n```', block, re.DOTALL)
        if bm:
            entry['body'] = bm.group(1).strip()
        entries.append(entry)
    return entries


def gen_pen_guide(host, entries, out_path):
    """生成渗透引导清单：按优先级分级，给AI手工渗透的验证建议"""
    # 优先级: 高价值关键词
    HIGH_KW = ['login', 'admin', 'upload', 'users', 'customer', 'api/v', 'token',
               'auth', 'order', 'password', 'secret', 'credential', 'backup', 'sql']
    MED_KW = ['swagger', 'api-docs', 'actuator', 'druid', 'profile', 'console', 'export']
    WRITE_METHODS = ['POST', 'PUT', 'DELETE', 'PATCH']

    lines = []
    lines.append('# DesJsFinder 渗透引导清单')
    lines.append('# Source: %s' % host)
    lines.append('# 生成: %s' % datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    lines.append('# 用途: 按优先级在浏览器手工验证（CRUD只读铁律：写操作仅提示不主动测）')
    lines.append('=' * 70)

    ranked = {'CRITICAL': [], 'HIGH': [], 'MEDIUM': [], 'LOW': []}
    for e in entries:
        ul = e['url'].lower()
        body = e['body'].lower()
        score = 0
        for kw in HIGH_KW:
            if kw in ul or kw in body:
                score += 3
                break
        for kw in MED_KW:
            if kw in ul:
                score += 1
                break
        # 有响应体的 +1（说明有真实数据）
        if e['body']:
            score += 1
        # 写操作标记
        is_write = e['method'] in WRITE_METHODS
        if score >= 4:
            cat = 'CRITICAL'
        elif score >= 3:
            cat = 'HIGH'
        elif score >= 2:
            cat = 'MEDIUM'
        else:
            cat = 'LOW'
        e['_is_write'] = is_write
        e['_score'] = score
        ranked[cat].append(e)

    for cat in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']:
        if not ranked[cat]:
            continue
        lines.append('\n[%s] %d 个' % (cat, len(ranked[cat])))
        lines.append('-' * 60)
        for e in ranked[cat]:
            write_tag = ' [写操作-仅提示]' if e['_is_write'] else ''
            lines.append('▸ %s %s%s' % (e['method'], e['url'], write_tag))
            if e['content_type']:
                lines.append('   类型: %s | 大小: %s' % (e['content_type'], e['size']))
            if e['fingerprint']:
                lines.append('   指纹: %s' % e['fingerprint'])
            if e['body']:
                snippet = e['body'][:200].replace('\n', ' ')
                lines.append('   响应: %s' % snippet)
            # 建议动作
            lines.append('   建议: %s' % suggest_action(e, cat))

    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    return len(ranked['CRITICAL']) + len(ranked['HIGH'])


def suggest_action(e, cat):
    """按类型给验证建议"""
    ul = e['url'].lower()
    if 'login' in ul or 'auth' in ul:
        return '弱口令/默认口令测试（只读）'
    if 'upload' in ul:
        return '文件上传校验测试（仅探测，不落地webshell）'
    if 'users' in ul or 'customer' in ul:
        return '未授权访问验证 → 浏览器直接打开看返回'
    if 'backup' in ul or 'sql' in ul or 'credential' in ul or 'secret' in ul:
        return '敏感文件泄露 → 浏览器直接打开，存证响应'
    if 'actuator' in ul:
        return 'Spring actuator → 浏览器看 env/heapdump'
    if 'api-docs' in ul or 'swagger' in ul:
        return 'API文档 → 从定义提取新接口，递归检测'
    if 'druid' in ul:
        return 'Druid监控 → 浏览器看 SQL/URI/Session'
    if 'export' in ul:
        return '导出接口 → 检查ID参数遍历/未授权'
    if cat == 'LOW':
        return '静态/低价值，跳过或快速过'
    return '浏览器打开验证可达性 + 响应内容'


def merge_to_results(hits, target_filter=None, md_paths=None):
    """合并 hits 到 B线 results，并解析 .md 报告生成渗透引导清单

    md_paths: {host: [md_path,...]} 每个目标对应的 .md 报告路径
    """
    by_target = {}
    for h in hits:
        m = re.match(r'https?://([^/]+)', h['url'])
        if not m:
            continue
        host = m.group(1)
        if target_filter and target_filter not in host:
            continue
        by_target.setdefault(host, []).append(h)

    for host, host_hits in by_target.items():
        safe = host.replace(':', '_').replace('.', '_')
        target_dir = os.path.join(WORK_DIR, 'results', safe)
        os.makedirs(target_dir, exist_ok=True)
        out_path = os.path.join(target_dir, '_desjs_hits.txt')
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write('# DesJsFinder AutoFuzz Hit (%s)\n' % datetime.now().strftime('%Y-%m-%d %H:%M'))
            f.write('# Source: %s\n' % host)
            f.write('# Total: %d\n\n' % len(host_hits))
            for h in host_hits:
                f.write('%d\t%s\t%s\n' % (h['status'], h['method'], h['url']))
        print('[desjs] %s: %d hits -> %s' % (host, len(host_hits), out_path))

        # 解析报告 + 完整响应体 → 渗透引导清单
        md_list = (md_paths or {}).get(host, [])
        raw_entries = []
        for mp in md_list:
            if os.path.isdir(mp):
                # 目录：desjs 下载的完整响应体 200_*.txt
                # 文件名: {status}_{ip}_{port}_{path以_替代/}.txt
                for rf in sorted(glob.glob(os.path.join(mp, '200_*.txt'))):
                    fn = os.path.basename(rf).replace('.txt', '')
                    parts = fn.split('_')
                    if len(parts) < 4 or not parts[0].isdigit():
                        continue
                    status = parts[0]
                    path = '/'.join(parts[3:])
                    url = 'http://%s:%s/%s' % (parts[1], parts[2], path)
                    try:
                        body = open(rf, 'r', encoding='utf-8', errors='ignore').read()
                    except Exception:
                        body = ''
                    # 剥掉响应体文件头的元信息（# GET ... # Status: ...）
                    body_lines = body.split('\n')
                    while body_lines and body_lines[0].startswith('#'):
                        body_lines.pop(0)
                    body = '\n'.join(body_lines).strip()
                    raw_entries.append({
                        'status': status, 'method': 'GET', 'url': url,
                        'content_type': '', 'size': str(len(body)), 'body': body[:800],
                        'fingerprint': '',
                    })
            else:
                raw_entries.extend(parse_md_report(mp))

        # 按 URL 去重（保留响应体最长的）
        best = {}
        for e in raw_entries:
            key = e['url'].split('?')[0]
            cur = best.get(key)
            if cur is None or len(e.get('body', '')) > len(cur.get('body', '')):
                best[key] = e
        all_entries = list(best.values())

        if all_entries:
            guide_path = os.path.join(target_dir, '_desjs_guide.md')
            high_cnt = gen_pen_guide(host, all_entries, guide_path)
            print('[desjs] %s: 渗透引导清单 %d CRITICAL/HIGH（%d 去重后）→ %s'
                  % (host, high_cnt, len(all_entries), guide_path))


def main():
    if '--list' in sys.argv:
        reports = list_reports()
        print('DesJsFinder reports (%d):' % len(reports))
        for r in sorted(reports, reverse=True)[:20]:
            sz = os.path.getsize(os.path.join(DESJS_DIR, r))
            print('  %s (%dB)' % (r, sz))
        return

    target_filter = None
    if '--target' in sys.argv:
        idx = sys.argv.index('--target')
        if idx + 1 < len(sys.argv):
            target_filter = sys.argv[idx + 1]

    hits_files = [f for f in os.listdir(DESJS_DIR) if f.endswith('_hits.txt')]
    if not hits_files:
        print('[desjs] no hits files found')
        return

    # 有 --target 时处理所有匹配该目标的报告（IP转下划线匹配文件名）
    # 否则只处理最新报告
    if target_filter:
        tkey = target_filter.replace('.', '_').replace(':', '_').replace('/', '_')
        matched = [f for f in hits_files if tkey in f]
        if not matched:
            print('[desjs] no report matching target: %s' % target_filter)
            return
        all_hits = []
        md_by_host = {}
        for latest in matched:
            hits_path = os.path.join(DESJS_DIR, latest)
            base_name = latest.replace('_hits.txt', '')
            # desjs 下载的报告是 .txt（非 .md），同目录是完整响应体
            report_path = os.path.join(DESJS_DIR, base_name + '.txt')
            hits = parse_hits(hits_path)
            fingerprints = parse_report(report_path)
            print('[desjs] Report: %s' % latest)
            print('[desjs] Hits: %d' % len(hits))
            if fingerprints:
                print('[desjs] Fingerprints: %d' % len(fingerprints))
                for fp in fingerprints[:3]:
                    print('  %s' % fp)
            all_hits.extend(hits)
            # 收集报告路径，按 host 分组（用于渗透引导清单）
            if os.path.exists(report_path):
                for h in hits:
                    m = re.match(r'https?://([^/]+)', h.get('url', ''))
                    if m:
                        host = m.group(1)
                        if target_filter and target_filter not in host:
                            continue
                        md_by_host.setdefault(host, []).append(report_path)
            # 同名字目录：desjs 下载的完整响应体（200_*.txt）
            resp_dir = os.path.join(DESJS_DIR, base_name)
            if os.path.isdir(resp_dir):
                for h in hits:
                    m = re.match(r'https?://([^/]+)', h.get('url', ''))
                    if m:
                        host = m.group(1)
                        if target_filter and target_filter not in host:
                            continue
                        # 记录响应体目录，供渗透清单读取完整响应
                        md_by_host.setdefault(host, []).append(resp_dir)
        merge_to_results(all_hits, target_filter, md_by_host)
        print('[desjs] Done')
        return

    latest = max(hits_files, key=lambda f: os.path.getmtime(os.path.join(DESJS_DIR, f)))
    hits_path = os.path.join(DESJS_DIR, latest)
    base_name = latest.replace('_hits.txt', '')
    report_path = os.path.join(DESJS_DIR, base_name + '.md')

    hits = parse_hits(hits_path)
    fingerprints = parse_report(report_path)

    print('[desjs] Report: %s' % latest)
    print('[desjs] Hits: %d' % len(hits))
    if fingerprints:
        print('[desjs] Fingerprints: %d' % len(fingerprints))
        for fp in fingerprints[:3]:
            print('  %s' % fp)

    merge_to_results(hits, target_filter)
    print('[desjs] Done')


if __name__ == '__main__':
    main()
