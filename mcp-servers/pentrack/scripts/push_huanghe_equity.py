# -*- coding: utf-8 -*-
"""补推 黄河股权树 24 子公司节点+24 contains 边 → DesRedTeam「宁夏黄河」(幂等)"""
import sys, os, json

sys.path.insert(0, r"%USERPROFILE%\pentrack")
os.environ.pop("DESREDTEAM_TOKEN", None)
from core import services as svc
import core.desredteam_sync as ds

PID = "08b6034c9c97"          # pentrack 项目
DST_NAME = "宁夏黄河"          # DesRedTeam 项目名(按名查找)

facts = svc.fact_list(PID)
new_facts = [f for f in facts if f["fact_key"].startswith("company/hl")]
print(f"待推公司节点: {len(new_facts)}")
for f in new_facts:
    ds.sync_fact(DST_NAME, f["fact_key"], f["category"], f["summary"],
                 f.get("body") or "", f.get("confidence") or "high", f.get("source") or "xiaolanben")
print("节点推送完成")

g = svc.fact_graph(PID)
new_edges = [e for e in g["edges"]
             if e.get("source") == "company/yellowriver_bank"
             and e.get("target", "").startswith("company/hl")
             and e.get("edge_type") == "contains"]
print(f"待推持股边: {len(new_edges)}")
for e in new_edges:
    ds.sync_fact_edge(DST_NAME, e["source"], e["target"], e["edge_type"],
                      e.get("confidence") or "high")
print("边推送完成")
