#!/usr/bin/env python3
"""
fetch-js.py — 智能 JS 发现与下载工具

从目标网站发现并下载所有 JS 文件，支持 Webpack/Vite/React/Vue/Nuxt 等框架。

用法:
  python fetch-js.py http://example.com                  # 发现并下载
  python fetch-js.py http://example.com --dir ./output    # 指定输出目录
  python fetch-js.py http://example.com --dry-run         # 只看不下载
  python fetch-js.py http://example.com --recurse 2       # 递归深度(默认1)
  python fetch-js.py http://example.com --sourcemap       # 尝试下载 .map 文件
  python fetch-js.py http://example.com --stats           # 只统计不下载

流程:
  1. 抓HTML → 提取所有 script/link[rel=preload]/modulepreload
  2. 扫描内联 script 中的 import()/require() 调用
  3. 下载JS → 递归扫描 import/require 引用
  4. 识别 Webpack/Vite 运行时 chunk 列表
"""

import os, sys, re, ssl, json
from urllib.request import Request, urlopen
from urllib.parse import urljoin, urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import deque

# ============================================================
# 配置
# ============================================================
STATIC_PREFIXES = [
    '/static/', '/assets/', '/public/', '/dist/', '/build/',
    '/images/', '/img/', '/fonts/', '/font/', '/media/',
    '/Content/', '/Scripts/', '/node_modules/',
]
STATIC_EXTS = ('.js', '.mjs', '.cjs', '.jsx', '.tsx', '.ts', '.vue', '.map')
# 框架特有的 chunk 检索模式
FRAMEWORK_CHUNK_PATTERNS = [
    # Webpack: __webpack_require__ + chunk id
    re.compile(r'__webpack_require__\.\w+\s*\(\s*["\']([^"\']+)["\']\s*\)'),
    re.compile(r'n\.exports\s*=\s*["\']([^"\']+)["\']'),
    re.compile(r'JSONP\s*\(\s*["\']([^"\']+)["\']'),
    # Vite: import("./xxx.js")
    re.compile(r'''import\s*\(\s*["'](\.[^"']+\.(?:js|mjs|vue|tsx|jsx))["']\s*\)'''),
    re.compile(r'''import\s*\(\s*["']([^"']+)["']\s*\)'''),
    # require.ensure (Webpack legacy)
    re.compile(r'''require\.ensure\s*\(\s*\[[^\]]*["']([^"']+)["']'''),
    re.compile(r'''require\s*\(\s*["'](\.[^"']+\.(?:js|mjs|jsx))["']\s*\)'''),
    # Webpack module map (JSON-like)
    re.compile(r'["\']([^"\']+\.(?:js|mjs))["\']:\s*function'),
]


def _is_js_url(url):
    """判断 URL 是否为 JS 资源"""
    p = urlparse(url)
    path = p.path.lower()
    if path.endswith(STATIC_EXTS):
        return True
    # 无扩展名但路径看起来像 chunk (如 /assets/abc123)
    if not path.endswith(('/')) and '.' not in path.split('/')[-1]:
        return True
    return False


def _resolve_url(base, href):
    """解析相对URL为绝对URL"""
    href = href.strip()
    if not href or href.startswith('#') or href.startswith('javascript:'):
        return None
    return urljoin(base, href)


def _fetch(url, timeout=10):
    """带证书忽略的下载"""
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = Request(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
            'Accept': '*/*',
        })
        resp = urlopen(req, timeout=timeout, context=ctx)
        body = resp.read()
        ctype = resp.headers.get('Content-Type', '')
        return body, ctype
    except Exception as e:
        return None, str(e)


class JsDiscoverer:
    def __init__(self, url, output_dir, max_depth=1, try_sourcemap=False, dry_run=False, routes_file=None, crawl_depth=0):
        self.base_url = url.rstrip('/')
        self.output_dir = output_dir
        self.max_depth = max_depth
        self.crawl_depth = crawl_depth  # HTML页面爬取深度(0=不爬)
        self.try_sourcemap = try_sourcemap
        self.dry_run = dry_run
        self.found = {}       # url → path (relative)
        self.queued = set()   # 已入队的 URL（含JS和HTML页面）
        self.errors = []
        self.base_domain = urlparse(url).netloc
        self.base_scheme = urlparse(url).scheme or 'http'
        self.seen_html_pages = set()  # 已提取过JS的HTML页面
        self.routes_file = routes_file  # route-scan输出文件

    def _save(self, url, content, ext=None):
        if self.dry_run:
            return
        p = urlparse(url)
        path = p.path.lstrip('/')
        if not path:
            path = f'index.{ext or "js"}'
        if p.query:
            path = path.replace('?', '_').replace('&', '_').replace('=', '_')
        path = path.replace('/', os.sep)
        full_path = os.path.join(self.output_dir, path)
        os.makedirs(os.path.dirname(full_path), exist_ok=True)
        try:
            if isinstance(content, bytes):
                with open(full_path, 'wb') as f:
                    f.write(content)
            else:
                with open(full_path, 'w', encoding='utf-8') as f:
                    f.write(content)
        except Exception as e:
            self.errors.append((url, str(e)))

    def extract_js_urls_from_html(self, html, base_url):
        """从HTML中发现JS文件URL"""
        urls = set()
        # <script src="...">
        for m in re.finditer(r'''<script\s[^>]*src\s*=\s*["']([^"']+)["']''', html, re.I):
            resolved = _resolve_url(base_url, m.group(1))
            if resolved and _is_js_url(resolved):
                urls.add(resolved)
        # <link rel="preload" as="script" href="...">
        for m in re.finditer(r'''<link\s[^>]*as\s*=\s*["']script["'][^>]*href\s*=\s*["']([^"']+)["']''', html, re.I):
            resolved = _resolve_url(base_url, m.group(1))
            if resolved:
                urls.add(resolved)
        # <link rel="modulepreload" href="...">
        for m in re.finditer(r'''<link\s[^>]*rel\s*=\s*["']modulepreload["'][^>]*href\s*=\s*["']([^"']+)["']''', html, re.I):
            resolved = _resolve_url(base_url, m.group(1))
            if resolved:
                urls.add(resolved)
        # <link rel="prefetch" as="script" href="...">
        for m in re.finditer(r'''<link\s[^>]*rel\s*=\s*["']prefetch["'][^>]*href\s*=\s*["']([^"']+)["']''', html, re.I):
            resolved = _resolve_url(base_url, m.group(1))
            if resolved and _is_js_url(resolved):
                urls.add(resolved)
        # Inline <script>中的 import() 调用
        for m in re.finditer(r'''<script\b[^>]*>([\s\S]*?)</script>''', html, re.I):
            inline_content = m.group(1)
            for pattern in FRAMEWORK_CHUNK_PATTERNS:
                for pm in pattern.finditer(inline_content):
                    resolved = _resolve_url(base_url, pm.group(1))
                    if resolved and resolved not in urls and self.base_domain in resolved:
                        urls.add(resolved)
        return urls

    def extract_links_from_html(self, html, base_url):
        """从HTML中发现同源页面链接（爬虫用）"""
        links = set()
        for m in re.finditer(r'''<a\s[^>]*href\s*=\s*["']([^"']+)["']''', html, re.I):
            resolved = _resolve_url(base_url, m.group(1))
            if not resolved:
                continue
            # 只保留同域名链接
            if self.base_domain not in urlparse(resolved).netloc:
                continue
            # 跳过静态资源
            p = urlparse(resolved).path.lower()
            skip_exts = ('.js', '.css', '.png', '.jpg', '.jpeg', '.gif', '.svg',
                        '.ico', '.woff', '.woff2', '.ttf', '.eot', '.pdf',
                        '.zip', '.rar', '.gz', '.tar', '.exe', '.msi')
            if any(p.endswith(e) for e in skip_exts):
                continue
            # 跳过锚点/空路径
            if resolved.endswith('#') or resolved == base_url:
                continue
            # 跳过退出/注销等明显无JS的页面
            skip_keywords = ['logout', 'signout', 'sign-out', 'exit', 'esc']
            if any(k in resolved.lower() for k in skip_keywords):
                continue
            links.add(resolved)
        return links

    def extract_js_from_js(self, js_content, base_url):
        """从JS内容中发现引用的JS文件"""
        urls = set()
        for pattern in FRAMEWORK_CHUNK_PATTERNS:
            for m in pattern.finditer(js_content.decode('utf-8', errors='replace')):
                ref = m.group(1).strip()
                if not ref:
                    continue
                resolved = _resolve_url(base_url, ref)
                if resolved and _is_js_url(resolved) and self.base_domain in resolved:
                    urls.add(resolved)
        # Webpack runtime chunk mapping: {"id": "./path/to/chunk.js"}
        # 形如 модуль.id: function(e, t, n) { ... }
        for m in re.finditer(r'''["']([^"']+\.(?:js|mjs))["']:\s*function\b''', js_content.decode('utf-8', errors='replace')):
            resolved = _resolve_url(base_url, m.group(1))
            if resolved and self.base_domain in resolved:
                urls.add(resolved)
        return urls

    def run(self):
        print(f'[fetch-js] 目标: {self.base_url}')
        print(f'[fetch-js] 最大递归深度: {self.max_depth}')
        print(f'[fetch-js] 输出目录: {self.output_dir or "(dry-run)"}')
        print('=' * 55)

        # Step 1: 下载首页HTML
        html_data, err = _fetch(self.base_url)
        if html_data is None:
            print(f'[ERROR] 下载首页失败: {err}')
            return
        html_str = html_data.decode('utf-8', errors='replace')
        print(f'[OK] HTML 下载成功 ({len(html_data)} bytes)')

        # 保存HTML
        if self.output_dir:
            self._save(self.base_url, html_data, 'html')

        # Step 2: 页面爬虫 — 发现更多页面，提取JS
        queue = deque()       # JS下载队列
        depth = {}            # 各URL深度
        found_any = False
        page_queue = deque()
        page_depth = {self.base_url: 0}
        page_crawled = set()

        # ★★★ 修复：先提取首页本身的 script src ★★★
        homepage_js = self.extract_js_urls_from_html(html_str, self.base_url)
        for js_url in homepage_js:
            if js_url not in self.queued:
                self.queued.add(js_url)
                depth[js_url] = 0
                queue.append((js_url, 0))

        if self.crawl_depth > 0:
            # 再从首页发现链接
            links = self.extract_links_from_html(html_str, self.base_url)
            for link in links:
                if link not in page_crawled:
                    page_crawled.add(link)
                    page_depth[link] = 0
                    page_queue.append((link, 0))
            print(f'[crawl] 首页发现 {len(links)} 个同源页面链接')

            # 爬取页面 → 提JS
            crawled_count = 0
            while page_queue:
                page_url, d = page_queue.popleft()
                if d >= self.crawl_depth:
                    continue

                print(f'  [page{"→" * (d + 1)}] {page_url}')
                page_html, err = _fetch(page_url, timeout=5)
                if page_html is None:
                    continue

                # 保存HTML
                if self.output_dir:
                    self._save(page_url, page_html, 'html')

                crawled_count += 1
                page_str = page_html.decode('utf-8', errors='replace')
                self.seen_html_pages.add(page_url)

                # 从此页面提取JS
                new_js = self.extract_js_urls_from_html(page_str, page_url)
                for js_url in new_js:
                    if js_url not in self.queued:
                        self.queued.add(js_url)
                        depth[js_url] = 0
                        queue.append((js_url, 0))

                # 递归发现更深页面
                if d + 1 < self.crawl_depth:
                    sub_links = self.extract_links_from_html(page_str, page_url)
                    for link in sub_links:
                        link_clean = link.rstrip('/') or link
                        if link_clean not in page_crawled:
                            page_crawled.add(link_clean)
                            page_depth[link_clean] = d + 1
                            page_queue.append((link_clean, d + 1))

            print(f'[crawl] 共爬取 {crawled_count} 个页面，发现 {len(self.queued)} 个JS')

        # Step 3: BFS递归下载JS
        with ThreadPoolExecutor(max_workers=10) as ex:
            while queue:
                url, d = queue.popleft()
                if d > self.max_depth:
                    continue
                if url in self.found:
                    continue

                print(f'  [{"→" * (d + 1)}] {url}')
                content, err = _fetch(url)
                if content is None:
                    self.errors.append((url, err))
                    print(f'      FAIL: {err[:60]}')
                    continue

                self.found[url] = True
                found_any = True

                if not self.dry_run:
                    self._save(url, content)

                # 递归扫描JS内容中的引用
                if d < self.max_depth:
                    refs = self.extract_js_from_js(content, url)
                    for ref in refs:
                        if ref not in self.queued:
                            self.queued.add(ref)
                            depth[ref] = d + 1
                            queue.append((ref, d + 1))

        # Step 3: 尝试发现 chunk 列表
        if self.found:
            self._detect_webpack_chunks()

        # Step 4: sourcemap
        if self.try_sourcemap and found_any:
            self._try_sourcemaps()

        # 输出统计
        print(f'\n{"=" * 55}')
        print(f'  JS 文件发现: {len(self.found)}')
        print(f'  下载失败: {len(self.errors)}')
        # Step 5: 如果提供了routes-file，扫每个路由的JS
        if self.routes_file and os.path.exists(self.routes_file):
            self._scan_routes_from_file()

        if not found_any and not self.routes_file:
            print(f'  警告: 未发现任何 JS 文件')

    def _scan_routes_from_file(self):
        """从route-scan输出文件加载路由，扫每个路由的JS"""
        print(f'\n[route-scan] 加载路由文件: {self.routes_file}')
        routes = []
        with open(self.routes_file, 'r', encoding='utf-8') as f:
            for line in f:
                # 提取URL: http://... 或 /path 格式
                for m in re.finditer(r'https?://\S+', line):
                    routes.append(m.group(0).rstrip(',.;'))
                for m in re.finditer(r'(?<!\w)(/\w[^\s"\']+)', line):
                    p = m.group(1)
                    if p.startswith('//'):  # 跳过协议相对
                        continue
                    if not p.startswith('/'):
                        continue
                    if any(p.endswith(e) for e in ['.js', '.css', '.png', '.jpg', '.ico']):
                        continue
                    # 去重
                    full = urljoin(self.base_url.rstrip('/') + '/', p.lstrip('/'))
                    if full not in routes:
                        routes.append(full)

        routes = list(dict.fromkeys(routes))
        print(f'  发现 {len(routes)} 个路由')

        found_any = False
        for route in routes:
            if route in self.seen_html_pages or route in self.found:
                continue
            print(f'\n  [页面] {route}')
            html_data, err = _fetch(route, timeout=3)
            if html_data is None:
                continue
            self.seen_html_pages.add(route)
            html_str = html_data.decode('utf-8', errors='replace')

            # 提取JS
            js_urls = self.extract_js_urls_from_html(html_str, route)
            if js_urls:
                print(f'    发现 {len(js_urls)} 个JS文件')
                for js_url in js_urls:
                    if js_url not in self.queued:
                        self.queued.add(js_url)
                        content, err2 = _fetch(js_url, timeout=5)
                        if content:
                            self.found[js_url] = True
                            found_any = True
                            if not self.dry_run:
                                self._save(js_url, content)
                            print(f'      [JS] {js_url}')
                        else:
                            print(f'      [FAIL] {js_url}')
            else:
                print(f'    未发现JS文件')

            # 保存HTML
            if not self.dry_run and self.output_dir:
                self._save(route, html_data, 'html')

        if found_any:
            print(f'\n  [OK] 从路由中额外发现 {len([u for u in self.found if u not in self.queued or True])} 个JS文件')

    def _detect_webpack_chunks(self):
        """从已下载JS中识别Webpack chunk列表"""
        all_content = ''
        for url in self.found:
            p = urlparse(url)
            path = p.path.lstrip('/')
            fp = os.path.join(self.output_dir if self.output_dir else '', path)
            if os.path.exists(fp):
                try:
                    all_content += open(fp, 'r', encoding='utf-8', errors='replace').read() + '\n'
                except:
                    pass

        # Webpack manifests
        found_manifests = re.findall(r'["\']([^"\']+)["\']:\s*\[\s*\d+\s*\]', all_content)
        for m in found_manifests:
            url = urljoin(self.base_url, m)
            if url not in self.queued and _is_js_url(url):
                self.queued.add(url)
                print(f'  [chunk] {url}')

        # 框架识别
        if re.search(r'__webpack_require__', all_content):
            print(f'  [info] 框架: Webpack')
        if re.search(r'createApp|createSSRApp', all_content):
            print(f'  [info] 框架: Vue 3')
        if re.search(r'React\.createElement|__REACT_DEVTOOLS', all_content):
            print(f'  [info] 框架: React')
        if re.search(r'Nuxt', all_content):
            print(f'  [info] 框架: Nuxt')
        if re.search(r'createRouter|createWebHistory', all_content):
            print(f'  [info] 路由器: Vue Router')

    def _try_sourcemaps(self):
        """尝试下载sourcemap"""
        for url in list(self.found.keys()):
            if url.endswith('.map'):
                continue
            map_url = url + '.map'
            content, err = _fetch(map_url, timeout=3)
            if content:
                print(f'  [sourcemap] {map_url}')
                if not self.dry_run:
                    self._save(map_url, content)


def main():
    import argparse
    ap = argparse.ArgumentParser(description='JS发现与下载')
    ap.add_argument('url', help='目标URL')
    ap.add_argument('--dir', default='', help='输出目录')
    ap.add_argument('--recurse', type=int, default=1, help='递归深度(默认1)')
    ap.add_argument('--sourcemap', action='store_true', help='尝试下载.map文件')
    ap.add_argument('--crawl', type=int, default=0,
                    help='页面爬取深度(0=不爬, 1=首页+子页面, 2=更深)')
    ap.add_argument('--dry-run', action='store_true', help='只看不下载')
    ap.add_argument('--stats', action='store_true', help='只统计不下载')
    ap.add_argument('--routes-file', default='',
                    help='route-scan输出文件，递归扫每个路由的JS')

    args = ap.parse_args()

    output_dir = args.dir
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
    elif not args.dry_run and not args.stats:
        domain = urlparse(args.url).netloc
        # Windows 不允许冒号等特殊字符在目录名中，替换为下划线
        safe_name = domain.replace(':', '_').replace('/', '_').replace('?', '_')
        output_dir = f'js_{safe_name}'

    d = JsDiscoverer(args.url, output_dir, args.recurse, args.sourcemap,
                     args.dry_run or args.stats, args.routes_file, args.crawl)
    d.run()

    if args.stats:
        return

    if d.found:
        print(f'\n[下一步] 提取 API:')
        print(f'  python uri-extract.py scan {output_dir or "目录/"}')


if __name__ == '__main__':
    main()
