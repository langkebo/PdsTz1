#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hermes-backfill-assets.py — 补推 pentrack 资产到 DesRedTeam (ad-hoc 一次性)

背景: 引擎 22:56-23:02 落库了 64 条 fofa 资产到 pentrack 本地, 但 DesRedTeam 双写
未执行(当时 sync token 401 被吞) → DesRedTeam 只有 22 条 pentrack-sync 资产,
供应链页系统/IP 区块为空。本脚本把 pentrack 宁夏黄河全部资产按原始 source 补推。
"""
import sys, os, json, time

sys.path.insert(0, r"%USERPROFILE%\pentrack")
os.environ.pop("DESREDTEAM_TOKEN", None)
import core.desredteam_sync as sync
from core import services as svc

PID = None
for p in svc.project_list():
    if p["name"] == "宁夏黄河":
        PID = p["id"]
        break
assert PID, "未找到宁夏黄河项目"

# 1) pentrack 本地资产
assets = svc.asset_list(PID)
print(f"pentrack 资产: {len(assets)} 条")
from collections import Counter
print("source 分布:", dict(Counter((a.get('source') or 'unknown') for a in assets)))

# 2) DesRedTeam 已有资产 (按 target 去重)
dpid = "4a00b9b6-e3d5-4009-9238-f29bbc2f1cc4"
r = sync._api("GET", f"/api/assets?project_id={dpid}&page_size=200&page=1")
dassets = r.get("assets") if isinstance(r, dict) else (r if isinstance(r, list) else [])
print(f"DesRedTeam 已有资产: {len(dassets)} 条")
existing = set()
for a in dassets:
    t = a.get("target") or a.get("host") or a.get("domain") or a.get("ip") or ""
    if t:
        existing.add(t)

# 3) 补推 (幂等: target 已存在跳过)
added = dup = fail = 0
for a in assets:
    host = a.get("host") or ""
    domain = a.get("domain") or ""
    ip = a.get("ip") or ""
    port = a.get("port") or 0
    service = a.get("service") or ""
    source = a.get("source") or "pentrack-sync"
    target = host or domain or ip or ""
    if not target:
        continue
    if target in existing:
        dup += 1
        continue
    sync.sync_asset("宁夏黄河", host, domain, ip, port, service, source=source)
    existing.add(target)
    added += 1
    if added % 20 == 0:
        print(f"  已推 {added} 条...")
    time.sleep(0.1)

print(f"\n补推完成: 新增 {added} / 已存在跳过 {dup} / 失败 {fail}")

# 4) 核对
r = sync._api("GET", f"/api/assets?project_id={dpid}&page_size=200&page=1")
dassets2 = r.get("assets") if isinstance(r, dict) else (r if isinstance(r, list) else [])
print(f"DesRedTeam 最终资产: {len(dassets2)} 条")
print("source 分布:", dict(Counter((a.get('source') or 'unknown') for a in dassets2)))
