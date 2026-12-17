# -*- coding: utf-8 -*-
"""
equity_import.py — 股权穿透/供应链收集结果 → pentrack 批量落库

对齐 DesRedTeam xiaolanben-equity 落库规范(2026-08-07 平台版):
- 公司节点: fact(category=company, fact_key=company/<cid>, body=工商JSON含 website/domains)
- 持股边:   fact_edge(source=company/<母>, target=company/<子>, edge_type=contains)
- 融资/邮箱/ICP: fact(category=financing/contacts/icp, body={"list":[...]})
- 域名资产: asset(domain=..., source=xiaolanben|dns|fofa)

输入 JSON 格式(小蓝本采集 / 供应链收集的结果):
{
  "root": "母公司名",
  "source": "xiaolanben",            # 或 fofa/dns/manual
  "companies": [                      # 全部公司(含根), 每层都平铺
    {"cid": "q0f1...", "name": "百胜中国", "ratio": 100, "legal": "法人",
     "city": "城市", "website": "www.yumchina.com", "domains": ["yumchina.com"],
     "financing": [{"date":"2024","round":"A轮","amount":"1亿","investors":["X"]}],
     "emails": ["a@b.com"], "icp": {"icp":"沪ICP备XXX号","subject":"主办单位"},
     "children": [{"cid": "q0f2..."}]   # 持股关系(children 里的 cid 必须存在于 companies)
    }
  ]
}

用法:
  python scripts/equity_import.py <data.json> [--project 项目名] [--target 目标]
      --project 缺省用根公司名; 已存在同名项目则复用(幂等, 重复落库自动跳过)
      --dry-run 只打印将落库的内容不写库

幂等: fact_key 已存在跳过; 资产 dedup 自动跳过; 持股边已存在跳过。
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import services as svc


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def safe(s):
    return "" if s is None else str(s)


def main():
    ap = argparse.ArgumentParser(description="股权穿透/供应链 → pentrack 落库")
    ap.add_argument("json_file", help="采集结果 JSON")
    ap.add_argument("--project", default="", help="项目名(缺省用根公司名)")
    ap.add_argument("--target", default="", help="项目目标(仅新建项目时用)")
    ap.add_argument("--dry-run", action="store_true", help="只打印不落库")
    args = ap.parse_args()

    data = load(args.json_file)
    companies = data.get("companies") or []
    if not companies:
        sys.exit("JSON 里没有 companies 数组")
    source = safe(data.get("source")) or "manual"
    root_name = safe(data.get("root")) or companies[0].get("name", "未知")
    proj_name = args.project or root_name

    # 1) 项目: 同名复用(幂等)
    conn_proj = None
    proj = None
    for p in svc.project_list():
        if p["name"] == proj_name:
            proj = p
            break
    if proj is None:
        if args.dry_run:
            print("[dry-run] 将创建项目:", proj_name)
        else:
            proj = svc.project_create(proj_name, args.target or root_name)
    pid = proj["id"]
    print("项目: %s (%s)" % (proj["name"], pid))

    # 2) 公司 fact + 域名资产 + 融资/邮箱/ICP
    cid_set = set()
    for c in companies:
        cid = safe(c.get("cid"))
        if not cid:
            print("  ⚠ 跳过无 cid 公司:", safe(c.get("name"))[:30])
            continue
        cid_set.add(cid)
        key = "company/%s" % cid
        body = {
            "name": safe(c.get("name")), "ratio": c.get("ratio"),
            "legal": safe(c.get("legal")), "city": safe(c.get("city")),
            "creditCode": safe(c.get("creditCode")), "regcap": safe(c.get("regcap")),
            "esdate": safe(c.get("esdate")), "status": safe(c.get("status")),
            "stockCode": safe(c.get("stockCode")), "shareholder": safe(c.get("shareholder")),
            "website": safe(c.get("website")),
            "domains": c.get("domains") or [],
        }
        # 幂等: fact_key 已存在跳过
        exists = any(f["fact_key"] == key for f in svc.fact_list(pid, key=key))
        if exists:
            print("  = 跳过已存在事实:", key)
        elif args.dry_run:
            print("  [dry-run] fact:", key, "-", body.get("name"))
        else:
            svc.fact_add(pid, key, category="company",
                         summary=safe(c.get("name")),
                         body=json.dumps(body, ensure_ascii=False),
                         confidence="high", source=source)
            print("  + 公司:", key, "-", body.get("name"))

        # 域名资产
        domains = set(c.get("domains") or [])
        if c.get("website"):
            domains.add(c["website"])
        for d in domains:
            if not d:
                continue
            r = svc.asset_add(pid, domain=d, service=source)
            flag = "=" if r.get("duplicated") else "+"
            if args.dry_run:
                print("  [dry-run] asset:", d)
            elif flag == "+":
                print("  %s 域名资产: %s" % (flag, d))

        # 融资/邮箱/ICP
        if c.get("financing"):
            fk = "financing/%s" % cid
            if not any(f["fact_key"] == fk for f in svc.fact_list(pid, key=fk)):
                if not args.dry_run:
                    svc.fact_add(pid, fk, category="financing", summary="融资",
                                 body=json.dumps({"list": c["financing"]}, ensure_ascii=False),
                                 confidence="medium", source=source)
                print("  + 融资:", fk, len(c["financing"]), "条")
        if c.get("emails"):
            ck = "contacts/%s" % cid
            if not any(f["fact_key"] == ck for f in svc.fact_list(pid, key=ck)):
                if not args.dry_run:
                    svc.fact_add(pid, ck, category="contacts", summary="邮箱",
                                 body=json.dumps({"list": c["emails"]}, ensure_ascii=False),
                                 confidence="medium", source=source)
                print("  + 邮箱:", ck, len(c["emails"]), "条")
        if c.get("icp"):
            ik = "icp/%s" % safe(c.get("website") or cid)
            if not any(f["fact_key"] == ik for f in svc.fact_list(pid, key=ik)):
                if not args.dry_run:
                    svc.fact_add(pid, ik, category="icp", summary="ICP备案",
                                 body=json.dumps(c["icp"], ensure_ascii=False),
                                 confidence="medium", source=source)
                print("  + ICP:", ik)

    # 3) 持股边(children → contains)
    for c in companies:
        cid = safe(c.get("cid"))
        if not cid:
            continue
        for ch in c.get("children") or []:
            ch_cid = safe(ch.get("cid"))
            if not ch_cid or ch_cid not in cid_set:
                print("  ⚠ 子节点 cid 不在 companies 列表, 跳过:", ch_cid)
                continue
            src, dst = "company/%s" % cid, "company/%s" % ch_cid
            g = svc.fact_graph(pid)
            exists = any(e["source"] == src and e["target"] == dst
                         for e in g["edges"])
            if exists:
                print("  = 跳过已存在边:", src, "->", dst)
            elif args.dry_run:
                print("  [dry-run] edge:", src, "-contains->", dst)
            else:
                svc.fact_edge(pid, src, dst, edge_type="contains")
                print("  + 持股边:", src, "-contains->", dst)

    # 4) 汇总
    g = svc.fact_graph(pid)
    n_assets = len(svc.asset_list(pid))
    print("\n完成! 项目 %s: 公司节点=%d 边=%d 资产=%d" % (
        proj_name, len([n for n in g["nodes"] if n.startswith("company/")]),
        len(g["edges"]), n_assets))


if __name__ == "__main__":
    main()
