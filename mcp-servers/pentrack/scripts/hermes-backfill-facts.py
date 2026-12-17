#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hermes-backfill-facts.py — 补推缺失事实到 DesRedTeam (ad-hoc 一次性)

背景: 引擎 22:56-23:02 落库了 5 条系统/招投标事实到 pentrack, 但 DesRedTeam
双写 token 失效 → 供应链页系统/IP/招投标区块为空。本脚本补推缺失 facts。
"""
import sys, os, json

sys.path.insert(0, r"%USERPROFILE%\pentrack")
os.environ.pop("DESREDTEAM_TOKEN", None)
import core.desredteam_sync as sync
from core import services as svc

dpid = "4a00b9b6-e3d5-4009-9238-f29bbc2f1cc4"

# DesRedTeam 已有 fact_key
r = sync._api("GET", f"/api/projects/{dpid}/facts")
dfacts = r if isinstance(r, list) else (r.get("facts") or [])
existing = {f.get("fact_key") for f in dfacts}
print(f"DesRedTeam 已有 fact_key: {len(existing)}")

added = skipped = failed = 0
for p in svc.project_list():
    if p["name"] != "宁夏黄河":
        continue
    pid = p["id"]
    for f in svc.fact_list(pid):
        k = f.get("fact_key", "")
        if k in existing:
            skipped += 1
            continue
        payload = {
            "fact_key": k,
            "category": f.get("category") or "general",
            "summary": f.get("summary") or k,
            "body": f.get("body") or "",
            "confidence": f.get("confidence") or "medium",
        }
        rr = sync._api("POST", f"/api/projects/{dpid}/facts", payload)
        if isinstance(rr, dict) and rr.get("error"):
            failed += 1
            print(f"  FAIL {k}: {str(rr)[:100]}")
        else:
            added += 1
            print(f"  + {k} | {(f.get('summary') or '')[:36]}")
print(f"\n补推完成: 新增 {added} / 跳过 {skipped} / 失败 {failed}")

# 核对
r = sync._api("GET", f"/api/projects/{dpid}/facts")
dfacts2 = r if isinstance(r, list) else (r.get("facts") or [])
print(f"DesRedTeam 最终 facts: {len(dfacts2)}")
miss = [k for k in ("asset/systems_yellowriver", "supply/nongxinyin_systems",
                    "supply/linongmall", "supply/bidding_projects")
        if k not in {f.get("fact_key") for f in dfacts2}]
print("仍缺失:", miss if miss else "无 ✓")
