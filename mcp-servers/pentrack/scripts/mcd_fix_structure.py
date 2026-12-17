# -*- coding: utf-8 -*-
"""麦当劳项目数据结构化修复 — body 文本 → 规范 JSON (name/ratio/website/domains/legal/regcap...)

引擎落库时 body 是 markdown 文本, 导致穿透页无法渲染持股徽章/域名 chip/详情。
从 summary+body 提取结构化字段回填, 保持 summary 原样(详情区显示), 同步 DesRedTeam。
"""
import json
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PID = "4e5653e4ed56"
DB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pentrack.db")

# 手工确认的每节点持股比例(母→子), 来自 summary/body 中的股东描述
# key: fact_key -> {ratio: 相对母公司的持股%, website, domains, legal, regcap, city}
FIELDS = {
    "company/jingongmen-china": {
        "name": "金拱门（中国）有限公司", "ratio": 100,
        "legal": "张家茵（CHEUNG KA YAN PHYLLIS）", "regcap": "1.1亿USD",
        "website": "www.mcdonalds.com.cn", "domains": ["mcdonalds.com.cn"],
    },
    "company/jingongmen-mgmt": {
        "name": "金拱门中国管理有限公司", "ratio": None,
        "legal": "张家茵",
        "note": "离岸控股主体, 2017年中信股份+中信资本+凯雷收购麦当劳中国80%股权(20.8亿美元)",
    },
    "company/group-regional-holding": {
        "name": "麦当劳中国集团区域控股公司", "ratio": None,
        "note": "华东/华中/华南/华北4家区域管理公司+金拱门华东(M CHINA EAST)+金拱门深圳控股",
    },
    "company/group-regional-ops": {
        "name": "麦当劳中国集团区域门店公司", "ratio": None,
        "note": "前城市麦当劳改名金拱门: 南京/武汉/北京/浙江/广东三元/四川/苏州/湖南/深圳/山西/长春/厦门/沈阳/大连/东莞等15+城市",
    },
    "company/group-members-rest": {
        "name": "麦当劳中国集团剩余成员", "ratio": None,
        "note": "无锡/东莞/江门/惠州/西安金拱门+广东金拱门餐饮+麦光快餐+原区域麦当劳(黑龙江汇良/河南迈乐加/广西禾唛)",
    },
    "company/ccp-fastfood-holdings": {
        "name": "CCP Fast Food Holdings Limited", "ratio": None,
        "note": "麦当劳全球/中信合资体系离岸股权层, 共同持股深见网络35%",
    },
    "supplychain/lexin-shanghai-havi": {
        "name": "乐信（上海）贸易有限公司", "ratio": 100,
        "legal": "施云", "regcap": "1250万HKD",
        "note": "原夏晖(上海)贸易(HAVI), 麦当劳供应链采购主体, 董事长张家茵",
    },
    "supplychain/jingongmen-guangzhou-data": {
        "name": "金拱门（广州）数据处理服务有限公司", "ratio": 100,
        "legal": "张家茵", "regcap": "160万USD",
        "note": "麦当劳中国IT/数据共享服务中心, 参保187人",
    },
    "supplychain/jingongmen-nanjing-digital": {
        "name": "金拱门（南京）数字科技有限公司", "ratio": 100,
        "legal": "陈世宏", "regcap": "2000万人民币",
        "note": "麦当劳中国数字化转型研发中心(2023成立, 参保290人)",
    },
    "supplychain/infinivision-deepvision": {
        "name": "深见网络科技（上海）有限公司", "ratio": 35,
        "legal": "张颖峰", "regcap": "100万",
        "website": "infinivision.cn", "domains": ["infinivision.cn"],
        "note": "麦当劳系AI/区块链技术商(已注销), 股东CCP Fast Food 35%+麦当劳中国35%+张颖峰30%",
    },
    "supplychain/sunnew-havi-guangzhou": {
        "name": "顺新晖（广州）供应链管理服务有限公司", "ratio": 100,
        "legal": "刘飞", "regcap": "4543.837万HKD",
        "domains": ["havi-cn.com", "xh-cn.com"],
        "note": "原夏晖食品(广州)/美国夏晖集团HAVI冷链物流核心实体, 股东顺新晖(香港)100%",
    },
    "supplychain/sunnew-havi-network": {
        "name": "顺新晖（原夏晖物流）全国冷链网络", "ratio": None,
        "note": "上海/北京/广州/东莞/湖北5家核心+沈阳/武汉分公司, 麦当劳中国冷链供应链主力",
    },
    "supplychain/overview": {
        "name": "麦当劳中国供应链体系", "ratio": None,
        "note": "乐信(采购)+顺新晖(冷链)+金拱门广州/南京(数字化)+深见网络(技术), 全为金拱门体系或HAVI系",
    },
}


def extract_ratio(text, default=None):
    m = re.search(r"持股[（(]?(\d+(?:\.\d+)?)%", text or "")
    if m:
        return float(m.group(1))
    return default


def main():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    cur = con.cursor()
    rows = list(cur.execute(
        "SELECT fact_key, summary, body FROM facts WHERE project_id=?", (PID,)))
    print("facts:", len(rows))

    updated = 0
    for r in rows:
        fk = r["fact_key"]
        spec = FIELDS.get(fk)
        if not spec:
            print("  skip(no spec):", fk)
            continue
        body = {
            "name": spec.get("name", ""),
            "ratio": spec.get("ratio", extract_ratio(r["summary"])),
            "legal": spec.get("legal", ""),
            "regcap": spec.get("regcap", ""),
            "website": spec.get("website", ""),
            "domains": spec.get("domains", []),
            "note": spec.get("note", ""),
        }
        # summary 长描述 → 存 body.raw (详情区展示原始总结)
        if r["summary"]:
            body["raw"] = r["summary"]
        new_body = json.dumps(body, ensure_ascii=False)
        cur.execute(
            "UPDATE facts SET body=? WHERE project_id=? AND fact_key=?",
            (new_body, PID, fk))
        # summary 改成纯公司名(树卡片显示短名)
        if spec.get("name"):
            cur.execute(
                "UPDATE facts SET summary=? WHERE project_id=? AND fact_key=?",
                (spec["name"], PID, fk))
        updated += 1
        print("  +", fk, "->", spec.get("name", ""), "| ratio:", body["ratio"],
              "| domains:", body["domains"])

    con.commit()
    print("updated:", updated)
    con.close()


if __name__ == "__main__":
    main()
