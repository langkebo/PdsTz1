# -*- coding: utf-8 -*-
"""
platform-vuln MCP server —— 让 AI 渗透落库时直接写 PdsTz 平台漏洞库（findings 表）。

与 pentrack 并存：pentrack 负责项目图谱（fact/asset/chain），本 server 负责
「平台漏洞库」的写入/查询（走 HTTP，不直连数据库）。

用法(手动测试):
  python platform_vuln_mcp.py            # stdio MCP server
  python platform_vuln_mcp.py --selftest # 打一条 info 级自检漏洞

工具:
  record_vulnerability  写入平台漏洞库(project_id 可选; 自动按名称匹配项目)
  list_vulnerabilities  按 project_id 列出漏洞
  get_vulnerability     按 id 查单条

配置(环境变量, 均可选):
  PdsTz_DRT_URL / DESREDTEAM_BASE_URL  平台地址(默认 http://127.0.0.1:18810)
  PdsTz_DRT_TOKEN / DESREDTEAM_TOKEN   固定 token
  PdsTz_DRT_USER / DESREDTEAM_USER     用户名(默认 PdsTz)
  PdsTz_DRT_PASSWORD / DESREDTEAM_PASSWORD 口令(用于登录换 token)
  同目录 .drt_config.json 亦可: {"url","token"} 或 {"url","username","password"}

HTTP 接口(见 server/dsh_compat.go):
  POST /api/vulnerabilities           {project_id,title,severity,type,target,...}
  GET  /api/exploration/findings      分页列表(支持 project_id/worker/severity/q)
  GET  /api/exploration/findings/{id} 单条详情
  GET  /api/projects                  项目列表(用于按名称解析 project_id)
"""
import io
import json
import os as _os
import sys
import time
import urllib.error
import urllib.request

# Windows 管道默认按 locale(GBK)解码 stdin/stdout，MCP 客户端发 UTF-8 字节会乱码。
if hasattr(sys.stdin, "buffer"):
    sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

TOOLS = [
    {
        "name": "record_vulnerability",
        "description": "把已验证漏洞写入 PdsTz 平台漏洞库(findings 表, 漏洞管理页可见)。project_id 可选: 传项目名或数字 id, 会按名称匹配; severity: critical/high/medium/low/info(info 归到 low)。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "平台项目ID 或 项目名(可选)"},
                "title": {"type": "string", "description": "漏洞标题(必填)"},
                "description": {"type": "string"},
                "severity": {"type": "string", "enum": ["critical", "high", "medium", "low", "info"]},
                "vulnerability_type": {"type": "string"},
                "target": {"type": "string"},
                "preconditions": {"type": "string"},
                "reproduction_steps": {"type": "string"},
                "evidence": {"type": "string"},
                "impact": {"type": "string"},
                "recommendation": {"type": "string"},
                "status": {"type": "string", "default": "open"},
            },
            "required": ["title", "severity"],
        },
    },
    {
        "name": "list_vulnerabilities",
        "description": "列出 PdsTz 平台某项目下的漏洞(按 project_id 或项目名过滤, 不传则列全部)",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "平台项目ID 或 项目名(可选)"},
                "limit": {"type": "integer", "default": 50},
            },
        },
    },
    {
        "name": "get_vulnerability",
        "description": "按 id 查平台单条漏洞详情",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
]

_DEFAULTS = {
    "url": "http://127.0.0.1:18810",
    "user": "PdsTz",
}

_cfg_cache = {"url": "", "token": "", "user": "", "password": ""}


def _peer_cfg():
    """读同目录 .drt_config.json（与 pentrack 共用一份配置）。"""
    p = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".drt_config.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _cfg():
    """解析运行配置：env > .drt_config.json > 默认值。"""
    if _cfg_cache["url"]:
        return _cfg_cache
    c = _peer_cfg()

    def pick(*names, default=""):
        for n in names:
            v = _os.environ.get(n, "")
            if v and v.strip():
                return v.strip()
        return default

    _cfg_cache["url"] = (pick("PdsTz_DRT_URL", "PENTRACK_DRT_URL", "DESREDTEAM_BASE_URL",
                              default=str(c.get("url") or "")) or _DEFAULTS["url"]).rstrip("/")
    _cfg_cache["token"] = pick("PdsTz_DRT_TOKEN", "PENTRACK_DRT_TOKEN", "DESREDTEAM_TOKEN",
                               default=str(c.get("token") or ""))
    _cfg_cache["user"] = pick("PdsTz_DRT_USER", "PENTRACK_DRT_USER", "DESREDTEAM_USER",
                              default=str(c.get("username") or _DEFAULTS["user"]))
    _cfg_cache["password"] = pick("PdsTz_DRT_PASSWORD", "PENTRACK_DRT_PASSWORD", "DESREDTEAM_PASSWORD",
                                  default=str(c.get("password") or ""))
    return _cfg_cache


def _login(cfg):
    """用账号密码换 token（仅在无固定 token 时）。"""
    body = json.dumps({"username": cfg["user"], "password": cfg["password"]}).encode()
    req = urllib.request.Request(cfg["url"] + "/api/auth/login", data=body,
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=8) as r:
        d = json.loads(r.read().decode("utf-8", "replace"))
    tok = (d.get("token") or "").strip()
    if tok:
        cfg["token"] = tok
    return tok


def _api(method, path, body=None, retry=True):
    cfg = _cfg()
    if not cfg["token"] and cfg["password"]:
        try:
            _login(cfg)
        except Exception:
            pass
    headers = {"Authorization": "Bearer " + cfg["token"]}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(cfg["url"] + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return json.loads(raw)
            except Exception:
                return {"_raw": raw[:300]}
    except urllib.error.HTTPError as e:
        detail = e.read(200).decode("utf-8", "replace")
        if e.code == 401 and retry and cfg["password"]:
            cfg["token"] = ""
            try:
                _login(cfg)
                return _api(method, path, body, retry=False)
            except Exception:
                pass
        return {"error": "HTTP %d" % e.code, "detail": detail[:300]}
    except Exception as e:
        return {"error": str(e)[:200]}


def _resolve_project(project_id):
    """把项目名/数字 id 解析成平台项目数字 id（解析不到返回空串）。"""
    s = (project_id or "").strip()
    if not s:
        return ""
    if s.isdigit():
        return s
    # 先按名称匹配（列表接口返回 items）
    data = _api("GET", "/api/projects?limit=500")
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        items = data if isinstance(data, list) else []
    low = s.lower()
    for it in items:
        name = str(it.get("name") or "")
        if name == s or low in name.lower() or name.lower() in low:
            return str(it.get("id") or "")
    return ""


def _norm_severity(v):
    s = str(v or "").strip().lower()
    if s in ("critical", "high", "medium", "low"):
        return s
    if s == "info":
        return "low"  # PdsTz findings 只接受四档
    return "medium"


def handle_record(args):
    title = str(args.get("title") or "").strip()
    if not title:
        return {"ok": False, "error": "title 必填"}
    pid = _resolve_project(args.get("project_id"))
    payload = {
        "project_id": pid,
        "title": title,
        "description": str(args.get("description") or ""),
        "severity": _norm_severity(args.get("severity")),
        "type": str(args.get("vulnerability_type") or ""),
        "target": str(args.get("target") or ""),
        "preconditions": str(args.get("preconditions") or ""),
        "reproduction_steps": str(args.get("reproduction_steps") or ""),
        "evidence": str(args.get("evidence") or ""),
        "impact": str(args.get("impact") or ""),
        "recommendation": str(args.get("recommendation") or ""),
        "status": str(args.get("status") or "open"),
    }
    r = _api("POST", "/api/vulnerabilities", payload)
    if isinstance(r, dict) and r.get("error"):
        return {"ok": False, "error": r.get("error"), "detail": r.get("detail", "")}
    return {"ok": True, "id": str(r.get("id") or ""), "project_id": pid, "title": r.get("title") or title}


def handle_list(args):
    limit = args.get("limit") or 50
    try:
        limit = min(int(limit), 200)
    except Exception:
        limit = 50
    pid = _resolve_project(args.get("project_id"))
    q = "/api/exploration/findings?page=1&limit=%d" % limit
    if pid:
        q += "&project_id=%s" % pid
    r = _api("GET", q)
    if isinstance(r, dict) and r.get("error"):
        return {"ok": False, "error": r.get("error"), "items": []}
    items = r.get("items") if isinstance(r, dict) else r
    if not isinstance(items, list):
        items = []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        out.append({
            "id": str(it.get("finding_id") or it.get("id") or ""),
            "title": it.get("name") or it.get("vulnclass") or "",
            "severity": it.get("severity") or "",
            "status": it.get("status") or "",
            "target": it.get("summary") or "",
            "created_at": it.get("ts") or "",
        })
    return {"ok": True, "total": len(out), "items": out}


def handle_get(args):
    fid = str(args.get("id") or "").strip()
    if not fid:
        return {"ok": False, "error": "id 必填"}
    r = _api("GET", "/api/exploration/findings/%s" % fid)
    if isinstance(r, dict) and r.get("error"):
        return {"ok": False, "error": r.get("error")}
    if not isinstance(r, dict) or not r:
        return {"ok": False, "error": "漏洞不存在"}
    return {"ok": True, "item": {
        "id": str(r.get("finding_id") or r.get("id") or fid),
        "title": r.get("name") or r.get("vulnclass") or "",
        "severity": r.get("severity") or "",
        "status": r.get("status") or "",
        "vulnerability_type": r.get("vulnclass") or "",
        "target": r.get("summary") or "",
        "evidence": r.get("evidence") or "",
        "impact": r.get("report") or "",
        "created_at": r.get("ts") or "",
    }}


HANDLERS = {
    "record_vulnerability": handle_record,
    "list_vulnerabilities": handle_list,
    "get_vulnerability": handle_get,
}


def main():
    """stdio JSON-RPC MCP server"""
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        print(json.dumps({"cfg": _cfg(), "record": handle_record({"title": "selftest", "severity": "info"})},
                         ensure_ascii=False))
        return
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        req_id = req.get("id")
        method = req.get("method", "")
        if method == "initialize":
            out = {"jsonrpc": "2.0", "id": req_id, "result": {
                "protocolVersion": "2024-11-05", "capabilities": {"tools": {}},
                "serverInfo": {"name": "platform-vuln", "version": "1.1.0"}}}
        elif method == "tools/list":
            out = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            params = req.get("params", {})
            name = params.get("name", "")
            args = params.get("arguments", {}) or {}
            if name in HANDLERS:
                try:
                    result = HANDLERS[name](args)
                    out = {"jsonrpc": "2.0", "id": req_id,
                           "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}}
                except Exception as e:
                    out = {"jsonrpc": "2.0", "id": req_id,
                           "result": {"content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)}]}}
            else:
                out = {"jsonrpc": "2.0", "id": req_id,
                       "result": {"content": [{"type": "text", "text": json.dumps({"ok": False, "error": "unknown tool " + name})}]}}
        elif method == "notifications/initialized":
            continue
        else:
            out = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
