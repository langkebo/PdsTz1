# -*- coding: utf-8 -*-
"""canvas_bridge.py — pentrack 写入 → 画板库 (u_pentest_*) 的镜像桥接。

## 目标（2026-09-12 用户钦定：「同时保证独立页面的画板数据也能到位，统一」）

Desktop 里存在两条独立的落库链，此前**互不相通**：

    链 A  pentest_add_* (dsh-pentest-store 插件) → 画板库 u_pentest_*  → 独立页(画板/资产/漏洞)
    链 B  asset_batch_add / fact_add / vuln_add (pentrack MCP) → pentrack.db
                                                              → _drt_sync → 平台库 → DRT 模式页

后果：用链 B 写的资产/漏洞，**独立页永远看不到**（用户实测：DRT 模式有、独立页没有）。

本模块把 **链 B 的产出镜像进画板库**，达成"写入一次，两处可见"。

## 纪律（与 _drt_sync_* 同）

  · **只追加**，绝不修改/删除画板库既有行（画板库归 dsh-pentest-store 所有）
  · **幂等**：按业务键去重，重复调用不产生重复行
  · **永不抛异常**：镜像失败不影响 pentrack 主写入；原因写进 result["_canvas_sync"]
  · **可关闭**：PENTRACK_CANVAS_SYNC=0 时整体跳过（排障用）

## session 分区

画板按 sessionId 分区。pentrack 没有会话概念，这里用 `pentrack-<project_id>`
作为稳定 sessionId —— 同一项目的资产在画板里聚成一个会话，可整体查看。
"""
from __future__ import annotations

import json
import os
import sqlite3

# 是否启用（默认开）
_ENABLED = os.environ.get("PENTRACK_CANVAS_SYNC", "1").strip() not in ("0", "false", "False", "")


def _canvas_db_paths():
    """按可信度列出候选画板库路径。"""
    out = []
    env = os.environ.get("DSH_PENTEST_CANVAS_DB", "").strip()
    if env:
        out.append(env)
    for k in ("DSH_HOME", "DSH_DESKTOP_HOME"):
        v = os.environ.get(k, "").strip()
        if v:
            out.append(os.path.join(v, "storages", "pentest-sessions.db"))
    appdata = os.environ.get("APPDATA", "")
    if appdata:
        out.append(os.path.join(appdata, "dsh-desktop-dev", "harness", "storages", "pentest-sessions.db"))
        out.append(os.path.join(appdata, "dsh-desktop", "harness", "storages", "pentest-sessions.db"))
    out.append(os.path.join(os.path.expanduser("~"), ".dsh", "storages", "pentest-sessions.db"))
    out.append(os.path.join(os.path.expanduser("~"), ".dsh-deepseek", "storages", "pentest-sessions.db"))
    return out


def canvas_db_path():
    for p in _canvas_db_paths():
        try:
            if p and os.path.isfile(p):
                return p
        except Exception:
            pass
    return None


def _session_id(project_id):
    pid = str(project_id or "").strip()
    return f"pentrack-{pid}" if pid else None


def _conn(path):
    c = sqlite3.connect(path, timeout=5.0)
    c.execute("PRAGMA busy_timeout=5000")
    return c


def _tables(cur):
    return {r[0] for r in cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def _next_id(cur, sid, kind):
    tbl = f"u_pentest_{kind}s"
    prefix = f"{sid}:{kind}-"
    mx = 0
    for (k,) in cur.execute(f'SELECT key FROM "{tbl}" WHERE key LIKE ?', (prefix + "%",)).fetchall():
        try:
            mx = max(mx, int(str(k).rsplit(f"{kind}-", 1)[-1]))
        except Exception:
            pass
    return f"{kind}-{mx + 1}"


def _ensure_goal(cur, sid, target="", objective=""):
    """确保会话有 goal（画板的分区键）。**已存在时按需补空字段**。

    ⚠️ 旧版一旦 goal 存在就直接 return False，即使 objective/target 是空的
    也不再补 —— 结果画板卡片**只有一个名字**（客户反馈第四条）。
    现在：仅当 goal 是我们自己镜像建的（authorization 带 pentrack 标记）、
    且对应字段为空时才回填，**绝不动用户在画板里手写的 goal**。

    另外要不要 objective 兜底文案？给 —— 否则卡片上永远空白，
    用户不知道为什么。用可识别的标记，便于日后区分"自动填的"与"用户写的"。
    """
    if "u_pentest_goals" not in _tables(cur):
        return False
    row = cur.execute('SELECT value FROM "u_pentest_goals" WHERE key=?', (sid,)).fetchone()
    auto_mark = "pentrack 镜像写入"
    if row:
        try:
            goal = json.loads(row[0])
        except Exception:
            return False
        # 只回填"我们自己建的" goal，且只补空字段
        if auto_mark not in str(goal.get("authorization") or ""):
            return False
        changed = False
        if not str(goal.get("target") or "").strip() and target:
            goal["target"] = target
            changed = True
        if not str(goal.get("objective") or "").strip():
            goal["objective"] = objective or "pentrack 落库镜像（目标/意图见探索链路）"
            changed = True
        if changed:
            cur.execute('UPDATE "u_pentest_goals" SET value=? WHERE key=?',
                        (json.dumps(goal, ensure_ascii=False), sid))
        return changed
    goal = {
        "id": "goal-1",
        "sessionId": sid,
        "target": target or "",
        "objective": objective or "pentrack 落库镜像（目标/意图见探索链路）",
        "authorization": auto_mark + "（mcp_server 双写）",
    }
    cur.execute('INSERT INTO "u_pentest_goals"(key,value) VALUES(?,?)',
                (sid, json.dumps(goal, ensure_ascii=False)))
    return True


def _find_by(cur, sid, kind, field, value):
    """按业务字段在已有行里找（幂等去重）。"""
    tbl = f"u_pentest_{kind}s"
    for k, v in cur.execute(f'SELECT key,value FROM "{tbl}" WHERE key LIKE ?',
                            (f"{sid}:%",)).fetchall():
        try:
            o = json.loads(v)
        except Exception:
            continue
        if str(o.get(field, "")).strip() == str(value).strip():
            return o
    return None


def _insert(cur, sid, kind, payload):
    tbl = f"u_pentest_{kind}s"
    node_id = payload.get("id") or _next_id(cur, sid, kind)
    payload = dict(payload)
    payload["id"] = node_id
    payload["sessionId"] = sid
    cur.execute(f'INSERT OR REPLACE INTO "{tbl}"(key,value) VALUES(?,?)',
                (f"{sid}:{node_id}", json.dumps(payload, ensure_ascii=False)))
    return node_id


# ══════════════════════════════════════════════════════════════════════════
# schema 适配层（2026-09-19 客户实机故障后补）
# ══════════════════════════════════════════════════════════════════════════
#
# ⚠️ 为什么必须有这一层：本模块是**裸 SQLite 直写**画板库的，
#    绕过了 `dsh-pentest-store` 的 zod 校验。而 `dsh-storage-domain.open()`
#    会**重新校验每一条**记录，未声明 `invalidRecords` 时**任意一条不合规
#    就让整个 pentest 域 open 失败** —— DB 里数据都在，但工具全部读不到。
#
#    客户实测（2026-09-19）：DB 有 9 资产/13 漏洞，pentest_* 工具报错不可用。
#    根因就是这里写进去的记录违反了 schema：
#      · kind 直接取 category（'flag' 不在 FACT_KINDS）
#      · confidence 传字符串（'high'，schema 要 number 0..1）
#      · finding 不写 intentId（必填）
#      · detail 可能为空（min(1)）
#
#    （同时已在 `dsh-pentest-store` 声明 `invalidRecords: 'backup-and-skip'`
#      做兜底 —— 两层防护：这里不产脏数据，那边遇到脏数据也不炸域。）
# ══════════════════════════════════════════════════════════════════════════

#: 与 `dsh-pentest-store` 的 `FACT_KINDS` **必须一致**（顺序无关）。
_FACT_KINDS = ("port", "service", "vuln", "finding", "http", "info")

#: pentrack 的 category → 画板 fact.kind。
#: 未列出的归 'info'（**绝不透传原名** —— 那是 bug 的根源）。
_CATEGORY_TO_KIND = {
    "port": "port",
    "service": "service",
    "vuln": "vuln",
    "vulnerability": "vuln",
    "flag": "vuln",          # 拿到 flag 属于"可利用"级别的事实
    "finding": "finding",
    "http": "http",
    "request": "http",
    "response": "http",
    "extract": "http",
    "tested": "finding",
    "info": "info",
    "recon": "info",
    "note": "info",
    "general": "info",
    "equity": "info",
    "chain": "info",
}

#: 画板 finding.severity 的合法值（同 SEVERITIES）。
_SEVERITIES = ("critical", "high", "medium", "low", "info")

#: pentrack/平台的 confidence 词 → 画板要求的小数（0..1）。
_CONFIDENCE_WORDS = {
    "high": 0.9, "confirmed": 0.95, "certain": 1.0, "verified": 0.9,
    "medium": 0.6, "moderate": 0.6, "probable": 0.7,
    "low": 0.3, "tentative": 0.3, "unconfirmed": 0.3, "speculative": 0.2,
    "info": 0.5,
}


def _map_fact_kind(category):
    """pentrack category → 合法 FACT_KIND（永不透传未知值）。"""
    if category is None:
        return "info"
    s = str(category).strip().lower()
    return _CATEGORY_TO_KIND.get(s, "info")


def _map_confidence(value):
    """任意 confidence 表示 → 0..1 的 float（schema 要求 number）。

    接受：数字（clamp 到 0..1）/ 词（high/medium/low…）/ 无法识别 → 0.5。
    **绝不返回字符串** —— 那是让整个域炸掉的直接原因。
    """
    if isinstance(value, bool):          # bool 是 int 的子类，先挡掉
        return 0.5
    if isinstance(value, (int, float)):
        try:
            return max(0.0, min(1.0, float(value)))
        except Exception:
            return 0.5
    if value is None:
        return 0.5
    s = str(value).strip().lower()
    if s in _CONFIDENCE_WORDS:
        return _CONFIDENCE_WORDS[s]
    # 数字字符串（'0.8'）
    try:
        return max(0.0, min(1.0, float(s)))
    except Exception:
        return 0.5


def _map_severity(value):
    """映射到合法 severity；未知 → 'info'。"""
    if value is None:
        return "info"
    s = str(value).strip().lower()
    if s in _SEVERITIES:
        return s
    # 常见别名
    alias = {"moderate": "medium", "warning": "low", "error": "high", "fatal": "critical"}
    return alias.get(s, "info")


def _nonempty(text, fallback):
    """schema 要求 detail/title 等 min(1)；空则用 fallback 兜底。"""
    s = str(text or "").strip()
    if s:
        return s
    fb = str(fallback or "").strip()
    return fb or "(no detail)"


def _ensure_link_intent(cur, sid):
    """保证会话有一个 intent 作为 fact/finding 的挂载点，返回其 id。

    ⚠️ 为什么需要（客户反馈第四条）：`pentestFindingSchema` 的 `intentId`
    是**必填**，而我们原先根本不写 ⇒ 记录不合规 ⇒ 炸域。
    另外画板渲染也靠 intent 组织探索链路，没有它卡片会成为孤儿。

    幂等：按固定 detail 文本查找，已存在则复用。
    """
    label = "链 B·pentrack 镜像"
    for k, v in cur.execute(
            'SELECT key,value FROM "u_pentest_intents" WHERE key LIKE ?', (f"{sid}:%",)).fetchall():
        try:
            o = json.loads(v)
        except Exception:
            continue
        if str(o.get("detail") or "") == label:
            return o.get("id")
    return _insert(cur, sid, "intent", {
        "detail": label,
        "intent": label,
        "target": "",
    })


# ── 对外：三个镜像函数，返回一句话状态 ────────────────────────────────────

def mirror_asset(project_id, asset):
    if not _ENABLED:
        return "skipped: PENTRACK_CANVAS_SYNC=0"
    p = canvas_db_path()
    if not p:
        return "skipped: 未找到画板库"
    sid = _session_id(project_id)
    if not sid:
        return "skipped: 无 project_id"
    val = (str(asset.get("host") or asset.get("ip") or "")
           + (f":{asset.get('port')}" if asset.get("port") else ""))
    if not val:
        return "skipped: 空资产"
    try:
        c = _conn(p)
        try:
            cur = c.cursor()
            _ensure_goal(cur, sid, target=val)
            if _find_by(cur, sid, "asset", "value", val):
                c.commit()
                return f"ok: 已存在 asset={val}"
            typ = "service" if asset.get("port") else ("ip" if asset.get("ip") else "root-domain")
            nid = _insert(cur, sid, "asset", {
                "type": typ,
                "value": val,
                "meta": json.dumps({k: v for k, v in asset.items()
                                    if v not in (None, "", 0)}, ensure_ascii=False),
            })
            c.commit()
            return f"ok: asset={nid} ({val})"
        finally:
            c.close()
    except Exception as e:
        return f"failed: {type(e).__name__}: {str(e)[:140]}"


def mirror_finding(project_id, vuln):
    if not _ENABLED:
        return "skipped: PENTRACK_CANVAS_SYNC=0"
    p = canvas_db_path()
    if not p:
        return "skipped: 未找到画板库"
    sid = _session_id(project_id)
    if not sid:
        return "skipped: 无 project_id"
    title = str(vuln.get("title") or "").strip()
    if not title:
        return "skipped: 空标题"
    try:
        c = _conn(p)
        try:
            cur = c.cursor()
            _ensure_goal(cur, sid, target=str(vuln.get("target") or ""))
            if _find_by(cur, sid, "finding", "title", title):
                c.commit()
                return f"ok: 已存在 finding={title[:40]}"
            steps = []
            rs = vuln.get("reproduction_steps") or vuln.get("reproducibleSteps")
            if isinstance(rs, str) and rs.strip():
                steps = [s.strip() for s in rs.split("\n") if s.strip()] or [rs.strip()]
            elif isinstance(rs, list):
                steps = [str(s).strip() for s in rs if str(s).strip()]
            # ⚠️ schema 要求 reproducibleSteps **至少 1 条**（min(1)）；
            #    空数组会让整条 finding 不合规 -> 整个域 open 失败。
            if not steps:
                steps = ["（原始记录未提供复现步骤；请在 pentrack 补全）"]
            nid = _insert(cur, sid, "finding", {
                "title": title,
                "severity": _map_severity(vuln.get("severity")),
                "description": str(vuln.get("description") or vuln.get("impact") or ""),
                "target": str(vuln.get("target") or ""),
                "reproducibleSteps": steps,
                "vulnerabilityType": str(vuln.get("vulnerability_type") or ""),
                "evidence": str(vuln.get("evidence") or ""),
                # ⚠️ intentId 是 schema **必填**；原先不写 => 记录不合规 => 炸域。
                #    同时它也是画板把卡片挂到探索链路上的依据。
                "intentId": _ensure_link_intent(cur, sid),
            })
            c.commit()
            return f"ok: finding={nid} ({title[:40]})"
        finally:
            c.close()
    except Exception as e:
        return f"failed: {type(e).__name__}: {str(e)[:140]}"


def mirror_fact(project_id, fact):
    if not _ENABLED:
        return "skipped: PENTRACK_CANVAS_SYNC=0"
    p = canvas_db_path()
    if not p:
        return "skipped: 未找到画板库"
    sid = _session_id(project_id)
    if not sid:
        return "skipped: 无 project_id"
    fk = str(fact.get("fact_key") or "").strip()
    if not fk:
        return "skipped: 无 fact_key"
    try:
        c = _conn(p)
        try:
            cur = c.cursor()
            _ensure_goal(cur, sid, target=str(fact.get("target") or ""))
            if _find_by(cur, sid, "fact", "factKey", fk):
                c.commit()
                return f"ok: 已存在 fact={fk}"
            nid = _insert(cur, sid, "fact", {
                "factKey": fk,
                "kind": _map_fact_kind(fact.get("category") or fact.get("kind")),
                "detail": _nonempty(str(fact.get("body") or fact.get("summary") or ""), fk),
                "target": str(fact.get("target") or ""),
                "confidence": _map_confidence(fact.get("confidence")),
                "intentId": _ensure_link_intent(cur, sid),
            })
            c.commit()
            return f"ok: fact={nid} ({fk})"
        finally:
            c.close()
    except Exception as e:
        return f"failed: {type(e).__name__}: {str(e)[:140]}"


def status():
    """自检：画板库位置 + 各表行数 + 各会话分布。"""
    p = canvas_db_path()
    if not p:
        return {"path": None, "error": "未找到画板库", "searched": _canvas_db_paths(),
                "enabled": _ENABLED}
    out = {"path": p, "enabled": _ENABLED, "sessions": {}}
    try:
        c = _conn(p)
        cur = c.cursor()
        for t in ("u_pentest_goals", "u_pentest_intents", "u_pentest_facts",
                  "u_pentest_findings", "u_pentest_assets", "u_pentest_edges"):
            try:
                out[t] = cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            except Exception as e:
                out[t] = f"ERR {e}"
        try:
            for (k,) in cur.execute('SELECT key FROM "u_pentest_goals"').fetchall():
                out["sessions"][k] = {
                    "assets": cur.execute('SELECT COUNT(*) FROM "u_pentest_assets" WHERE key LIKE ?',
                                          (k + ":%",)).fetchone()[0],
                    "findings": cur.execute('SELECT COUNT(*) FROM "u_pentest_findings" WHERE key LIKE ?',
                                            (k + ":%",)).fetchone()[0],
                }
        except Exception:
            pass
        c.close()
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out
