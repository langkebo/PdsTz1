#!/usr/bin/env python3
"""
uri-extract.py — 从 JS/HTML 源码中提取 API URI 和参数

移植自 desurl.html 的 9 策略引擎，纯正则零依赖。

用法:
  # 从文件提取
  python uri-extract.py extract target.com_alive_apis.txt

  # 从标准输入
  cat app.js | python uri-extract.py extract

  # 提取URI + 参数（给每个URI找出上下文中的参数名）
  python uri-extract.py extract-params bundle.js

  # 单文件快速扫描
  python uri-extract.py scan /path/to/js/files/

  # 从HTML提取表单字段（<input name="xxx">）
  python uri-extract.py html-params page.html

  # 从JSON响应提取字段名（API返回字段 → 可能是请求参数）
  python uri-extract.py json-fields response.json

  # 一站式：URI + JS参数 + HTML表单 + JSON字段
  python uri-extract.py all target.html
"""

import os, sys, re, json
from urllib.parse import urlparse

# ============================================================
# 静态资源后缀黑名单
# ============================================================
STATIC_TLDS = {
    'js', 'css', 'png', 'jpg', 'jpeg', 'gif', 'ico', 'svg', 'webp',
    'woff', 'woff2', 'ttf', 'eot', 'otf', 'map', 'vue', 'scss', 'less',
    'sass', 'json', 'xml', 'txt', 'html', 'htm', 'shtml',
    'ts', 'tsx', 'jsx', 'mjs', 'cjs',
    'mp4', 'mp3', 'mkv', 'flv', 'avi', 'webm',
    'pdf', 'doc', 'docx', 'xls', 'xlsx',
    'zip', 'rar', '7z', 'tar', 'gz', 'bz2',
    'swf', 'svga', 'lrc', 'tpl', 'cur',
    'exe', 'apk', 'dll', 'so', 'dylib',
    'py', 'rb', 'php', 'java', 'class', 'go', 'rs',
}

STATIC_RESOURCE_EXT = {
    '.js', '.css', '.png', '.jpg', '.jpeg', '.gif', '.ico', '.svg',
    '.webp', '.woff', '.woff2', '.ttf', '.eot', '.otf',
    '.map', '.vue', '.scss', '.less', '.sass',
    '.json', '.xml', '.txt', '.html', '.htm', '.shtml',
    '.ts', '.tsx', '.jsx', '.mjs', '.cjs',
    '.mp4', '.mp3', '.mkv', '.flv', '.avi', '.webm',
    '.pdf', '.doc', '.docx', '.xls', '.xlsx',
    '.zip', '.rar', '.7z', '.tar', '.gz',
    '.swf', '.svga', '.lrc', '.tpl', '.cur',
    '.exe', '.apk', '.dll', '.so', '.woff2',
}

KNOWN_FILE_PATTERNS = [
    re.compile(r'[.\-]min\.'),
    re.compile(r'\.bundle\.'),
    re.compile(r'\.chunk\.'),
    re.compile(r'chunk[\-.]'),
    re.compile(r'vendor[\-.]'),
    re.compile(r'polyfill', re.I),
    re.compile(r'\.[a-f0-9]{8,}\.'),
    re.compile(r'^[a-z]+-[a-f0-9]{8,}$'),
    re.compile(r'^[a-f0-9]{8,}$'),
    re.compile(r'__webpack_'),
    re.compile(r'/node_modules/'),
    re.compile(r'/@'),
    re.compile(r'^webpack/'),
    re.compile(r'\.production\.'),
    re.compile(r'\.development\.'),
    re.compile(r'runtime[\-.]'),
    re.compile(r'core[\-.]js'),
    re.compile(r'regenerator', re.I),
]

JS_OBJECT_PREFIXES = {
    'this', 'window', 'document', 'refs', 'vnode', 'props',
    'state', 'store', 'router', 'route', 'vm', 'el',
}

COMMON_JS_WORDS = {
    'data', 'info', 'rows', 'item', 'list', 'user', 'name', 'type',
    'form', 'body', 'head', 'html', 'text', 'code', 'page', 'size',
    'sort', 'file', 'path', 'host', 'port', 'href', 'link', 'node',
    'root', 'main', 'view', 'home', 'next', 'prev', 'back', 'stop',
    'done', 'fail', 'good', 'last', 'full', 'half', 'part', 'self',
    'void', 'null', 'true', 'over', 'kind', 'step', 'mode', 'flag',
    'prototype', 'constructor', 'tostring', 'valueof', 'hasownproperty',
    'apply', 'call', 'bind', 'push', 'pop', 'shift', 'unshift',
    'splice', 'slice', 'concat', 'join', 'indexof', 'foreach', 'map',
    'filter', 'reduce', 'find', 'some', 'every', 'includes', 'keys',
    'values', 'entries', 'assign', 'create', 'define', 'freeze',
    'seal', 'parse', 'stringify', 'then', 'catch', 'finally',
    'resolve', 'reject', 'length', 'key', 'set', 'get', 'has',
    'add', 'delete', 'clear', 'size', 'event', 'target', 'current',
    'source', 'origin', 'result', 'status', 'error', 'warning',
}

JS_KEYWORDS = {
    'true', 'false', 'null', 'undefined', 'if', 'else', 'for', 'while',
    'do', 'switch', 'case', 'break', 'continue', 'return', 'function',
    'var', 'let', 'const', 'new', 'this', 'typeof', 'instanceof',
    'try', 'catch', 'finally', 'throw', 'class', 'extends', 'import',
    'export', 'default', 'from', 'as', 'async', 'await', 'yield',
    'require', 'module', '__dirname', '__filename', 'process', 'console',
    'window', 'document', 'location', 'history', 'navigator',
    'length', 'constructor', 'prototype', 'call', 'apply', 'bind',
    'resolve', 'reject', 'then', 'catch', 'finally',
}

STATIC_PREFIXES = [
    '/static/', '/assets/', '/public/', '/dist/', '/build/',
    '/images/', '/img/', '/fonts/', '/font/', '/media/',
    '/scripts/', '/js/', '/css/', '/styles/', '/style/',
    '/Content/', '/Scripts/', '/Images/', '/Fonts/',
    '/node_modules/', '/webpack/', '/@vite/', '/@fs/',
]


# ============================================================
# 核心函数
# ============================================================

def _is_static_domain(domain):
    """判断是否为静态资源域名"""
    parts = domain.lower().split('.')
    tld = parts[-1]
    if tld in STATIC_TLDS:
        return True
    lower = domain.lower()
    if '.prototype.' in lower:
        return True
    for p in KNOWN_FILE_PATTERNS:
        if p.search(lower):
            return True
    # JS属性链检测
    if parts[0] in JS_OBJECT_PREFIXES:
        return True
    for seg in parts:
        if re.search(r'[a-z][A-Z]', seg):  # camelCase
            return True
        if re.match(r'^[A-Z][a-z]', seg):  # PascalCase
            return True
        if '_' in seg and re.search(r'[A-Z]', seg):  # snake_camel混合
            return True
        if len(seg) == 1:  # 单字符
            return True
        if len(seg) > 1 and re.match(r'^[A-Z0-9_]+$', seg):  # 纯大写
            return True
    if all(re.match(r'^\d+$', s) for s in parts):  # 全数字
        return True
    return False


def _is_static_uri(path):
    """判断是否为静态资源URI"""
    lower = path.lower().split('?')[0].split('#')[0]
    for ext in STATIC_RESOURCE_EXT:
        if lower.endswith(ext):
            return True
    if lower.startswith('javascript:'):
        return True
    for prefix in STATIC_PREFIXES:
        if lower.startswith(prefix):
            return True
    return False


def _filter_js_props(domains, source_text):
    """过滤JS属性访问产生的假域名"""
    result = []
    for d in domains:
        segs = d.lower().split('.')
        # 3段全是JS关键字 → data.info.rows
        if len(segs) == 3 and all(s in COMMON_JS_WORDS for s in segs):
            continue
        # 检查原文上下文
        idx = source_text.find(d)
        skip = False
        while idx != -1:
            prev = source_text[idx - 1] if idx > 0 else ''
            next_ch = source_text[idx + len(d)] if idx + len(d) < len(source_text) else ''
            if prev in ('.', '(') or next_ch in ('(', ')', '=', '.'):
                if not (prev == '.' and idx >= 4 and source_text[idx-4:idx] == 'www.'):
                    skip = True
                    break
            if re.match(r'[a-zA-Z0-9_]', prev):
                skip = True
                break
            idx = source_text.find(d, idx + 1)
        if not skip:
            result.append(d)
    return result


def extract_urls(text):
    """提取完整URL"""
    pat = re.compile(r'\b(https?://|www\.)[-A-Za-z0-9+&@#/%?=~_|!:,.;]*[-A-Za-z0-9+&@#/%=~_|]')
    return list(dict.fromkeys(pat.findall(text)))


def extract_domains(text):
    """提取域名"""
    domains = []
    urls = extract_urls(text)
    for url in urls:
        try:
            domain = urlparse(url if '://' in url else 'http://' + url).hostname
            if domain and not re.match(r'^\d+\.\d+\.\d+\.\d+$', domain) and not _is_static_domain(domain):
                domain = re.sub(r'^www\.', '', domain)
                domains.append(domain)
        except:
            pass
    # 裸域名
    bare_pat = re.compile(
        r'(?<!www\.)(?<!http://)(?<!https://)'
        r'[a-zA-Z0-9][a-zA-Z0-9-]{0,61}[a-zA-Z0-9]'
        r'(?:\.[a-zA-Z0-9][a-zA-Z0-9-]{0,61}[a-zA-Z0-9]){2,}(?!\.[a-zA-Z])'
    )
    for d in bare_pat.findall(text):
        d = re.sub(r'^www\.', '', d)
        if not re.match(r'^\d+\.\d+\.\d+\.\d+$', d) and not _is_static_domain(d):
            domains.append(d)
    domains = _filter_js_props(domains, text)
    return list(dict.fromkeys(domains))


def extract_uris(text):
    """提取API URI路径（9策略）"""
    routes = []
    seen = set()

    def add(p, source):
        if p not in seen and p.startswith('/') and '/' in p[1:] and not _is_static_uri(p):
            seen.add(p)
            routes.append({'uri': p, 'source': source})

    # A: Vue/React Router — path: "/login"
    for m in re.finditer(r'''(?:path|route|to)\s*:\s*["'](\/[^"'\s]{1,300})["']''', text, re.I):
        add(m.group(1), 'router')

    # B: redirect: "/path"
    for m in re.finditer(r'''redirect\s*:\s*["'](\/[^"'\s]{1,300})["']''', text, re.I):
        add(m.group(1), 'redirect')

    # C: url: "/path" (JS API对象)
    for m in re.finditer(r'''url\s*:\s*["'](\/[a-zA-Z][^"'\s]{2,300})["']''', text, re.I):
        add(m.group(1), 'url_obj')

    # D: <a href="/path">
    for m in re.finditer(r'''<a\s[^>]*href\s*=\s*["'](\/[^"'\s><?#]{1,300})["']''', text, re.I):
        p = m.group(1)
        if not p.startswith('javascript:'):
            add(p, 'href')

    # E: data-active="/path"
    for m in re.finditer(r'''data-active\s*=\s*["']([^"']+)["']''', text, re.I):
        for pp in m.group(1).split():
            pp = pp.strip()
            if pp.startswith('/') and '/' in pp[1:]:
                add(pp, 'data_active')

    # F: location.href = "/path"
    for m in re.finditer(r'''location\s*\.\s*(?:href|pathname|replace|assign)\s*=\s*["']([^"'\s]{1,300})["']''', text, re.I):
        p = m.group(1).split('?')[0].split('#')[0]
        add(p, 'location')

    # G: axios/fetch/$.get("/path")
    for m in re.finditer(r'''(?:axios|fetch|\$)\s*(?:\.\s*(?:get|post|put|delete|patch|getJSON)|\s*\()\s*\(\s*["'](\/[^"'\s]{2,300})["']''', text, re.I):
        add(m.group(1), 'axios_fetch')

    # H: $.ajax({url:"/path"})
    for m in re.finditer(r'''\$\s*\.\s*(?:ajax|get|post|getJSON)\s*\(\s*\{[^}]*url\s*:\s*["'](\/[^"'\s]{2,300})["']''', text, re.I):
        add(m.group(1), 'jquery')

    # I: URL中提取路径
    for url in extract_urls(text):
        try:
            path = urlparse(url if '://' in url else 'http://' + url).path
            if path and path != '/':
                add(path, 'raw_url')
        except:
            pass

    # J: 字符串字面量（先扫<script>块；无块则扫全文，适配纯.js文件）
    script_blocks = re.findall(r'<script\b[^>]*>([\s\S]*?)</script>', text, re.I)
    scan_texts = script_blocks if script_blocks else [text]
    for scan_text in scan_texts:
        for sm in re.finditer(r'''["'](\/[a-zA-Z][a-zA-Z0-9_/\-\.]{4,200})["']''', scan_text):
            p = sm.group(1)
            # 至少2级路径
            if p not in seen and not _is_static_uri(p) and len(p.split('/')) >= 3:
                seen.add(p)
                routes.append({'uri': p, 'source': 'string_literal'})

    return routes


def extract_params_for_uri(text, uri):
    """为单个URI提取上下文中的参数名"""
    params = []

    def valid_param(name):
        name = name.strip()
        if not name or len(name) > 40:
            return False
        if name.lower() in JS_KEYWORDS:
            return False
        if not re.match(r'^[a-zA-Z_$][a-zA-Z0-9_$]*$', name):
            return False
        if len(name) <= 1 and name != '_':
            return False
        if re.match(r'^_{2,}', name):
            return False
        return True

    def extract_keys(obj_str):
        result = []
        for m in re.finditer(r'''([a-zA-Z_$][a-zA-Z0-9_$]*)\s*(?::\s*(?:['"`][^'"]*['"`]|\[[^\]]*\]|\{[^}]*\}|true|false|null|undefined|[\w.$]+\(|[.\w]+)|\s*[,}])''', obj_str):
            if valid_param(m.group(1)):
                result.append(m.group(1))
        return result

    pure_uri = uri.split('?')[0].split('#')[0]

    # 截取上下文（300字符窗口）
    contexts = []
    idx = text.find(pure_uri)
    while idx != -1 and len(contexts) < 5:
        start = max(0, idx - 300)
        end = min(len(text), idx + len(pure_uri) + 300)
        contexts.append(text[start:end])
        idx = text.find(pure_uri, idx + 1)

    all_ctx = '\n---CTX---\n'.join(contexts)

    # 策略A: axios/fetch调用中的data/params对象
    escaped = re.escape(pure_uri)
    # axios.post('/api', {name, phone})
    for m in re.finditer(
        r'''(?:axios|this\.\$http|this\.http|http)\s*\.\s*(?:get|post|put|delete|patch)\s*\(\s*['"`]''' +
        escaped + r'''['"`]\s*,\s*\{([^}]+)\}''', all_ctx, re.I):
        params.extend(extract_keys(m.group(1)))

    # data/params/body对象
    for m in re.finditer(r'''(?:data|params|body|payload|query|formData|form)\s*:\s*\{([^}]+)\}''', all_ctx, re.I):
        params.extend(extract_keys(m.group(1)))

    # fetch body: JSON.stringify({...})
    for m in re.finditer(r'''body\s*:\s*JSON\s*\.\s*stringify\s*\(\s*\{([^}]+)\}\s*\)''', all_ctx, re.I):
        params.extend(extract_keys(m.group(1)))

    # 策略B: jQuery
    for m in re.finditer(
        r'''\$\s*\.\s*(?:get|post|getJSON|put|delete)\s*\(\s*['"`]''' +
        escaped + r"""['"`]\s*,\s*\{([^}]+)\}""", all_ctx, re.I):
        params.extend(extract_keys(m.group(1)))

    # 策略C: URL查询参数
    if '?' in uri:
        qs = uri.split('?')[1].split('#')[0]
        for pair in qs.split('&'):
            key = pair.split('=')[0].strip()
            if valid_param(key):
                params.append(key)

    # 策略D: 错误信息中的参数名
    for m in re.finditer(r"""['"]([a-zA-Z_][a-zA-Z0-9_]*)['"]\s*(?:不能为空|非法的|参数|必填|必选|必须|不能为)""", all_ctx):
        if valid_param(m.group(1)):
            params.append(m.group(1))
    for m in re.finditer(r"""(?:不能为空|非法的|参数|必填|必选|必须|不能为)\s*['"]([a-zA-Z_][a-zA-Z0-9_]*)['"]""", all_ctx):
        if valid_param(m.group(1)):
            params.append(m.group(1))

    return list(dict.fromkeys(params))


def extract_uri_params(text):
    """提取URI及参数（带上下文分析）"""
    routes = extract_uris(text)
    results = []
    for r in routes:
        params = extract_params_for_uri(text, r['uri'])
        if params:
            results.append(f"{r['uri']} → [{', '.join(params)}]")
        else:
            results.append(r['uri'])
    return results


# ============================================================
# 从HTML表单提取参数（最多！<input name="xxx">）
# ============================================================

def extract_html_params(text):
    """从HTML提取表单字段名"""
    params = set()

    # <input name="xxx">
    for m in re.finditer(r'''<input\s[^>]*name\s*=\s*["']([^"'\s>]+)["']''', text, re.I):
        params.add(m.group(1))
    # <select name="xxx">
    for m in re.finditer(r'''<select\s[^>]*name\s*=\s*["']([^"'\s>]+)["']''', text, re.I):
        params.add(m.group(1))
    # <textarea name="xxx">
    for m in re.finditer(r'''<textarea\s[^>]*name\s*=\s*["']([^"'\s>]+)["']''', text, re.I):
        params.add(m.group(1))
    # <button name="xxx">
    for m in re.finditer(r'''<button\s[^>]*name\s*=\s*["']([^"'\s>]+)["']''', text, re.I):
        params.add(m.group(1))
    # <form name="xxx" 或 id="xxx-form" (不直接是参数名，但可能是)
    # data-xxx 属性中的参数名
    for m in re.finditer(r'''data-(?:param|field|key|name)\s*=\s*["']([^"'\s>]+)["']''', text, re.I):
        params.add(m.group(1))
    # JSON embedded in HTML <script id="data" type="application/json">{...}</script>
    for m in re.finditer(r'''<script\s[^>]*type\s*=\s*["']application/json["'][^>]*>([\s\S]*?)</script>''', text, re.I):
        try:
            data = json.loads(m.group(1))
            _extract_json_keys(data, '', params)
        except:
            pass

    return sorted(params)


def _extract_json_keys(obj, prefix, result):
    """递归提取JSON中的key作为参数名"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            full = f'{prefix}.{k}' if prefix else k
            result.add(full)
            _extract_json_keys(v, full, result)
    elif isinstance(obj, list) and obj:
        _extract_json_keys(obj[0], f'{prefix}[]', result)


def extract_json_fields(text):
    """从JSON响应体中提取字段名（API返回的字段通常也是请求参数）"""
    params = set()

    # 尝试解析完整JSON
    try:
        data = json.loads(text)
        _extract_json_keys(data, '', params)
        return sorted(params)
    except:
        pass

    # 多行JSON对象
    for m in re.finditer(r'''\{[^{}]*"[a-zA-Z_]\w*"[^{}]*\}''', text):
        try:
            data = json.loads(m.group(0))
            _extract_json_keys(data, '', params)
        except:
            pass

    # 行内JSONP
    for m in re.finditer(r'''(?:callback|jsonp)\(([\s\S]*?)\)\s*[; \n]''', text, re.I):
        try:
            data = json.loads(m.group(1))
            _extract_json_keys(data, '', params)
        except:
            pass

    # 兜底: 直接提取双引号key名
    for m in re.finditer(r'"([a-zA-Z_]\w{1,40})"\s*:', text):
        name = m.group(1)
        if name.lower() not in ('true', 'false', 'null', 'undefined', 'errcode', 'errmsg'):
            params.add(name)

    return sorted(params)


# ============================================================
# CLI入口
# ============================================================

def cmd_extract(args):
    """提取URI"""
    text = sys.stdin.read() if not args else open(args[0], 'r', encoding='utf-8', errors='replace').read()
    routes = extract_uris(text)
    for r in routes:
        print(r['uri'])


def cmd_extract_params(args):
    """提取URI+参数"""
    text = sys.stdin.read() if not args else open(args[0], 'r', encoding='utf-8', errors='replace').read()
    results = extract_uri_params(text)
    for r in results:
        print(r)


def cmd_scan(args):
    """扫描目录下所有JS/HTML文件"""
    if not args:
        print('用法: python uri-extract.py scan <目录>')
        return
    root = args[0]
    all_routes = []
    for dirpath, _, filenames in os.walk(root):
        for f in filenames:
            if not f.endswith(('.js', '.html', '.htm', '.vue', '.ts')):
                continue
            fp = os.path.join(dirpath, f)
            try:
                text = open(fp, 'r', encoding='utf-8', errors='replace').read()
                routes = extract_uris(text)
                for r in routes:
                    all_routes.append({'file': fp, 'uri': r['uri'], 'source': r['source']})
            except:
                pass

    # 去重输出
    seen = set()
    for r in all_routes:
        key = r['uri']
        if key not in seen:
            seen.add(key)
            srcs = [x['source'] for x in all_routes if x['uri'] == key]
            print(f"{r['uri']:50s} [{','.join(dict.fromkeys(srcs))}]")


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]
    rest = sys.argv[2:]

    if cmd == 'extract':
        cmd_extract(rest)
    elif cmd == 'extract-params':
        cmd_extract_params(rest)
    elif cmd == 'scan':
        cmd_scan(rest)
    elif cmd in ('html-params', 'form-fields'):
        text = sys.stdin.read() if not rest else open(rest[0], 'r', encoding='utf-8', errors='replace').read()
        for p in extract_html_params(text):
            print(p)
        print(f'\n--- {len(extract_html_params(text))} params ---', file=sys.stderr)
    elif cmd in ('json-fields', 'response-fields'):
        text = sys.stdin.read() if not rest else open(rest[0], 'r', encoding='utf-8', errors='replace').read()
        for p in extract_json_fields(text):
            print(p)
        print(f'\n--- {len(extract_json_fields(text))} fields ---', file=sys.stderr)
    elif cmd == 'all':
        """一站式提取：URI + JS参数 + HTML表单 + JSON字段"""
        text = sys.stdin.read() if not rest else open(rest[0], 'r', encoding='utf-8', errors='replace').read()
        print('=== API路由 ===')
        for r in extract_uris(text):
            print(f'  {r["uri"]}  [{r["source"]}]')
        print(f'\n=== JS上下文参数 ===')
        for r in extract_uri_params(text):
            print(f'  {r}')
        print(f'\n=== HTML表单字段 ===')
        for p in extract_html_params(text):
            print(f'  {p}')
        print(f'\n=== JSON响应字段 ===')
        for p in extract_json_fields(text):
            print(f'  {p}')
    else:
        print(f'未知命令: {cmd}')
        print(__doc__)
