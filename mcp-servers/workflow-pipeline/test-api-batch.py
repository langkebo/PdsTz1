#!/usr/bin/env python3
"""
test-api-batch.py — API 端点批量存活探测工具

用法:
  python test-api-batch.py <host> <api_list.txt>              # 基本扫描
  python test-api-batch.py target.com swagger_apis.txt
  python test-api-batch.py target.com swagger_apis.txt --https --port 443
  python test-api-batch.py target.com swagger_apis.txt --method-only POST

功能:
  - 从 swagger_apis.txt 提取所有 API 路径
  - 批量并发测试哪些端点存活（非404）
  - 自动区分 GET/POST
  - 输出存活端点 + 响应码 + 响应体摘要
  - 直接给出可用于 curl 的命令
"""

import os, sys, re, json, ssl
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

BASE = os.path.dirname(os.path.abspath(__file__))

# 全局计数器线程安全
counter_lock = threading.Lock()
total_tested = 0


def parse_api_list(path):
    """解析 swagger_apis.txt 格式: /path [METHOD] - 描述"""
    endpoints = []
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            # 格式: /api/login [POST] - 描述
            m = re.match(r'(\/\S+?)\s+\[(\w+)\]', line)
            if m:
                path_part = m.group(1).rstrip('/')
                method = m.group(2).upper()
                if method not in ('GET', 'POST', 'PUT', 'DELETE', 'PATCH'):
                    method = 'GET'
                endpoints.append((path_part, method))

    # 去重
    seen = set()
    unique = []
    for p, m in endpoints:
        key = f'{m}:{p}'
        if key not in seen:
            seen.add(key)
            unique.append((p, m))

    return unique


def test_endpoint(host, path, method, use_https=False, port=None, timeout=5):
    """测试单个API端点是否存活"""
    proto = 'https' if use_https else 'http'
    port_str = f':{port}' if port else ''
    url = f'{proto}://{host}{port_str}{path}'

    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        data = None
        if method == 'POST':
            data = b'{}'

        req = Request(url, data=data, method=method)
        req.add_header('User-Agent', 'Mozilla/5.0')
        req.add_header('Accept', 'application/json, text/plain, */*')

        resp = urlopen(req, timeout=timeout, context=ctx)
        code = resp.status
        body = resp.read(200).decode('utf-8', errors='replace')[:100]

        # 判断是否存活（非404/非框架错误）
        is_alive = code != 404 and '找不到与请求 URI' not in body

        return {
            'url': url,
            'method': method,
            'code': code,
            'alive': is_alive,
            'body': body.strip()[:80],
        }

    except HTTPError as e:
        code = e.code
        body = ''
        try:
            body = e.read(100).decode('utf-8', errors='replace')[:80]
        except:
            pass
        is_alive = code != 404 and code != 405 and '找不到与请求 URI' not in body
        return {
            'url': url,
            'method': method,
            'code': code,
            'alive': is_alive,
            'body': body.strip()[:80],
        }
    except URLError as e:
        return {
            'url': url,
            'method': method,
            'code': 0,
            'alive': False,
            'body': str(e.reason)[:80],
        }
    except Exception as e:
        return {
            'url': url,
            'method': method,
            'code': -1,
            'alive': False,
            'body': str(e)[:80],
        }


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    host = sys.argv[1].strip()
    api_list_path = sys.argv[2].strip()

    # 命令行选项
    use_https = '--https' in sys.argv
    port = None
    method_filter = None
    for i, a in enumerate(sys.argv[1:]):
        if a == '--port' and i + 2 < len(sys.argv):
            port = int(sys.argv[i + 2])
        if a == '--method-only' and i + 2 < len(sys.argv):
            method_filter = sys.argv[i + 2].upper()

    max_workers = int(sys.argv[sys.argv.index('--threads') + 1]
                       if '--threads' in sys.argv else '20')

    # 解析API列表
    if not os.path.exists(api_list_path):
        # 尝试在BASE目录下查找
        alt_path = os.path.join(BASE, api_list_path)
        if os.path.exists(alt_path):
            api_list_path = alt_path
        else:
            print(f'[ERROR] API列表文件不存在: {api_list_path}')
            sys.exit(1)

    endpoints = parse_api_list(api_list_path)
    if not endpoints:
        print(f'[ERROR] 未解析到API端点')
        sys.exit(1)

    # 快速模式：只测试登录/注册/授权/上传相关端点
    if '--quick' in sys.argv:
        keywords = ['login', 'register', 'auth', 'token', 'upload', 'verify',
                     'Login', 'Register', 'Auth', 'Token', 'Upload', 'Verify',
                     'GetToken', 'CreateToken', 'CheckLogin', 'UserLogin', 'SendSms']
        filtered = [(p, m) for p, m in endpoints
                     if any(k in p or k in m for k in keywords)]
        if filtered:
            endpoints = filtered
            print(f'  [快速模式] 筛选到 {len(endpoints)} 个认证/上传相关端点')
        else:
            print(f'  [快速模式] 关键词过滤为空，回退全量')

    # 过滤方法
    if method_filter:
        endpoints = [(p, m) for p, m in endpoints if m == method_filter]

    print(f'{"=" * 60}')
    print(f'  API 存活探测')
    print(f'  目标: {host}')
    print(f'  {"HTTPS" if use_https else "HTTP"}{" :"+str(port) if port else ""}')
    print(f'  API端点数: {len(endpoints)}')
    print(f'  并发: {max_workers}')
    print(f'{"=" * 60}')

    global total_tested
    alive_endpoints = []

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {}
        for path, method in endpoints:
            fut = executor.submit(
                test_endpoint, host, path, method, use_https, port
            )
            futures[fut] = (path, method)

        for fut in as_completed(futures):
            path, method = futures[fut]
            with counter_lock:
                total_tested += 1
                count = total_tested
                total = len(endpoints)

            try:
                result = fut.result()
                if result['alive']:
                    alive_endpoints.append(result)
                    print(f'\n[LIVE] {result["method"]:4s} {result["code"]} {result["url"]}')
                    if result['body']:
                        print(f'       body: {result["body"][:80]}')
                else:
                    # 每50个非存活打一个点表示进度
                    if count % 50 == 0:
                        print(f'.', end='', flush=True)
            except Exception as e:
                pass

            sys.stdout.write(f'\r  进度: {count}/{total}')
            sys.stdout.flush()

    print(f'\n{"=" * 60}')
    print(f'  完成! 存活: {len(alive_endpoints)} / {len(endpoints)}')
    print(f'{"=" * 60}')

    # 输出存活端点
    if alive_endpoints:
        print(f'\n{"=" * 60}')
        print(f'  存活端点列表')
        print(f'{"=" * 60}')
        for ep in sorted(alive_endpoints, key=lambda x: x['url']):
            print(f'  {ep["method"]:4s} {ep["code"]} {ep["url"]}')
            if ep['body']:
                print(f'  → {ep["body"]}')

        # 输出到文件
        out_path = os.path.join(BASE, f'{host}_alive_apis.txt')
        with open(out_path, 'w', encoding='utf-8') as f:
            f.write(f'Alive APIs for {host}\n')
            f.write(f'Total: {len(alive_endpoints)} / {len(endpoints)}\n\n')
            for ep in sorted(alive_endpoints, key=lambda x: x['code']):
                f.write(f'{ep["method"]:4s} {ep["code"]} {ep["url"]}\n')
                if ep['body']:
                    f.write(f'       {ep["body"]}\n')

        print(f'\n[OK] 存活端点已保存: {out_path}')


if __name__ == '__main__':
    main()
