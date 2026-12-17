# -*- coding: utf-8 -*-
"""百盛(Parkson)股权穿透/供应链 结构化补录 — 从采集事实 body 提取, 落 company 节点 + contains 持股边 + 域名资产。

依据 equity-supply-pentrack 落库规范:
- 公司节点: fact_add(company/<cid>, category=company, body=工商JSON)
- 持股边:   fact_edge(company/<母>, company/<子>, edge_type=contains)  母→子
- 域名资产: asset_add(domain=..., service=..., source=xiaolanben-20260811)

无小蓝本 cid 的公司用稳定伪 cid: "pks" + md5(公司名)[:24] (幂等可重跑)。
"""
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core import services as svc

PROJ_NAME = "百盛集团-信息收集"
PROJ_TARGET = "parkson.com.cn"
SOURCE = "xiaolanben-20260811"

# 已知真实 cid (小蓝本)
CIDS = {
    "百盛商业发展有限公司": "q016ada1947a31dbaafd8c467f43d7954",
    "金狮百盛投资有限公司": "qde13dbf47a14684dea9f3e02caf08f92",
    "百盛商业(另一主体)": "q43a11a76044cb67d3dff8aa4df520ae5",
}

def cid_of(name):
    if name in CIDS:
        return CIDS[name]
    return "pks" + hashlib.md5(name.encode("utf-8")).hexdigest()[:24]

# 公司节点: name -> 工商信息 dict (可选字段)
COMPANIES = {
    "百盛商业发展有限公司": {
        "legal": "钟珊珊(锺珊珊 JULIANA CHENG SAN SAN)", "regcap": "1668万USD",
        "esdate": "1993-10-20", "status": "存续", "city": "",
        "website": "www.parksongroup.com.cn",
        "emails": ["zhaolei@parkson.com.cn", "tongzh@parkson.com.cn"],
        "note": "大陆运营主体, 100%股东 Malverest (HK); 所属集团昆明百盛; 参保136人; 风险: 行政处罚23/法院公告9/裁判文书79/开庭公告34",
    },
    "Malverest (Hong Kong) Limited": {
        "note": "香港控股平台, 100%持股百盛商业发展; 工商股东未披露(壳公司)",
    },
    "金狮百盛投资有限公司": {
        "legal": "JULIANA CHENG SAN SAN(锺珊珊)", "regcap": "3000万USD(实缴)",
        "esdate": "2006-05-22", "status": "存续", "city": "上海自贸区",
        "emails": ["jitt@parkson.com.cn"],
        "note": "境内投资总部, 地址长宁区娄山关路555号长房国际广场3-5F; 参保87人; 对外投资11家合计7亿; 股东: 益盛普利(HK)70% + PARKSON INVESTMENT PTE LTD(新加坡)30%",
    },
    "益盛普利有限公司": {
        "note": "香港控股70%金狮百盛投资; 集团成员(9.6亿牛)",
    },
    "PARKSON INVESTMENT PTE LTD": {
        "note": "新加坡股东, 30%金狮百盛投资",
    },
    "百盛供应有限公司": {
        "note": "集团采购/供应链平台(海外, 7200万牛); 对外投资: 绵阳富临百盛广场60% + 百盛商业(另一主体)100%",
    },
    "百盛商业(另一主体)": {
        "note": "供应链主体, 被百盛供应100%持股(独立于百盛商业发展有限公司)",
    },
    "绵阳富临百盛广场": {"note": "被百盛供应60%持股"},
    # ── 百盛商业发展对外投资10家 ──
    "上海狮杰服装": {"note": "服装供应链(2.8亿牛); 百盛商业发展35.71% + 金狮百盛投资60.71%"},
    "上海畅悦餐饮管理": {"note": "餐饮供应链(2亿牛), 百盛商业发展50.12%"},
    "青岛百盛购物广场": {"note": "百盛商业发展100%"},
    "张家口百盛购物广场": {"note": "百盛商业发展100%"},
    "青岛百盛啤酒城物业管理": {"note": "物业配套, 百盛商业发展100%"},
    "西安长安百盛百货": {"note": "百盛商业发展49%"},
    "新疆友好百盛商业发展": {"note": "百盛商业发展51%(李成)"},
    "哈尔滨百盛商业发展": {"note": "百盛商业发展100%(刘敬锻)"},
    "石家庄时尚百盛商贸": {"note": "百盛商业发展100%(钟荣俊)"},
    "时代百盛": {"note": "百盛商业发展49%"},
    # ── 金狮百盛投资对外投资11家 ──
    "绍兴时尚百盛商业发展": {"note": "金狮百盛投资80.61%(霍建明)"},
    "济南狮贸咨询管理": {"note": "咨询/管理服务, 金狮百盛投资58.81%"},
    "兰州时尚百盛商业": {"note": "金狮百盛投资49.55%(解莉贤)"},
    "上海莘庄百盛商业发展": {"note": "金狮百盛投资100%"},
    "贵州遵义百盛商业发展": {"note": "金狮百盛投资10%"},
    "自贡百盛商业": {"note": "金狮百盛投资100%"},
    "上海旌浉商业管理": {"note": "金狮百盛投资100%"},
    "大连时尚百盛商业发展": {"note": "金狮百盛投资46.41%"},
    "上海狮贸化妆品": {"note": "化妆品自营供应链, 金狮百盛投资100%"},
    "上海伟盛餐饮管理": {"note": "餐饮板块, 金狮百盛投资100%(张军)"},
}

# 持股边: (母, 子, ratio)
EDGES = [
    ("Malverest (Hong Kong) Limited", "百盛商业发展有限公司", 100),
    ("益盛普利有限公司", "金狮百盛投资有限公司", 70),
    ("PARKSON INVESTMENT PTE LTD", "金狮百盛投资有限公司", 30),
    ("百盛商业发展有限公司", "上海狮杰服装", 35.71),
    ("百盛商业发展有限公司", "上海畅悦餐饮管理", 50.12),
    ("百盛商业发展有限公司", "青岛百盛购物广场", 100),
    ("百盛商业发展有限公司", "张家口百盛购物广场", 100),
    ("百盛商业发展有限公司", "青岛百盛啤酒城物业管理", 100),
    ("百盛商业发展有限公司", "西安长安百盛百货", 49),
    ("百盛商业发展有限公司", "新疆友好百盛商业发展", 51),
    ("百盛商业发展有限公司", "哈尔滨百盛商业发展", 100),
    ("百盛商业发展有限公司", "石家庄时尚百盛商贸", 100),
    ("百盛商业发展有限公司", "时代百盛", 49),
    ("金狮百盛投资有限公司", "上海狮杰服装", 60.71),
    ("金狮百盛投资有限公司", "绍兴时尚百盛商业发展", 80.61),
    ("金狮百盛投资有限公司", "济南狮贸咨询管理", 58.81),
    ("金狮百盛投资有限公司", "兰州时尚百盛商业", 49.55),
    ("金狮百盛投资有限公司", "上海莘庄百盛商业发展", 100),
    ("金狮百盛投资有限公司", "贵州遵义百盛商业发展", 10),
    ("金狮百盛投资有限公司", "自贡百盛商业", 100),
    ("金狮百盛投资有限公司", "上海旌浉商业管理", 100),
    ("金狮百盛投资有限公司", "大连时尚百盛商业发展", 46.41),
    ("金狮百盛投资有限公司", "上海狮贸化妆品", 100),
    ("金狮百盛投资有限公司", "上海伟盛餐饮管理", 100),
    ("百盛供应有限公司", "绵阳富临百盛广场", 60),
    ("百盛供应有限公司", "百盛商业(另一主体)", 100),
]

# 域名资产 (dedup_key 与靶场项目已有资产相同 → 跨项目 duplicated 跳过, 不产生重复)
DOMAINS = [
    ("parkson.com.cn", "百盛线上商城/官网"),
    ("parksongroup.com.cn", "百盛集团官网"),
]


def main():
    dry = "--dry-run" in sys.argv
    # 1) 项目: 同名复用(幂等)
    proj = None
    for p in svc.project_list():
        if p["name"] == PROJ_NAME:
            proj = p
            break
    if proj is None:
        if dry:
            print("[dry-run] 将创建项目:", PROJ_NAME)
            proj = {"id": "dry"}
        else:
            proj = svc.project_create(PROJ_NAME, PROJ_TARGET)
    pid = proj["id"]
    print("项目: %s (%s)" % (PROJ_NAME, pid))

    # 2) 公司节点
    for name, info in COMPANIES.items():
        cid = cid_of(name)
        key = "company/%s" % cid
        body = {
            "name": name,
            "ratio": None,
            "legal": info.get("legal", ""),
            "city": info.get("city", ""),
            "website": info.get("website", ""),
            "regcap": info.get("regcap", ""),
            "esdate": info.get("esdate", ""),
            "status": info.get("status", ""),
            "note": info.get("note", ""),
            "domains": [],
        }
        if not dry:
            exists = any(f["fact_key"] == key for f in svc.fact_list(pid, key=key))
            if exists:
                print("  = 已存在:", key)
                continue
        print("  [dry-run] fact:" if dry else "  + 公司:", key, "-", name)
        if dry:
            continue
        svc.fact_add(pid, key, category="company", summary=name,
                     body=json.dumps(body, ensure_ascii=False),
                     confidence="high", source=SOURCE)
        # 邮箱 contacts
        emails = info.get("emails") or []
        if emails:
            ck = "contacts/%s" % cid
            if not any(f["fact_key"] == ck for f in svc.fact_list(pid, key=ck)):
                svc.fact_add(pid, ck, category="contacts", summary="邮箱",
                             body=json.dumps({"list": emails}, ensure_ascii=False),
                             confidence="medium", source=SOURCE)
                print("    + 邮箱:", ck, len(emails), "条")

    # 3) 持股边
    for src_name, dst_name, ratio in EDGES:
        if src_name not in COMPANIES or dst_name not in COMPANIES:
            print("  ⚠ 边端点不在节点表, 跳过:", src_name, "->", dst_name)
            continue
        src, dst = "company/%s" % cid_of(src_name), "company/%s" % cid_of(dst_name)
        if not dry:
            g = svc.fact_graph(pid)
            exists = any(e["source"] == src and e["target"] == dst for e in g["edges"])
            if exists:
                print("  = 已存在边:", src, "->", dst)
                continue
        print("  [dry-run] edge:" if dry else "  + 持股边:", src, "-contains->", dst, "(%s%%)" % ratio)
        if dry:
            continue
        svc.fact_edge(pid, src, dst, edge_type="contains", confidence="high")

    # 4) 域名资产
    for domain, service in DOMAINS:
        if dry:
            print("  [dry-run] asset:", domain)
            continue
        r = svc.asset_add(pid, domain=domain, service=service, source=SOURCE)
        if r.get("duplicated"):
            print("  = 域名已存在(跳过):", domain, r.get("note", ""))
        else:
            print("  + 域名资产:", domain)

    if dry:
        print("\n[dry-run] 结束, 未写库")
        return

    g = svc.fact_graph(pid)
    n_assets = len(svc.asset_list(pid))
    print("\n完成! 项目 %s: 公司节点=%d 边=%d 资产=%d" % (
        PROJ_NAME,
        len([n for n in g["nodes"] if n.startswith("company/")]),
        len(g["edges"]), n_assets))


if __name__ == "__main__":
    main()
