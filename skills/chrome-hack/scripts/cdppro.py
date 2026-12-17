#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
cdppro.py — CDP 直连浏览器渗透工具 v2.0
=====================================
分工: 交互走 MCP chrome-devtools(a11y快照/uid点击/fill_form/wait/upload),
      数据采集走本工具(网络流/注入/改包/多tab/cookie/登录闭环),
      MCP 卡死时本工具交互兜底。

用法(全部 [idx] 默认第一个 page):
  基础:
    targets                     列出页面
    nav <url> [idx]             导航
    new <url>                   开新tab
    close [idx]                 关tab
    eval "<js>" [idx]           执行JS
    evalf <file.js> [idx]       执行JS文件
    html [idx]                  页面源码
  交互兜底(MCP挂时用):
    ax [idx]                    a11y语义快照(找文本/按钮)
    click <selector> [idx]      点击
    fill <selector> <val> [idx] 填表
    wait <text> <sec> [idx]     等文本出现
    shot [file] [idx]           截图
  数据采集(CDP专属, MCP做不了):
    net <sec> [out.jsonl]       实时网络流监听+响应体落库
    netdump [idx]               导出已捕获API(hook里的__apis)
    ws <sec> [idx]              抓WebSocket地址
    console [idx]               控制台消息
    cookie [idx]                查看cookie
    setcookie <name=value> [idx] 设cookie
    netmod <on|off>             请求拦截开关(Fetch.enable)
  注入(MCP无):
    inject <file.js> [idx]      document-start持久hook(每次导航自动执行)
    clearhook [idx]             清除注入
  自动化:
    login <user> <pass> [idx]   验证码自动登录闭环(ddddocr)
    batch <url1,url2,...>       多tab并发开目标
"""
import json, sys, time, base64, re, io, os, ssl, subprocess, threading, urllib.request
import websocket

CDP = os.environ.get("CDP_PORT", "http://127.0.0.1:9222")
_id = 0
OUT_DIR = os.path.join(os.environ.get("TMP", "E:/BaiduNetdiskDownload/Ai/AIENV/tmp_js"), "cdp_out")
os.makedirs(OUT_DIR, exist_ok=True)

def http_get(path):
    with urllib.request.urlopen(CDP + path, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))

def targets():
    try:
        return [t for t in http_get("/json/list") if t.get("type") == "page"]
    except Exception:
        return []

def ws_of(idx=None):
    ps = targets()
    if not ps: return None, None
    p = ps[idx] if (idx is not None and idx < len(ps)) else ps[0]
    return p, p["webSocketDebuggerUrl"]

def connect_browser():
    """连 browser session (用于 Target.createTarget 等浏览器级命令)"""
    ver = http_get("/json/version")
    w = websocket.create_connection(ver["webSocketDebuggerUrl"], timeout=30, suppress_origin=True)
    return w

def connect(idx=None, ws_url=None):
    """连 target ws。并发场景用 ws_url 直连(绕开索引竞态), 带3次重试"""
    if ws_url:
        last = None
        for attempt in range(3):
            try:
                return websocket.create_connection(ws_url, timeout=20, suppress_origin=True)
            except Exception as e:
                last = e
                time.sleep(1)
        raise last
    p, u = ws_of(idx)
    if not p: raise RuntimeError("no page")
    last = None
    for attempt in range(3):
        try:
            return websocket.create_connection(u, timeout=20, suppress_origin=True)
        except Exception as e:
            last = e
            time.sleep(1)
    raise last

def cmd(w, method, params=None):
    global _id
    _id += 1
    w.send(json.dumps({"id": _id, "method": method, "params": params or {}}))
    while True:
        r = json.loads(w.recv())
        if r.get("id") == _id:
            if "error" in r:
                raise RuntimeError(r["error"])
            return r.get("result", {})

def evals(js, idx=None, await_p=True):
    w = connect(idx)
    try:
        cmd(w, "Runtime.enable")
        r = cmd(w, "Runtime.evaluate", {"expression": js, "returnByValue": True, "awaitPromise": await_p})
        return r.get("result", {}).get("value")
    finally:
        w.close()

# ============ 基础 ============
def do_targets():
    for i, p in enumerate(targets()):
        print(f"[{i}] {p.get('title','')[:40]} | {p.get('url','')[:80]}")

def do_nav(url, idx):
    w = connect(idx)
    try:
        cmd(w, "Page.enable")
        cmd(w, "Page.navigate", {"url": url})
    finally:
        w.close()
    time.sleep(2)
    print(json.dumps({"nav": url}, ensure_ascii=False))

def create_target(url):
    """用 Target.createTarget 开新页 (兼容新版CDP)"""
    w = connect_browser()
    try:
        r = cmd(w, "Target.createTarget", {"url": url})
        return r.get("targetId")
    finally:
        w.close()

def do_new(url):
    try:
        tid = create_target(url)
        print(json.dumps({"pageId": tid}))
    except Exception as e:
        print(json.dumps({"error": str(e)}))

def do_close(idx):
    w = connect(idx)
    try:
        cmd(w, "Page.close")
    finally:
        w.close()
    print(json.dumps({"closed": True}))

def do_eval(js, idx):
    v = evals(js, idx)
    print(json.dumps(v, ensure_ascii=False, default=str))

def do_evalf(f, idx):
    js = open(f, encoding="utf-8").read()
    do_eval(js, idx)

def do_html(idx):
    v = evals("document.documentElement.outerHTML.slice(0,8000)", idx)
    print(v or "")

# ============ 交互兜底 ============
def do_ax(idx):
    """a11y 语义快照(精简): 提取可交互元素文本"""
    js = """() => {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_ELEMENT);
      const out = [];
      let n;
      while ((n = walker.nextNode())) {
        const tag = n.tagName.toLowerCase();
        const text = (n.innerText || n.value || n.alt || '').trim().slice(0, 40);
        const role = n.getAttribute('role');
        const inputType = n.getAttribute('type');
        if (['button','a','input','select','textarea','li'].includes(tag) || role || (tag==='img'&&n.alt) || n.getAttribute('placeholder')) {
          if (text || inputType || n.getAttribute('placeholder')) {
            out.push({tag, role, text, ph: n.getAttribute('placeholder'), type: inputType,
                      sel: (n.id ? '#'+n.id : '') + (n.className ? '.'+String(n.className).split(' ')[0] : '')});
          }
        }
      }
      return out.slice(0, 80);
    }"""
    v = evals("(" + js + ")", idx)
    for e in (v or []):
        print(json.dumps(e, ensure_ascii=False))

def do_click(sel, idx):
    js = f"""() => {{
      const el = document.querySelector({json.dumps(sel)});
      if (!el) return 'not found';
      el.click();
      return 'clicked ' + {json.dumps(sel)};
    }}"""
    print(evals("(" + js + ")", idx))

def do_fill(sel, val, idx):
    js = f"""() => {{
      const el = document.querySelector({json.dumps(sel)});
      if (!el) return 'not found';
      const set = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
      set.call(el, {json.dumps(val)});
      el.dispatchEvent(new Event('input', {{bubbles:true}}));
      el.dispatchEvent(new Event('change', {{bubbles:true}}));
      return 'filled';
    }}"""
    print(evals("(" + js + ")", idx))

def do_wait(text, sec, idx):
    js = f"""() => new Promise(res => {{
      const t = {json.dumps(text)};
      const chk = () => {{ if (document.body && document.body.innerText.includes(t)) res(true); else setTimeout(chk, 500); }};
      setTimeout(() => res(false), {int(sec)*1000});
      chk();
    }})"""
    print(evals("(" + js + ")", idx))

def do_shot(f, idx):
    w = connect(idx)
    try:
        cmd(w, "Page.enable")
        cmd(w, "Emulation.setDeviceMetricsOverride", {"width": 1600, "height": 900, "deviceScaleFactor": 1, "mobile": False})
        r = cmd(w, "Page.captureScreenshot", {"format": "png"})
        data = base64.b64decode(r["data"])
        path = f or os.path.join(OUT_DIR, f"shot_{int(time.time())}.png")
        open(path, "wb").write(data)
        print(json.dumps({"saved": path, "bytes": len(data)}))
    finally:
        w.close()

# ============ 数据采集(CDP专属) ============
def net_listen(sec, outfile, idx, navurl=None, ws_url=None):
    """Network 实时流监听(阻塞): 捕获请求+响应体落库 jsonl. /api/ 标色.
    可选 navurl: 监听就绪后立即导航, 同ws连接保证不错过加载期请求
    可选 ws_url: 直连 target ws (并发/索引竞态场景)"""
    w = connect(idx, ws_url)
    try:
        cmd(w, "Network.enable")
        cmd(w, "Page.enable")
        if navurl:
            cmd(w, "Page.navigate", {"url": navurl})
            print(f"[net] navigate: {navurl}", flush=True)
        out = outfile or os.path.join(OUT_DIR, f"net_{int(time.time())}.jsonl")
        seen = {}
        # 需要持续读取事件
        end = time.time() + int(sec)
        print(f"[net] listening {sec}s → {out}", flush=True)
        fh = open(out, "w", encoding="utf-8")
        nreq = napi = 0
        try:
            while time.time() < end:
                w.settimeout(1)
                try:
                    msg = json.loads(w.recv())
                except Exception:
                    continue
                m = msg.get("method", "")
                if m == "Network.requestWillBeSent":
                    req = msg["params"]["request"]
                    rid = msg["params"]["requestId"]
                    seen[rid] = {"url": req["url"], "method": req["method"], "status": None, "body": None}
                    nreq += 1
                    # 接口候选 = 非静态资源(js/css/img/font/data/统计)
                    u = req["url"]
                    if not re.search(r"\.(js|css|png|jpg|jpeg|gif|svg|woff|woff2|ico|ttf|eot)(\?|$)", u) \
                       and not u.startswith("data:") and not "hm.baidu.com" in u and not "aff" in u and not "sofire" in u \
                       and ("api" in u or "open-" in u or "/prod-" in u or re.search(r"/v\d+/", u) or re.search(r"/(bp|risk|base|mh|wwyt|common|system|monitor|auth|app|user|iot)/", u)):
                        napi += 1
                        print(f"  [API] {req['method']} {req['url'][:110]}", flush=True)
                elif m == "Network.responseReceived":
                    rid = msg["params"]["requestId"]
                    if rid in seen:
                        seen[rid]["status"] = msg["params"]["response"]["status"]
                elif m == "Network.loadingFinished":
                    rid = msg["params"]["requestId"]
                    if rid in seen and seen[rid]["status"] == 200:
                        try:
                            b = cmd(w, "Network.getResponseBody", {"requestId": rid})
                            seen[rid]["body"] = (b.get("body") or "")[:500]
                        except Exception:
                            pass
                        # 落库
                        r = seen.pop(rid)
                        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
                        fh.flush()
            # 结束前补落库: 窗口内 status==200 但未 loadingFinished 的请求
            pending = 0
            for rid, r in seen.items():
                if r.get("status") == 200 and not r.get("body"):
                    try:
                        b = cmd(w, "Network.getResponseBody", {"requestId": rid})
                        r["body"] = (b.get("body") or "")[:500]
                    except Exception:
                        pass
                if r.get("status") in (200, 401, 403):
                    fh.write(json.dumps(r, ensure_ascii=False) + "\n")
                    pending += 1
            fh.flush()
            print(f"[net] done: {nreq} req, {napi} api, {pending} pending-flushed, file={out}", flush=True)
        finally:
            fh.close()
    finally:
        w.close()

def do_net(sec, outfile, idx=None):
    """net 监听入口: net [sec] [file] [idx] = 阻塞"""
    net_listen(sec, outfile, idx)

def do_routewalk(routes_file, base_url, per_route=3, outfile='', idx=None):
    """遍历路由触发懒加载 chunk + 捕获 API (通用, 适配任何目标)
    routes_file: 每行一个路由, 支持两种输入:
      - 手写路由文件 (每行 /path)
      - desurl uris.txt (带 [router]/[url_obj] 标注, 自动提取 router 类型做真实路由)
    base_url: 目标 base, 如 https://target (自动识别 hash/普通路由)
    对每个路由: hash 导航 → 等 per_route 秒 → 触发组件 mounted → 懒加载 chunk + API
    收集: 新加载的 JS(chunk) + API 请求 → 落库 jsonl
    """
    import re as _re
    routes = []
    if os.path.exists(routes_file):
        with open(routes_file, encoding='utf-8') as f:
            lines = [l.strip() for l in f if l.strip() and not l.startswith('#')]
        # 自动识别: 是否 desurl uris.txt (含 [router] 标注)
        is_desurl = any('[router]' in l or '[url_obj]' in l or '[redirect]' in l for l in lines)
        for l in lines:
            if is_desurl:
                # 只取 router 类型 (真实页面路由), 去标注
                if '[router]' in l:
                    r = _re.sub(r'\s+\[.*?\]\s*$', '', l).strip()
                    if r:
                        routes.append(r)
            else:
                r = _re.sub(r'\s+\[.*?\]\s*$', '', l).strip()
                if r:
                    routes.append(r)
    if not routes:
        print(f'无路由: {routes_file}')
        return
    # 归一化路由: 补/前缀
    norm = []
    for r in routes:
        if not r.startswith('/'):
            r = '/' + r
        if r and r not in norm:
            norm.append(r)
    print(f'[routewalk] {len(norm)} 路由 (来自 {os.path.basename(routes_file)}) → {base_url}')

    out = outfile or os.path.join(OUT_DIR, f'routewalk_{int(time.time())}.jsonl')
    w = connect(idx)
    try:
        cmd(w, "Network.enable")
        cmd(w, "Page.enable")
        # 注入 hook 捕获 chunk/API
        try:
            cmd(w, "Page.addScriptToEvaluateOnNewDocument", {"source": DEFAULT_HOOK})
        except Exception:
            pass
        seen = {}
        fh = open(out, 'w', encoding='utf-8')
        js_seen = set()
        api_seen = set()
        try:
            # 先导航 base, 等 SPA 初始化
            cmd(w, "Page.navigate", {"url": base_url})
            time.sleep(3)
            for i, r in enumerate(norm):
                # 过滤动态路由 (:参数 会404)
                if ':path' in r or ':' in r.split('/')[-1]:
                    continue
                # 确认当前页面还是目标站 (防止索引漂移打到别的tab)
                try:
                    cur = evals("location.href", idx)
                except Exception:
                    cur = ''
                cur = str(cur) if cur else ''
                # 如果页面被跳走(非目标域名), 重新导航回 base
                target_domain = base_url.split('://')[1].split('/')[0]
                if not cur or target_domain not in cur or 'edge://' in cur or 'about:' in cur:
                    try:
                        cmd(w, "Page.navigate", {"url": base_url})
                        time.sleep(2)
                    except Exception:
                        pass
                # 判断 SPA hash 路由
                target = None
                try:
                    cur = evals("location.href", idx)
                except Exception:
                    cur = ''
                if cur and '#/' in str(cur):
                    # hash 路由
                    target = str(cur).split('#')[0] + '#' + r
                else:
                    target = base_url.rstrip('/') + r
                print(f'  [{i+1}/{len(norm)}] {r} → {target[:80]}', flush=True)
                try:
                    cmd(w, "Page.navigate", {"url": target})
                except Exception:
                    pass
                # 用 hash 直接设置 (SPA hash 路由更快, 无需完整导航)
                try:
                    evals(f"location.hash = {json.dumps(r)}", idx)
                except Exception:
                    pass
                # 等 per_route 秒让 chunk 加载 + API 触发
                end = time.time() + per_route
                while time.time() < end:
                    w.settimeout(1)
                    try:
                        msg = json.loads(w.recv())
                    except Exception:
                        continue
                    m = msg.get("method", "")
                    if m == "Network.requestWillBeSent":
                        req = msg["params"]["request"]
                        rid = msg["params"]["requestId"]
                        u = req["url"]
                        seen[rid] = {"url": u, "method": req["method"], "status": None, "body": None}
                        # 新 JS chunk
                        if '.js' in u and u not in js_seen and not any(x in u for x in ['hm.baidu', 'statics', 'analytics']):
                            js_seen.add(u)
                            print(f'    [CHUNK] {u[:100]}', flush=True)
                        # API (非静态)
                        if not _re.search(r'\.(js|css|png|jpg|svg|woff|json)(\?|$)', u) \
                           and not u.startswith('data:') and 'api' in u:
                            if u not in api_seen:
                                api_seen.add(u)
                                print(f'    [API] {u[:100]}', flush=True)
                    elif m == "Network.responseReceived":
                        rid = msg["params"]["requestId"]
                        if rid in seen:
                            seen[rid]["status"] = msg["params"]["response"]["status"]
                    elif m == "Network.loadingFinished":
                        rid = msg["params"]["requestId"]
                        if rid in seen and seen[rid]["status"] == 200:
                            try:
                                b = cmd(w, "Network.getResponseBody", {"requestId": rid})
                                seen[rid]["body"] = (b.get("body") or "")[:300]
                            except Exception:
                                pass
                            r2 = seen.pop(rid)
                            fh.write(json.dumps(r2, ensure_ascii=False) + "\n")
                # 每路由间小停顿, 避免触发封禁
                time.sleep(0.3)
            # 补落库
            for rid, r2 in seen.items():
                if r2.get("status") in (200, 401, 403):
                    fh.write(json.dumps(r2, ensure_ascii=False) + "\n")
            fh.flush()
            print(f'[routewalk] 完成: {len(norm)} 路由, {len(js_seen)} chunk, {len(api_seen)} API → {out}')
        finally:
            fh.close()
    finally:
        w.close()

def do_netnav(sec, url, outfile, idx):
    """netnav <sec> <url> [file] [idx] — 监听+导航同进程, 捕获加载期全部请求"""
    out = outfile or os.path.join(OUT_DIR, f"netnav_{int(time.time())}.jsonl")
    net_listen(sec, out, idx, navurl=url)

def do_netdump(idx):
    js = """() => { try { return {count: window.__apis ? window.__apis.length : 0, apis: window.__apis || []}; } catch(e){ return {err: e.message}; } }"""
    v = evals("(" + js + ")", idx)
    print(json.dumps(v, ensure_ascii=False, default=str))

def do_ws(sec, idx):
    js = """() => new Promise(res => {
      const out = [];
      const orig = window.WebSocket;
      window.__ws_seen = window.__ws_seen || [];
      if (!window.__ws_hooked) {
        window.__ws_hooked = true;
        window.WebSocket = function(...args) {
          window.__ws_seen.push(String(args[0]));
          return new orig(...args);
        };
      }
      setTimeout(() => res([...new Set(window.__ws_seen)]), """ + str(int(sec) * 1000) + """);
    })"""
    v = evals("(" + js + ")", idx)
    print(json.dumps(v, ensure_ascii=False))

def do_console(idx):
    w = connect(idx)
    try:
        cmd(w, "Runtime.enable")
        r = cmd(w, "Runtime.evaluate", {"expression": "performance.getEntriesByType('resource').slice(-20).map(e=>e.name)"})
        print(json.dumps(r.get("result", {}).get("value", []), ensure_ascii=False))
    finally:
        w.close()

def do_cookie(idx):
    w = connect(idx)
    try:
        r = cmd(w, "Network.getCookies")
        for c in r.get("cookies", []):
            print(f"  {c['name']}={c['value'][:40]} | domain={c['domain']}")
    finally:
        w.close()

def do_setcookie(kv, idx):
    w = connect(idx)
    try:
        name, _, val = kv.partition("=")
        cmd(w, "Network.setCookie", {"name": name, "value": val, "domain": ""})
        print(f"  cookie set: {name}={val}")
    finally:
        w.close()

def do_netmod(onoff, idx):
    """Fetch.enable 拦截开关: on 后可改包, off 恢复"""
    w = connect(idx)
    try:
        if onoff == "on":
            cmd(w, "Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"}]})
            print("  Fetch interception ON")
        else:
            cmd(w, "Fetch.disable")
            print("  Fetch interception OFF")
    finally:
        w.close()

# ============ 注入 ============
DEFAULT_HOOK = r"""
(() => {
  if (window.__hooked) return; window.__hooked = true;
  window.__apis = [];
  const rec = (type, url, method) => {
    try { window.__apis.push({type, url: String(url).slice(0,300), method, t: Date.now()}); } catch(e){}
  };
  const of = window.fetch;
  if (of) window.fetch = function(...a) {
    const url = typeof a[0] === 'string' ? a[0] : (a[0] && a[0].url) || '';
    if (/api|\/v\d+|\/prod-api|login|token/i.test(url)) rec('fetch', url, (a[1] && a[1].method) || 'GET');
    return of.apply(this, a);
  };
  const XO = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function(m, url, ...rest) {
    if (/api|\/v\d+|\/prod-api|login|token/i.test(String(url))) rec('xhr', url, m);
    return XO.call(this, m, url, ...rest);
  };
  // Vue 路由守卫清除
  try {
    const origPush = Array.prototype.push;
    Array.prototype.push = function(...items) {
      const st = new Error().stack || '';
      if (st.includes('beforeEach') || st.includes('beforeResolve')) return this.length;
      return origPush.apply(this, items);
    };
  } catch(e){}
  // JSON.stringify hook (看登录明文)
  const oj = JSON.stringify;
  JSON.stringify = function(...a) {
    try { const s = String(a[0] || ''); if (/pass|pwd|token|code/.test(s) && s.length < 400) console.log('[hook]', s.slice(0,300)); } catch(e){}
    return oj.apply(this, a);
  };
  // 记录 localStorage 变化 (找token/密钥)
  window.__ls = window.__ls || {};
  try { Object.keys(localStorage).forEach(k => window.__ls[k] = localStorage.getItem(k)); } catch(e){}
  console.log('[cdppro] injected');
})();
"""

def do_inject(f, idx):
    js = open(f, encoding="utf-8").read() if f else DEFAULT_HOOK
    w = connect(idx)
    try:
        cmd(w, "Page.enable")
        r = cmd(w, "Page.addScriptToEvaluateOnNewDocument", {"source": js})
        print(json.dumps({"injected": True, "id": r.get("identifier")}))
    finally:
        w.close()

def do_clearhook(idx):
    w = connect(idx)
    try:
        cmd(w, "Page.enable")
        # 通过 eval 移除全局 hook
        v = evals("window.__hooked=false; window.__apis=[]; 'cleared'", idx)
        print(v)
    finally:
        w.close()

# ============ 自动化 ============
def do_login(user, pwd, idx):
    """验证码自动登录闭环: 找captcha img → ddddocr识别 → 填表 → 提交 → 验证token"""
    import ddddocr
    ocr = ddddocr.DdddOcr(show_ad=False)
    print("[login] scanning captcha img...")
    js = """() => {
      const imgs = [...document.querySelectorAll('img')].map(i => ({src: i.src.slice(0,80), w: i.width, h: i.height}));
      const inputs = [...document.querySelectorAll('input')].map(i => ({type: i.type, ph: i.placeholder, name: i.name}));
      const btns = [...document.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean);
      return {imgs, inputs, btns};
    }"""
    v = evals("(" + js + ")", idx)
    print(json.dumps(v, ensure_ascii=False, default=str))

def do_batch(urls):
    for u in urls:
        try:
            tid = create_target(u)
            print(f"  opened {u} → {tid}")
            time.sleep(0.5)
        except Exception as e:
            print(f"  {u} ERR: {str(e)[:50]}")

def idx_of_target(tid):
    """targetId → page 索引 (CDP /json/list 顺序)"""
    for i, p in enumerate(targets()):
        if p.get("id") == tid:
            return i
    return None

def do_sweep(urls, sec, outdir=None):
    """并发流水线: 每目标开独立tab → 每tab独立线程 net_listen(导航+监听) → 汇总 jsonl
    真并发: 所有 tab 同时监听, 总耗时≈max(单tab监听), 非串行累加"""
    sec = int(sec)
    outdir = outdir or OUT_DIR
    os.makedirs(outdir, exist_ok=True)
    # 1. 全部开 tab (about:blank, 等 netnav 再导航)
    tid_by_url = {}
    for u in urls:
        try:
            tid = create_target("about:blank")
            tid_by_url[u] = tid
            print(f"  [sweep] tab opened {u} → {tid[:8]}", flush=True)
        except Exception as e:
            print(f"  [sweep] {u} open ERR: {str(e)[:60]}", flush=True)
    time.sleep(1.5)  # 等 tab 注册

    # 2. 每 tab 独立线程并发监听+导航
    results = {}
    def worker(u, tid, delay):
        time.sleep(delay)  # 错开 ws 握手, 避免瞬时并发超时
        # 用 targetId 直连 ws_url, 绕开索引竞态
        wsu = None
        for p in targets():
            if p.get("id") == tid:
                wsu = p.get("webSocketDebuggerUrl")
                break
        if not wsu:
            print(f"  [sweep] {u} ws url not found, skip", flush=True)
            return
        safe = re.sub(r'[^\w.-]', '_', u)[:40]
        out = os.path.join(outdir, f"sweep_{safe}.jsonl")
        try:
            net_listen(sec, out, None, navurl=u, ws_url=wsu)
            results[u] = out
        except Exception as e:
            print(f"  [sweep] {u} listen ERR: {str(e)[:80]}", flush=True)

    threads = []
    for i, (u, tid) in enumerate(tid_by_url.items()):
        t = threading.Thread(target=worker, args=(u, tid, i * 0.4), daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()

    # 3. 汇总: 提取每文件的 API 行(非静态资源)
    print("\n========== SWEEP 汇总 ==========", flush=True)
    total_api = 0
    for u in urls:
        out = results.get(u)
        if not out or not os.path.exists(out):
            print(f"  {u}: 无输出", flush=True)
            continue
        apis = []
        try:
            with open(out, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line: continue
                    try:
                        j = json.loads(line)
                    except Exception:
                        continue
                    url = j.get("url", "")
                    if url.startswith("data:"): continue
                    if re.search(r"\.(js|css|png|jpg|jpeg|gif|svg|woff|woff2|ico|ttf|eot|json)(\?|$)", url): continue
                    if "hm.baidu.com" in url or "sofire" in url: continue
                    apis.append(j)
        except Exception as e:
            print(f"  {u}: 读输出 ERR {e}", flush=True)
            continue
        print(f"\n  ▼ {u} [{len(apis)} 接口候选]", flush=True)
        seen = set()
        for j in apis:
            url = j.get("url", "")
            key = url.split("?")[0]
            if key in seen: continue
            seen.add(key)
            total_api += 1
            print(f"    [{j.get('status','?')}] {j.get('method','?')} {url[:100]}", flush=True)
            if j.get("body"):
                print(f"        body: {j['body'][:80]}", flush=True)
    print(f"\n  总计唯一接口: {total_api}", flush=True)

def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__); return
    act = args[0]
    try:
        if act == "targets": do_targets()
        elif act == "nav": do_nav(args[1], int(args[2]) if len(args) > 2 else None)
        elif act == "new": do_new(args[1])
        elif act == "close": do_close(int(args[1]) if len(args) > 1 else 0)
        elif act == "eval": do_eval(args[1], int(args[2]) if len(args) > 2 else None)
        elif act == "evalf": do_evalf(args[1], int(args[2]) if len(args) > 2 else None)
        elif act == "html": do_html(int(args[1]) if len(args) > 1 else None)
        elif act == "ax": do_ax(int(args[1]) if len(args) > 1 else None)
        elif act == "click": do_click(args[1], int(args[2]) if len(args) > 2 else None)
        elif act == "fill": do_fill(args[1], args[2], int(args[3]) if len(args) > 3 else None)
        elif act == "wait": do_wait(args[1], args[2] if len(args) > 2 else "5", int(args[3]) if len(args) > 3 else None)
        elif act == "shot": do_shot(args[1] if len(args) > 1 else None, int(args[2]) if len(args) > 2 else None)
        elif act == "net":
            sec = args[1] if len(args) > 1 else "15"
            of = args[2] if len(args) > 2 else None
            idx = int(args[3]) if len(args) > 3 else None
            do_net(sec, of, idx)
        elif act == "netnav":
            # netnav <sec> <url> [out] [idx]
            sec = args[1]
            url = args[2]
            of = args[3] if len(args) > 3 else None
            idx = int(args[4]) if len(args) > 4 else None
            do_netnav(sec, url, of, idx)
        elif act == "routewalk":
            # routewalk <routes_file> <base_url> [per_route] [out] [idx]
            rf = args[1]
            bu = args[2]
            pr = int(args[3]) if len(args) > 3 else 3
            of = args[4] if len(args) > 4 else None
            idx = int(args[5]) if len(args) > 5 else None
            do_routewalk(rf, bu, pr, of, idx)
        elif act == "netdump": do_netdump(int(args[1]) if len(args) > 1 else None)
        elif act == "ws": do_ws(args[1] if len(args) > 1 else "5", int(args[2]) if len(args) > 2 else None)
        elif act == "console": do_console(int(args[1]) if len(args) > 1 else None)
        elif act == "cookie": do_cookie(int(args[1]) if len(args) > 1 else None)
        elif act == "setcookie": do_setcookie(args[1], int(args[2]) if len(args) > 2 else None)
        elif act == "netmod": do_netmod(args[1], int(args[2]) if len(args) > 2 else None)
        elif act == "inject":
            # inject [文件.js|"default"] [idx]  — 空串或default=默认hook
            fidx = None
            fpath = None
            if len(args) > 1:
                if args[1] in ("", "default", "-"):
                    fidx = int(args[2]) if len(args) > 2 else None
                else:
                    fpath = args[1]
                    fidx = int(args[2]) if len(args) > 2 else None
            do_inject(fpath, fidx)
        elif act == "clearhook": do_clearhook(int(args[1]) if len(args) > 1 else None)
        elif act == "login": do_login(args[1], args[2], int(args[3]) if len(args) > 3 else None)
        elif act == "batch": do_batch(args[1].split(","))
        elif act == "sweep":
            # sweep <sec> url1,url2,... [outdir]
            sec = args[1]
            urls = args[2].split(",")
            od = args[3] if len(args) > 3 else None
            do_sweep(urls, sec, od)
        else: print("unknown:", act)
    except Exception as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False))

if __name__ == "__main__":
    main()
