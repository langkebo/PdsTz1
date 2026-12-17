#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reconcile_desredteam.py — 双写对账自愈 (2026-08-11)

用途: 引擎落库后自动/手动跑, 保证 pentrack ↔ DesRedTeam 数据一致。
- 事实: 缺失 fact_key 补推 / 已存在跳过(sync_fact 幂等)
- 资产: 缺失 target 补推(带 source 透传) / 已存在跳过
- 持股边: 缺失 源/目标/类型 补推(sync_fact_edge 幂等)
- equity 文本事实: 未拆成公司节点时自动触发 auto_expand_equity 兜底拆解
- token: 401 时 _api 自动重登(desredteam_sync 自愈)

用法:
  python scripts/reconcile_desredteam.py                 # 当前项目
  python scripts/reconcile_desredteam.py --project 宁夏黄河
  python scripts/reconcile_desredteam.py --all           # 全部项目
  python scripts/reconcile_desredteam.py --dry-run       # 只报告不补推
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DESREDTEAM_SYNC", "1")
os.environ.setdefault("DESREDTEAM_BASE_URL", "http://127.0.0.1:8080")

from core import services as svc
from core import desredteam_sync as ds

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
try:
    import auto_expand_equity as aee
except Exception:
    aee = None


def reconcile(pid, name, dry=False):
    print("== 项目: %s (%s) ==" % (name, pid))
    if not ds.enabled():
        print("  !! 双写未启用: 检查 DESREDTEAM_SYNC=1 + DESREDTEAM_TOKEN")
        return
    dpid = ds._resolve_project(name)
    if not dpid:
        print("  !! DesRedTeam 项目解析失败")
        return

    # ── 1. 事实对账 ──
    r = ds._api("GET", f"/api/projects/{dpid}/facts")
    dfacts = r if isinstance(r, list) else (r.get("facts") or [])
    dexist = {f.get("fact_key") for f in dfacts}
    facts = svc.fact_list(pid) or []
    miss_f = [f for f in facts if f.get("fact_key") not in dexist]
    print("  事实: pentrack %d / DesRedTeam %d / 缺失 %d" % (len(facts), len(dfacts), len(miss_f)))
    for f in miss_f:
        if dry:
            print("    [dry] fact:", f.get("fact_key"))
        else:
            try:
                ds.sync_fact(name, f.get("fact_key", ""), f.get("category", "general"),
                             f.get("summary", ""), f.get("body", ""),
                             f.get("confidence", "medium"), f.get("source", ""))
            except Exception as e:
                print("    FAIL fact:", f.get("fact_key"), e)

    # ── 2. 资产对账 ──
    all_da = []
    for pg in range(1, 6):
        r = ds._api("GET", f"/api/assets?project_id={dpid}&page_size=100&page={pg}")
        batch = r.get("assets") if isinstance(r, dict) else (r if isinstance(r, list) else [])
        all_da.extend(batch)
        if not batch or len(all_da) >= (r.get("total") or 0) if isinstance(r, dict) else True:
            if not batch:
                break
    dexist_a = set()
    for a in all_da:
        t = a.get("target") or a.get("host") or a.get("domain") or a.get("ip") or ""
        if t:
            dexist_a.add(t)
    assets = svc.asset_list(pid) or []
    miss_a = []
    for a in assets:
        t = a.get("host") or a.get("domain") or a.get("ip") or ""
        if t and t not in dexist_a:
            miss_a.append(a)
    print("  资产: pentrack %d / DesRedTeam %d / 缺失 %d" % (len(assets), len(all_da), len(miss_a)))
    for a in miss_a:
        if dry:
            print("    [dry] asset:", a.get("host") or a.get("domain") or a.get("ip"))
        else:
            try:
                ds.sync_asset(name, a.get("host", ""), a.get("domain", ""), a.get("ip", ""),
                              a.get("port", ""), a.get("service", ""), source=a.get("source", ""))
                time.sleep(0.05)
            except Exception as e:
                print("    FAIL asset:", a.get("host") or a.get("domain"), e)

    # ── 3. 持股边对账 ──
    r = ds._api("GET", f"/api/projects/{dpid}/fact-edges")
    dedges = r if isinstance(r, list) else []
    dexist_e = {(e.get("source_fact_key"), e.get("target_fact_key"), e.get("edge_type") or e.get("type"))
                for e in dedges}
    g = svc.fact_graph(pid)
    pedges = g.get("edges") or []
    miss_e = [e for e in pedges
              if (e.get("source"), e.get("target"), e.get("edge_type")) not in dexist_e]
    print("  边: pentrack %d / DesRedTeam %d / 缺失 %d" % (len(pedges), len(dedges), len(miss_e)))
    for e in miss_e:
        if dry:
            print("    [dry] edge:", e.get("source"), "-%s->" % e.get("edge_type"), e.get("target"))
        else:
            try:
                ds.sync_fact_edge(name, e.get("source", ""), e.get("target", ""),
                                  e.get("edge_type", "contains"), e.get("confidence", "medium"))
            except Exception as e2:
                print("    FAIL edge:", e.get("source"), e2)

    # ── 4. equity 文本事实 → 自动拆解(兜底) ──
    if aee and not dry:
        eq = [f for f in facts if f.get("category") == "equity"
              and ("对外投资" in (f.get("summary") or "") or "参股" in (f.get("summary") or ""))]
        for f in eq:
            text = (f.get("summary") or "") + "\n" + (f.get("body") or "")
            if aee.find_parent(name, facts, text):
                print("  equity 文本事实待拆解:", f.get("fact_key"), "→ 触发 auto_expand")
        n, e, s = aee.expand(pid, name, dry=False, create_parent=True)
        if n or e:
            print("  auto_expand: +%d 节点 +%d 边 (跳过 %d)" % (n, e, s))

    print("  对账完成。")
    return len(miss_f), len(miss_a), len(miss_e)


def main():
    ap = argparse.ArgumentParser(description="pentrack ↔ DesRedTeam 双写对账自愈")
    ap.add_argument("--project", default="", help="项目名(缺省当前项目)")
    ap.add_argument("--all", action="store_true", help="全部项目")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    projects = svc.project_list()
    if args.all:
        targets = projects
    elif args.project:
        targets = [p for p in projects if p["name"] == args.project]
    else:
        cur = svc.project_current() or {}
        targets = [p for p in projects if p.get("id") == cur.get("id")] or projects[:1]

    total = [0, 0, 0]
    for p in targets:
        m = reconcile(p["id"], p["name"], args.dry_run)
        total = [t + x for t, x in zip(total, m)]
    print("\n汇总: 缺失事实 %d / 缺失资产 %d / 缺失边 %d" % tuple(total))
    if args.dry_run:
        print("(dry-run, 未实际补推)")


if __name__ == "__main__":
    main()
