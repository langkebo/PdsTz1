#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
des — Des_workflow 统一 CLI v2.0

用法:
  des attack <target> [target2 ...]     完整攻击管线（A线→浏览器→B线→轮询）
  des scan <target> [target2 ...]       只跑 A线（fscan→spray→ehole）
  des bline <url> [url2 ...]            只跑 B线（异步三路，不阻塞）

  des browse <url>                      开浏览器导航到目标（输出 MCP JSON）
  des status [--json]                   看 A线+B线 整体状态
  des check [--new|--json]             查 B线 增量产出
  des poll [--json]                     轮询一次（供 ScheduleWakeup）

  des summary <target>                  汇总报告（已去重）
  des plan <target>                     生成攻击决策（B线三路融合）
  des desjs [--list] [--target x]       读 DesJsFinder 产出

  des fuzz <url>                        参数模糊测试
  des brute <url> [--mode f|j|c]        密码爆破 (form/json/csrf)
  des extract <dir|url>                 从 JS 提取 URI/参数

  des help [cmd]                        看某子命令的详细帮助

--json  全局 flag：纯 JSON 输出，AI 直接 json.loads() 解析
--target自动复用上次目标，无需重复输入

所有长任务异步不阻塞，无结果立即报"无产出"不等待。
"""

import os, sys, json, subprocess, time, re, glob
from datetime import datetime
from urllib.parse import urlparse
from collections import OrderedDict

BASE = os.path.dirname(os.path.abspath(__file__)) if '__file__' in dir() else os.getcwd()
DESJS_DIR = os.environ.get("DESJS_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "desjs_auto")
RESULTS_DIR = os.path.join(BASE, 'results')
TARGET_FILE = os.path.join(BASE, '_des_target.txt')       # 最近一次目标

# ── 工具 ─────────────────────────────────────────────────────────

def p(msg, color=None):
    colors = {'green': '\033[92m', 'yellow': '\033[93m', 'red': '\033[91m', 'cyan': '\033[96m', 'reset': '\033[0m'}
    # GBK 环境下替换非ASCII字符
    if sys.stdout.encoding and sys.stdout.encoding.lower() in ('gbk', 'gb2312', 'gb18030'):
        msg = msg.replace('✓', 'OK').replace('❌', 'X').replace('⭐', '**')
        msg = msg.replace('⏳', '..').replace('○', 'o').replace('●', '*')
        msg = msg.replace('，', ',').replace('：', ':').replace('！', '!')
    if color and sys.stdout.isatty():
        msg = f"{colors.get(color, '')}{msg}{colors['reset']}"
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        print(msg.encode('utf-8', errors='replace').decode('utf-8', errors='replace'), flush=True)

def run(cmd, timeout=30):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, cwd=BASE, timeout=timeout,
                           encoding='utf-8', errors='replace')
        return r.returncode, r.stdout or '', r.stderr or ''
    except subprocess.TimeoutExpired:
        return -1, '', 'TIMEOUT'
    except Exception as e:
        return -1, '', str(e)

def run_bg(cmd, title="des"):
    if os.name == 'nt':
        os.system(f'start "{title}" /D "{BASE}" cmd /c {cmd}')
    else:
        subprocess.Popen(cmd, shell=True, cwd=BASE, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def is_running(name):
    if os.name == 'nt':
        r = os.system(f'tasklist 2>nul | findstr /i {name} >nul')
        return r == 0
    try:
        out = subprocess.run(['ps', '-eo', 'args='], capture_output=True, text=True, timeout=5).stdout or ''
        return any(name in line for line in out.splitlines())
    except Exception:
        return False

def safe_print(text):
    if text is None: return
    try:
        print(text, end='', flush=True)
    except UnicodeEncodeError:
        safe = text.encode('utf-8', errors='replace').decode('utf-8', errors='replace')
        for ch, repl in [('─', '-'), ('│', '|'), ('┌', '+'), ('┐', '+'), ('└', '+'), ('┘', '+')]:
            safe = safe.replace(ch, repl)
        print(safe, end='', flush=True)

def sanitize(url):
    u = urlparse(url)
    raw = f"{u.hostname}_{u.port}" if u.port else u.hostname
    return raw.replace('.', '_')

def json_out(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))

def section(title):
    w = 56
    side = (w - len(title) - 2) // 2
    bar = '=' * w
    p(bar, 'cyan')
    p(f"{'=' * side} {title} {'=' * (w - side - len(title) - 2)}", 'cyan')
    p(bar, 'cyan')

def save_target(t):
    """记住最近一次目标"""
    with open(TARGET_FILE, 'w') as f:
        f.write(t.strip())

def load_target():
    """读最近一次目标，没有就返回 None"""
    if os.path.exists(TARGET_FILE):
        return open(TARGET_FILE).read().strip()
    return None


# ── 子命令实现 ──────────────────────────────────────────────────

def cmd_scan(targets):
    if not targets:
        p("❌ 需要目标 IP/域名", 'red')
        return 1
    save_target(targets[0])
    section(f"A线扫描 ({len(targets)} 目标)")
    run_bg(f'python _launcher.py {" ".join(targets)}', 'A线扫描')
    p("✓ 已异步启动, des status 看进度", 'green')

def cmd_bline(urls):
    if not urls:
        p("❌ 需要目标 URL", 'red')
        return 1
    save_target(urls[0])
    section(f"B线启动 ({len(urls)} 目标)")
    for u in urls:
        p(f"  → {u}", 'yellow')
    run_bg(f'python _launch_b.py {" ".join(urls)}', 'B线启动')
    p("✓ 已异步启动, des check --new 查增量", 'green')

def cmd_attack(targets):
    if not targets:
        p("X 需要目标 IP/域名", 'red')
        return 1
    save_target(targets[0])
    section(f"攻击管线启动 ({len(targets)} 目标)")

    p("Phase 1: A线扫描 ...", 'yellow')
    run_bg(f'python _launcher.py {" ".join(targets)}', 'A线扫描')

    # Phase 2: B线 — 只在目标带端口时启动，裸IP等A线出结果再手动
    bline_urls = [t for t in targets if t.startswith(('http://', 'https://'))]
    bline_urls += [f'http://{t}' for t in targets if ':' in t and not t.startswith(('http://', 'https://'))]
    has_port_targets = [t for t in targets if ':' in t]
    bare_targets = [t for t in targets if ':' not in t and not t.startswith(('http://', 'https://'))]

    if bline_urls:
        p(f"Phase 2: B线启动 ({len(bline_urls)} 目标) ...", 'yellow')
        run_bg(f'python _launch_b.py {" ".join(bline_urls)}', 'B线启动')
    if bare_targets:
        p(f"Phase 2: 裸IP无端口跳过B线. A线出结果后:", 'yellow')
        p(f"  des bline http://IP:PORT1 http://IP:PORT2 ...", 'green')

    poll_file = os.path.join(BASE, "_bline_polling.txt")
    marker = {
        "ts": time.time(),
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "targets": targets,
        "launched": bool(bline_urls),
        "round": 0,
        "mode": "attack"
    }
    with open(poll_file, "w") as f:
        json.dump(marker, f, ensure_ascii=False, indent=2)

    # MCP 调用模板输出
    mcp_targets = bline_urls[:]
    if not mcp_targets and bare_targets:
        mcp_targets = [f'http://{t}' for t in bare_targets]  # 不带端口, 浏览器自动访问
    p("Phase 3: 开浏览器 → 用 MCP navigate_page", 'green')
    for u in mcp_targets[:5]:
        print(json.dumps({"tool": "navigate_page", "desc": f"打开目标: {u}", "args": {"url": u}}, ensure_ascii=False))

    p("", None)
    p("⚡ 管线已全部异步启动！", 'green')
    p("  des status         ← 进度", 'green')
    p("  des check --new    ← 增量", 'green')
    p("  des summary        ← 汇总", 'green')

def cmd_browse(urls):
    """输出 MCP JSON 模板供 AI 复制"""
    urls = urls or ['http://localhost']
    for u in urls:
        print(json.dumps({"tool": "navigate_page", "args": {"url": u}}, ensure_ascii=False))
        print(json.dumps({"tool": "new_page", "desc": "开新标签页", "args": {"url": u}}, ensure_ascii=False))

def cmd_candidates():
    """读取 A线 filtered_targets.txt，按优先级分组，输出 MCP 操作"""
    ft = os.path.join(BASE, 'filtered_targets.txt')
    if not os.path.exists(ft) or os.path.getsize(ft) < 10:
        p("X 无 A线 产出 (filtered_targets.txt 不存在或为空)", 'red')
        p("  先跑: des scan <IP> 或等 A线 出结果", 'yellow')
        return 1

    # 解析分级
    levels = {'[CRITICAL]': [], '[HIGH]': [], '[MEDIUM]': [], '[LOW]': [], '[INFO]': []}
    current_level = None
    with open(ft, 'r', encoding='utf-8', errors='replace') as f:
        for line in f:
            ls = line.strip()
            if not ls or ls.startswith('---') or ls.startswith('===') or ls.startswith('SPRAY'):
                continue  # 跳过分隔线
            # 检测分级标记: [CRITICAL] - N items
            for level_key in levels:
                if ls.startswith(level_key):
                    current_level = level_key
                    break
            if current_level is None:
                continue
            # 跳过标题行（只含级别标记的行本身）
            if ls.startswith(tuple(levels.keys())):
                continue
            # 提取 URL
            for part in ls.split():
                if part.startswith('http'):
                    levels[current_level].append(part)
                    break

    # 按优先级合并，去重
    seen = set()
    ordered = []
    for level_name in ['[CRITICAL]', '[HIGH]', '[MEDIUM]', '[LOW]']:
        for url in levels.get(level_name, []):
            key = url.split('?')[0]  # 去参
            if key not in seen:
                seen.add(key)
                ordered.append((level_name, url))

    if not ordered:
        p("X A线 产出中无可用 URL", 'red')
        return 1

    # 分组输出（每3个一组）
    section(f"A线 候选目标 ({len(ordered)} 个)")
    groups = [ordered[i:i+3] for i in range(0, len(ordered), 3)]
    for gi, group in enumerate(groups, 1):
        p(f"", None)
        p(f"=== 第 {gi} 组 ({len(group)} 个) ===", 'cyan')
        for level_name, url in group:
            label = level_name.strip('[]')
            color = {'CRITICAL': 'red', 'HIGH': 'yellow', 'MEDIUM': 'green', 'LOW': None}.get(label)
            p(f"  [{label}] {url}", color)
            # 输出 MCP JSON
            print(json.dumps({"tool": "navigate_page", "args": {"url": url}, "group": gi}, ensure_ascii=False))
            # 如果是 CRITICAL，额外输出 new_page 建议
            if level_name == '[CRITICAL]':
                print(json.dumps({"tool": "new_page", "desc": f"{label} 目标: {url}", "args": {"url": url}}, ensure_ascii=False))

    p(f"\n共 {len(groups)} 组，每次 MCP 开一组，DesJsFinder 自动分析", 'green')
    p("继续: navigate_page 下一组  |  跳过: 直接下一组", 'yellow')

def cmd_status(json_mode=False):
    """看 A线+B线 整体状态，支持 --json"""
    result = {"section": "pipeline_status", "timestamp": datetime.now().isoformat(), "aline": {}, "bline": {}}

    # A线
    for label, f in [
        ('fscan_result', 'result.txt'),
        ('urls', 'url.txt'),
        ('spray_result', 'res.json'),
        ('filtered_targets', 'filtered_targets.txt'),
        ('ehole_result', 'ehole_result.json'),
    ]:
        fp = os.path.join(BASE, f)
        size = os.path.getsize(fp) if os.path.exists(fp) else 0
        result["aline"][label] = {"exists": os.path.exists(fp), "size": size}

    # B线
    status_file = os.path.join(BASE, '_bline_status.json')
    if os.path.exists(status_file):
        try:
            with open(status_file, 'r', encoding='utf-8') as f:
                st = json.load(f)
            result["bline"]["status_file"] = st
        except:
            result["bline"]["error"] = "读取状态文件失败"

    # B线进程
    running = any(is_running(p) for p in ['fetch-js', 'route-scan', 'jjjjjjs'])
    result["bline"]["running"] = running

    # 最新存档
    archives = sorted(glob.glob(os.path.join(BASE, 'results', '2*')), reverse=True)
    result["latest_archive"] = os.path.basename(archives[0]) if archives else None

    if json_mode:
        json_out(result)
        return

    # 人类可读
    section("管线状态")
    p("【A线】", 'cyan')
    for label, f in [
        ('result.txt (fscan)', 'result.txt'),
        ('url.txt', 'url.txt'),
        ('res.json (spray)', 'res.json'),
        ('filtered_targets.txt', 'filtered_targets.txt'),
        ('ehole_result.json', 'ehole_result.json'),
    ]:
        fp = os.path.join(BASE, f)
        ok = os.path.exists(fp) and os.path.getsize(fp) > 10
        sz = os.path.getsize(fp) if os.path.exists(fp) else 0
        sz_str = f"{sz/1024:.1f}KB" if sz > 1024 else f"{sz}B"
        p(f"  [{'✓' if ok else ' '}] {label} ({sz_str})")

    p("", None); p("【B线】", 'cyan')
    if status_file and os.path.exists(status_file):
        try:
            with open(status_file) as f:
                st = json.load(f)
            for url, tools in st.get('tools', {}).items():
                done = sum(1 for v in tools.values() if v in ('DONE', 'DONE-NOOP'))
                total = len(tools)
                p(f"  {url}: {done}/{total}", 'green' if done == total else 'yellow')
        except:
            p("  (读取失败)", 'yellow')
    else:
        p("  (B线未启动)", 'yellow')
    p(f"  {'⏳ 运行中' if running else '○ 空闲'}", 'yellow' if running else 'green')
    if result.get("latest_archive"):
        p(f"【存档】最新: {result['latest_archive']}", 'cyan')
    p("提示: des check --new  ← 增量 | des summary 目标  ← 汇总", 'yellow')

def cmd_check(args, json_mode=False):
    """查B线增量/状态"""

    # ── 纯 JSON 输出模式 ──
    if json_mode:
        # 合成结构化数据供 AI 用
        result = {"section": "bline_check", "timestamp": datetime.now().isoformat(), "findings": []}

        # 检查 _new_finding.json
        finding_file = os.path.join(BASE, "_new_finding.json")
        if os.path.exists(finding_file):
            try:
                with open(finding_file, 'r', encoding='utf-8') as f:
                    result["new_finding"] = json.load(f)
            except:
                pass

        # 检查 B线状态
        status_file = os.path.join(BASE, '_bline_status.json')
        if os.path.exists(status_file):
            try:
                with open(status_file) as f:
                    st = json.load(f)
                for url_t, tools in st.get('tools', {}).items():
                    for tool, sts in tools.items():
                        if sts == 'DONE':
                            result["findings"].append({"url": url_t, "tool": tool, "source": status_file})
            except:
                pass

        # 检查 jjjjjjs 产出
        for pth in glob.glob(os.path.join(RESULTS_DIR, '*', '_jjjjjs_apis.txt')):
            try:
                content = open(pth, 'r', encoding='utf-8', errors='replace').read()
                apis = [l.strip() for l in content.split('\n') if l.strip() and l.startswith('[')]
                result.setdefault("apis", []).extend(apis)
            except:
                pass

        json_out(result)
        return

    # ── 旧模式 ──
    if '--new' in args:
        code, out, err = run('python _bline_check.py --new', timeout=15)
        safe_print(out + err)
        return code
    elif '--status' in args or '--watch' in args:
        flag = '--watch' if '--watch' in args else '--status'
        code, out, err = run(f'python _bline_status.py {flag}', timeout=15)
        safe_print(out + err)
        return code
    else:
        code, out, err = run('python _bline_status.py --check', timeout=15)
        safe_print(out + err)
        return code

def cmd_poll(json_mode=False):
    """轮询一次，支持 --json 纯 JSON 输出"""
    code, out, err = run('python _bline_poll.py', timeout=15)

    if json_mode:
        # 直接读 _bline_polling.txt 组装纯 JSON
        poll_file = os.path.join(BASE, "_bline_polling.txt")
        if os.path.exists(poll_file):
            try:
                with open(poll_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                json_out(data)
                return code
            except:
                pass
        # fallback
        json_out({"all_done": True, "has_new_findings": False, "need_continue": False})
        return code

    safe_print(out + err)
    return code

def cmd_summary(targets):
    """汇总报告（delegate to attack_summary.py 并后处理去重）"""
    target = targets[0] if targets else load_target()
    if not target:
        p("❌ 需要目标，或先运行 des scan/attack/bline 设定目标", 'red')
        return 1

    save_target(target)
    section(f"汇总报告: {target}")

    code, out, err = run(f'python attack_summary.py {target}', timeout=60)
    if code != 0 and 'TIMEOUT' in err:
        p("⏱ attack_summary.py 超时，尝试直接收集数据...", 'yellow')
    else:
        # 去重：同 URL 只保留第一个，相同 URL 不同参数也视为重复
        seen = set()
        deduped = []
        for line in out.split('\n'):
            stripped = line.strip()
            if stripped.startswith('HIT:'):
                # 去掉协议/端口差异，只保留 URL 路径核心
                key = stripped.split('?')[0]  # 按 ? 截断，不问参数
                if key not in seen:
                    seen.add(key)
                    deduped.append(line)
            else:
                deduped.append(line)
        safe_print('\n'.join(deduped))
        # 显示去重统计
        hit_count = sum(1 for l in out.split('\n') if l.strip().startswith('HIT:'))
        dedup_count = len(seen)
        if hit_count > dedup_count:
            print(f"\n[去重] {hit_count} → {dedup_count} 条唯一 HIT (已合并重复参数)", flush=True)

    # 检查 JSON output
    json_path = os.path.join(BASE, f'attack_summary_{sanitize(target)}.json')
    if os.path.exists(json_path):
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                summary = json.load(f)
            # 输出精简 JSON 给 AI
            print("\n── AI 结构数据 ──")
            brief = {"target": target, "active_ports": summary.get("active_ports", 0)}
            if "priorities" in summary:
                brief["priorities"] = summary["priorities"][:3]
            json_out(brief)
        except:
            pass

    return code

def cmd_plan(targets):
    """生成攻击决策"""
    target = targets[0] if targets else load_target()
    if not target:
        p("❌ 需要目标，或先运行 des scan/attack/bline 设定目标", 'red')
        return 1

    save_target(target)
    code, out, err = run(f'python _attack_plan.py --target {target}', timeout=60)
    safe_print(out + err)
    return code

def cmd_desjs(args, json_mode=False):
    """读 DesJsFinder 产出，支持 --json"""

    target = None
    for i, a in enumerate(args):
        if a == '--target' and i + 1 < len(args):
            target = args[i + 1]
            break

    # 自动补目标：如果没指定 target，用上次的
    if not target:
        target = load_target()

    # 记住目标（如果显式指定）
    if target:
        save_target(target)

    if '--list' in args or json_mode:
        reports = []
        if os.path.exists(DESJS_DIR):
            for f in sorted(glob.glob(os.path.join(DESJS_DIR, '*_hits.txt')), reverse=True):
                sz = os.path.getsize(f)
                # 缩略显示
                name = os.path.basename(f)
                # 把冗长的文件名缩略
                for pfx in ['https___', 'http___']:
                    if name.startswith(pfx):
                        name = name[len(pfx):]
                # 只在详细时保留完整路径
                reports.append({"file": os.path.basename(f), "size": sz, "name_short": name})

        if json_mode:
            json_out({"section": "desjsfinder", "total": len(reports), "reports": reports[:20]})
            return

        if reports:
            section("DesJsFinder 报告")
            for r in reports[:20]:
                p(f"  {r['name_short'][:60]} ({r['size']}B)")
            if len(reports) > 20:
                p(f"  ... 还有 {len(reports)-20} 个")
        else:
            p("(无 DesJsFinder 产出)")
        return

    code, out, err = run(f'python read_desjs.py{" --target " + target if target else ""}', timeout=30)
    safe_print(out + err)
    return code

def cmd_fuzz(urls):
    if not urls:
        p("用法: des fuzz <url> [--params p1,p2]", 'red')
        return 1
    url = urls[0]
    args = urls[1:] if len(urls) > 1 else []
    extra = ''
    if '--params' in args:
        idx = args.index('--params') + 1
        if idx < len(args):
            extra = f'--params {args[idx]}'
    code, out, err = run(f'python param-fuzz.py {url} {extra}', timeout=60)
    safe_print(out + err)
    return code

def cmd_brute(urls):
    if not urls:
        p("用法: des brute <url> [--mode f|j|c] [--user admin] [--passlist p1,p2,p3]", 'red')
        return 1
    url = urls[0]
    args = urls[1:] if len(urls) > 1 else []
    mode = 'json'
    user = 'admin'
    passlist = ''
    for i, a in enumerate(args):
        if a == '--mode' and i + 1 < len(args):
            m = args[i+1]
            mode = {'f': 'form', 'j': 'json', 'g': 'get'}.get(m, m)
        if a == '--user' and i + 1 < len(args):
            user = args[i+1]
        if a == '--passlist' and i + 1 < len(args):
            passlist = args[i+1]

    # 异步弹窗（5min硬超时，不阻塞主线程）
    cmd = f'python _brute_runner.py "{url}" --user {user} --method {mode}'
    if passlist:
        cmd += f' --passlist "{passlist}"'
    run_bg(cmd, f'A-brute_{user}')
    p(f"[brute] 异步启动: {url} (user={user}, mode={mode}, 超时5min)")
    p(f"[brute] 结果查看: type _brute_results.json")
    return 0

def cmd_extract(args):
    target = args[0] if args else ''
    if not target:
        p("用法: des extract <dir|url> [scan|extract-params|html-params]", 'red')
        return 1
    subcmd = 'scan'
    for x in ('scan', 'extract-params', 'html-params'):
        if x in args:
            subcmd = x
            break
    code, out, err = run(f'python uri-extract.py {subcmd} {target}', timeout=30)
    safe_print(out + err)
    return code

def cmd_help(cmds):
    topic = cmds[0] if cmds else None
    help_map = {
        'attack': """des attack <IP|域名> [target2 ...]

  完整攻击管线：一键启动 A线 + B线 + 轮询标记
  - A线: fscan → spray → ehole（后台异步）
  - B线: fetch-js + route-scan + jjjjjjs（后台异步）
  - 写轮询标记 → AI 可 ScheduleWakeup 自轮询
  - 输出 MCP navigate_page JSON 模板

  异步启动后：
    1. 开浏览器导航到目标
    2. 渗透间隙查增量: des check --new
    3. 看状态: des status
""",
        'scan': """des scan <IP|域名> [target2 ...]

  只跑 A线扫描：fscan → url提取 → spray目录爆破 → ehole指纹
  产出: results/YYYYMMDD_HHMMSS/
""",
        'bline': """des bline <URL> [url2 ...]

  只跑 B线：fetch-js(JS下载) + route-scan(路由) + jjjjjjs(API检测)
  全部异步不阻塞。
""",
        'browse': """des browse <URL>

  输出 MCP JSON 模板供 AI 直接复用:
    {"tool": "navigate_page", "args": {"url": "..."}}
""",
        'status': """des status [--json]

  --json    纯 JSON 输出（AI 解析用）
  默认: 人类可读文本。显示 A线/B线 各环节状态。
""",
        'check': """des check [--new|--json]

  --new      查 B线增量产出
  --json     纯 JSON 输出结构化数据（AI 解析用）
  (默认)     显示每个目标找到了什么
""",
        'poll': """des poll [--json]

  轮询一次，供 ScheduleWakeup 调用。
  --json     纯 JSON 输出
  默认: 文字 + JSON 混合（人类可读）
""",
        'summary': """des summary <target>

  汇总报告（HIT 已按路径去重，同路径不同参数只显示第一个）。
  未指定目标时自动复用上次操作的目标。
""",
        'plan': """des plan <target>

  生成攻击决策（B线三路融合）。
  未指定目标时自动复用上次操作的目标。
""",
    }
    if topic and topic in help_map:
        p(help_map[topic])
    else:
        p(__doc__)

# ── 主入口 ──────────────────────────────────────────────────────

def main():
    # 全局 --json 解析
    args = sys.argv[1:]
    json_mode = '--json' in args
    if json_mode:
        args.remove('--json')

    if not args or args[0] in ('-h', '--help', 'help'):
        cmd_help(args[1:] if args else [])
        return

    cmd = args[0]
    cmd_args = args[1:]

    handlers = {
        'scan':    lambda: cmd_scan(cmd_args),
        'bline':   lambda: cmd_bline(cmd_args),
        'attack':  lambda: cmd_attack(cmd_args),
        'browse':  lambda: cmd_browse(cmd_args),
        'status':  lambda: cmd_status(json_mode),
        'check':   lambda: cmd_check(cmd_args, json_mode),
        'poll':    lambda: cmd_poll(json_mode),
        'summary': lambda: cmd_summary(cmd_args),
        'plan':    lambda: cmd_plan(cmd_args),
        'desjs':   lambda: cmd_desjs(cmd_args, json_mode),
        'candidates': lambda: cmd_candidates(),
        'fuzz':    lambda: cmd_fuzz(cmd_args),
        'brute':   lambda: cmd_brute(cmd_args),
        'extract': lambda: cmd_extract(cmd_args),
        'help':    lambda: cmd_help(cmd_args),
    }

    handler = handlers.get(cmd)
    if not handler:
        p(f"未知命令: {cmd}", 'red')
        p("可用命令: " + ' '.join(handlers.keys()), 'yellow')
        sys.exit(1)

    try:
        sys.exit(handler() or 0)
    except KeyboardInterrupt:
        p("\n中断", 'yellow')
        sys.exit(130)
    except Exception as e:
        p(f"❌ 错误: {e}", 'red')
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == '__main__':
    main()
