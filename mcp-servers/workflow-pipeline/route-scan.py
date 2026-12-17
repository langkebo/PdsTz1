#!/usr/bin/env python3
"""
route-scan.py — 框架感知的一级路由发现 + 深度扫描

三阶段：
  Phase 1: 框架识别（检测 ASP.NET MVC / Spring Boot / ThinkPHP / Vue / React / ThinkAdmin）
  Phase 2: 框架特定路由发现（Controller/Actuator/API前缀/SPA chunk）
  Phase 3: 深度扫描（对每个存活路由探 actuator/swagger/druid/备份文件/敏感路径）

用法:
  python route-scan.py http://target                          # 自动识别+全量扫描
  python route-scan.py http://target --framework spring        # 强制Spring Boot模式
  python route-scan.py http://target --framework mvc           # 强制ASP.NET MVC模式
  python route-scan.py http://target --deep                    # 深度扫描（actuator/swagger/druid/备份）
  python route-scan.py http://target --output result.txt       # 输出到文件
"""

import os, sys, re, json, ssl, time
from urllib.request import Request, urlopen
from urllib.parse import urlparse, urljoin
from urllib.error import URLError, HTTPError
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============================================================
# 框架指纹
# ============================================================
FRAMEWORK_SIGNATURES = [
    ('aspnet_mvc', [
        ('header', 'X-AspNet-Version'),
        ('header', 'X-AspNetMvc-Version'),
        ('body', r'__RequestVerificationToken'),
        ('body', r'__VIEWSTATE'),
        ('body', r'ASP\.NET_SessionId'),
        ('body', r'WebResource\.axd'),
    ]),
    ('spring', [
        ('header', 'X-Application-Context'),
        ('body', r'Whitelabel Error Page'),
        ('body', r'Spring Boot'),
        ('body', r'actuator'),
        ('body', r'/swagger-ui'),
        ('body', r'springfox'),
    ]),
    ('thinkphp', [
        ('body', r'ThinkPHP'),
        ('body', r'APP_DEBUG'),
        ('body', r'think\.exception'),
        ('body', r'<title>系统发生错误</title>'),
    ]),
    ('thinkcmf', [
        ('body', r'ThinkCMF'),
        ('body', r'cmf\\controller'),
        ('body', r'plugins/'),
    ]),
    ('thinkadmin', [
        ('body', r'ThinkAdmin'),
        ('body', r'admin/login\.html'),
        ('path', r'/admin/login.html'),
    ]),
    ('vue', [
        ('body', r'id="app"'),
        ('body', r'createApp'),
        ('body', r'Vue\.'),
        ('body', r'vue\.min\.js'),
        ('body', r'/js/app\.\w+\.js'),
        ('body', r'/js/chunk-vendors\.'),
        ('header', 'X-Powered-By: Express'),  # Nuxt SSR
    ]),
    ('react', [
        ('body', r'React\.createElement'),
        ('body', r'react\.production'),
        ('body', r'__REACT_DEVTOOLS'),
        ('body', r'_reactRootContainer'),
        ('body', r'react-dom'),
    ]),
    ('thinkphp_legacy', [
        ('body', r'/index\.php\?s='),
        ('body', r'/index\.php\?g='),
        ('body', r'/index\.php\?m='),
    ]),
]

# ============================================================
# 框架特定的路由词典
# ============================================================

# ASP.NET MVC Controller 列表（常用）
MVC_CONTROLLERS = [
    # ====== 基础通用 ======
    'Home', 'Account', 'Login', 'User', 'Admin', 'Manage',
    'Api', 'Order', 'Product', 'Payment', 'Report', 'System',
    'Config', 'Setting', 'File', 'Upload', 'Download',
    'Register', 'Help', 'About', 'Contact', 'News', 'Article',
    'Log', 'Audit', 'Error', 'Test', 'Debug', 'Health',
    'Monitor', 'Dashboard', 'Console', 'Backup', 'Export',
    'Import', 'Template', 'Workflow', 'Task', 'Message',
    'Notice', 'Notification', 'Sms', 'Email', 'Search',
    'Statistics', 'Analysis', 'Mobile', 'App', 'Wap', 'Open',
    # ====== 常见行业 ======
    'Sale', 'Cashier', 'Checkout', 'Settle',
    'Inventory', 'Stock', 'Warehouse', 'Supplier', 'Purchase',
    'Member', 'Vip', 'Card', 'Coupon', 'Discount', 'Promotion',
    'Store', 'Shop', 'Branch', 'Shift',
    'Customer', 'Employee', 'Department', 'Role', 'Permission',
    'Patient', 'Doctor', 'Nurse', 'Clinic',
    'Registration', 'Appointment', 'Prescription', 'Pharmacy',
    'Student', 'Teacher', 'Course', 'Class', 'Grade', 'Exam',
    'Finance', 'Contract', 'Project', 'Asset',
    'Hr', 'Staff', 'Salary', 'Attendance',
    'Vehicle', 'Property', 'Maintenance',
]

MVC_ACTIONS = ['Index', 'List', 'Detail', 'Create', 'Edit',
               'Update', 'Delete', 'Save', 'Search', 'Login', 'Logout',
               'Get', 'Set', 'Add', 'Remove', 'Upload', 'Download',
               'Export', 'Import', 'Info', 'Page', 'Main', 'About']

# Spring Boot 常见 actuator + 上下文路径
SPRING_ACTUATOR_PATHS = [
    '/actuator', '/actuator/health', '/actuator/info', '/actuator/env',
    '/actuator/beans', '/actuator/mappings', '/actuator/configprops',
    '/actuator/httptrace', '/actuator/heapdump', '/actuator/threaddump',
    '/actuator/loggers', '/actuator/metrics', '/actuator/prometheus',
    '/actuator/gateway', '/actuator/refresh', '/actuator/restart',
    '/actuator/shutdown',
]

SPRING_SWAGGER_PATHS = [
    '/swagger-ui.html', '/swagger-ui/', '/swagger-resources',
    '/v2/api-docs', '/v3/api-docs', '/swagger-resources/configuration/ui',
    '/swagger-resources/configuration/security', '/doc.html',
]

SPRING_OTHER_PATHS = [
    '/druid/index.html', '/druid/login.html', '/druid/api.json',
    '/nacos', '/nacos/', '/nacos/v1/auth/users',
    '/geoserver', '/geoserver/web', '/xxl-job-admin',
    '/scheduledTasks', '/jmreport', '/druid/',
]

# ThinkPHP 模块+控制器
THINKPHP_MODULES = ['home', 'index', 'admin', 'api', 'user', 'portal', 'app']
THINKPHP_CONTROLLERS = ['Index', 'Login', 'User', 'Admin', 'Api', 'File', 'Upload']

# 通用管理路径
ADMIN_PATHS = [
    '/admin', '/admin/', '/admin/login', '/admin/login.html',
    '/manage', '/manage/', '/manager', '/manager/',
    '/console', '/console/', '/dashboard', '/dashboard/',
    '/system', '/system/', '/sys', '/sys/',
    '/management', '/management/',
    '/webadmin', '/webadmin/', '/admin/admin',
    '/admin/index', '/admin/index.html',
    '/admin/index.php', '/admin/login.php',
    '/backup', '/backup/', '/bak', '/bak/',
    '/upload', '/upload/', '/uploads', '/uploads/',
    '/file', '/file/', '/files', '/files/',
]

# 敏感文件/备份
SENSITIVE_FILES = [
    '/.git/config', '/.git/HEAD',
    '/.svn/entries', '/.svn/wc.db',
    '/WEB-INF/web.xml', '/WEB-INF/classes/',
    '/BOOT-INF/classes/',
    '/.env', '/.env.example',
    '/config.json', '/config.php', '/config.yaml',
    '/database.php', '/database.yml',
    '/robots.txt', '/sitemap.xml',
    '/crossdomain.xml', '/clientaccesspolicy.xml',
    '/phpinfo.php', '/info.php',
    '/dump.sql', '/backup.sql', '/dump.rar', '/backup.zip',
    '/app.js.bak', '/api.js.bak', '/main.js.bak',
    '/index.php.bak', '/index.php~', '/index.php.swp',
    '/composer.json', '/package.json', '/Dockerfile',
    '/docker-compose.yml', '/nginx.conf', '/web.config',
    '/.htaccess', '/.htpasswd',
]

# 通用API前缀
API_PREFIXES = [
    '/api/', '/api/v1/', '/api/v2/', '/api/v3/',
    '/rest/', '/rest/v1/', '/rest/v2/',
    '/service/', '/services/',
    '/soap/', '/graphql', '/odata',
    '/mobile/', '/app/', '/wap/',
    '/open/', '/oauth/', '/sso/',
    '/inner/', '/internal/', '/private/',
]

# SPA 前端内部路由（Vue/React Admin面板常见路由）
SPA_ROUTES = [
    '/dashboard', '/admin', '/user', '/system',
    '/manage', '/setting', '/settings', '/home',
    '/overview', '/profile', '/report', '/audit',
    '/log', '/logs', '/config', '/configuration',
    '/order', '/orders', '/device', '/devices',
    '/monitor', '/statistics', '/stats',
    '/permission', '/permissions', '/role', '/roles',
    '/menu', '/menus', '/dept', '/department',
    '/organization', '/org', '/workflow',
    '/task', '/tasks', '/schedule', '/scheduler',
    '/api/docs', '/swagger', '/v1', '/v2',
    '/internal', '/backend', '/operation', '/ops',
    '/deploy', '/pipeline', '/ci',
    '/wiki', '/document', '/file', '/files',
    '/upload', '/import', '/export',
    '/data', '/database', '/db', '/cache',
    '/redis', '/mq', '/queue',
    '/notice', '/notification', '/message',
    '/mail', '/sms', '/template',
    '/dict', '/code', '/gen', '/tool', '/tools',
]


# WAF 检测状态（全局，按域名追踪）
_waf_state = {}  # domain -> {'blocked': True, 'consecutive_blocks': N, 'reason': '...'}

# WAF 特征关键词（响应体包含即视为 WAF 拦截）
WAF_KEYWORDS = [
    'WAAP', 'waf', 'WAF', '安全防护', '拦截', '拒绝访问',
    'blocked', 'access denied', 'forbidden', 'please wait',
    '安全联盟', 'web application firewall', 'anti-attack',
    '触发安全策略', '请求被拦截', 'cc attack', 'frequency',
]

# WAF 状态码（直接视为被拦）
WAF_STATUS_CODES = {403, 418, 429, 503}


def _reset_waf():
    """重置 WAF 状态（每次 scan() 开始时调用）"""
    _waf_state.clear()


def _print_waf_summary():
    """输出 WAF 拦截汇总"""
    blocked = [(d, s) for d, s in _waf_state.items() if s.get('blocked')]
    if blocked:
        print(f'\n{"=" * 50}')
        print(f'  WAF 拦截汇总: {len(blocked)} 个目标被拦')
        for domain, state in blocked:
            print(f'  - {domain}: {state.get("reason", "unknown")}')
        print(f'{"=" * 50}')


def _get_domain(url):
    """从 URL 提取域名"""
    m = re.match(r'https?://([^/]+)', url)
    return m.group(1) if m else url


def _is_waf_blocked(body, headers, code, url=''):
    """检测是否被 WAF 拦截"""
    # 状态码检测
    if code in WAF_STATUS_CODES:
        return True, f'HTTP {code}'

    # 关键词检测
    body_lower = body.lower() if isinstance(body, str) else ''
    for kw in WAF_KEYWORDS:
        if kw.lower() in body_lower:
            return True, f'keyword: {kw}'

    # 极小响应检测（正常页面一般 >200B，WAF 拦截页常 <200B）
    if code == 200 and 10 < len(body) < 200 and 'html' not in body.lower():
        return True, f'tiny body ({len(body)}B)'

    return False, ''


def _check_waf(url):
    """检查域名是否已被 WAF 标记"""
    domain = _get_domain(url)
    state = _waf_state.get(domain, {})
    if state.get('blocked'):
        return True
    return False


def _mark_waf(url, reason=''):
    """标记域名被 WAF 拦截 + 自适应背压"""
    domain = _get_domain(url)
    state = _waf_state.setdefault(domain, {'blocked': False, 'consecutive_blocks': 0})
    state['consecutive_blocks'] = state.get('consecutive_blocks', 0) + 1
    n = state['consecutive_blocks']
    if n >= 10:
        state['blocked'] = True
        state['reason'] = reason
        print(f'  [WAF] {domain} 被拦截({reason})，跳过后续探测')
    elif n > 1:
        print(f'  [WAF] {domain} 连续第{n}次被拦({reason})，暂停{n}s')
        time.sleep(n)  # 连续被拦→指数退避


def _fetch(url, timeout=2):
    """带证书忽略的GET请求（含 WAF 检测）"""
    # 前置 WAF 检查
    if _check_waf(url):
        return '', {'x-waf-skip': '1'}, 0

    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = Request(url, method='GET',
                      headers={'User-Agent': 'Mozilla/5.0'})
        resp = urlopen(req, timeout=timeout, context=ctx)
        body = resp.read(5000).decode('utf-8', errors='replace')
        headers = {k.lower(): v for k, v in resp.headers.items()}

        # WAF 响应检测
        waf_flag, reason = _is_waf_blocked(body, headers, resp.status, url)
        if waf_flag:
            _mark_waf(url, reason)
            return body, headers, 0  # 返回 0 表示被拦
        else:
            # 正常响应，重置连续拦截计数
            domain = _get_domain(url)
            state = _waf_state.get(domain, {})
            if state.get('consecutive_blocks', 0) > 0:
                state['consecutive_blocks'] = 0
            return body, headers, resp.status

    except HTTPError as e:
        body = e.read(2000).decode('utf-8', errors='replace')
        headers = {k.lower(): v for k, v in e.headers.items()}
        code = e.code
        waf_flag, reason = _is_waf_blocked(body, headers, code, url)
        if waf_flag:
            _mark_waf(url, reason)
            return body, headers, 0
        return body, headers, code
    except Exception as e:
        return '', {}, 0


def detect_framework(base_url):
    """Phase 1: 框架识别"""
    body, headers, code = _fetch(base_url)
    result = set()

    for fw_name, signatures in FRAMEWORK_SIGNATURES:
        score = 0
        for sig_type, pattern in signatures:
            if sig_type == 'header':
                for hk, hv in headers.items():
                    if pattern.lower() in hk or (isinstance(pattern, str) and pattern.lower() in str(hv).lower()):
                        score += 1
            elif sig_type == 'body':
                if re.search(pattern, body, re.I):
                    score += 1
            elif sig_type == 'path':
                if re.search(pattern, base_url, re.I):
                    score += 1
        if score >= 2:
            result.add(fw_name)
        elif score == 1 and fw_name in ('vue', 'react'):
            result.add(fw_name)

    if not result:
        # 默认按响应特征判断
        if 'x-aspnet' in str(headers).lower():
            result.add('aspnet_mvc')
        elif 'x-application-context' in headers or '/actuator' in body:
            result.add('spring')
        elif 'think' in body.lower():
            result.add('thinkphp')
        else:
            result.add('generic')

    # 检查是否为SPA
    if 'vue' in result or ('id="app"' in body and 'createApp' in body):
        result.add('spa')
    if 'react' in result:
        result.add('spa')

    return result, body, headers, code


def probe_path(base_url, path, timeout=2):
    """探测单个路径"""
    url = urljoin(base_url.rstrip('/') + '/', path.lstrip('/'))
    body, headers, code = _fetch(url, timeout)
    return url, code, body, headers


def framework_routes(frameworks):
    """Phase 2: 根据框架生成路由列表"""
    routes = set()
    is_spa = 'spa' in frameworks

    # 通用管理路径
    for p in ADMIN_PATHS:
        routes.add(p)

    # API前缀
    for p in API_PREFIXES:
        routes.add(p)

    # 敏感文件
    for p in SENSITIVE_FILES:
        routes.add(p)

    # ASP.NET MVC
    if 'aspnet_mvc' in frameworks:
        for ctrl in MVC_CONTROLLERS:
            routes.add(f'/{ctrl}')
            routes.add(f'/{ctrl}/Index')
            for action in ['List', 'Detail', 'Get', 'Info']:
                routes.add(f'/{ctrl}/{action}')

    # Spring Boot
    if 'spring' in frameworks:
        for p in SPRING_ACTUATOR_PATHS:
            routes.add(p)
        for p in SPRING_SWAGGER_PATHS:
            routes.add(p)
        for p in SPRING_OTHER_PATHS:
            routes.add(p)

    # ThinkPHP
    if 'thinkphp' in frameworks or 'thinkcmf' in frameworks or 'thinkadmin' in frameworks:
        for module in THINKPHP_MODULES:
            routes.add(f'/index.php?s={module}/Index/index')
            routes.add(f'/index.php?s={module}/Login/index')
            for ctrl in THINKPHP_CONTROLLERS:
                routes.add(f'/index.php?s={module}/{ctrl}/index')
                routes.add(f'/index.php?s={module}/{ctrl}/login')
        # ThinkCMF 插件路径
        if 'thinkcmf' in frameworks:
            for plugin in ['ueditor', 'Main', 'Admin', 'File', 'User']:
                routes.add(f'/index.php?s=plugins/{plugin}/index&_plugin={plugin}')
                routes.add(f'/index.php?s=plugins/{plugin}/upload&_plugin={plugin}')

    # SPA 特定（管理面板常见路由）
    if is_spa:
        for p in SPA_ROUTES:
            routes.add(p)
        routes.add('/index.html')
        routes.add('/favicon.ico')
        # SPA chunk 发现
        routes.add('/js/')
        routes.add('/css/')
        routes.add('/assets/')
        routes.add('/img/')
        routes.add('/fonts/')

    return sorted(routes)


def deep_scan(base_url, alive_routes, concurrency=15):
    """Phase 3: 深度扫描 - 对存活路由做二次探测"""
    print(f'\n{"=" * 50}')
    print(f'  Phase 3: 深度扫描')
    print(f'  存活路由: {len(alive_routes)}')
    print(f'{"=" * 50}')

    deep_findings = []

    # Spring Boot 深度扫描
    for route in alive_routes:
        for sp in SPRING_ACTUATOR_PATHS:
            url = urljoin(base_url.rstrip('/') + '/', sp.lstrip('/'))
            _, _, code = _fetch(url, timeout=2)
            if code == 200:
                body, _, _ = _fetch(url)
                if 'actuator' in body.lower() or '{' in body[:50]:
                    deep_findings.append(f'{sp}  [actuator 200]')
                    print(f'  [actuator] 200 {url}')

    # Swagger 深度扫描
    for route in alive_routes:
        for sp in SPRING_SWAGGER_PATHS:
            url = urljoin(base_url.rstrip('/') + '/', sp.lstrip('/'))
            _, _, code = _fetch(url, timeout=2)
            if code == 200:
                deep_findings.append(f'{sp}  [swagger 200]')
                print(f'  [swagger] 200 {url}')

    # Druid 深度扫描
    for route in alive_routes:
        for sp in ['/druid/index.html', '/druid/login.html', '/druid/api.json']:
            url = urljoin(base_url.rstrip('/') + '/', sp.lstrip('/'))
            _, _, code = _fetch(url, timeout=2)
            if code == 200:
                deep_findings.append(f'{sp}  [druid 200]')
                print(f'  [druid] 200 {url}')

    return deep_findings


def scan(base_url, frameworks=None, deep=False, concurrency=20, output=None, extra_routes=None):
    """主扫描流程"""
    _reset_waf()
    extra_routes = extra_routes or []
    # Phase 1
    print(f'[route-scan] 目标: {base_url}')
    detected_fws, body, headers, code = detect_framework(base_url)
    fw_list = frameworks or detected_fws
    print(f'[route-scan] 框架: {", ".join(sorted(fw_list))}')
    print(f'[route-scan] 状态码: {code}')
    print(f'[route-scan] 页面大小: {len(body)} bytes')

    # 框架特定信息
    if 'aspnet_mvc' in fw_list:
        mvc_ver = headers.get('x-aspnetmvc-version', '')
        print(f'  ASP.NET MVC {mvc_ver}')
    if 'spring' in fw_list:
        ctx = headers.get('x-application-context', '')
        print(f'  Spring Context: {ctx}')
    if 'thinkphp' in fw_list:
        if 'APP_DEBUG' in body:
            print(f'  ⚠ APP_DEBUG=true (信息泄露)')

    # Phase 2
    print(f'\n{"=" * 50}')
    print(f'  Phase 2: 路由发现')
    print(f'{"=" * 50}')

    routes = framework_routes(fw_list)
    # 合并MCP发现的额外路由
    for r in extra_routes:
        if r not in routes:
            routes.append(r)
    alive = []

    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futs = {ex.submit(probe_path, base_url, r): r for r in routes}
        for fut in as_completed(futs):
            route = futs[fut]
            try:
                url, code, body, hdrs = fut.result()
                if code not in (0, 404):
                    label = ''
                    if code == 200:
                        if 'swagger' in url.lower():
                            label = '[swagger]'
                        elif 'actuator' in url.lower():
                            label = '[actuator]'
                        elif 'druid' in url.lower():
                            label = '[druid]'
                        elif '.git' in url:
                            label = '[git]'
                        elif '.svn' in url:
                            label = '[svn]'
                        elif 'web.xml' in url:
                            label = '[webxml]'
                        elif 'phpinfo' in url:
                            label = '[phpinfo]'
                        elif 'backup' in url.lower() or '.bak' in url or url.endswith('~'):
                            label = '[backup]'
                        elif '/admin' in url or '/manage' in url:
                            label = '[admin]'
                    info = f'  {label or "":10s} {code} {url}'
                    if code == 200 and body:
                        title_m = re.search(r'<title>([^<]+)</title>', body, re.I)
                        if title_m:
                            info += f'  | {title_m.group(1).strip()[:60]}'
                    print(info)
                    alive.append(route)
            except:
                pass

    print(f'\n[OK] 存活: {len(alive)} / {len(routes)}')

    # Phase 3
    results = alive[:]
    if deep:
        deep_results = deep_scan(base_url, alive, concurrency)
        results.extend(deep_results)

    # 输出
    if output:
        with open(output, 'w', encoding='utf-8') as f:
            f.write(f'Route Scan Results: {base_url}\n')
            f.write(f'Framework: {", ".join(sorted(fw_list))}\n')
            f.write(f'Found: {len(alive)} routes\n\n')
            for r in results:
                f.write(f'{r}\n')
        print(f'\n[OK] 结果已保存: {output}')

    _print_waf_summary()
    return results, fw_list


def mcp_hint(frameworks, base_url=''):
    if 'spa' in frameworks:
        print(f'''
{"=" * 50}
  MCP 交互建议（SPA需要浏览器遍历）
{"=" * 50}
  1. chrome_navigate "{base_url or 'URL'}"
  2. take_snapshot → 点击导航/菜单发现新路由
  3. 发现新路由 → 追加到 routes.txt 再深扫:
     python route-scan.py {base_url or 'URL'} --routes-from routes.txt --deep
  4. chrome_javascript 执行 XHR 探测:
     try{{var x=new XMLHttpRequest();
       x.open('GET','/api/user/list',false);x.send();
       return x.status+'|'+x.responseText.substring(0,200);
     }}catch(e){{return 'ERR';}}
''')


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='框架感知路由扫描')
    ap.add_argument('url', help='目标URL')
    ap.add_argument('--framework', default='', help='强制指定框架(spring/mvc/thinkphp/vue/react)')
    ap.add_argument('--deep', action='store_true', help='深度扫描(actuator/swagger/druid/备份)')
    ap.add_argument('--concurrent', type=int, default=20, help='并发数')
    ap.add_argument('--output', default='', help='结果输出文件')
    ap.add_argument('--routes-from', default='',
                    help='从文件读取额外路由（MCP发现的新路由）')
    args = ap.parse_args()

    fw = None
    if args.framework:
        fw = {args.framework.lower()}

    # 从文件加载额外路由
    extra_routes = []
    if args.routes_from:
        with open(args.routes_from, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    extra_routes.append(line)
        print(f'[route-scan] 额外加载 {len(extra_routes)} 条路由')

    results, frameworks = scan(args.url, fw, args.deep, args.concurrent, args.output, extra_routes)
    mcp_hint(frameworks, args.url)
