# -*- coding: utf-8 -*-
"""
report.py — pentrack 报告生成(纯标准库,零依赖)

从数据库读取项目信息 + 事实图谱 + 资产 + 漏洞 + 攻击链 + 产物索引,
生成中文 Markdown 渗透测试报告,保存到 reports/ 目录。
"""
import os
import re
import datetime

from core import db


def _clean(v):
    """统一清洗: None -> '', 去掉首尾空白"""
    return "" if v is None else str(v).strip()


def _fmt(v, default="未记录"):
    """空值兜底为 default"""
    v = _clean(v)
    return v if v else default


def _safe_filename(name):
    """过滤 Windows 文件名非法字符 \\ / : * ? " < > |,保底用项目 id"""
    name = re.sub(r'[\\/:*?"<>|]', "_", _clean(name))
    return name or "project"


def _assets_table(conn, pid):
    rows = conn.execute(
        "SELECT host, domain, ip, port, service FROM assets "
        "WHERE project_id=? ORDER BY created_at, id", (pid,)).fetchall()
    if not rows:
        return "_暂无资产记录_"
    lines = ["| host | domain | ip | port | service |", "|---|---|---|---|---|"]
    for r in rows:
        lines.append("| {} | {} | {} | {} | {} |".format(
            _fmt(r["host"]), _fmt(r["domain"]), _fmt(r["ip"]),
            _fmt(r["port"]), _fmt(r["service"])))
    return "\n".join(lines)


def _vulns_section(conn, pid):
    rows = conn.execute(
        "SELECT * FROM vulnerabilities WHERE project_id=? "
        "ORDER BY created_at, id", (pid,)).fetchall()
    if not rows:
        return "_暂无漏洞记录_"
    parts = []
    for i, r in enumerate(rows, 1):
        parts.append(f"### {i}. {_fmt(r['title'], '未命名漏洞')}\n")
        parts.append(f"- **严重级别**: {_fmt(r['severity'])}")
        parts.append(f"- **类型**: {_fmt(r['vulnerability_type'])}")
        parts.append(f"- **目标**: {_fmt(r['target'])}")
        parts.append(f"- **前置条件**: {_fmt(r['preconditions'])}")
        parts.append(f"- **复现步骤**: {_fmt(r['reproduction_steps'])}")
        parts.append(f"- **证据**: {_fmt(r['evidence'])}")
        parts.append(f"- **影响**: {_fmt(r['impact'])}")
        parts.append(f"- **状态**: {_fmt(r['status'])}\n")
    return "\n".join(parts)


def _facts_section(conn, pid):
    facts = conn.execute(
        "SELECT fact_key, category, summary, confidence FROM facts "
        "WHERE project_id=? ORDER BY created_at, id", (pid,)).fetchall()
    edges = conn.execute(
        "SELECT source_key, target_key, edge_type, confidence FROM fact_edges "
        "WHERE project_id=? ORDER BY created_at, id", (pid,)).fetchall()
    parts = ["### 事实节点(fact_key 列表)\n"]
    if facts:
        for f in facts:
            parts.append("- `{}` — {} (类别: {}, 置信度: {})".format(
                f["fact_key"], _fmt(f["summary"]),
                _fmt(f["category"]), _fmt(f["confidence"])))
    else:
        parts.append("_暂无事实记录_")
    parts.append("\n### 事实边(fact_edges)\n")
    if edges:
        for e in edges:
            parts.append("- `{}` -[{}]-> `{}` (置信度: {})".format(
                e["source_key"], _fmt(e["edge_type"]),
                e["target_key"], _fmt(e["confidence"])))
    else:
        parts.append("_暂无事实边_")
    return "\n".join(parts)


def _chain_section(conn, pid):
    nodes = conn.execute(
        "SELECT id, node_name, node_type, risk_score, metadata_json "
        "FROM attack_chain_nodes WHERE project_id=? ORDER BY created_at, id",
        (pid,)).fetchall()
    edges = conn.execute(
        "SELECT source_node, target_node, edge_type, weight "
        "FROM attack_chain_edges WHERE project_id=? ORDER BY created_at, id",
        (pid,)).fetchall()
    parts = ["### 攻击链节点\n"]
    if nodes:
        for n in nodes:
            parts.append("- `{}` (类型: {}, **风险分: {}**){}".format(
                _fmt(n["node_name"]), _fmt(n["node_type"]), n["risk_score"],
                "" if _clean(n["metadata_json"]) in ("", "{}") else
                " metadata: " + _clean(n["metadata_json"])))
    else:
        parts.append("_暂无攻击链节点_")
    parts.append("\n### 攻击链边\n")
    if edges:
        for e in edges:
            parts.append("- `{}` -[{}]-> `{}` (权重: {})".format(
                e["source_node"], _fmt(e["edge_type"]),
                e["target_node"], e["weight"]))
    else:
        parts.append("_暂无攻击链边_")
    return "\n".join(parts)


def _artifacts_table(conn, pid):
    rows = conn.execute(
        "SELECT file_path, description, sha256, size_bytes FROM artifacts "
        "WHERE project_id=? ORDER BY created_at, id", (pid,)).fetchall()
    if not rows:
        return "_暂无产物记录_"
    lines = ["| 文件路径 | 描述 | sha256(前12位) | 大小(KB) |", "|---|---|---|---|"]
    for r in rows:
        sha = _clean(r["sha256"])
        sha12 = sha[:12] if sha else "未记录"
        kb = "未记录"
        if r["size_bytes"] is not None:
            kb = f"{r['size_bytes'] / 1024:.2f}"
        lines.append("| {} | {} | {} | {} |".format(
            _fmt(r["file_path"]), _fmt(r["description"]), sha12, kb))
    return "\n".join(lines)


def _summary_section(conn, pid):
    """风险统计摘要:资产/漏洞/事实计数 + 按严重级别统计"""
    n_assets = conn.execute("SELECT COUNT(*) FROM assets WHERE project_id=?",
                            (pid,)).fetchone()[0]
    n_vulns = conn.execute("SELECT COUNT(*) FROM vulnerabilities WHERE project_id=?",
                           (pid,)).fetchone()[0]
    n_facts = conn.execute("SELECT COUNT(*) FROM facts WHERE project_id=?",
                           (pid,)).fetchone()[0]
    n_edges = conn.execute("SELECT COUNT(*) FROM fact_edges WHERE project_id=?",
                           (pid,)).fetchone()[0]
    n_artifacts = conn.execute("SELECT COUNT(*) FROM artifacts WHERE project_id=?",
                               (pid,)).fetchone()[0]
    # 按严重级别统计漏洞
    sev_order = ["critical", "high", "medium", "low", "info"]
    sev_map = {}
    for r in conn.execute(
            "SELECT severity, COUNT(*) AS n FROM vulnerabilities WHERE project_id=? "
            "GROUP BY severity", (pid,)).fetchall():
        sev_map[r["severity"]] = r["n"]
    sev_str = "、".join(
        "{} {}".format(_fmt(s), sev_map.get(s, 0)) for s in sev_order)
    sev_str = sev_str or "无"
    # 高危急漏洞汇总(给管理层看的关键数字)
    n_high = sum(sev_map.get(s, 0) for s in ("critical", "high"))
    return "\n".join([
        "| 指标 | 数值 |",
        "|---|---|",
        "| 资产总数 | {} |".format(n_assets),
        "| 漏洞总数 | {} |".format(n_vulns),
        "| 事实节点 | {} |".format(n_facts),
        "| 事实边 | {} |".format(n_edges),
        "| 产物记录 | {} |".format(n_artifacts),
        "| 高危及以上漏洞 | **{}** |".format(n_high),
        "| 漏洞严重级别分布 | {} |".format(sev_str),
    ])


def generate(proj_id, template="full"):
    """生成渗透测试报告。

    返回 (markdown_str, save_path)。
    - template: "full" 完整版(资产/漏洞/事实图谱/攻击链/产物),
      "simple" 精简版(资产/漏洞/产物 + 风险统计,省略事实图谱与攻击链)
    - 从数据库读取项目信息 + facts + assets + vulnerabilities + 攻击链 + artifacts
    - 保存到 <pentrack 根>/reports/<项目名>_<YYYYMMDD_HHMM>.md(自动建目录)
    """
    conn = db.get_conn()
    try:
        proj = conn.execute(
            "SELECT * FROM projects WHERE id=?", (proj_id,)).fetchone()
        if proj is None:
            raise ValueError(f"项目不存在: {proj_id}")

        now_str = db.now()
        title = _clean(proj["name"]) or "未命名项目"

        md = []
        md.append(f"# {title} 渗透测试报告")
        md.append("")
        md.append(f"> 生成时间: {now_str}")
        md.append("")
        md.append("## 项目信息")
        md.append("")
        md.append("| 字段 | 值 |")
        md.append("|---|---|")
        md.append(f"| 项目 ID | {_fmt(proj['id'])} |")
        md.append(f"| 目标 | {_fmt(proj['target'])} |")
        md.append(f"| 创建时间 | {_fmt(proj['created_at'])} |")
        md.append("")
        md.append("## 风险统计")
        md.append("")
        md.append(_summary_section(conn, proj_id))
        md.append("")
        md.append("## 一、资产清单")
        md.append("")
        md.append(_assets_table(conn, proj_id))
        md.append("")
        md.append("## 二、漏洞清单")
        md.append("")
        md.append(_vulns_section(conn, proj_id))
        if template == "full":
            md.append("")
            md.append("## 三、事实图谱")
            md.append("")
            md.append(_facts_section(conn, proj_id))
            md.append("")
            md.append("## 四、攻击链")
            md.append("")
            md.append(_chain_section(conn, proj_id))
            md.append("")
        md.append("## 五、产物索引")
        md.append("")
        md.append(_artifacts_table(conn, proj_id))
        md.append("")
        md_str = "\n".join(md)

        # 保存到 <项目根>/reports/<项目名>_<YYYYMMDD_HHMM>.md
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        reports_dir = os.path.join(root, "reports")
        os.makedirs(reports_dir, exist_ok=True)
        stamp = "%s_%s" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"),
                          db.new_id()[:4])   # 随机后缀防同秒覆盖
        fname = f"{_safe_filename(title)}_{stamp}.md"
        save_path = os.path.join(reports_dir, fname)
        with open(save_path, "w", encoding="utf-8") as f:
            f.write(md_str)
        return md_str, save_path
    finally:
        conn.close()


if __name__ == "__main__":
    # 冒烟: 用法示例
    import sys as _sys
    if len(_sys.argv) > 1:
        _md, _path = generate(_sys.argv[1])
        print("REPORT SAVED:", _path)
        print(_md[:500])
    else:
        print("用法: python -m core.report <project_id>")
