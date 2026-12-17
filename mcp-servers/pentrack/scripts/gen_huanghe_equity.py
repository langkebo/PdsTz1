# -*- coding: utf-8 -*-
"""生成 宁夏黄河 股权树中间 JSON(equity_import.py 输入)"""
import hashlib, json, os

def cid(name):
    return "hl" + hashlib.md5(name.encode("utf-8")).hexdigest()[:24]

# (公司名, 持股比例, 备注)
subs = [
    ("宁夏永宁农商行", 100, "全资"),
    ("宁夏固原农商行", 100, "全资"),
    ("宁夏中宁农商行", 100, "全资"),
    ("宁夏灵武农商行", 79.33, "控股"),
    ("宁夏隆德农商行", 74.72, "控股"),
    ("宁夏西吉农商行", 66.66, "控股"),
    ("宁夏贺兰农商行", 59.27, "控股"),
    ("宁夏平罗农商行", 55.88, "控股"),
    ("宁夏同心农商行", 47.87, "参股"),
    ("宁夏彭阳农商行", 45.19, "参股"),
    ("宁夏红寺堡农商行", 42.76, "参股"),
    ("乌海海勃湾黄河村镇银行", 36.80, "跨省村镇银行"),
    ("平罗沙湖村镇银行", 36.50, "村镇银行"),
    ("宁夏青铜峡农商行", 27.29, "参股"),
    ("宁夏盐池农商行", 20.15, "参股"),
    ("巴彦淖尔临河黄河村镇银行", 20.00, "跨省村镇银行"),
    ("宁夏泾源农商行", 19.98, "参股"),
    ("宁夏石嘴山农商行", 19.83, "参股"),
    ("宁夏惠农农商行", 19.79, "参股"),
    ("宁夏吴忠农商行", 15.66, "参股"),
    ("三亚马兰花假日饭店", 6.43, "酒店物业"),
    ("农信银资金清算中心", 0.96, "金融基础设施"),
    ("无锡信安一号投资合伙企业", 0.25, "中信私募财务投资"),
    ("宁夏海原农商行", None, "持股比例未披露"),
]

companies = [{
    "cid": "yellowriver_bank",
    "name": "宁夏黄河农村商业银行",
    "ratio": 100,
    "children": [{"cid": cid(n)} for n, _, _ in subs],
}]
for name, ratio, note in subs:
    companies.append({
        "cid": cid(name),
        "name": name,
        "ratio": ratio,
        "note": note,
        "children": [],
    })

data = {
    "root": "宁夏黄河农村商业银行",
    "source": "xiaolanben",
    "companies": companies,
}
out = r"%USERPROFILE%\pentrack\scripts\huanghe_equity.json"
with open(out, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=1)
print("生成:", out)
print("公司节点:", len(companies), "| 子公司:", len(subs))
