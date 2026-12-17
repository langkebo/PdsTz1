# -*- coding: utf-8 -*-
"""
services.py — pentrack 统一数据服务层(纯标准库,零依赖)

CLI(pentrack.py)与 MCP(mcp_server.py)共用的唯一业务逻辑来源,
杜绝两边各写一套 CRUD 导致的逻辑漂移(如 asset dedup 不一致)。

约定:
- 所有函数返回可 JSON 序列化的 dict / list
- 业务错误抛 ValueError(带中文提示)
- 项目不存在/未选项目等通用错误由本层统一处理

当前项目机制: project_select 写入当前项目文件(默认 ~/pentrack/.current,
可用环境变量 PENTRACK_CURRENT 覆盖 —— 测试隔离用)。
"""
import datetime
import hashlib
import json
import os
import re

from core import db

# 当前项目记忆文件(默认 ~/pentrack/.current;PENTRACK_CURRENT 可覆盖,测试隔离)
CURRENT_FILE = os.environ.get(
    "PENTRACK_CURRENT",
    os.path.join(os.path.expanduser("~"), "pentrack", ".current"),
)

# 合法取值集合(CLI/MCP 共用校验)
CONFIDENCE = ("high", "medium", "low")
SEVERITY = ("critical", "high", "medium", "low", "info")
NODE_TYPES = ("info", "asset", "vuln", "webshell", "c2", "domain")
# contains = 持股/包含关系(母→子), 对齐 DesRedTeam xiaolanben-equity 落库规范
FACT_EDGE_TYPES = ("related", "parent", "child", "uses", "contains")
CHAIN_EDGE_TYPES = ("step", "exploit", "pivot")

APP_NAME = "pentrack"


def _clean(v):
    return "" if v is None else str(v).strip()


def _check(value, allowed, name):
    if value not in allowed:
        raise ValueError("%s 取值必须是: %s" % (name, ", ".join(allowed)))


# ============ 当前项目 ============

def read_current():
    """读取当前项目 id,无则返回 None"""
    try:
        with open(CURRENT_FILE, encoding="utf-8") as f:
            pid = f.read().strip()
        return pid or None
    except OSError:
        return None


def write_current(pid):
    os.makedirs(os.path.dirname(CURRENT_FILE), exist_ok=True)
    with open(CURRENT_FILE, "w", encoding="utf-8") as f:
        f.write(pid)


def resolve_project(project_id=None, need=True):
    """解析项目 id: 显式传入优先,其次当前项目;need=True 且都没有时报错"""
    pid = _clean(project_id) or read_current()
    if pid:
        return pid
    if need:
        raise ValueError("缺少项目,请先创建项目(project_create)或选择当前项目(project_select)")
    return None


def get_project_or_raise(conn, pid):
    row = conn.execute(
        "SELECT id,name,target,status,created_at,updated_at FROM projects WHERE id=?",
        (pid,)).fetchone()
    if not row:
        raise ValueError("项目不存在: %s" % pid)
    return dict(row)


# ============ 项目 ============

def project_create(name, target=""):
    """创建项目,并自动设为当前项目"""
    name = _clean(name)
    if not name:
        raise ValueError("项目名称不能为空")
    pid = db.new_id()
    now = db.now()
    conn = db.get_conn()
    try:
        conn.execute(
            "INSERT INTO projects (id,name,target,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?)",
            (pid, name, _clean(target), "active", now, now))
        conn.commit()
    finally:
        conn.close()
    write_current(pid)
    return {"id": pid, "name": name, "target": _clean(target)}


def project_list():
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT id,name,target,status,created_at FROM projects ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def project_select(project_id):
    pid = _clean(project_id)
    if not pid:
        raise ValueError("project_id 不能为空")
    conn = db.get_conn()
    try:
        info = get_project_or_raise(conn, pid)
    finally:
        conn.close()
    write_current(pid)
    return info


def project_current():
    pid = read_current()
    if not pid:
        return None
    conn = db.get_conn()
    try:
        row = conn.execute(
            "SELECT id,name,target,status,created_at FROM projects WHERE id=?",
            (pid,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def project_delete(project_id):
    """级联删除项目及其全部关联数据"""
    pid = resolve_project(project_id, need=True)
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        tables = ("fact_edges", "facts", "assets", "vulnerabilities",
                  "attack_chain_edges", "attack_chain_nodes", "artifacts")
        for t in tables:
            conn.execute("DELETE FROM %s WHERE project_id=?" % t, (pid,))
        conn.execute("DELETE FROM projects WHERE id=?", (pid,))
        conn.commit()
    finally:
        conn.close()
    # 当前项目被删则清空记忆
    if read_current() == pid:
        try:
            os.remove(CURRENT_FILE)
        except OSError:
            pass
    return {"deleted": pid}


# ============ 事实 ============

_VULN_TYPE_KW = [
    ("SQL注入", ["sql", "注入", "sqli"]),
    ("RCE", ["rce", "命令执行", "远程代码", "反序列化", "代码执行", "webshell"]),
    ("弱口令", ["弱口令", "默认口令", "默认密码", "爆破", "暴力破解", "弱密码"]),
    ("未授权访问", ["未授权", "无认证", "无鉴权", "未鉴权", "未登录可", "无需登录", "无token"]),
    ("认证缺陷", ["验证码", "绕过", "认证缺陷", "越权", "水平越权", "垂直越权", "登录绕过"]),
    ("SSRF", ["ssrf", "服务端请求伪造"]),
    ("XXE", ["xxe", "xml外部实体"]),
    ("文件上传", ["文件上传", "任意上传", "getshell"]),
    ("信息泄露", ["泄露", "信息泄露", "明文", "敏感信息", "硬编码", "凭据", "机器码"]),
]
_VULN_SEV_KW = [
    ("critical", ["sql注入", "rce", "命令执行", "反序列化", "未授权全库", "接管", "任意文件写", "getshell"]),
    ("high", ["弱口令", "任意文件读取", "越权", "上传", "未授权", "认证缺陷", "全库", "ssrf", "内网"]),
    ("medium", ["验证码", "绕过", "信息泄露", "枚举", "泄露", "机器码"]),
]


def _infer_vuln_type_sev(text):
    """从 finding 文本推断 漏洞类型/严重级别(关键词命中优先序)"""
    t = (text or "").lower()
    vtype = "信息泄露"
    for name, kws in _VULN_TYPE_KW:
        if any(k in t for k in kws):
            vtype = name
            break
    sev = "medium"
    for s, kws in _VULN_SEV_KW:
        if any(k in t for k in kws):
            sev = s
            break
    return vtype, sev


def fact_add(project_id, fact_key, category="general", summary="", body="",
             confidence="medium", source=""):
    pid = resolve_project(project_id)
    fact_key = _clean(fact_key)
    if not fact_key:
        raise ValueError("fact_key 不能为空")
    _check(confidence, CONFIDENCE, "confidence")
    fid = db.new_id()
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        conn.execute(
            "INSERT INTO facts (id,project_id,fact_key,category,summary,body,"
            "confidence,source,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (fid, pid, fact_key, _clean(category), _clean(summary), _clean(body),
             confidence, _clean(source), db.now()))
        conn.commit()
    finally:
        conn.close()
    # ── DesRedTeam 双写钩子 (配置 DESREDTEAM_SYNC=1 时同步) ──
    try:
        from .desredteam_sync import sync_fact
        _proj = project_current() or {}
        sync_fact(_proj.get("name", ""), fact_key, category, summary, body, confidence, source)
    except Exception:
        pass
    # ── 画板镜像（独立画板页 u_pentest_*）──
    _canvas_mirror("fact", pid, {
        "fact_key": fact_key, "category": category, "summary": summary,
        "body": body, "confidence": confidence, "source": source,
    })
    # ── equity 文本事实自动拆解 (落库即触发, 幂等) ──
    # 引擎若偷懒只写一条 "XXX对外投资N家..." 文本, 自动拆 company 节点+contains 边
    try:
        if category == "equity" and ("对外投资" in (summary or "") or "参股" in (summary or "")):
            import sys as _sys
            import os as _os
            _base = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
            if _base not in _sys.path:
                _sys.path.insert(0, _base)
            from scripts.auto_expand_equity import expand as _aee_expand
            _pid = resolve_project(pid)
            _proj_name = (project_current() or {}).get("name", "")
            _aee_expand(_pid, _proj_name, dry=False, create_parent=True)
    except Exception:
        pass
    # ── finding → vuln 自动转换 (2026-08-12 新增: 平台 AI 只落 finding/ 前缀 fact 时自动升漏洞入库) ──
    try:
        if fact_key.startswith("finding/") or _clean(category) == "finding":
            _text = (summary or "") + " " + (body or "")
            _vtype, _sev = _infer_vuln_type_sev(_text)
            _title = (summary or fact_key)[:200]
            _conn = db.get_conn()
            try:
                _dup = _conn.execute(
                    "SELECT id FROM vulnerabilities WHERE project_id=? AND title=?",
                    (pid, _title)).fetchone()
            finally:
                _conn.close()
            if not _dup:
                vuln_add(pid, _title, target="", severity=_sev, vulnerability_type=_vtype,
                         evidence=str(body or summary or "")[:500] + " [来源: finding 自动转换, 待人工确认]",
                         impact="由 finding 事实自动转换(fact_key=%s)" % fact_key)
    except Exception:
        pass
    return {"id": fid, "fact_key": fact_key}


def fact_list(project_id, key=None):
    pid = resolve_project(project_id)
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        if key:
            rows = conn.execute(
                "SELECT fact_key,category,summary,body,confidence,source,created_at "
                "FROM facts WHERE project_id=? AND fact_key=? ORDER BY created_at",
                (pid, key)).fetchall()
        else:
            rows = conn.execute(
                "SELECT fact_key,category,summary,body,confidence,source,created_at "
                "FROM facts WHERE project_id=? ORDER BY created_at", (pid,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def fact_search(project_id, keyword, limit=50):
    """五字段模糊搜索: fact_key/category/summary/body/source"""
    pid = resolve_project(project_id)
    kw = _clean(keyword)
    if not kw:
        raise ValueError("keyword 不能为空")
    limit = min(max(int(limit), 1), 200)
    like = "%" + kw + "%"
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT fact_key,category,summary,body,confidence,source,created_at FROM facts "
            "WHERE project_id=? AND (fact_key LIKE ? OR category LIKE ? OR summary LIKE ? "
            "OR body LIKE ? OR source LIKE ?) ORDER BY created_at DESC LIMIT ?",
            (pid, like, like, like, like, like, limit)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def fact_edge(project_id, source_key, target_key, edge_type="related", confidence="medium"):
    pid = resolve_project(project_id)
    source_key = _clean(source_key)
    target_key = _clean(target_key)
    if not source_key or not target_key:
        raise ValueError("source_key / target_key 不能为空")
    _check(edge_type, FACT_EDGE_TYPES, "edge_type")
    eid = db.new_id()
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        conn.execute(
            "INSERT INTO fact_edges (id,project_id,source_key,target_key,edge_type,"
            "confidence,created_at) VALUES (?,?,?,?,?,?,?)",
            (eid, pid, source_key, target_key, edge_type, confidence, db.now()))
        conn.commit()
    finally:
        conn.close()
    # ── DesRedTeam 双写钩子 (配置 DESREDTEAM_SYNC=1 时同步持股边, 供平台股权穿透页渲染) ──
    try:
        from .desredteam_sync import sync_fact_edge
        _proj = project_current() or {}
        sync_fact_edge(_proj.get("name", ""), source_key, target_key, edge_type, confidence)
    except Exception:
        pass
    return {"id": eid, "source_key": source_key, "target_key": target_key,
            "edge_type": edge_type}


def fact_graph(project_id):
    pid = resolve_project(project_id)
    conn = db.get_conn()
    try:
        keys = [r[0] for r in conn.execute(
            "SELECT DISTINCT fact_key FROM facts WHERE project_id=? ORDER BY fact_key",
            (pid,))]
        edges = [dict(r) for r in conn.execute(
            "SELECT source_key,target_key,edge_type FROM fact_edges "
            "WHERE project_id=? ORDER BY created_at", (pid,))]
        for e in edges:
            e["source"] = e.pop("source_key")
            e["target"] = e.pop("target_key")
        return {"nodes": keys, "edges": edges}
    finally:
        conn.close()


# ============ 资产 ============

def _asset_dedup_key(host, domain, ip, port, service):
    """全字段小写 f=v 拼接(CLI/MCP 唯一实现, 同 IP 多端口 = 不同资产)"""
    parts = []
    for f, v in (("host", host), ("domain", domain), ("ip", ip),
                 ("port", port), ("service", service)):
        v = _clean(v).lower()
        if v:
            parts.append("%s=%s" % (f, v))
    if not parts:
        raise ValueError("host/domain/ip/port/service 至少填一个才能去重")
    return "|".join(parts)


def asset_add(project_id, host="", domain="", ip="", port="", service="", source=""):
    pid = resolve_project(project_id)
    host, domain, ip = _clean(host), _clean(domain), _clean(ip)
    port, service = _clean(port), _clean(service)
    dedup_key = _asset_dedup_key(host, domain, ip, port, service)
    conn = db.get_conn()
    result = None
    try:
        get_project_or_raise(conn, pid)
        exist = conn.execute(
            "SELECT id FROM assets WHERE project_id=? AND dedup_key=?",
            (pid, dedup_key)).fetchone()
        if exist:
            result = {"id": exist["id"], "dedup_key": dedup_key, "duplicated": True}
        else:
            aid = db.new_id()
            try:
                conn.execute(
                    "INSERT INTO assets (id,project_id,host,domain,ip,port,service,"
                    "dedup_key,source,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (aid, pid, host, domain, ip, port, service, dedup_key,
                     _clean(source), db.now()))
                conn.commit()
                result = {"id": aid, "dedup_key": dedup_key, "duplicated": False}
            except Exception:
                conn.rollback()
                # dedup_key 全局 UNIQUE: 其他项目已有同 key 资产
                result = {"dedup_key": dedup_key, "duplicated": True,
                          "note": "其他项目已存在相同资产(跨项目),未重复插入"}
    finally:
        conn.close()
    # ── DesRedTeam 双写钩子 (仅新插入时; 修复: 原钩子在 return 之后为死代码) ──
    if result and not result.get("duplicated"):
        try:
            from .desredteam_sync import sync_asset
            _proj = project_current() or {}
            sync_asset(_proj.get("name", ""), host, domain, ip, port, service,
                       source=_clean(source))
            _canvas_mirror("asset", pid, {
                "host": host, "domain": domain, "ip": ip, "port": port,
                "service": service, "source": _clean(source),
            })  # 透传原始 source(fofa/小蓝本等)
        except Exception:
            pass
    return result


def asset_list(project_id):
    pid = resolve_project(project_id)
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT id,host,domain,ip,port,service,source,created_at FROM assets "
            "WHERE project_id=? ORDER BY created_at", (pid,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def asset_delete(project_id, asset_id):
    """按 id 删除资产(仅限项目内), 不存在抛 ValueError"""
    pid = resolve_project(project_id)
    aid = _clean(asset_id)
    if not aid:
        raise ValueError("asset_id 不能为空")
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        cur = conn.execute(
            "DELETE FROM assets WHERE id=? AND project_id=?", (aid, pid))
        deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if not deleted:
        raise ValueError("资产不存在: %s" % aid)
    return {"deleted": aid}


def asset_batch_add(project_id, assets):
    """批量添加资产(一次多条, 复用 asset_add 去重逻辑)。

    assets: [{host,domain,ip,port,service,source}, ...]
    返回 {total, added, duplicated, items:[...]}; 单条异常不中断(记入 items.error)。
    """
    pid = resolve_project(project_id)
    if not isinstance(assets, list) or not assets:
        raise ValueError("assets 必须是非空列表")
    added = duplicated = 0
    items = []
    for a in assets:
        if not isinstance(a, dict):
            items.append({"error": "条目必须是对象"})
            continue
        try:
            r = asset_add(pid, a.get("host", ""), a.get("domain", ""), a.get("ip", ""),
                          a.get("port", ""), a.get("service", ""), a.get("source", ""))
            items.append({"id": r.get("id"), "dedup_key": r.get("dedup_key"),
                          "duplicated": bool(r.get("duplicated"))})
            if r.get("duplicated"):
                duplicated += 1
            else:
                added += 1
        except Exception as e:
            items.append({"error": str(e)})
    return {"total": len(assets), "added": added, "duplicated": duplicated,
            "items": items}


# ============ 漏洞 ============

def vuln_add(project_id, title, target="", severity="medium", vulnerability_type="",
             preconditions="", reproduction_steps="", evidence="", impact="",
             status="open"):
    pid = resolve_project(project_id)
    title = _clean(title)
    if not title:
        raise ValueError("漏洞标题不能为空")
    _check(severity, SEVERITY, "severity")
    vid = db.new_id()
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        conn.execute(
            "INSERT INTO vulnerabilities (id,project_id,title,target,severity,"
            "vulnerability_type,preconditions,reproduction_steps,evidence,impact,"
            "status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (vid, pid, title, _clean(target), severity, _clean(vulnerability_type),
             _clean(preconditions), _clean(reproduction_steps), _clean(evidence),
             _clean(impact), _clean(status) or "open", db.now()))
        conn.commit()
    finally:
        conn.close()
    # ── DesRedTeam 双写钩子 ──
    try:
        from .desredteam_sync import sync_vuln
        _proj = project_current() or {}
        sync_vuln(_proj.get("name", ""), title, target, severity, vulnerability_type,
                  preconditions, reproduction_steps, evidence, impact, status)
    except Exception:
        pass
    # ── 画板镜像（独立画板页 u_pentest_*）──
    _canvas_mirror("finding", pid, {
        "title": title, "target": _clean(target), "severity": severity,
        "impact": _clean(impact), "reproduction_steps": _clean(reproduction_steps),
        "vulnerability_type": _clean(vulnerability_type), "evidence": _clean(evidence),
    })
    return {"id": vid, "title": title, "severity": severity}


def vuln_list(project_id, severity=None):
    pid = resolve_project(project_id)
    conn = db.get_conn()
    try:
        if severity:
            rows = conn.execute(
                "SELECT id,title,target,severity,vulnerability_type,evidence,impact,"
                "status,created_at FROM vulnerabilities WHERE project_id=? AND severity=? "
                "ORDER BY created_at", (pid, severity)).fetchall()
        else:
            rows = conn.execute(
                "SELECT id,title,target,severity,vulnerability_type,evidence,impact,"
                "status,created_at FROM vulnerabilities WHERE project_id=? "
                "ORDER BY created_at", (pid,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def vuln_delete(project_id, vuln_id):
    """按 id 删除漏洞(仅限项目内), 不存在抛 ValueError"""
    pid = resolve_project(project_id)
    vid = _clean(vuln_id)
    if not vid:
        raise ValueError("vuln_id 不能为空")
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        cur = conn.execute(
            "DELETE FROM vulnerabilities WHERE id=? AND project_id=?", (vid, pid))
        deleted = cur.rowcount
        conn.commit()
    finally:
        conn.close()
    if not deleted:
        raise ValueError("漏洞不存在: %s" % vid)
    return {"deleted": vid}


# ============ 攻击链 ============

def chain_node(project_id, node_name, node_type="info", risk_score=0, metadata_json="{}"):
    pid = resolve_project(project_id)
    node_name = _clean(node_name)
    if not node_name:
        raise ValueError("节点名不能为空")
    _check(node_type, NODE_TYPES, "node_type")
    risk = max(0, min(int(risk_score), 100))
    nid = db.new_id()
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        conn.execute(
            "INSERT INTO attack_chain_nodes (id,project_id,node_type,node_name,"
            "risk_score,metadata_json,created_at) VALUES (?,?,?,?,?,?,?)",
            (nid, pid, node_type, node_name, risk, metadata_json or "{}", db.now()))
        conn.commit()
    finally:
        conn.close()
    return {"id": nid, "node_name": node_name, "node_type": node_type, "risk_score": risk}


def chain_edge(project_id, source_node, target_node, edge_type="step", weight=1):
    pid = resolve_project(project_id)
    source_node = _clean(source_node)
    target_node = _clean(target_node)
    if not source_node or not target_node:
        raise ValueError("source_node / target_node 不能为空")
    _check(edge_type, CHAIN_EDGE_TYPES, "edge_type")
    eid = db.new_id()
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        conn.execute(
            "INSERT INTO attack_chain_edges (id,project_id,source_node,target_node,"
            "edge_type,weight,created_at) VALUES (?,?,?,?,?,?,?)",
            (eid, pid, source_node, target_node, edge_type, int(weight), db.now()))
        conn.commit()
    finally:
        conn.close()
    return {"id": eid, "source_node": source_node, "target_node": target_node,
            "edge_type": edge_type}


def chain_list(project_id):
    pid = resolve_project(project_id)
    conn = db.get_conn()
    try:
        nodes = [dict(r) for r in conn.execute(
            "SELECT id,node_name,node_type,risk_score,metadata_json FROM "
            "attack_chain_nodes WHERE project_id=? ORDER BY created_at", (pid,))]
        edges = [dict(r) for r in conn.execute(
            "SELECT id,source_node,target_node,edge_type,weight FROM "
            "attack_chain_edges WHERE project_id=? ORDER BY created_at", (pid,))]
        return {"nodes": nodes, "edges": edges}
    finally:
        conn.close()


# ============ 产物 ============

def artifact_link(project_id, file_path, description="", conversation_id=""):
    pid = resolve_project(project_id)
    file_path = _clean(file_path)
    if not file_path:
        raise ValueError("file_path 不能为空")
    if not os.path.isfile(file_path):
        raise ValueError("文件不存在: %s" % file_path)
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    sha = h.hexdigest()
    size = os.path.getsize(file_path)
    aid = db.new_id()
    conn = db.get_conn()
    try:
        get_project_or_raise(conn, pid)
        conn.execute(
            "INSERT INTO artifacts (id,project_id,conversation_id,file_path,"
            "description,sha256,size_bytes,created_at) VALUES (?,?,?,?,?,?,?,?)",
            (aid, pid, _clean(conversation_id), file_path, _clean(description),
             sha, size, db.now()))
        conn.commit()
    finally:
        conn.close()
    return {"id": aid, "sha256": sha, "size_bytes": size, "file_path": file_path}


def artifact_list(project_id):
    pid = resolve_project(project_id)
    conn = db.get_conn()
    try:
        rows = conn.execute(
            "SELECT id,conversation_id,file_path,description,sha256,size_bytes,"
            "created_at FROM artifacts WHERE project_id=? ORDER BY created_at",
            (pid,)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ============ 导出 / 导入 ============

def project_export(project_id):
    """导出项目全量数据为 dict(备份/迁移/交接)"""
    pid = resolve_project(project_id)
    conn = db.get_conn()
    try:
        proj = get_project_or_raise(conn, pid)
        data = {
            "app": APP_NAME,
            "exported_at": db.now(),
            "project": proj,
            "facts": [dict(r) for r in conn.execute(
                "SELECT * FROM facts WHERE project_id=? ORDER BY created_at", (pid,))],
            "fact_edges": [dict(r) for r in conn.execute(
                "SELECT * FROM fact_edges WHERE project_id=? ORDER BY created_at", (pid,))],
            "assets": [dict(r) for r in conn.execute(
                "SELECT * FROM assets WHERE project_id=? ORDER BY created_at", (pid,))],
            "vulnerabilities": [dict(r) for r in conn.execute(
                "SELECT * FROM vulnerabilities WHERE project_id=? ORDER BY created_at", (pid,))],
            "attack_chain": {
                "nodes": [dict(r) for r in conn.execute(
                    "SELECT * FROM attack_chain_nodes WHERE project_id=? ORDER BY created_at", (pid,))],
                "edges": [dict(r) for r in conn.execute(
                    "SELECT * FROM attack_chain_edges WHERE project_id=? ORDER BY created_at", (pid,))],
            },
            "artifacts": [dict(r) for r in conn.execute(
                "SELECT * FROM artifacts WHERE project_id=? ORDER BY created_at", (pid,))],
        }
        return data
    finally:
        conn.close()


def _safe_project_name(name):
    """Windows 非法字符过滤 + 去首尾空白"""
    return re.sub(r'[\\\\/:*?"<>|]', "_", _clean(name)) or "project"


def project_import(data, new_name=None):
    """导入 export 的 JSON dict,重建项目(全新 id;重名加时间戳后缀)。

    返回 (new_pid, stats)。
    """
    if not isinstance(data, dict) or data.get("app") != APP_NAME:
        raise ValueError("不是有效的 pentrack 导出数据")
    proj_src = data.get("project") or {}
    name = _clean(new_name) or _clean(proj_src.get("name")) or "导入项目"
    conn = db.get_conn()
    try:
        dup = conn.execute("SELECT 1 FROM projects WHERE name=?", (name,)).fetchone()
        if dup:
            name = "%s_imported_%s" % (name, datetime.datetime.now().strftime("%H%M%S"))
        new_pid = db.new_id()
        now = db.now()
        conn.execute(
            "INSERT INTO projects (id,name,target,status,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?)",
            (new_pid, name, _clean(proj_src.get("target")),
             _clean(proj_src.get("status")) or "active", now, now))

        def _reinsert_simple(table, rows):
            if not rows:
                return
            cols = [c for c in rows[0].keys() if c != "id"]
            ph = ",".join("?" * len(cols))
            for r in rows:
                vals = [new_pid if c == "project_id" else r[c] for c in cols]
                conn.execute(
                    "INSERT INTO %s (id,%s) VALUES (?,%s)" % (table, ",".join(cols), ph),
                    [db.new_id()] + vals)

        _reinsert_simple("facts", data.get("facts") or [])
        _reinsert_simple("fact_edges", data.get("fact_edges") or [])
        _reinsert_simple("assets", data.get("assets") or [])
        _reinsert_simple("vulnerabilities", data.get("vulnerabilities") or [])
        _reinsert_simple("attack_chain_nodes", data.get("attack_chain", {}).get("nodes") or [])
        _reinsert_simple("attack_chain_edges", data.get("attack_chain", {}).get("edges") or [])
        _reinsert_simple("artifacts", data.get("artifacts") or [])
        conn.commit()
        stats = {
            "facts": len(data.get("facts") or []),
            "fact_edges": len(data.get("fact_edges") or []),
            "assets": len(data.get("assets") or []),
            "vulnerabilities": len(data.get("vulnerabilities") or []),
            "chain_nodes": len(data.get("attack_chain", {}).get("nodes") or []),
            "chain_edges": len(data.get("attack_chain", {}).get("edges") or []),
            "artifacts": len(data.get("artifacts") or []),
        }
        return {"id": new_pid, "name": name, "stats": stats}
    finally:
        conn.close()


# ============ 报告 ============

def report_generate(project_id, template="full", out_path=None):
    """生成 markdown 报告,返回 (markdown, save_path)。

    优先 core.report.generate;不存在时内联简单生成(兜底)。
    """
    pid = resolve_project(project_id)
    try:
        from core import report
        md, path = report.generate(pid, template=template)
    except ImportError:
        md, path = _report_inline(pid)
    if out_path:
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(md)
        path = out_path
    return md, path


def _report_inline(pid):
    """report.py 缺失时的内联兜底(极简报告)"""
    conn = db.get_conn()
    try:
        proj = get_project_or_raise(conn, pid)
        facts = [dict(r) for r in conn.execute(
            "SELECT fact_key,category,summary,confidence FROM facts "
            "WHERE project_id=? ORDER BY created_at", (pid,))]
        assets = [dict(r) for r in conn.execute(
            "SELECT host,domain,ip,port,service FROM assets "
            "WHERE project_id=? ORDER BY created_at", (pid,))]
        vulns = [dict(r) for r in conn.execute(
            "SELECT title,target,severity,status FROM vulnerabilities "
            "WHERE project_id=? ORDER BY created_at", (pid,))]
    finally:
        conn.close()
    L = ["# %s 渗透测试报告" % _clean(proj["name"])]
    L.append("")
    L.append("- 项目ID: %s" % pid)
    L.append("- 目标: %s" % (_clean(proj.get("target")) or "-"))
    L.append("- 生成时间: %s" % db.now())
    L.append("")
    L.append("## 资产(%d)" % len(assets))
    for a in assets:
        parts = " ".join(x for x in (a.get("host"), a.get("domain"), a.get("ip"),
                                     a.get("port"), a.get("service")) if x)
        L.append("- %s" % parts)
    L.append("")
    L.append("## 漏洞(%d)" % len(vulns))
    for v in vulns:
        L.append("- [%s] %s @ %s (%s)" % (
            v.get("severity"), v.get("title"), v.get("target") or "-", v.get("status")))
    L.append("")
    L.append("## 事实(%d)" % len(facts))
    for f in facts:
        L.append("- [%s] %s: %s (置信度 %s)" % (
            f.get("category"), f.get("fact_key"), f.get("summary"), f.get("confidence")))
    L.append("")
    md = "\\n".join(L)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    reports_dir = os.path.join(root, "reports")
    os.makedirs(reports_dir, exist_ok=True)
    stamp = "%s_%s" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), db.new_id()[:4])
    path = os.path.join(reports_dir, "%s_%s.md" % (_safe_project_name(proj["name"]), stamp))
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    return md, path

# ══════════════════════════════════════════════════════════════════════════
# 画板镜像钩子（2026-09-19 数据层下沉）
# ══════════════════════════════════════════════════════════════════════════
#
# 为什么下沉到这里：`canvas_bridge.mirror_*` 原先只在 mcp_server.py 的 4 个
# MCP 工具里被调用，走 CLI(pentrack.py) 或 scripts/*.py 落库时**完全绕过**
# ⇒ 独立画板页看不到数据（实测画板库 pentrack-* 分区数 = 0）。
#
# 与既有 `desredteam_sync` 钩子的关系：**互补，不是替代**
#   · desredteam_sync → 平台（DRT 模式页 / 项目库）
#   · canvas_bridge   → 画板库 u_pentest_*（独立画板/资产/漏洞页）
#
# 纪律（与既有钩子一致）：
#   · **永不抛异常** —— 镜像失败绝不影响 pentrack 主写入
#   · **幂等** —— canvas_bridge 内部按业务键去重
#   · 可用 PENTRACK_CANVAS_SYNC=0 整体关闭
def _canvas_mirror(kind, project_id, payload):
    """统一入口：kind ∈ {fact, asset, finding}；返回一句话状态（失败也返回）。"""
    try:
        from . import canvas_bridge as _cb
        pid = resolve_project(project_id) if project_id else ""
        fn = {
            "fact": _cb.mirror_fact,
            "asset": _cb.mirror_asset,
            "finding": _cb.mirror_finding,
        }.get(kind)
        if fn is None:
            return "skipped: unknown kind"
        return fn(pid, payload)
    except Exception as e:  # 绝不外抛
        return "canvas mirror error: %s" % e

