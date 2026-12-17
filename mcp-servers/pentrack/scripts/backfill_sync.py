# -*- coding: utf-8 -*-
"""补同步: pentrack 项目全量数据 -> DesRedTeam (修复双写环境变量丢失后的缺口)"""
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DESREDTEAM_SYNC", "1")
os.environ.setdefault("DESREDTEAM_BASE_URL", "http://127.0.0.1:8080")
os.environ.setdefault("DESREDTEAM_TOKEN", "35d6c603-f28f-431d-ad6a-631a149a58df")

from core import services as svc
from core import desredteam_sync as ds

def main():
    if not ds.enabled():
        print("!! 双写未启用: DESREDTEAM_SYNC=%s TOKEN=%s" % (ds.ENABLED, bool(ds.TOKEN)))
        return
    pid = sys.argv[1] if len(sys.argv) > 1 else svc.project_current().get("id")
    proj = None
    for p in svc.project_list():
        if p.get("id") == pid:
            proj = p
            break
    if not proj:
        print("!! 项目不存在:", pid)
        return
    name = proj.get("name", "")
    print("项目:", name)

    # 事实
    facts = svc.fact_list(pid) or []
    nf = 0
    for f in facts:
        try:
            ds.sync_fact(name, f.get("fact_key",""), f.get("category","general"),
                         f.get("summary",""), f.get("body",""), f.get("confidence","medium"),
                         f.get("source",""))
            nf += 1
        except Exception as e:
            print("  fact 失败:", f.get("fact_key"), e)
    print("事实已同步:", nf, "/", len(facts))

    # 资产
    assets = svc.asset_list(pid) or []
    na = 0
    for a in assets:
        try:
            ds.sync_asset(name, a.get("host",""), a.get("domain",""), a.get("ip",""),
                          a.get("port",""), a.get("service",""))
            na += 1
        except Exception as e:
            print("  asset 失败:", a, e)
    print("资产已同步:", na, "/", len(assets))

    # 漏洞
    vulns = svc.vuln_list(pid) or []
    nv = 0
    for v in vulns:
        try:
            ds.sync_vuln(name, v.get("title",""), v.get("target",""), v.get("severity","medium"),
                         v.get("vulnerability_type",""), v.get("preconditions",""),
                         v.get("reproduction_steps",""), v.get("evidence",""),
                         v.get("impact",""), v.get("status","open"))
            nv += 1
        except Exception as e:
            print("  vuln 失败:", v.get("title"), e)
    print("漏洞已同步:", nv, "/", len(vulns))

if __name__ == "__main__":
    main()
