#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
小蓝本股权穿透 + 域名提取 xlsx 报告生成器
=============================================
生成 Excel 报告，包含 3 个 sheet:
  Sheet 1 - 股权树 (层级结构)
  Sheet 2 - 域名明细 (所有域名带颜色标记)
  Sheet 3 - 汇总统计 (透视表)

Usage:
    python _xiaolanben_report.py --input data.json
    python _xiaolanben_report.py < data.json
    python _xiaolanben_report.py                      # 内置示例数据

Output: results/xiaolanben_report_{timestamp}.xlsx
"""

import json, sys, os
from datetime import datetime
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

RESULTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def load_input():
    if len(sys.argv) > 1 and sys.argv[1] in ("-i", "--input"):
        with open(sys.argv[2], encoding="utf-8") as f:
            return json.load(f)
    elif not sys.stdin.isatty():
        return json.load(sys.stdin)
    else:
        print("[*] 使用内置示例数据，通过 --input 传入真实数据")
        return get_sample_data()


def get_sample_data():
    return {
        "report_name": "国家电投集团股权穿透 + 域名资产",
        "root": "国家电投集团黄河上游水电开发有限责任公司",
        "date": "2026-07-17",
        "source": "小蓝本 sou.xiaolanben.com",
        "levels": [
            {"level": 0, "companies": [{
                "name": "国家电投集团黄河上游水电开发有限责任公司",
                "ratio": None,
                "domains": [{"url": "www.hhsd.com.cn", "product": "黄河上游水电官网", "source": "公司联系方式"}],
                "emails": ["1132986649@qq.com"], "asset_scale": "1210亿", "children": []
            }]},
            {"level": 1, "companies": [{
                "name": "青海黄河上游水电开发有限责任公司",
                "ratio": "65.03%",
                "domains": [
                    {"url": "www.hhsd.com.cn", "product": "黄河上游水电", "source": "网站栏目"},
                    {"url": "www.hhsd.com", "product": "黄河上游水电", "source": "网站栏目"},
                    {"url": "www.ljxsdz.com", "product": "李家峡发电分公司", "source": "网站栏目"},
                ],
                "emails": ["1132986649@qq.com", "478150222@qq.com"],
                "asset_scale": "1210亿", "children": [0, 1, 2, 3]
            }, {
                "name": "黄河鑫业有限公司",
                "ratio": "100%",
                "domains": [{"url": "www.hhxy.com.cn", "product": "黄河鑫业官网", "source": "公司联系方式"}],
                "emails": ["Anna_302@163.com", "hhsd_xy@163.com"],
                "asset_scale": "29亿", "children": []
            }]},
            {"level": 2, "companies": [
                {"name": "国家电投集团陕西电力有限公司", "ratio": "100%", "domains": [], "emails": [], "asset_scale": "43.4亿", "children": []},
                {"name": "青海黄电共和光伏发电有限公司", "ratio": "100%", "domains": [], "emails": [], "asset_scale": "27.7亿", "children": []},
                {"name": "国家电投集团甘肃电力有限公司", "ratio": "100%", "domains": [], "emails": [], "asset_scale": "23.9亿", "children": []},
                {"name": "水光互补太阳能", "ratio": "100%", "domains": [], "emails": [], "asset_scale": "18.1亿", "children": []},
            ]}
        ]
    }


# ══════════════════════════════════════════════
# 样式定义
# ══════════════════════════════════════════════

THIN = Side(style="thin", color="d0d0d0")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

# 调色板
C_HEADER = PatternFill("solid", fgColor="6c5ce7")    # 紫色表头
C_SUBHEADER = PatternFill("solid", fgColor="dfe6e9")  # 灰色子表头
C_LEVEL0 = PatternFill("solid", fgColor="ffeaa7")     # 黄色 Level 0
C_LEVEL1 = PatternFill("solid", fgColor="dfe6e9")     # 灰色 Level 1
C_LEVEL2 = PatternFill("solid", fgColor="f8f9fa")     # 浅灰 Level 2
C_DOMAIN = PatternFill("solid", fgColor="e8f4fd")     # 淡蓝域名
C_WHITE = PatternFill("solid", fgColor="ffffff")

LEVEL_FILLS = {0: C_LEVEL0, 1: C_LEVEL1, 2: C_LEVEL2}

F_HEADER = Font(bold=True, color="ffffff", size=11)
F_BOLD = Font(bold=True, size=11)
F_NORMAL = Font(size=10)
F_DIM = Font(size=10, color="636e72")
F_LINK = Font(size=10, color="0984e3", underline="single")
F_TITLE = Font(bold=True, size=14, color="2d3436")

ALIGN_CENTER = Alignment(horizontal="center", vertical="center")
ALIGN_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)


def auto_width(ws, min_w=8, max_w=50):
    """根据内容自动调整列宽"""
    for col in ws.columns:
        col_letter = get_column_letter(col[0].column)
        lengths = []
        for cell in col:
            val = str(cell.value or "")
            # 中文字符算2个宽度
            cjk = sum(1 for c in val if '一' <= c <= '鿿')
            lengths.append(len(val) + cjk)
        w = max(lengths) + 2 if lengths else min_w
        ws.column_dimensions[col_letter].width = max(min_w, min(w, max_w))


# ══════════════════════════════════════════════
# Sheet 1: 股权树
# ══════════════════════════════════════════════

def build_tree_sheet(wb, data):
    ws = wb.active
    ws.title = "股权树"
    ws.sheet_properties.tabColor = "6c5ce7"

    # 标题行
    ws.merge_cells("A1:F1")
    ws["A1"] = data.get("report_name", "股权穿透报告")
    ws["A1"].font = F_TITLE
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")

    ws.merge_cells("A2:F2")
    ws["A2"] = "根节点: %s  |  %s" % (data["root"], data.get("date", ""))
    ws["A2"].font = F_DIM

    # 表头
    headers = ["层级", "公司名", "持股比例", "资产规模", "域名数", "邮箱"]
    for i, h in enumerate(headers, 1):
        cell = ws.cell(row=4, column=i, value=h)
        cell.font = F_HEADER
        cell.fill = C_HEADER
        cell.alignment = ALIGN_CENTER
        cell.border = BORDER

    # 数据行 - 扁平化所有公司带层级
    row = 5
    levels = data["levels"]
    for level in levels:
        lvl = level["level"]
        for ci, comp in enumerate(level["companies"]):
            ratio = comp.get("ratio") or ""
            scale = comp.get("asset_scale") or ""
            dc = len(comp.get("domains", []))
            emails = ", ".join(comp.get("emails", []))
            lvl_label = "Level %d" % lvl

            fill = LEVEL_FILLS.get(lvl, C_WHITE)

            values = [lvl_label, comp["name"], ratio, scale, dc if dc else "", emails]
            for i, v in enumerate(values, 1):
                cell = ws.cell(row=row, column=i, value=v)
                cell.font = F_NORMAL
                cell.fill = fill
                cell.alignment = ALIGN_LEFT
                cell.border = BORDER

            # 域名子行 - 缩进在"公司名"列下面
            for di, d in enumerate(comp.get("domains", [])):
                row += 1
                prod = d.get("product", "") or ""
                src = d.get("source", "") or ""
                domain_name = d["url"]

                # 层级留空，公司名列放域名（缩进）
                ws.cell(row=row, column=1, value=lvl_label).font = F_DIM
                ws.cell(row=row, column=1).fill = C_DOMAIN
                ws.cell(row=row, column=1).border = BORDER

                url_cell = ws.cell(row=row, column=2, value="  └ " + domain_name)
                url_cell.font = F_LINK
                url_cell.fill = C_DOMAIN
                url_cell.border = BORDER

                ws.cell(row=row, column=3, value="").border = BORDER
                ws.cell(row=row, column=4, value=prod).border = BORDER
                ws.cell(row=row, column=4).font = F_DIM
                ws.cell(row=row, column=4).fill = C_DOMAIN

                ws.cell(row=row, column=5, value="").border = BORDER
                ws.cell(row=row, column=6, value=src).border = BORDER
                ws.cell(row=row, column=6).font = F_DIM
                ws.cell(row=row, column=6).fill = C_DOMAIN

            row += 1  # 公司间隔行

    auto_width(ws)
    ws.column_dimensions["A"].width = 10
    ws.column_dimensions["B"].width = 40


# ══════════════════════════════════════════════
# Sheet 2: 域名明细
# ══════════════════════════════════════════════

def build_domain_sheet(wb, data):
    ws = wb.create_sheet(title="域名明细")
    ws.sheet_properties.tabColor = "0984e3"

    ws.merge_cells("A1:E1")
    ws["A1"] = data.get("report_name", "") + " — 域名明细"
    ws["A1"].font = F_TITLE

    headers = ["层级", "公司名", "域名", "产品", "来源"]
    for i, h in enumerate(headers, 1):
        cell = ws.cell(row=3, column=i, value=h)
        cell.font = F_HEADER
        cell.fill = C_HEADER
        cell.alignment = ALIGN_CENTER
        cell.border = BORDER

    row = 4
    levels = data["levels"]
    for level in levels:
        lvl = level["level"]
        for comp in level["companies"]:
            domains = comp.get("domains", [])
            if not domains:
                continue

            lvl_label = "Level %d" % lvl
            ratio = " (%s)" % comp["ratio"] if comp.get("ratio") else ""
            name = comp["name"] + ratio

            for di, d in enumerate(domains):
                prod = d.get("product", "") or "-"
                src = d.get("source", "") or "-"

                ws.cell(row=row, column=1, value=lvl_label).border = BORDER
                ws.cell(row=row, column=2, value=name).border = BORDER
                ws.cell(row=row, column=2).font = F_BOLD if di == 0 else F_NORMAL

                url_cell = ws.cell(row=row, column=3, value=d["url"])
                url_cell.font = F_LINK
                url_cell.border = BORDER

                ws.cell(row=row, column=4, value=prod).border = BORDER
                ws.cell(row=row, column=5, value=src).border = BORDER

                row += 1

    auto_width(ws)
    ws.column_dimensions["B"].width = 40
    ws.column_dimensions["C"].width = 35


# ══════════════════════════════════════════════
# Sheet 3: 汇总统计
# ══════════════════════════════════════════════

def build_stats_sheet(wb, data):
    ws = wb.create_sheet(title="汇总统计")
    ws.sheet_properties.tabColor = "00b894"

    ws.merge_cells("A1:D1")
    ws["A1"] = data.get("report_name", "") + " — 汇总统计"
    ws["A1"].font = F_TITLE

    # === 统计计算 ===
    levels = data["levels"]
    all_domains = []
    company_count = 0
    source_stats = {}
    level_stats = {}

    for level in levels:
        lvl = level["level"]
        companies = level["companies"]
        ld = []
        for c in companies:
            company_count += 1
            for d in c.get("domains", []):
                all_domains.append(d)
                ld.append(d)
                src = d.get("source", "未知")
                source_stats[src] = source_stats.get(src, 0) + 1
        level_stats[lvl] = {
            "companies": len(companies),
            "domains": len(ld),
            "has_domain": sum(1 for c in companies if c.get("domains")),
        }

    unique_urls = list(set(d["url"] for d in all_domains))

    # === 表1: 按层级统计 ===
    row = 3
    ws.cell(row=row, column=1, value="按层级统计").font = F_BOLD
    row += 1

    headers = ["层级", "公司数", "有域名的公司", "域名总数"]
    for i, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=i, value=h)
        cell.font = F_HEADER
        cell.fill = C_HEADER
        cell.alignment = ALIGN_CENTER
        cell.border = BORDER
    row += 1

    for lvl in sorted(level_stats):
        ls = level_stats[lvl]
        vals = ["Level %d" % lvl, ls["companies"], ls["has_domain"], ls["domains"]]
        for i, v in enumerate(vals, 1):
            cell = ws.cell(row=row, column=i, value=v)
            cell.border = BORDER
            cell.alignment = ALIGN_LEFT
        row += 1

    # === 表2: 域名来源分布 ===
    row += 1
    ws.cell(row=row, column=1, value="域名来源分布").font = F_BOLD
    row += 1

    headers2 = ["来源", "数量"]
    for i, h in enumerate(headers2, 1):
        cell = ws.cell(row=row, column=i, value=h)
        cell.font = F_HEADER
        cell.fill = C_SUBHEADER
        cell.alignment = ALIGN_CENTER
        cell.border = BORDER
    row += 1

    for k, v in sorted(source_stats.items(), key=lambda x: -x[1]):
        ws.cell(row=row, column=1, value=k).border = BORDER
        ws.cell(row=row, column=2, value=v).border = BORDER
        row += 1

    # === 总览 ===
    row += 1
    ws.cell(row=row, column=1, value="总览").font = F_BOLD
    row += 1

    overview = [
        ("公司总数", company_count),
        ("域名总数", len(all_domains)),
        ("唯一域名", len(unique_urls)),
        ("来源", data.get("source", "")),
        ("报告生成", data.get("date", "")),
    ]
    for label, val in overview:
        ws.cell(row=row, column=1, value=label).font = F_BOLD
        ws.cell(row=row, column=1).border = BORDER
        ws.cell(row=row, column=2, value=val).border = BORDER
        row += 1

    auto_width(ws)
    ws.column_dimensions["A"].width = 20


# ══════════════════════════════════════════════
# 主入口
# ══════════════════════════════════════════════

def main():
    data = load_input()

    wb = Workbook()
    build_tree_sheet(wb, data)
    build_domain_sheet(wb, data)
    build_stats_sheet(wb, data)

    os.makedirs(RESULTS_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    fname = "xiaolanben_report_%s.xlsx" % ts
    fpath = os.path.join(RESULTS_DIR, fname)
    wb.save(fpath)

    abspath = os.path.abspath(fpath)
    print("")
    print("  " + "=" * 50)
    print("  报告已生成:")
    print("    " + abspath)
    print("  " + "=" * 50)

    # 尝试打开
    try:
        os.startfile(abspath)
    except Exception:
        pass


if __name__ == "__main__":
    main()
