# -*- coding: utf-8 -*-
"""
pentrack.py — 渗透作业知识库 CLI(纯 Python 标准库,零依赖)

业务逻辑全部走 core.services 统一数据层(与 MCP 共用,杜绝逻辑漂移)。

用法:
    python pentrack.py <命令> ...

子命令:
    proj add|list|select|current|delete   项目管理(delete=级联删除)
    fact add|list|graph|edge|search       事实与事实图谱(含关键词搜索)
    asset add|list                        资产(全字段去重)
    vuln add|list                         漏洞
    chain node|edge|list                  攻击链
    artifact link|list                    产物登记(自动 sha256/size)
    report gen                            生成 Markdown 报告(支持模板)
    export / import                       项目 JSON 导出 / 导入(备份恢复闭环)
  export-xlsx [--view equity|supply|all]    导出 xlsx 表格(股权穿透/供应链视角)
    export-xlsx                          导出 xlsx 表格(股权穿透/供应链视角)
    help                                  显示全部命令用法
"""
import argparse
import datetime
import json
import os
import re
import sys
import unicodedata

# 保证从任意工作目录运行都能 import core
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from core import services as svc
from core import db


# ============ 表格输出 ============

def disp_width(s):
    """显示宽度: 中日韩全角字符按 2 个字符宽计算,保证表格对齐"""
    w = 0
    for ch in str(s):
        w += 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
    return w


def pad(s, width, align="l"):
    """按显示宽度填充到指定宽度"""
    s = str(s)
    n = max(0, width - disp_width(s))
    return (" " * n + s) if align == "r" else (s + " " * n)


def print_table(headers, rows, aligns=None):
    """固定宽度对齐的简单表格(中文按 2 字符宽对齐)"""
    aligns = aligns or ["l"] * len(headers)
    widths = []
    for i, h in enumerate(headers):
        w = disp_width(h)
        for r in rows:
            w = max(w, disp_width(r[i]))
        widths.append(w)
    fmt_line = lambda vals: "| " + " | ".join(
        pad(v, widths[i], aligns[i]) for i, v in enumerate(vals)) + " |"
    print(fmt_line(headers))
    print("| " + " | ".join("-" * w for w in widths) + " |")
    for r in rows:
        print(fmt_line(r))


# ============ 通用 ============

def resolve_proj(args, need=True):
    """解析项目 id: 显式 --proj 优先,其次当前项目;无则报错退出"""
    try:
        return svc.resolve_project(getattr(args, "proj", None), need=need)
    except ValueError as e:
        sys.exit(str(e))


def _err(fn, *a, **kw):
    """执行 services 调用,ValueError 转为 sys.exit"""
    try:
        return fn(*a, **kw)
    except ValueError as e:
        sys.exit(str(e))


# ============ proj 项目管理 ============

def cmd_proj_add(args):
    r = _err(svc.project_create, args.name, args.target or "")
    print("已创建项目: %s  (id=%s, 已设为当前项目)" % (r["name"], r["id"]))


def cmd_proj_list(args):
    rows = svc.project_list()
    if not rows:
        print("(暂无项目)")
        return
    print_table(
        ["ID", "名称", "目标", "状态", "创建时间"],
        [[r["id"], r["name"], r["target"], r["status"], r["created_at"]] for r in rows])


def cmd_proj_select(args):
    conn = db.get_conn()
    try:
        # 支持名称关键字匹配
        kw = args.name.strip()
        row = conn.execute(
            "SELECT id,name FROM projects WHERE id=? OR name LIKE ? ORDER BY created_at DESC LIMIT 1",
            (kw, "%" + kw + "%")).fetchone()
        if not row:
            sys.exit("项目不存在: %s" % kw)
        pid = row["id"]
    finally:
        conn.close()
    r = _err(svc.project_select, pid)
    print("已选择当前项目: %s  (id=%s)" % (r["name"], r["id"]))


def cmd_proj_current(args):
    r = svc.project_current()
    if not r:
        print("(无当前项目)")
        return
    print("当前项目: %s  (id=%s, 目标=%s, 状态=%s)" % (
        r["name"], r["id"], r["target"] or "-", r["status"]))


def cmd_proj_delete(args):
    pid = args.proj or svc.read_current()
    if not pid:
        sys.exit("请指定 --proj 或先选择当前项目")
    confirm = args.yes
    if not confirm:
        ans = input("确认级联删除项目 %s? 该操作不可恢复 (y/N): " % pid).strip().lower()
        if ans not in ("y", "yes"):
            print("已取消")
            return
    r = _err(svc.project_delete, pid)
    print("已级联删除项目: %s (事实/资产/漏洞/攻击链/产物均已删除)" % r["deleted"])


# ============ fact 事实与图谱 ============

def cmd_fact_add(args):
    r = _err(svc.fact_add, args.proj, args.key, args.category or "general",
             args.summary or "", args.body or "", args.confidence or "medium",
             args.source or "")
    print("已添加事实: %s  (id=%s)" % (r["fact_key"], r["id"]))


def cmd_fact_list(args):
    rows = _err(svc.fact_list, args.proj, args.key or None)
    if not rows:
        print("(无事实记录)")
        return
    print_table(
        ["KEY", "分类", "置信度", "摘要", "来源", "创建时间"],
        [[r["fact_key"], r["category"], r["confidence"], r["summary"],
          r["source"], r["created_at"]] for r in rows])


def cmd_fact_search(args):
    kw = (args.keyword or "").strip()
    if not kw:
        sys.exit("请输入搜索关键词")
    rows = _err(svc.fact_search, args.proj, kw, args.limit or 50)
    if not rows:
        print("(无匹配事实, 关键词: %s)" % kw)
        return
    print_table(
        ["KEY", "分类", "置信度", "摘要", "创建时间"],
        [[r["fact_key"], r["category"], r["confidence"], r["summary"],
          r["created_at"]] for r in rows])
    print("共 %d 条(上限 %s), 关键词: %s" % (len(rows), args.limit or 50, kw))


def cmd_fact_graph(args):
    g = _err(svc.fact_graph, args.proj)
    if not g["nodes"] and not g["edges"]:
        print("(该项目的知识图谱为空)")
        return
    if g["nodes"]:
        print("节点(%d):" % len(g["nodes"]))
        for n in g["nodes"]:
            print("  %s" % n)
    if g["edges"]:
        print("边(%d):" % len(g["edges"]))
        for e in g["edges"]:
            print("  %s -> %s -> %s" % (e["source"], e["edge_type"], e["target"]))


def cmd_fact_edge(args):
    r = _err(svc.fact_edge, args.proj, args.from_key, args.to_key, args.type or "related")
    print("已添加事实边: %s -> %s -> %s  (id=%s)" % (
        r["source_key"], r["edge_type"], r["target_key"], r["id"]))


# ============ asset 资产 ============

def cmd_asset_add(args):
    r = _err(svc.asset_add, args.proj, args.host or "", args.domain or "",
             args.ip or "", args.port or "", args.service or "")
    if r.get("duplicated"):
        print("资产已存在,跳过: %s" % r.get("dedup_key"))
    else:
        print("已添加资产: %s  (id=%s, dedup_key=%s)" % (
            args.host or args.domain or args.ip or "(空)", r["id"], r["dedup_key"]))


def cmd_asset_list(args):
    rows = _err(svc.asset_list, args.proj)
    if not rows:
        print("(无资产记录)")
        return
    print_table(
        ["主机", "域名", "IP", "端口", "服务", "来源", "创建时间"],
        [[r["host"], r["domain"], r["ip"], r["port"], r["service"],
          r["source"], r["created_at"]] for r in rows])


# ============ vuln 漏洞 ============

def cmd_vuln_add(args):
    r = _err(svc.vuln_add, args.proj, args.title, args.target or "",
             args.severity or "medium", args.type or "", args.preconditions or "",
             args.repro or "", args.evidence or "", args.impact or "")
    print("已添加漏洞: %s  (id=%s, %s)" % (r["title"], r["id"], r["severity"]))


def cmd_vuln_list(args):
    rows = _err(svc.vuln_list, args.proj, args.severity or None)
    if not rows:
        print("(无漏洞记录)")
        return
    print_table(
        ["严重级别", "标题", "目标", "类型", "状态", "创建时间"],
        [[r["severity"], r["title"], r["target"], r["vulnerability_type"],
          r["status"], r["created_at"]] for r in rows])


# ============ chain 攻击链 ============

def cmd_chain_node(args):
    r = _err(svc.chain_node, args.proj, args.name, args.type or "info",
             args.risk if args.risk is not None else 0)
    print("已添加攻击链节点: %s  (id=%s, risk=%s)" % (r["node_name"], r["id"], r["risk_score"]))


def cmd_chain_edge(args):
    r = _err(svc.chain_edge, args.proj, args.from_node, args.to_node,
             args.type or "step", args.weight if args.weight is not None else 1)
    print("已添加攻击链边: %s --%s--> %s  (id=%s)" % (
        r["source_node"], r["edge_type"], r["target_node"], r["id"]))


def cmd_chain_list(args):
    c = _err(svc.chain_list, args.proj)
    if not c["nodes"] and not c["edges"]:
        print("(该项目的攻击链为空)")
        return
    if c["nodes"]:
        print("攻击链节点(%d):" % len(c["nodes"]))
        for n in c["nodes"]:
            print("  [%s] %s  (risk=%s)" % (n["node_type"], n["node_name"], n["risk_score"]))
    if c["edges"]:
        print("攻击链边(%d):" % len(c["edges"]))
        for e in c["edges"]:
            print("  %s --%s--> %s  (weight=%s)" % (
                e["source_node"], e["edge_type"], e["target_node"], e["weight"]))


# ============ artifact 产物 ============

def cmd_artifact_link(args):
    r = _err(svc.artifact_link, args.proj, args.path, args.desc or "", args.conv or "")
    print("已关联产物: %s  (id=%s, sha256=%s, %dB)" % (
        r["file_path"], r["id"], r["sha256"][:12], r["size_bytes"]))


def cmd_artifact_list(args):
    rows = _err(svc.artifact_list, args.proj)
    if not rows:
        print("(无产物记录)")
        return
    print_table(
        ["文件路径", "描述", "sha256(前12)", "大小(B)", "创建时间"],
        [[r["file_path"], r["description"], (r["sha256"] or "")[:12],
          r["size_bytes"], r["created_at"]] for r in rows])


# ============ report 报告 ============

def cmd_report_gen(args):
    md, path = _err(svc.report_generate, args.proj, args.template or "full", args.out or None)
    print("报告已生成: %s" % path)


# ============ export / import ============

def cmd_export(args):
    pid = resolve_proj(args)
    data = _err(svc.project_export, pid)
    if args.out:
        path = args.out
    else:
        exp_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exports")
        os.makedirs(exp_dir, exist_ok=True)
        safe = re.sub(r'[\\/:*?"<>|]', "_", str(data["project"]["name"])) or "project"
        path = os.path.join(exp_dir, "%s_%s.json" % (
            safe, datetime.datetime.now().strftime("%Y%m%d_%H%M%S")))
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("已导出项目 [%s] 到: %s" % (data["project"]["name"], path))
    print("包含: facts=%d edges=%d assets=%d vulns=%d chain_nodes=%d chain_edges=%d artifacts=%d"
          % (len(data["facts"]), len(data["fact_edges"]), len(data["assets"]),
             len(data["vulnerabilities"]), len(data["attack_chain"]["nodes"]),
             len(data["attack_chain"]["edges"]), len(data["artifacts"])))


def cmd_export_xlsx(args):
    """xlsx 表格导出: --view equity|supply|all"""
    pid = resolve_proj(args)
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "scripts"))
    from export_xlsx import run as xlsx_run
    try:
        out, stats = xlsx_run(pid, args.view, args.out)
    except ImportError as e:
        sys.exit("export_xlsx 需要 openpyxl: pip install openpyxl (%s)" % e)
    print("已导出 xlsx: %s" % out)
    print(stats)


def cmd_import(args):
    if not args.file:
        sys.exit("请指定 --file <导出JSON文件>")
    try:
        with open(args.file, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        sys.exit("读取导入文件失败: %s" % e)
    r = _err(svc.project_import, data, args.name or None)
    print("已导入项目: %s  (id=%s)" % (r["name"], r["id"]))
    print("导入内容: " + ", ".join("%s=%d" % (k, v) for k, v in r["stats"].items() if v))


# ============ help ============

USAGE = """\
pentrack — 渗透作业知识库 CLI(纯标准库,零依赖)

用法: python pentrack.py <命令> [参数]

项目管理:
  proj add <名称> [--target 目标]                         创建项目,输出项目ID,自动设为当前
  proj list                                               列出全部项目
  proj select <id或名称关键字>                             选择当前项目
  proj current                                            显示当前项目
  proj delete [--proj id] [--yes]                         级联删除项目(事实/资产/漏洞/链/产物)

事实与图谱:
  fact add --key <fact_key> [--category 分类] [--summary 摘要] [--body 详情]
           [--confidence high|medium|low] [--source 来源] [--proj id]
  fact list [--proj id] [--key 关键字]
  fact search <关键词> [--proj id] [--limit 上限]          模糊搜索 fact_key/category/summary/body/source
  fact graph [--proj id]                                   输出事实图谱(source -> edge_type -> target)
  fact edge --from <key> --to <key> [--type related|parent|child|uses] [--proj id]

资产:
  asset add --host <主机> [--domain 域名] [--ip IP] [--port 端口] [--service 服务] [--proj id]
  asset list [--proj id]

漏洞:
  vuln add --title <标题> [--target 目标] [--severity critical|high|medium|low|info]
          [--type 类型] [--preconditions 前置] [--repro 复现] [--evidence 证据] [--impact 影响] [--proj id]
  vuln list [--proj id] [--severity 过滤]

攻击链:
  chain node --name <节点名> [--type info|asset|vuln|webshell|c2|domain] [--risk 0-100] [--proj id]
  chain edge --from <节点> --to <节点> [--type step|exploit|pivot] [--weight 1-10] [--proj id]
  chain list [--proj id]

产物:
  artifact link --path <文件路径> [--desc 描述] [--conv 会话id] [--proj id]
  artifact list [--proj id]

报告:
  report gen [--proj id] [--out 输出文件] [--template full|simple]
                                                          生成 Markdown 报告(默认 full 完整版,
                                                          simple 精简版省略事实图谱/攻击链,
                                                          均含风险统计摘要)

导入导出:
  export [--proj id] [--out 输出文件]                      导出项目全量数据为 JSON(备份/迁移)
  export-xlsx [--proj id] [--view equity|supply|all]    导出 xlsx 表格(股权穿透/供应链视角,默认 all)
  import --file <导出JSON> [--name 新名称]                 导入项目(重名自动加后缀)

其他:
  help                                                     显示全部命令用法

说明: 所有命令默认使用当前项目(proj select 记忆),显式 --proj 优先;
      无当前项目且未指定 --proj 时,除 proj 系列外均会报错提示。
"""


def cmd_help(args):
    print(USAGE)


# ============ argparse 构建 ============

def _add_proj_arg(p):
    p.add_argument("--proj", default="", help="项目ID(默认使用当前项目)")


def build_parser():
    parser = argparse.ArgumentParser(
        prog="pentrack", description="渗透作业知识库 CLI(纯标准库,零依赖)")
    sub = parser.add_subparsers(dest="command")

    # ---- proj ----
    p_proj = sub.add_parser("proj", help="项目管理")
    sp = p_proj.add_subparsers(dest="proj_cmd")
    p = sp.add_parser("add", help="创建项目")
    p.add_argument("name", help="项目名称")
    p.add_argument("--target", default="", help="目标")
    p.set_defaults(func=cmd_proj_add)
    p = sp.add_parser("list", help="列出项目")
    p.set_defaults(func=cmd_proj_list)
    p = sp.add_parser("select", help="选择当前项目")
    p.add_argument("name", help="项目ID或名称关键字")
    p.set_defaults(func=cmd_proj_select)
    p = sp.add_parser("current", help="显示当前项目")
    p.set_defaults(func=cmd_proj_current)
    p = sp.add_parser("delete", help="级联删除项目")
    _add_proj_arg(p)
    p.add_argument("--yes", action="store_true", help="跳过确认")
    p.set_defaults(func=cmd_proj_delete)

    # ---- fact ----
    p_fact = sub.add_parser("fact", help="事实与图谱")
    sp = p_fact.add_subparsers(dest="fact_cmd")
    p = sp.add_parser("add", help="添加事实")
    p.add_argument("--key", required=True, help="事实KEY")
    p.add_argument("--category", default="", help="分类")
    p.add_argument("--summary", default="", help="摘要")
    p.add_argument("--body", default="", help="详情")
    p.add_argument("--confidence", default="", help="high|medium|low")
    p.add_argument("--source", default="", help="来源")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_fact_add)
    p = sp.add_parser("list", help="列出事实")
    p.add_argument("--key", default="", help="按 fact_key 关键字过滤")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_fact_list)
    p = sp.add_parser("search", help="关键词搜索事实")
    p.add_argument("keyword", help="搜索关键词")
    p.add_argument("--limit", default="50", help="返回上限(默认50,最大200)")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_fact_search)
    p = sp.add_parser("graph", help="输出事实图谱")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_fact_graph)
    p = sp.add_parser("edge", help="添加事实边")
    p.add_argument("--from", dest="from_key", required=True, help="源事实KEY")
    p.add_argument("--to", dest="to_key", required=True, help="目标事实KEY")
    p.add_argument("--type", default="", help="related|parent|child|uses")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_fact_edge)

    # ---- asset ----
    p_asset = sub.add_parser("asset", help="资产")
    sp = p_asset.add_subparsers(dest="asset_cmd")
    p = sp.add_parser("add", help="添加资产(全字段去重,重复自动跳过)")
    p.add_argument("--host", default="", help="主机")
    p.add_argument("--domain", default="", help="域名")
    p.add_argument("--ip", default="", help="IP")
    p.add_argument("--port", default="", help="端口")
    p.add_argument("--service", default="", help="服务")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_asset_add)
    p = sp.add_parser("list", help="列出资产")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_asset_list)

    # ---- vuln ----
    p_vuln = sub.add_parser("vuln", help="漏洞")
    sp = p_vuln.add_subparsers(dest="vuln_cmd")
    p = sp.add_parser("add", help="添加漏洞")
    p.add_argument("--title", required=True, help="标题")
    p.add_argument("--target", default="", help="目标")
    p.add_argument("--severity", default="", help="critical|high|medium|low|info")
    p.add_argument("--type", default="", help="漏洞类型")
    p.add_argument("--preconditions", default="", help="前置条件")
    p.add_argument("--repro", default="", help="复现步骤")
    p.add_argument("--evidence", default="", help="证据")
    p.add_argument("--impact", default="", help="影响")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_vuln_add)
    p = sp.add_parser("list", help="列出漏洞")
    p.add_argument("--severity", default="", help="按严重性过滤")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_vuln_list)

    # ---- chain ----
    p_chain = sub.add_parser("chain", help="攻击链")
    sp = p_chain.add_subparsers(dest="chain_cmd")
    p = sp.add_parser("node", help="添加攻击链节点")
    p.add_argument("--name", required=True, help="节点名")
    p.add_argument("--type", default="", help="info|asset|vuln|webshell|c2|domain")
    p.add_argument("--risk", type=int, default=None, help="风险分 0-100")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_chain_node)
    p = sp.add_parser("edge", help="添加攻击链边")
    p.add_argument("--from", dest="from_node", required=True, help="源节点")
    p.add_argument("--to", dest="to_node", required=True, help="目标节点")
    p.add_argument("--type", default="", help="step|exploit|pivot")
    p.add_argument("--weight", type=int, default=None, help="权重 1-10")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_chain_edge)
    p = sp.add_parser("list", help="列出攻击链")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_chain_list)

    # ---- artifact ----
    p_art = sub.add_parser("artifact", help="产物")
    sp = p_art.add_subparsers(dest="artifact_cmd")
    p = sp.add_parser("link", help="登记产物(自动算 sha256/size)")
    p.add_argument("--path", required=True, help="文件路径")
    p.add_argument("--desc", default="", help="描述")
    p.add_argument("--conv", default="", help="会话ID")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_artifact_link)
    p = sp.add_parser("list", help="列出产物")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_artifact_list)

    # ---- report ----
    p_report = sub.add_parser("report", help="报告")
    sp = p_report.add_subparsers(dest="report_cmd")
    p = sp.add_parser("gen", help="生成 Markdown 报告")
    p.add_argument("--out", default="", help="输出文件路径(默认自动命名)")
    p.add_argument("--template", default="", help="full(默认,完整版)|simple(精简版)")
    _add_proj_arg(p)
    p.set_defaults(func=cmd_report_gen)

    # ---- export / import ----
    p_exp = sub.add_parser("export", help="导出项目全量 JSON")
    p_exp.add_argument("--out", default="", help="输出文件路径(默认 exports/ 下自动命名)")
    _add_proj_arg(p_exp)
    p_exp.set_defaults(func=cmd_export)
    p_x = sub.add_parser("export-xlsx", help="导出 xlsx 表格(股权穿透/供应链视角)")
    p_x.add_argument("--view", default="all", choices=["equity", "supply", "all"],
                     help="equity=股权穿透 | supply=供应链 | all=两者(默认)")
    p_x.add_argument("--out", default="", help="输出文件路径(默认 exports/ 下自动命名)")
    _add_proj_arg(p_x)
    p_x.set_defaults(func=cmd_export_xlsx)
    p_imp = sub.add_parser("import", help="导入项目 JSON(备份恢复)")
    p_imp.add_argument("--file", required=True, help="导出 JSON 文件路径")
    p_imp.add_argument("--name", default="", help="覆盖导入后的项目名")
    p_imp.set_defaults(func=cmd_import)

    # ---- help ----
    p_help = sub.add_parser("help", help="显示全部命令用法")
    p_help.set_defaults(func=cmd_help)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if not getattr(args, "func", None):
        cmd_help(None)
        return
    try:
        args.func(args)
    except KeyboardInterrupt:
        sys.exit(130)


if __name__ == "__main__":
    main()
