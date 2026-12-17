#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# cdp_dump_scripts.py - CDP 内存全量 JS 提取 (chrome-hack 0.7b 固化版)
# 用法: python cdp_dump_scripts.py <url关键字> <输出目录>
# 依赖: websocket-client
import sys, os, json, re, time, ssl, urllib.request, websocket

CDP_HTTP = "http://127.0.0.1:9222"

def get_pages():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    r = urllib.request.Request(CDP_HTTP + "/json/list", headers={"User-Agent": "Mozilla/5.0"})
    return json.loads(urllib.request.urlopen(r, timeout=5, context=ctx).read().decode())

def ws_connect(ws_url):
    """Edge v111+ 未配 --remote-allow-origins 时, 任何带 Origin 的握手必被 403。
    websocket-client 1.9+ 默认会自动带 Origin: http://<host>:<port>, 必须 suppress_origin=True 禁掉。
    (2026-08-23 实测: 5 个常见 Origin 全被拒, 只有不带 Origin 才能连上)"""
    return websocket.create_connection(ws_url, timeout=10, suppress_origin=True)

def dump(url_key, out_dir, ws_timeout=15):
    pages = get_pages()
    target = [p for p in pages if url_key in p.get("url", "") and p.get("type") == "page"]
    if not target:
        print("[!] 未找到含 '%s' 的页面" % url_key)
        return 1
    t = target[0]
    print("[*] 目标: %s" % t.get("url", "")[:80])
    try:
        ws = ws_connect(t["webSocketDebuggerUrl"])
    except Exception as e:
        print("[!] CDP WebSocket 连接失败(Origin 拒绝): %s" % str(e)[:120])
        print("[!] 兜底方案: 用浏览器 evaluate_script 的 performance.getEntriesByType('resource')")
        print("    枚举全部 JS URL → 批量下载 → desurl_extract.py 提取(见 SKILL.md 头部铁律)")
        return 2
    c = {"mid": 0}
    scripts = {}
    def send(method, params=None):
        c["mid"] += 1
        ws.send(json.dumps({"id": c["mid"], "method": method, "params": params or {}}))
        return c["mid"]
    send("Debugger.enable")
    time.sleep(2.0)
    deadline = time.time() + 3
    while time.time() < deadline:
        try:
            ws.settimeout(0.4)
            m = json.loads(ws.recv())
            if m.get("method") == "Debugger.scriptParsed":
                s = m["params"]
                scripts[s["scriptId"]] = s.get("url", "")
        except websocket.WebSocketTimeoutException:
            pass
        except Exception:
            break
    http_s = {k: v for k, v in scripts.items()
              if v and "webpack://" not in v and "extension" not in v and "pptr:" not in v}
    print("[*] 已加载 %d 脚本, http 业务 %d 个" % (len(scripts), len(http_s)))
    os.makedirs(out_dir, exist_ok=True)
    saved, total_size = 0, 0
    for sid, url in http_s.items():
        if not (url.endswith(".js") or ".js?" in url):
            continue
        send("Debugger.getScriptSource", {"scriptId": sid})
        try:
            ws.settimeout(8)
            src = json.loads(ws.recv()).get("result", {}).get("scriptSource", "")
            if len(src) < 200:
                continue
            fname = re.sub(r'[\\/:*?"<>|]', "_", url.split("/")[-1].split("?")[0]) or (sid + ".js")
            path = os.path.join(out_dir, sid + "_" + fname)
            with open(path, "w", encoding="utf-8", errors="replace") as f:
                f.write(src)
            saved += 1
            total_size += len(src)
        except Exception:
            pass
    ws.close()
    print("[+] 落盘 %d 个 JS (%.0f KB) -> %s" % (saved, total_size / 1024.0, out_dir))
    return 0

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    sys.exit(dump(sys.argv[1], sys.argv[2]))
