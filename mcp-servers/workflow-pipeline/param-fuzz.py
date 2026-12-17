#!/usr/bin/env python3
"""
param-fuzz.py — API 参数批量模糊测试（v2）

核心理念：批量全上，不一个一个测。

策略:
  Batch: 一次请求带所有高SQLi概率参数 → 对比基线 → 有差异才二分定位
  优先级: 按SQLi概率排序（id > sort > orderBy > page > limit > ...）

用法:
  # 单端点批量fuzz（推荐）
  python param-fuzz.py https://target/api/user

  # 批量扫描API列表
  python param-fuzz.py scan apis.txt

  # 指定方法+请求体
  python param-fuzz.py https://target/api/login --method POST --json-body '{}'

  # 加载行业参数词典
  python param-fuzz.py https://target/api/user --dict C:/Users/Administrator/AppData/Roaming/dsh-desktop/harness/mcp/desworkflow/dicts/Web-参数Fuzz全字典.md

输出:
  /api/user → [id, page, sort, status]  ← 确认有效的参数
"""

import os, sys, re, json, ssl, hashlib
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlparse, quote
from urllib.error import URLError, HTTPError
from concurrent.futures import ThreadPoolExecutor, as_completed

# ============================================================
# SQLi 概率分级参数
# ============================================================
PARAMS_HIGH_SQLI = [
    'id', 'uid', 'uuid', 'pid', 'cid', 'sid', 'eid', 'rid',
    'ids', 'id[]',
    'sort', 'order', 'orderBy', 'order_by', 'orderby',
    'field', 'fields', 'select',
    'page', 'limit', 'offset', 'pageSize', 'page_size',
    'type', 'types', 'category',
    'status', 'state',
    'name', 'username', 'account', 'title',
    'code', 'codeId',
    'parentId', 'parent_id',
    'roleId', 'role_id',
    'userId', 'user_id',
    'productId', 'product_id',
    'orderId', 'order_id',
    'itemId', 'item_id',
    'groupId', 'group_id',
    'key', 'keys',
    'value', 'values',
    'tab', 'mode',
    'year', 'month', 'day',
    'start', 'end',
    'callback',
    'lang', 'locale',
    'format',
    'ajax',
    'timestamp',
]

PARAMS_MEDIUM_SQLI = [
    'keyword', 'keywords', 'search', 'q', 'query', 'text',
    'content', 'description', 'remark', 'memo',
    'token', 'access_token', 'api_key', 'apikey',
    'date', 'startDate', 'start_date', 'endDate', 'end_date',
    'dir', 'direction', 'sortDir', 'sort_dir',
    'include', 'exclude', 'expand',
    'only', 'except',
    'count', 'total',
    'pageNum', 'page_num', 'pageNo', 'page_no', 'pageNumber', 'page_number',
    'perPage', 'per_page', 'perpage',
    'startRow', 'endRow', 'firstResult', 'maxResults',
    'method', 'action', 'operation', 'cmd', 'command',
    'func', 'function', 'do', 'op',
    'source', 'target',
    'url', 'path', 'redirect', 'returnUrl', 'return_url',
    'to', 'from',
    'msg', 'message',
    'errmsg',
    'result', 'results',
    'data', 'info', 'list',
    'totalCount', 'total_count',
    'pages',
    'currentPage', 'current_page',
    'rows',
    'item', 'items',
    'size',
    'file', 'files', 'upload', 'image', 'img',
    'download', 'attachment',
    'categoryId', 'category_id',
    'tag', 'tags', 'label',
    'publish', 'published',
    'enable', 'enabled', 'disable', 'disabled',
    'lock', 'locked',
    'delete', 'deleted',
    'show', 'hide',
    'visible', 'hidden',
    'new', 'old',
    'current', 'last',
    'next', 'prev', 'previous',
    'max', 'min', 'avg', 'sum',
    'count',
    'top', 'bottom',
    'index',
    'load',
    'init',
    'ready',
    'complete',
    'success',
    'fail', 'failure',
    'error',
    'warning',
    'info',
    'debug',
    'log',
    'level',
    'version',
    'env',
    'host',
    'port',
    'ip',
    'device',
    'platform',
    'app', 'appId', 'app_id',
    'clientId', 'client_id',
    'sessionId', 'session_id',
    'ticket',
    'nonce',
    'sign',
    'signature',
]

# 行业参数（从para目录加载后会合并到这里）
INDUSTRY_PARAMS = []


def load_para_dict(path):
    """从 Web-参数Fuzz全字典.md 提取参数名（支持代码块和行内两种格式）"""
    if not os.path.exists(path):
        return []
    params = []

    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        text = f.read()

    # 策略1: 代码块中的参数 (``` ... ```)
    in_code = False
    for line in text.split('\n'):
        line_stripped = line.strip()
        if line_stripped.startswith('```'):
            in_code = not in_code
            continue
        if in_code and line_stripped and not line_stripped.startswith('#'):
            # 代码块中的每一行可能是一个参数名
            for name in line_stripped.split():
                name = name.strip().strip(',').strip(';')
                if re.match(r'^[a-zA-Z_]\w{0,50}$', name) and not name[0].isdigit():
                    params.append(name)

    # 策略2: 行内反引号 `param`
    for m in re.finditer(r'`([a-zA-Z_]\w{1,50})`', text):
        p = m.group(1)
        params.append(p)

    # 去重
    skip_words = {'true', 'false', 'null', 'undefined', 'int', 'string', 'bool',
                  'get', 'post', 'put', 'delete', 'patch', 'head', 'options',
                  'if', 'else', 'for', 'while', 'return', 'function', 'var',
                  'let', 'const', 'class', 'new', 'this', 'import', 'export'}
    seen = set()
    result = []
    for p in params:
        p_clean = p.strip()
        if p_clean and p_clean not in seen and p_clean.lower() not in skip_words:
            seen.add(p_clean)
            result.append(p_clean)
    return result


class ParamFuzzer:
    def __init__(self, base_url, method='GET', json_body=None, headers=None,
                 concurrency=20, timeout=3, para_dict_path=None):
        self.base_url = base_url.rstrip('/')
        self.method = method.upper()
        self.json_body = json_body
        self.headers = headers or {}
        self.concurrency = concurrency
        self.timeout = timeout

        # 构建参数池（含行业参数）
        self.params = list(PARAMS_HIGH_SQLI) + list(PARAMS_MEDIUM_SQLI) + list(INDUSTRY_PARAMS)
        if para_dict_path:
            extra = load_para_dict(para_dict_path)
            # 合并行业参数（去重）
            existing = set(self.params)
            for p in extra:
                if p not in existing:
                    self.params.append(p)

        self.ctx = ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE

    def _fetch(self, url, data=None, timeout=None):
        t = timeout or self.timeout
        try:
            req = Request(url, data=data, method=self.method)
            req.add_header('User-Agent', 'Mozilla/5.0')
            req.add_header('Accept', 'application/json, text/plain, */*')
            for k, v in self.headers.items():
                req.add_header(k, v)
            if data and self.json_body is not None:
                req.add_header('Content-Type', 'application/json')
            elif data:
                req.add_header('Content-Type', 'application/x-www-form-urlencoded')

            resp = urlopen(req, timeout=t, context=self.ctx)
            body = resp.read(2000).decode('utf-8', errors='replace')
            return body, resp.status
        except HTTPError as e:
            body = ''
            try:
                body = e.read(1000).decode('utf-8', errors='replace')
            except:
                pass
            return body, e.code
        except Exception as e:
            return str(e), -1

    def _body_hash(self, body):
        """响应体哈希，用于对比 - 尽可能剥离动态内容"""
        sig = body[:1000] + f'|len={len(body)}'
        # UUID格式: 8-4-4-4-12
        sig = re.sub(r'[0-9a-f]{8}[-_][0-9a-f]{4}[-_][0-9a-f]{4}[-_][0-9a-f]{4}[-_][0-9a-f]{12}', '<UUID>', sig, flags=re.I)
        # request id / requestId 等后的值
        sig = re.sub(r'(request[_ ]?id|requestId|traceid|traceId|msgId|nonce)[=:]\s*["\']?[^"\'&\s,}]+', '', sig, flags=re.I)
        # 时间戳
        sig = re.sub(r'\b\d{10}\b', '', sig)
        sig = re.sub(r'\b\d{13}\b', '', sig)
        # 纯hex串
        sig = re.sub(r'[a-f0-9]{16,}', '', sig)
        # 服务器标识
        sig = re.sub(r'"server"\s*:\s*"[^"]+"', '', sig, flags=re.I)
        sig = re.sub(r'"date"\s*:\s*"[^"]+"', '', sig, flags=re.I)
        return hashlib.md5(sig.encode()).hexdigest()[:16]

    def batch_test(self):
        """批量测试：一次请求带所有参数 vs 基线"""
        result = {
            'base_url': self.base_url,
            'alive': False,
            'accepted_params': [],
            'error': None,
        }

        # Step 1: 基线请求
        base_url = self.base_url
        if self.method == 'GET':
            baseline = f'{base_url}?_debug_=1'
            base_data = None
        elif self.json_body is not None:
            baseline = base_url
            base_data = self.json_body.encode() if isinstance(self.json_body, str) else self.json_body
        else:
            baseline = base_url
            base_data = b'dummy=1'

        body_baseline, code_baseline = self._fetch(baseline, base_data)
        hash_baseline = self._body_hash(body_baseline)
        print(f'  [基线] {code_baseline} hash={hash_baseline}')

        # Step 2: 按SQLi概率分批
        # 第一批：高SQLi参数（最有可能产生注入的点）
        # 第二批：中SQLi参数
        # 第三批：行业参数
        batches = [
            ('high', PARAMS_HIGH_SQLI),
            ('medium', PARAMS_MEDIUM_SQLI),
        ]

        # 行业参数作为第三批
        high_set = set(PARAMS_HIGH_SQLI)
        med_set = set(PARAMS_MEDIUM_SQLI)
        industry_params = [p for p in self.params
                          if p not in high_set and p not in med_set]
        if industry_params:
            batches.append(('industry', industry_params))

        all_accepted = []

        for batch_name, batch_params in batches:
            if not batch_params:
                continue

            # 分批内再切块
            chunk_size = 30
            for i in range(0, len(batch_params), chunk_size):
                chunk = batch_params[i:i + chunk_size]
                if self.method == 'GET':
                    qs = '&'.join([f'{quote(p)}=1' for p in chunk])
                    test_url = f'{base_url}?{qs}'
                    data = None
                else:
                    test_url = base_url
                    if self.json_body is not None:
                        # JSON：合并参数到body
                        try:
                            body_data = json.loads(self.json_body)
                        except:
                            body_data = {}
                        for p in chunk:
                            body_data[p] = '1'
                        data = json.dumps(body_data).encode()
                    else:
                        data = '&'.join([f'{p}=1' for p in chunk]).encode()

                body_test, code_test = self._fetch(test_url, data)
                hash_test = self._body_hash(body_test)

                # 差异判断
                if hash_test != hash_baseline or code_test != code_baseline:
                    # 有差异！这块参数至少有一个有效
                    # 二分查找具体哪个
                    accepted = self._binary_search(chunk, 0, len(chunk) - 1,
                                                   base_url, hash_baseline, code_baseline)
                    all_accepted.extend(accepted)

        result['accepted_params'] = all_accepted
        result['alive'] = len(all_accepted) > 0

        return result

    def _binary_search(self, params, start, end, base_url, hash_base, code_base):
        """二分查找哪个参数有效"""
        if start > end:
            return []
        if start == end:
            # 单个参数测试
            p = params[start]
            if self.method == 'GET':
                url = f'{base_url}?{p}=1'
                data = None
            else:
                url = base_url
                if self.json_body is not None:
                    data = json.dumps({p: '1'}).encode()
                else:
                    data = f'{p}=1'.encode()

            body, code = self._fetch(url, data)
            h = self._body_hash(body)
            if h != hash_base or code != code_base:
                return [p]
            return []

        # 二分
        mid = (start + end) // 2
        left_slice = params[start:mid + 1]

        # 测试左半块
        if self.method == 'GET':
            qs = '&'.join([f'{quote(p)}=1' for p in left_slice])
            url = f'{base_url}?{qs}'
            data = None
        else:
            url = base_url
            if self.json_body is not None:
                try:
                    body_data = json.loads(self.json_body)
                except:
                    body_data = {}
                for p in left_slice:
                    body_data[p] = '1'
                data = json.dumps(body_data).encode()
            else:
                data = '&'.join([f'{p}=1' for p in left_slice]).encode()

        body, code = self._fetch(url, data)
        h = self._body_hash(body)
        left_hit = (h != hash_base or code != code_base)

        # 递归
        result = []
        if left_hit:
            result.extend(self._binary_search(params, start, mid,
                                              base_url, hash_base, code_base))

        # 右半块
        right_hit = None
        if mid + 1 <= end:
            right_slice = params[mid + 1:end + 1]
            if self.method == 'GET':
                qs = '&'.join([f'{quote(p)}=1' for p in right_slice])
                url = f'{base_url}?{qs}'
                data = None
            else:
                url = base_url
                if self.json_body is not None:
                    try:
                        body_data = json.loads(self.json_body)
                    except:
                        body_data = {}
                    for p in right_slice:
                        body_data[p] = '1'
                    data = json.dumps(body_data).encode()
                else:
                    data = '&'.join([f'{p}=1' for p in right_slice]).encode()

            body, code = self._fetch(url, data)
            h = self._body_hash(body)
            right_hit = (h != hash_base or code != code_base)

        if right_hit:
            result.extend(self._binary_search(params, mid + 1, end,
                                              base_url, hash_base, code_base))

        return result


def fuzz_endpoint(url, method='GET', json_body=None, headers=None,
                  concurrency=20, timeout=3, para_dict=None):
    """fuzz单个端点"""
    print(f'\n[param-fuzz] {url}')
    print(f'  Method: {method}')
    print(f'  参数池: {len(PARAMS_HIGH_SQLI)}高优先 + {len(PARAMS_MEDIUM_SQLI)}中优先'
          f' + {len(INDUSTRY_PARAMS)}行业')

    fuzzer = ParamFuzzer(url, method, json_body, headers, concurrency, timeout, para_dict)
    result = fuzzer.batch_test()

    accepted = result['accepted_params']
    if accepted:
        print(f'  有效参数 ({len(accepted)}): {", ".join(accepted)}')
        # 按SQLi概率排序输出
        high_found = [p for p in accepted if p in PARAMS_HIGH_SQLI]
        med_found = [p for p in accepted if p in PARAMS_MEDIUM_SQLI]
        other = [p for p in accepted if p not in PARAMS_HIGH_SQLI and p not in PARAMS_MEDIUM_SQLI]
        print(f'    [高优先] {", ".join(high_found)}' if high_found else '')
        print(f'    [中优先] {", ".join(med_found)}' if med_found else '')
        print(f'    [行业字典] {", ".join(other)}' if other else '')
    else:
        print(f'  未发现有效参数')

    return result


def scan_file(api_file, method='GET', json_body=None, concurrency=10, timeout=3, para_dict=None):
    """批量扫描API列表"""
    apis = []
    with open(api_file, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                if '→' in line:
                    line = line.split('→')[0].strip()
                if line.startswith('http'):
                    apis.append(line)

    print(f'\n[param-fuzz] 批量扫描 {len(apis)} 个端点')
    print(f'{"=" * 55}')

    all_results = []
    for api in apis:
        r = fuzz_endpoint(api, method, json_body, concurrency=concurrency,
                          timeout=timeout, para_dict=para_dict)
        all_results.append(r)

    # 汇总
    print(f'\n{"=" * 55}')
    print(f'  汇总')
    print(f'{"=" * 55}')
    for r in all_results:
        if r['accepted_params']:
            print(f'  {r["base_url"]} → [{", ".join(r["accepted_params"])}]')

    # 保存
    out_path = api_file.replace('.txt', '_param_result.txt')
    with open(out_path, 'w', encoding='utf-8') as f:
        for r in all_results:
            f.write(f'{r["base_url"]}\n')
            if r['accepted_params']:
                f.write(f'  accepted: {json.dumps(r["accepted_params"])}\n')
            else:
                f.write(f'  accepted: []\n')
    print(f'\n[OK] 结果保存: {out_path}')


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(description='API参数批量模糊测试(v2)')
    ap.add_argument('target', help='API URL 或 scan 命令')
    ap.add_argument('--method', default='GET', help='HTTP方法')
    ap.add_argument('--json-body', default=None, help='JSON请求体模板')
    ap.add_argument('--concurrent', type=int, default=10, help='并发数')
    ap.add_argument('--timeout', type=int, default=3, help='超时秒数')
    ap.add_argument('--dict', default='', help='行业参数词典路径')
    ap.add_argument('--high-only', action='store_true',
                    help='仅测试高SQLi概率参数（最快）')
    args = ap.parse_args()

    # 加载行业词典
    industry_params_loaded = []
    if args.dict:
        loaded = load_para_dict(args.dict)
        industry_params_loaded = loaded
        print(f'[param-fuzz] 加载 {len(loaded)} 个行业参数 (来自 {args.dict})')
    else:
        # 默认只从para目录加载前200个高频参数 (2026-08-26 路径同步到本机, 字典缺失时回退内建参数)
        default_dict = r'C:\Users\Administrator\AppData\Roaming\dsh-desktop\harness\mcp\desworkflow\dicts\Web-参数Fuzz全字典.md'
        if os.path.exists(default_dict):
            loaded = load_para_dict(default_dict)
            industry_params_loaded = loaded[:500]  # 只取前500
            print(f'[param-fuzz] 加载 {len(industry_params_loaded)} 个行业参数 (默认词典前500)')

    # 如果 --high-only，清空中低优先级参数
    if args.high_only:
        PARAMS_MEDIUM_SQLI.clear()
        industry_params_loaded = []
        print('[param-fuzz] 仅测试高SQLi概率参数')

    # 设置全局行业参数
    globals()['INDUSTRY_PARAMS'] = industry_params_loaded

    if args.target == 'scan':
        rest = sys.argv[sys.argv.index('scan') + 1]
        scan_file(rest, args.method, args.json_body, args.concurrent, args.timeout, args.dict)
    else:
        fuzz_endpoint(args.target, args.method, args.json_body,
                      concurrency=args.concurrent, timeout=args.timeout,
                      para_dict=args.dict if args.dict else '')
