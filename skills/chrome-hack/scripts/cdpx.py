#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CDP 直连驱动工具 — 绕过 chrome-devtools MCP 卡死问题
用法:
  python cdpx.py targets                    # 列出页面
  python cdpx.py nav <url> [pageId]         # 导航到URL(默认用第一个page)
  python cdpx.py new <url>                  # 开新页面
  python cdpx.py eval "<js>" [pageId]       # 执行JS
  python cdpx.py net [pageId]               # 列出network请求(fetch/xhr/doc)
  python cdpx.py html [pageId]              # 返回document HTML截断
  python cdpx.py close [pageId]             # 关闭页面
"""
import json, sys, time, base64, urllib.request
import websocket  # websocket-client

CDP = "http://127.0.0.1:9222"
_id = 0

def http_get(path):
    with urllib.request.urlopen(CDP + path, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))

def targets():
    return http_get("/json/list")

def page_ws(pageId=None):
    t = targets()
    pages = [x for x in t if x.get("type") == "page"]
    if not pages:
        return None, None
    p = pages[pageId] if (pageId is not None and pageId < len(pages)) else pages[0]
    return p, p["webSocketDebuggerUrl"]

def cmd(ws, method, params=None):
    global _id
    _id += 1
    msg = {"id": _id, "method": method, "params": params or {}}
    ws.send(json.dumps(msg))
    while True:
        resp = json.loads(ws.recv())
        if resp.get("id") == _id:
            return resp
        # 忽略事件

def new_page(url):
    p = http_get("/json/new?" + urllib.request.quote(url, safe=""))
    return p.get("id")

def eval_js(js, pageId=None):
    p, wsu = page_ws(pageId)
    if not p: return {"error": "no page"}
    ws = websocket.create_connection(wsu, timeout=60, suppress_origin=True)
    cmd(ws, "Runtime.enable")
    r = cmd(ws, "Runtime.evaluate", {"expression": js, "awaitPromise": True, "returnByValue": True})
    ws.close()
    if "error" in r:
        return {"error": r["error"]}
    return r.get("result", {}).get("result", {}).get("value")

def navigate(url, pageId=None):
    p, wsu = page_ws(pageId)
    if not p: return {"error": "no page"}
    ws = websocket.create_connection(wsu, timeout=30, suppress_origin=True)
    cmd(ws, "Page.enable")
    r = cmd(ws, "Page.navigate", {"url": url})
    ws.close()
    time.sleep(2)
    return {"navigated": url, "target": p.get("url")}

def network(pageId=None):
    p, wsu = page_ws(pageId)
    if not p: return {"error": "no page"}
    ws = websocket.create_connection(wsu, timeout=60, suppress_origin=True)
    cmd(ws, "Page.enable")
    # 抓 performance resource entries
    js = """() => { const types = ['fetch','xhr','document','script','other']; return performance.getEntriesByType('resource').filter(r => r.initiatorType === 'fetch' || r.initiatorType === 'xmlhttprequest' || r.initiatorType === 'document').map(r => r.name); }"""
    r = cmd(ws, "Runtime.evaluate", {"expression": "(" + js + ")()", "returnByValue": True})
    ws.close()
    v = r.get("result", {}).get("result", {}).get("value", [])
    return {"apis": list(dict.fromkeys(v))}

def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__); return
    act = args[0]
    try:
        if act == "targets":
            for i, t in enumerate(targets()):
                if t.get("type") == "page":
                    print(f"[{i}] {t.get('title','')[:40]} | {t.get('url','')}")
        elif act == "nav":
            print(json.dumps(navigate(args[1], int(args[2]) if len(args) > 2 else None), ensure_ascii=False))
        elif act == "new":
            pid = new_page(args[1])
            print(json.dumps({"pageId": pid}))
        elif act == "eval":
            js = args[1]
            pid = int(args[2]) if len(args) > 2 else None
            v = eval_js(js, pid)
            print(json.dumps(v, ensure_ascii=False, default=str))
        elif act == "evalf":
            with open(args[1], "r", encoding="utf-8") as f:
                js = f.read()
            pid = int(args[2]) if len(args) > 2 else None
            v = eval_js(js, pid)
            print(json.dumps(v, ensure_ascii=False, default=str))
        elif act == "net":
            pid = int(args[1]) if len(args) > 1 else None
            print(json.dumps(network(pid), ensure_ascii=False))
        elif act == "html":
            pid = int(args[1]) if len(args) > 1 else None
            v = eval_js("document.documentElement.outerHTML.slice(0,3000)", pid)
            print(v)
        elif act == "close":
            pid = args[1]
            p, wsu = page_ws(None)
            ws = websocket.create_connection(wsu, timeout=10, suppress_origin=True)
            cmd(ws, "Page.close")
            ws.close()
            print(json.dumps({"closed": pid}))
    except Exception as e:
        print(json.dumps({"error": str(e)}))

if __name__ == "__main__":
    main()
