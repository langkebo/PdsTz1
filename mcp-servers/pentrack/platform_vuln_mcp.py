# -*- coding: utf-8 -*-
"""
platform-vuln MCP server — 让 Hermes AIAgent 渗透落库时直接写 DesRedTeam 平台 vulnerabilities 表。
注册到 Hermes ~/.hermes/config.yaml mcp_servers.platform-vuln 后,
AI 会看到 mcp__platform-vuln__record_vulnerability 等工具, 与 pentrack 并存。

用法(手动测试):
  python platform_vuln_mcp.py           # stdio MCP server
工具:
  record_vulnerability  写入平台漏洞表(项目 project_id 必传; 自动补 owner=admin)
  list_vulnerabilities  按 project_id 列出
  get_vulnerability     按 id 查单条
"""
import io
import json
import sqlite3
import sys
import time
import uuid

import os as _os

# Windows 管道默认按 locale(GBK)解码 stdin/stdout, Hermes MCP 客户端发 UTF-8
# 字节会乱码/产生孤立代理项(surrogate)导致 json.dumps 报错。强制 UTF-8 + 容错。
if hasattr(sys.stdin, "buffer"):
    sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
PLATFORM_DB = _os.environ.get("PLATFORM_DB", r"C:\av\DesRedTeam-Source-All\desredteam\data\conversations.db")
DEFAULT_OWNER = "admin"

TOOLS = [
    {
        "name": "record_vulnerability",
        "description": "把已验证漏洞写入 DesRedTeam 平台漏洞库(平台漏洞管理页可见)。参数 project_id 必传(平台项目ID); 若用 pentrack 项目ID, 会尝试按名称匹配平台项目。severity: critical/high/medium/low/info",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "平台项目ID(必传)"},
                "title": {"type": "string"},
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
            "required": ["project_id", "title", "severity"],
        },
    },
    {
        "name": "list_vulnerabilities",
        "description": "列出 DesRedTeam 平台某项目下的漏洞",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string"},
                "limit": {"type": "integer", "default": 50},
            },
            "required": ["project_id"],
        },
    },
    {
        "name": "get_vulnerability",
        "description": "按 ID 查询平台漏洞详情",
        "inputSchema": {
            "type": "object",
            "properties": {"id": {"type": "string"}},
            "required": ["id"],
        },
    },
]


def _connect():
    return sqlite3.connect(PLATFORM_DB, timeout=30)


def _project_name_to_id(db, name):
    """按名称模糊匹配平台项目, 返回 ID 或 None。"""
    if not name:
        return None
    row = db.execute(
        "SELECT id FROM projects WHERE name=? OR name LIKE ? OR ? LIKE ('%'||name||'%') LIMIT 1",
        (name, "%" + name + "%", name),
    ).fetchone()
    return row[0] if row else None


def _normalize_project(db, project_id):
    """平台项目ID直用; pentrack 12位hex ID 尝试按名称匹配。"""
    if not project_id:
        return None
    # 平台项目ID 是 UUID 格式
    if "-" in project_id and len(project_id) >= 32:
        row = db.execute("SELECT id FROM projects WHERE id=?", (project_id,)).fetchone()
        if row:
            return row[0]
    # pentrack 风格 12位hex 或名称 → 匹配平台项目名
    row = db.execute("SELECT id, name FROM projects WHERE name LIKE ? ORDER BY created_at DESC LIMIT 1", ("%" + project_id + "%",)).fetchone()
    if row:
        return row[0]
    return None


def handle_record(args):
    db = _connect()
    try:
        pid = _normalize_project(db, (args.get("project_id") or "").strip())
        if not pid:
            return {"ok": False, "error": f"项目未匹配到平台项目: {args.get('project_id')}"}
        vid = uuid.uuid4().hex
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        db.execute(
            """INSERT INTO vulnerabilities
               (id, conversation_id, conversation_tag, task_tag, title, description, severity, status,
                vulnerability_type, target, preconditions, reproduction_steps, evidence, impact,
                recommendation, retest_notes, created_at, updated_at, project_id, owner_user_id)
               VALUES (?, '', '', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (vid, args.get("title", ""), args.get("description", ""), args.get("severity", "high"),
             args.get("status", "open"), args.get("vulnerability_type", ""), args.get("target", ""),
             args.get("preconditions", ""), args.get("reproduction_steps", ""), args.get("evidence", ""),
             args.get("impact", ""), args.get("recommendation", ""), "", now, now, pid, DEFAULT_OWNER),
        )
        db.commit()
        return {"ok": True, "id": vid, "project_id": pid, "title": args.get("title", "")}
    finally:
        db.close()


def handle_list(args):
    db = _connect()
    try:
        pid = _normalize_project(db, (args.get("project_id") or "").strip())
        if not pid:
            return {"ok": False, "error": "项目不存在", "items": []}
        limit = min(int(args.get("limit", 50)), 200)
        rows = db.execute(
            "SELECT id, title, severity, status, target, created_at FROM vulnerabilities WHERE project_id=? ORDER BY created_at DESC LIMIT ?",
            (pid, limit),
        ).fetchall()
        return {"ok": True, "items": [dict(zip(["id", "title", "severity", "status", "target", "created_at"], r)) for r in rows]}
    finally:
        db.close()


def handle_get(args):
    db = _connect()
    try:
        row = db.execute(
            "SELECT id, title, severity, status, vulnerability_type, target, evidence, impact, created_at FROM vulnerabilities WHERE id=?",
            (args.get("id", ""),),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "漏洞不存在"}
        return {"ok": True, "item": dict(zip(["id", "title", "severity", "status", "vulnerability_type", "target", "evidence", "impact", "created_at"], row))}
    finally:
        db.close()


HANDLERS = {
    "record_vulnerability": handle_record,
    "list_vulnerabilities": handle_list,
    "get_vulnerability": handle_get,
}


def main():
    """stdio JSON-RPC MCP server"""
    if len(sys.argv) > 1 and sys.argv[1] == "--selftest":
        r = handle_record({"project_id": "0812", "title": "selftest", "severity": "info"})
        print(json.dumps(r, ensure_ascii=False))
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
            out = {"jsonrpc": "2.0", "id": req_id, "result": {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": {"name": "platform-vuln", "version": "1.0.0"}}}
        elif method == "tools/list":
            out = {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
        elif method == "tools/call":
            params = req.get("params", {})
            name = params.get("name", "")
            args = params.get("arguments", {}) or {}
            if name in HANDLERS:
                try:
                    result = HANDLERS[name](args)
                    out = {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}}
                except Exception as e:
                    out = {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False)}]}}
            else:
                out = {"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": json.dumps({"ok": False, "error": f"unknown tool {name}"})}]}}
        elif method == "notifications/initialized":
            continue
        else:
            out = {"jsonrpc": "2.0", "id": req_id, "result": {}}
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
