#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
attack_summary.py - v1.3
One-shot attack summary. Reads ALL existing output files.
Usage: python attack_summary.py <target_ip>

Reads:
  - results/{target_port}/_jjjjjs_apis.txt
  - results/{target_port}_route.txt
  - js_{target_port}/
  - ~/Downloads/desjs_auto/*_hits.txt
  - results/YYYYMMDD_HHMMSS/03_spray/filtered_targets.txt
"""
import os
import sys, os, json, glob, re
from datetime import datetime

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
DOWNLOADS = os.environ.get("DESJS_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "desjs_auto")
def read(f):
    try: return open(f, 'r', encoding='utf-8', errors='replace').read()
    except: return ""

def p(msg):
    print(msg.encode('ascii', errors='replace').decode('ascii'))
    sys.stdout.flush()

def get_port(name):
    """Extract port number from filename/dirname.
    Handles: _8001_route.txt, .133_8001_xxx, :8080, _8001$
    Filters out IP octets (0-255) and small numbers."""
    # Find ALL digit sequences >= 2 chars that could be ports
    ms = re.findall(r'(\d{2,5})(?:$|[._])', name)
    for port in ms:
        if int(port) > 255:  # Real port, not IP octet
            return port
    # Try :port format
    m = re.search(r':(\d{2,5})(?:$|/)', name)
    if m and int(m.group(1)) > 255:
        return m.group(1)
    return None

def main(target):
    SAFE = target.replace('.', '_')
    RD = results_dir = os.path.join(WORK_DIR, "results")

    p("[*] attack_summary - " + target)

    # Collect all ports from all sources
    all_ports = {}  # port -> {source: data}

    # ===== 1. jjjjjjs (in results/{ip_port}/_jjjjjs_apis.txt) =====
    for item in os.listdir(RD):
        dp = os.path.join(RD, item)
        if not os.path.isdir(dp): continue
        if target not in item: continue  # 192.168.80.133 in dirname
        apis = os.path.join(dp, '_jjjjjs_apis.txt')
        if os.path.exists(apis):
            port = get_port(item)
            if not port: continue
            text = read(apis)
            valid = [l.replace('[VALID]','').strip() for l in text.split('\n') if l.startswith('[VALID]')]
            paths = [l.replace('[PATH]','').strip() for l in text.split('\n') if l.startswith('[PATH]') and '/href' not in l]
            all_ports.setdefault(port, {})
            all_ports[port]['jjjjjjs_valid'] = valid
            all_ports[port]['jjjjjjs_paths'] = paths[:20]

    # ===== 2. route-scan (*_port_route.txt in results/) =====
    for f in os.listdir(RD):
        if not f.endswith('_route.txt'): continue
        if SAFE not in f: continue
        port = get_port(f)
        if not port: continue
        text = read(os.path.join(RD, f))
        routes = [l.strip() for l in text.split('\n') if l.strip() and not l.startswith('Route') and not l.startswith('Framework') and not l.startswith('Found')]
        if routes:
            all_ports.setdefault(port, {})
            all_ports[port]['routes'] = routes
            all_ports[port]['route_count'] = len(routes)

    # ===== 3. fetch-js (js_{ip_port}/ in WORK_DIR) =====
    for item in os.listdir(WORK_DIR):
        if not item.startswith('js_'): continue
        if SAFE not in item: continue
        port = get_port(item)
        if not port: continue
        js_dir = os.path.join(WORK_DIR, item)
        if os.path.isdir(js_dir):
            files = [f for f in os.listdir(js_dir) if f.endswith('.js')]
            all_ports.setdefault(port, {})
            all_ports[port]['fetch_js_files'] = len(files)

    # ===== 4. DesJsFinder hits =====
    if os.path.isdir(DOWNLOADS):
        for f in os.listdir(DOWNLOADS):
            if SAFE not in f or '_hits.txt' not in f: continue
            port = get_port(f)
            if not port: continue
            text = read(os.path.join(DOWNLOADS, f))
            hits = []
            for l in text.split('\n'):
                parts = l.strip().split('\t')
                if len(parts) >= 3 and parts[0] in ('200','401','403','405','500'):
                    hits.append({'status': parts[0], 'url': parts[2]})
            if hits:
                all_ports.setdefault(port, {})
                all_ports[port].setdefault('desjs_hits', []).extend(hits)
                all_ports[port]['desjs_file'] = f

    # ===== 5. A line SPRAY =====
    archives = sorted([d for d in os.listdir(RD) if os.path.isdir(os.path.join(RD, d)) and d.startswith('202')], reverse=True)
    spray_data = {}
    for a in archives:
        sf = os.path.join(RD, a, "03_spray", "filtered_targets.txt")
        if os.path.exists(sf):
            text = read(sf)
            cur = None
            spray_data = {'critical': [], 'high': [], 'medium': [], 'archive': a}
            for line in text.split('\n'):
                l = line.strip()
                if '[CRITICAL]' in l: cur = 'critical'
                elif '[HIGH]' in l: cur = 'high'
                elif '[MEDIUM]' in l: cur = 'medium'
                elif cur and l.startswith('http'):
                    spray_data[cur].append(l.split()[-1])
            break

    # ===== 6. Build output =====
    findings = []
    for port in sorted(all_ports.keys(), key=lambda p: int(p)):
        pp = all_ports[port]
        entry = {'port': port}
        summary_parts = []

        rc = pp.get('route_count', 0)
        if rc > 0:
            entry['routes_found'] = rc
            summary_parts.append(str(rc)+'R')

        va = pp.get('jjjjjjs_valid', [])
        if va:
            entry['valid_apis'] = va
            summary_parts.append(str(len(va))+'VA')

        dh = pp.get('desjs_hits', [])
        if dh:
            entry['desjs_hits'] = dh
            summary_parts.append(str(len(dh))+'DH')

        jf = pp.get('fetch_js_files', 0)
        if jf:
            entry['js_files'] = jf
            summary_parts.append(str(jf)+'JS')

        # Score
        score = 0
        if any('swagger' in str(r).lower() for r in pp.get('routes',[])): score += 10
        if dh: score += min(len(dh)*3, 12)
        if va: score += 8
        if jf: score += 3
        if rc > 50: score += 5

        entry['score'] = score
        entry['summary'] = ' | '.join(summary_parts) if summary_parts else 'alive'
        findings.append(entry)

    findings.sort(key=lambda x: x['score'], reverse=True)

    # Print
    p("[*] Active ports: " + str(len(findings)))
    for fe in findings:
        tag = "C" if fe['score'] >= 15 else ("H" if fe['score'] >= 8 else "I")
        line = "  [" + tag + "] :" + fe['port'].ljust(5) + " (s=" + str(fe['score']) + ") " + fe['summary']
        p(line)

        # Details per port
        pp = all_ports[fe['port']]
        for v in pp.get('jjjjjjs_valid', []):
            p("    VALID: " + v)
        for h in pp.get('desjs_hits', []):
            p("    HIT: " + h['status'] + " " + h['url'])
        if pp.get('fetch_js_files', 0) > 0:
            p("    JS: " + str(pp['fetch_js_files']) + " files in js_" + target + "_" + fe['port'])

    if spray_data:
        p("[*] SPRAY (" + spray_data.get('archive','') + "):")
        for level in ['critical', 'high', 'medium']:
            items = spray_data.get(level, [])
            if items:
                p("  [" + level.upper() + "] " + str(len(items)) + " items")
                for url in items[:3]:
                    p("    " + url)

    p("[*] Priority:")
    for i, fe in enumerate(findings[:5], 1):
        p("  " + str(i) + ". :" + fe['port'] + " - " + fe['summary'])

    # Save JSON
    report = {
        'target': target,
        'time': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'ports': findings,
        'spray': spray_data,
        'attack_priority': [{'port': f['port'], 'score': f['score']} for f in findings]
    }
    out = os.path.join(WORK_DIR, "attack_summary_" + SAFE + ".json")
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    p("[OK] " + out)

if __name__ == '__main__':
    if len(sys.argv) < 2:
        p("Usage: python " + sys.argv[0] + " <target_ip>")
        sys.exit(1)
    main(sys.argv[1])
