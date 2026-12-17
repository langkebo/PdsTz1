# -*- coding: utf-8 -*-
"""
auto_expand_equity.py — equity 文本事实自动拆解为 公司节点+contains 边 (兜底)

背景: 引擎/手工落库时, 对外投资常被写成一条文本事实 (equity/invest_network),
股权树因此只有母节点、看不到子孙公司。本脚本扫描项目内 category=equity 的事实,
从 summary/body 自动解析 "公司名 + 持股比例", 拆成 company/<伪cid> 节点 +
contains 持股边 (母→子), 幂等可重复跑。

用法:
  python scripts/auto_expand_equity.py --project "宁夏黄河" [--dry-run]
  python scripts/auto_expand_equity.py --all          # 扫全部项目

解析规则:
  - 母节点: summary/body 中 "XXX对外投资" / "XXX参股" 的 XXX, 匹配项目内 company 节点
    (名称包含); 匹配不到则跳过该事实并告警
  - 子条目: 按 【】、;；换行 切分, 每段提取 公司名(去括号注释) + 比例(数字%)
    支持 全资/控股/参股 前缀标记; "未披露" 等无比例条目 ratio 置 None 仍建节点
  - 伪 cid: "auto" + md5(项目名+公司名)[:24] (稳定, 重跑不变)
"""
import argparse
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import services as svc

PERCENT_RE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%")
MARK_RE = re.compile(r"^(?:全资|绝对控股|控股|参股|相对控股)\s*[\d>.<]*\s*%?\s*")
NAME_SKIP = ("对外投资", "持股比例", "未披露", "总额", "集团化", "整合", "其余",
             "体系", "母行", "自治区", "农信社:", "拆解", "占比")


def norm_name(s):
    """归一化公司名: 去括号注释 / 比例尾巴 / 前后标记 / 空白"""
    s = re.sub(r"[（(].*?[)）]", "", s)
    s = re.sub(r"[\d.]+%?$", "", s)
    s = re.sub(r"[:：].*$", "", s)
    s = re.sub(r"^[-—\-·\s]+", "", s)
    return s.strip()


def pseudo_cid(project_name, company_name):
    return "auto" + hashlib.md5((project_name + company_name).encode("utf-8")).hexdigest()[:24]


def company_nodes(facts):
    return [f for f in facts if f.get("category") == "company"]


def match_company(facts, name):
    """把解析出的简称匹配到已有 company 节点; 返回 fact_key 或 None。
    匹配链: 全等 → 归一化包含(仅较长名含较短名且短名≥3字) → 顺序字符覆盖(≥0.9)。
    防止"测试子公司乙"误匹配"控股测试子公司甲"(子串太宽)。"""
    comps = company_nodes(facts)
    nm = norm_name(name)
    if not nm or len(nm) < 2:
        return None
    for f in comps:
        if (f.get("summary") or "") == name:
            return f["fact_key"]
    for f in comps:
        sn = norm_name(f.get("summary") or "")
        if not sn:
            continue
        # 较长名称包含较短名称才视为同一家; 短名必须 ≥3 字避免 "测试" 级误配
        if (len(nm) >= len(sn) and sn and len(sn) >= 3 and nm != sn and nm.endswith(sn)) \
                or (len(sn) > len(nm) and len(nm) >= 3 and sn.endswith(nm)):
            return f["fact_key"]
    best, best_score = None, 0.0
    for f in comps:
        sn = f.get("summary") or ""
        it = iter(sn)
        covered = sum(1 for ch in nm if ch in it)  # 顺序子序列覆盖
        score = covered / max(len(nm), 1)
        if score > best_score:
            best, best_score = f["fact_key"], score
    return best if best_score >= 0.9 else None


def find_parent(project_name, facts, text, pid=None, create_if_missing=False):
    """从 'XXX对外投资' / 'XXX参股' 提取母节点; 无则 None。
    create_if_missing=True 且 pid 给定时: 匹配不到 company 节点则用项目名自动建母节点
    (公司/<project_name>), 保证空项目首条 equity 文本也能拆解。"""
    m = re.search(r"([\u4e00-\u9fa5A-Za-z0-9·]{2,20}?)(?:对外投资|参股)", text)
    if not m:
        return None
    cand = m.group(1)
    # 1) 精确包含
    for f in company_nodes(facts):
        nm = f.get("summary") or ""
        if nm and (cand in nm or nm in cand):
            return f["fact_key"]
    # 2) 归一化包含 (去 股份/有限/公司 等后缀干扰)
    cn = norm_name(cand)
    for f in company_nodes(facts):
        sn = norm_name(f.get("summary") or "")
        if sn and cn and (cn in sn or sn in cn):
            return f["fact_key"]
    # 3) 顺序字符覆盖: 简称全部字符按序出现在全称中 (黄河农商 → 宁夏黄河农村商业银行…)
    best, best_score = None, 0.0
    for f in company_nodes(facts):
        sn = f.get("summary") or ""
        it = iter(sn)
        covered = sum(1 for ch in cn if ch in it)
        score = covered / max(len(cn), 1)
        if score > best_score:
            best, best_score = f["fact_key"], score
    if best and best_score >= 0.8:
        return best
    # 4) 兜底: 用项目名建母节点 (仅 create_if_missing 模式, 幂等)
    if create_if_missing and pid and project_name:
        key = "company/%s" % pseudo_cid(project_name, project_name)
        if not any(x.get("fact_key") == key for x in facts):
            svc.fact_add(pid, key, category="company", summary=project_name,
                         body=json.dumps({"name": project_name}, ensure_ascii=False),
                         confidence="medium", source="auto-expand")
            return key
        return key
    return None


def parse_children(project_name, text, dry):
    """解析子条目 → [(公司名, ratio|None)]; 支持 【分组】/顿号/行/斜杠缩写"""
    out = []
    seen = set()
    parts = re.split(r"[【】、,，;；=\n]", text)
    for p in parts:
        p = p.strip().lstrip("0123456789. ")
        if not re.search(r"[\u4e00-\u9fa5]", p):
            continue
        # 斜杠缩写合并段(如 '全资控股永宁/固原/中宁农商行' 或 '控股灵武79.33%/隆德74.72%')
        # 一律跳过 — summary 简写, 正文 body 有完整条目
        if "/" in p:
            continue
        m = PERCENT_RE.search(p)
        ratio = float(m.group(1)) if m else None
        name = MARK_RE.sub("", p)
        name = re.sub(r"[（(].*?[)）]", "", name)
        name = re.sub(r"[:：].*$", "", name)
        name = re.sub(r"[\d.]+%?$", "", name).strip()
        name = re.sub(r"^[-—\-·\s]+", "", name).strip()
        if len(name) < 2 or not re.search(r"[\u4e00-\u9fa5]{2}", name):
            continue
        # 描述性短语(对外投资/总额/整合/体系等)不可能是公司名 → 无条件跳过
        if any(s in name for s in NAME_SKIP):
            continue
        if name in seen:
            continue
        seen.add(name)
        out.append((name, ratio))
    return out


def expand(pid, project_name, dry=False, create_parent=False):
    facts = svc.fact_list(pid)
    eq_facts = [f for f in facts if f.get("category") == "equity"]
    added_nodes = added_edges = skipped = 0
    for f in eq_facts:
        text = (f.get("summary") or "") + "\n" + (f.get("body") or "")
        if "对外投资" not in text and "参股" not in text:
            continue
        parent_key = find_parent(project_name, facts, text, pid=pid,
                                 create_if_missing=create_parent)
        if not parent_key:
            print("  ⚠ 找不到母节点, 跳过:", f["fact_key"], "|", (f.get("summary") or "")[:40])
            continue
        children = parse_children(project_name, text, dry)
        if not children:
            continue
        print("  %s -> %d 家子公司" % (parent_key, len(children)))
        for name, ratio in children:
            # 防自环: 子条目解析出母节点名(如 "黄河农商")→ 跳过
            if name == project_name or (parent_key and match_company(facts, name) == parent_key):
                continue
            # 优先归并到已有 company 节点(简称/全称模糊匹配), 匹配不到才新建
            existing = match_company(facts, name)
            if existing:
                key = existing
                merged = True
            else:
                key = "company/%s" % pseudo_cid(project_name, name)
                merged = False
            exists = any(x["fact_key"] == key for x in facts)
            if not exists:
                if dry:
                    print("    [dry-run] fact:", key, "-", name, ratio,
                          "(归并到 %s)" % existing if merged else "(新建)")
                else:
                    body = {"name": name, "ratio": ratio, "domains": []}
                    svc.fact_add(pid, key, category="company", summary=name,
                                 body=json.dumps(body, ensure_ascii=False),
                                 confidence="medium", source="auto-expand")
                    added_nodes += 1
            else:
                skipped += 1
            # 边
            g = svc.fact_graph(pid)
            has_edge = any(e["source"] == parent_key and e["target"] == key
                           for e in g["edges"])
            if not has_edge:
                if dry:
                    print("    [dry-run] edge:", parent_key, "-contains->", key)
                else:
                    svc.fact_edge(pid, parent_key, key, edge_type="contains",
                                  confidence="medium")
                    added_edges += 1
            facts = svc.fact_list(pid)  # 刷新(新节点参与后续匹配)
    return added_nodes, added_edges, skipped


def main():
    ap = argparse.ArgumentParser(description="equity 文本事实 → 公司节点+contains 边 自动拆解")
    ap.add_argument("--project", default="", help="项目名(缺省用 --all)")
    ap.add_argument("--all", action="store_true", help="扫全部项目")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    projects = svc.project_list()
    targets = projects if args.all else [p for p in projects if p["name"] == args.project]
    if not targets:
        sys.exit("未找到项目: %s" % args.project)

    for p in targets:
        pid, name = p["id"], p["name"]
        print("== 项目: %s (%s) ==" % (name, pid))
        n, e, s = expand(pid, name, args.dry_run)
        g = svc.fact_graph(pid)
        print("  新增节点=%d 新增边=%d 跳过=%d | 公司节点=%d 边=%d" % (
            n, e, s,
            len([x for x in g["nodes"] if x.startswith("company/")]),
            len(g["edges"])))


if __name__ == "__main__":
    main()
