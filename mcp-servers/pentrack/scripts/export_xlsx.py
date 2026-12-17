# -*- coding: utf-8 -*-
"""
pentrack xlsx 导出 — 股权穿透视角 + 供应链视角
用法: python scripts/export_xlsx.py --proj <项目id或名> [--view equity|supply|all] [--out 文件.xlsx]

数据源: core/services 的 fact_list / fact_graph / asset_list
- equity 视角: 公司节点(company/* JSON body) + 持股关系(contains 边,BFS 层级) + 融资记录
- supply 视角: 供应链公司(supply*/supplychain*/company) + 域名资产 + 系统清单 + 招投标
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict, deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import services as svc  # noqa: E402

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402

HEADER_FILL = PatternFill("solid", fgColor="4A4F57")
HEADER_FONT = Font(color="FFFFFF", bold=True)
TITLE_FILL = PatternFill("solid", fgColor="3A3F45")
SUB_FILL = PatternFill("solid", fgColor="EDEFF3")
ZEBRA_FILL = PatternFill("solid", fgColor="F5F6F8")
THIN = Side(style="thin", color="E1E5EB")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
RED_FONT = Font(color="E60012")  # 商务红点缀: 关键数字列
WRAP = Alignment(vertical="top", wrap_text=True)

# company body JSON 字段 (pentrack equity_import 约定)
COMPANY_FIELDS = ["name", "ratio", "legal", "city", "creditCode", "regcap",
                  "esdate", "status", "website", "domains", "emails", "note"]
COMPANY_COLS = ["fact_key", "公司名", "持股比例%", "法人", "城市", "信用代码",
                "注册资本", "成立日期", "状态", "官网", "域名", "邮箱", "备注"]


def parse_json_body(fact):
    """body 优先 JSON,失败回退文本 dict"""
    b = fact.get("body") or ""
    if isinstance(b, dict):
        return b
    try:
        d = json.loads(b)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def fact_map(facts):
    return {f["fact_key"]: f for f in facts}


def name_of(fact, key=None):
    """公司节点显示名: body.name > summary > fact_key"""
    if fact is None:
        return key or ""
    b = parse_json_body(fact)
    return b.get("name") or fact.get("summary") or key or fact.get("fact_key", "")


# ============ equity 视角 ============

def company_rows(facts):
    """Sheet1 公司节点"""
    rows = []
    for f in facts:
        if f.get("category") != "company" and not f["fact_key"].startswith("company/"):
            continue
        b = parse_json_body(f)
        rows.append([
            f["fact_key"],
            name_of(f),
            b.get("ratio", ""),
            b.get("legal", ""),
            b.get("city", ""),
            b.get("creditCode", ""),
            b.get("regcap", ""),
            b.get("esdate", ""),
            b.get("status", ""),
            b.get("website", ""),
            " ".join(b.get("domains") or []),
            " ".join(b.get("emails") or []),
            b.get("note", ""),
        ])
    return rows


def equity_edges(facts, edges):
    """Sheet2 持股关系: contains 边 company->company,BFS 算层级,比例取子节点 body.ratio"""
    fmap = fact_map(facts)
    contains = [e for e in edges if e.get("edge_type") == "contains"
                and e["source"].startswith("company/")
                and e["target"].startswith("company/")]
    children = defaultdict(list)
    parents = defaultdict(list)
    for e in contains:
        children[e["source"]].append(e["target"])
        parents[e["target"]].append(e["source"])
    # 根 = company 节点中无 contains 入边的
    roots = [k for k in fmap if k.startswith("company/") and not parents[k]]
    if not roots and contains:
        roots = [e["source"] for e in contains]
    # BFS 层级
    level = {}
    q = deque((r, 1) for r in roots)
    while q:
        k, lv = q.popleft()
        if k in level:
            continue
        level[k] = lv
        for c in children[k]:
            if c not in level:
                q.append((c, lv + 1))
    rows = []
    for e in contains:
        sub = fmap.get(e["target"])
        ratio = parse_json_body(sub).get("ratio", "") if sub else ""
        rows.append([level.get(e["source"], ""), name_of(fmap.get(e["source"]), e["source"]),
                     name_of(sub, e["target"]), ratio, e["source"], e["target"]])
    return rows


def financing_rows(facts):
    """Sheet3 融资记录: financing/* facts body.list + company body.financing + 文本融资史"""
    rows = []
    for f in facts:
        key, cat = f["fact_key"], f.get("category")
        if cat == "financing" or key.startswith("financing/"):
            b = parse_json_body(f)
            lst = b.get("list") if isinstance(b, dict) else None
            if isinstance(lst, list):
                for it in lst:
                    rows.append([key, it.get("date", ""), it.get("round", ""),
                                 it.get("amount", ""), " ".join(it.get("investors") or [])])
            else:
                rows.append([key, "", "", "", str(f.get("body") or "")[:500]])
        elif cat == "company" or key.startswith("company/"):
            b = parse_json_body(f)
            fin = b.get("financing") if isinstance(b, dict) else None
            if isinstance(fin, list):
                for it in fin:
                    rows.append([key, it.get("date", ""), it.get("round", ""),
                                 it.get("amount", ""), " ".join(it.get("investors") or [])])
            # 文本 body 融资史兜底
            body = f.get("body") or ""
            if isinstance(body, str) and "融资史" in body:
                m = re.search(r"融资史[:：]\s*(.+)", body, re.S)
                if m:
                    rows.append([key, "", "", "", m.group(1).strip()[:500]])
    return rows


# ============ supply 视角 ============

def supply_company_rows(facts):
    """Sheet1 供应链公司: supply*/supplychain*/company 类全部"""
    rows = []
    for f in facts:
        key, cat = f["fact_key"], f.get("category")
        if not (cat in ("company", "supply", "supplychain", "infra", "business")
                or key.startswith(("supply/", "supplychain/", "company/"))):
            continue
        b = parse_json_body(f)
        rows.append([
            key, name_of(f),
            "company" if key.startswith("company/") else (cat or "supply"),
            f.get("summary") or "",
            b.get("legal", ""), b.get("regcap", ""),
            b.get("website", ""), " ".join(b.get("emails") or []),
            b.get("address", ""),
        ])
    return rows


def asset_rows(assets):
    """Sheet2 域名资产"""
    return [[a.get("host", ""), a.get("domain", ""), a.get("ip", ""),
             a.get("port", ""), a.get("service", ""), a.get("source", ""),
             a.get("created_at", "")] for a in assets]


# 行形态: [- ] host(:port) [(ip:port)] [业务名]
SYSTEM_LINE = re.compile(
    r"^\s*[-•*]?\s*([A-Za-z0-9._-]+(?:\.[A-Za-z]{2,})?)"
    r"(?::(\d+))?"
    r"(?:\s*\((\d{1,3}(?:\.\d{1,3}){3})(?::(\d+))?\))?"
    r"(?:\s+\(([^)]*)\))?"
    r"\s*(.*)$"
)


def system_rows(facts):
    """Sheet3 系统清单: asset/systems_* / supply/*_systems 等 fact body 逐行解析"""
    rows = []
    for f in facts:
        key = f["fact_key"]
        body = f.get("body") or ""
        if not isinstance(body, str):
            continue
        hit = ("systems" in key or key.startswith(("asset/", "supply/", "supplychain/"))
               and ("system" in key.lower() or "系统" in body[:200]))
        if not hit:
            continue
        for ln in body.splitlines():
            ln = ln.strip()
            if not ln or ln.startswith(("小蓝本", "1.", "2.")):
                continue
            m = SYSTEM_LINE.match(ln)
            if m and m.group(1) and "." in m.group(1):
                host, port, ip, ipport, paren, biz = m.groups()
                # 纯裸域名无端口无IP无业务名 → 不归类系统
                if not (port or ip or ipport or biz):
                    continue
                biz = re.sub(r"\s*title=.*$", "", biz or "").strip()  # title= 噪音
                biz = re.sub(r"^=\s*", "", biz).strip()  # "host = 业务名" 分隔符
                rows.append([key, host, ip or "", port or ipport or "",
                             biz or (paren or "")])
    return rows


def bidding_rows(facts):
    """Sheet4 招投标: fact_key 含 bidding/招投标 或 body 含招标/中标 的 fact,行级输出"""
    rows = []
    for f in facts:
        key = f["fact_key"]
        body = f.get("body") or ""
        if isinstance(body, dict):
            body = json.dumps(body, ensure_ascii=False)
        body = str(body)
        if not ("bidding" in key or "招标" in key or "招投标" in key
                or "招标" in body or "中标" in body or "供应商" in body):
            continue
        lines = [l for l in body.splitlines() if l.strip()]
        if not lines:
            rows.append([key, ""])
            continue
        for ln in lines:
            rows.append([key, ln.strip()])
    return rows


# ============ workbook 构建 ============

SHEETS = {
    "equity": [("公司节点", COMPANY_COLS, company_rows),
               ("持股关系", ["层级", "母公司", "子公司", "持股比例%", "母fact_key", "子fact_key"], equity_edges),
               ("融资记录", ["fact_key", "日期", "轮次", "金额", "投资方/详情"], financing_rows),
               ("域名资产", ["host", "domain", "ip", "port", "service", "来源", "创建时间"], asset_rows)],
    "supply": [("供应链公司", ["fact_key", "公司名", "类别", "定位/简介", "法人",
                             "注册资本", "官网", "邮箱", "地址"], supply_company_rows),
               ("域名资产", ["host", "domain", "ip", "port", "service", "来源", "创建时间"], asset_rows),
               ("系统清单", ["fact_key", "系统/主机", "IP", "端口", "业务/平台名"], system_rows),
               ("招投标", ["fact_key", "内容"], bidding_rows)],
}


def write_sheet(ws, cols, rows, title="", subtitle="", red_cols=()):
    """商务报表样式: 标题行(深灰) + 副标题(浅灰) + 表头(中灰白字) + 斑马纹 + 细边框
    red_cols: 1-indexed 列集合, 非空值红字点缀(品牌红 #e60012)"""
    ncol = len(cols)
    r = 1
    if title:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncol)
        c = ws.cell(row=r, column=1, value=title)
        c.fill = TITLE_FILL
        c.font = Font(color="FFFFFF", bold=True, size=12)
        c.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[r].height = 24
        r += 1
    if subtitle:
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=ncol)
        c = ws.cell(row=r, column=1, value=subtitle)
        c.fill = SUB_FILL
        c.font = Font(color="6C757D", size=9)
        c.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[r].height = 15
        r += 1
    for ci, h in enumerate(cols, 1):
        c = ws.cell(row=r, column=ci, value=h)
        c.fill = HEADER_FILL
        c.font = HEADER_FONT
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = BORDER
    ws.row_dimensions[r].height = 18
    header_row = r
    for ri, row in enumerate(rows):
        rr = header_row + 1 + ri
        for ci, v in enumerate(row, 1):
            c = ws.cell(row=rr, column=ci, value=v)
            c.border = BORDER
            c.alignment = WRAP
            if ri % 2 == 1:
                c.fill = ZEBRA_FILL
            if ci in red_cols and v not in (None, ""):
                c.font = RED_FONT
    ws.freeze_panes = "A%d" % (header_row + 1)
    for ci in range(1, ncol + 1):
        width = max([len(str(cols[ci - 1]))] +
                    [len(str(r[ci - 1])) for r in rows[:200] if ci - 1 < len(r)])
        ws.column_dimensions[get_column_letter(ci)].width = min(max(width + 2, 8), 60)


def _resolve(proj):
    """id 或名称关键字 -> 项目 id(services.resolve_project 只认 id/当前项目,名称直接透传)"""
    proj = str(proj or "").strip()
    if not proj:
        return svc.resolve_project(None)
    ids = {p["id"] for p in svc.project_list()}
    if proj in ids:
        return proj
    name = proj
    exact = [p for p in svc.project_list() if p["name"] == name]
    if len(exact) == 1:
        return exact[0]["id"]
    cands = [p for p in svc.project_list() if name in p["name"] or p["name"] in name]
    if len(cands) == 1:
        return cands[0]["id"]
    if len(cands) > 1:
        raise ValueError("名称匹配多个项目: %s" % ", ".join(p["name"] for p in cands))
    raise ValueError("项目不存在: %s" % name)


def build(project_id, view="all", proj_name=""):
    facts = svc.fact_list(project_id)
    edges = svc.fact_graph(project_id)["edges"]
    assets = svc.asset_list(project_id)
    wb = Workbook()
    wb.remove(wb.active)
    views = ["equity", "supply"] if view == "all" else [view]
    now = __import__("datetime").datetime.now().strftime("%Y-%m-%d %H:%M")
    labels = {"equity": "股权穿透", "supply": "供应链"}
    # 红列(1-indexed): equity 两个比例列红字点缀; supply 系统清单 IP 列
    red_map = {"equity-公司节点": (3,), "equity-持股关系": (4,), "supply-系统清单": (3,)}
    for v in views:
        for sheet_name, cols, fn in SHEETS[v]:
            ws = wb.create_sheet("%s-%s" % (v, sheet_name))
            if fn is asset_rows:
                rows = fn(assets)
            elif fn is equity_edges:
                rows = fn(facts, edges)
            else:
                rows = fn(facts)
            title = "%s · %s" % (proj_name, labels[v]) if proj_name else labels[v]
            write_sheet(ws, cols, rows, title=title,
                        subtitle="导出时间: %s | pentrack" % now,
                        red_cols=red_map.get("%s-%s" % (v, sheet_name), ()))
    return wb


def run(project_id, view="all", out=""):
    project_id = _resolve(project_id)
    proj = [p for p in svc.project_list() if p["id"] == project_id]
    proj_name = proj[0]["name"] if proj else project_id
    wb = build(project_id, view, proj_name)
    if not out:
        safe = re.sub(r'[\\/:*?"<>|]', "_", str(proj_name)) or "project"
        exp_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "exports")
        os.makedirs(exp_dir, exist_ok=True)
        out = os.path.join(exp_dir, "%s_%s_%s.xlsx" % (safe, view,
                            __import__("datetime").datetime.now().strftime("%Y%m%d_%H%M%S")))
    wb.save(out)
    stats = " | ".join("%s=%d行" % (ws.title, ws.max_row - 1) for ws in wb.worksheets)
    return out, stats


def main():
    ap = argparse.ArgumentParser(description="pentrack xlsx 导出")
    ap.add_argument("--proj", help="项目 id 或名称关键字")
    ap.add_argument("--view", default="all", choices=["equity", "supply", "all"],
                    help="equity=股权穿透 | supply=供应链 | all=两者(默认)")
    ap.add_argument("--out", default="", help="输出文件路径(默认 exports/ 自动命名)")
    args = ap.parse_args()
    pid = svc.resolve_project(args.proj or None)
    out, stats = run(pid, args.view, args.out)
    print("已导出到: %s" % out)
    print(stats)


if __name__ == "__main__":
    main()
