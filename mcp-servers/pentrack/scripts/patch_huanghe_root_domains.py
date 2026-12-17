# -*- coding: utf-8 -*-
"""给 黄河母行 company/yellowriver_bank 补结构化 body(domains 16) + summary 纯公司名
本地 UPDATE + DesRedTeam PUT 同步(幂等)"""
import sys, os, json, re

sys.path.insert(0, r"%USERPROFILE%\pentrack")
os.environ.pop("DESREDTEAM_TOKEN", None)
from core import db, services as svc
import core.desredteam_sync as ds

PID = "08b6034c9c97"
KEY = "company/yellowriver_bank"

facts = svc.fact_list(PID)
f16 = next(f for f in facts if f["fact_key"] == "asset/domains_16")
raw = f16.get("body") or ""
domains = []
for line in raw.splitlines():
    m = re.search(r"\.(com|cn|net)(\.cn)?", line)
    if not m:
        continue
    name = line.strip().lstrip("0123456789. ").split(" (")[0]
    name = name.replace("www.", "")
    if name and name not in domains:
        domains.append(name)
print("提取域名:", len(domains))

body = {
    "name": "宁夏黄河农村商业银行",
    "ratio": 100,
    "legal": "白向阳",
    "city": "银川",
    "regcap": "18.5亿(实缴11.82亿)",
    "esdate": "2009-01-01",
    "status": "在营(开业)",
    "website": "www.bankyellowriver.com",
    "domains": domains,
    "note": "宁夏农商行体系母行; 工商股东101个, 第一大股东郑新平25.73%; 对外投资24家(永宁/固原/中宁全资, 灵武79.33%/隆德74.72%/西吉66.66%/贺兰59.27%/平罗55.88%控股)",
}
body_json = json.dumps(body, ensure_ascii=False)
summary = "宁夏黄河农村商业银行股份有限公司"

# 本地 UPDATE
conn = db.get_conn()
cur = conn.execute(
    "UPDATE facts SET summary=?, body=?, confidence='high' WHERE project_id=? AND fact_key=?",
    (summary, body_json, PID, KEY),
)
conn.commit()
print("本地 UPDATE rows:", cur.rowcount)
conn.close()

# DesRedTeam 同步(幂等: 已存在 → PUT)
ds.sync_fact("宁夏黄河", KEY, "company", summary, body_json, "high", "xiaolanben")
print("DesRedTeam 同步完成")

# 验证
f = next(x for x in svc.fact_list(PID) if x["fact_key"] == KEY)
b = json.loads(f["body"])
print("验证 summary:", f["summary"][:30])
print("验证 domains:", len(b.get("domains") or []), "个, 前3:", b["domains"][:3])
