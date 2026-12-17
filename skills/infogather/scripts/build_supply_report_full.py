#!/usr/bin/env python3
"""整合 FOFA + WebSearch 六维度，生成<客户集团>供应链完整总表到桌面"""
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from pathlib import Path

OUT = Path.home() / "Desktop" / "supply_chain" / "<客户集团>_供应链完整总表_20260805.xlsx"

wb = Workbook()
hdr_font = Font(bold=True, color="FFFFFF", size=11)
hdr_fill = PatternFill("solid", fgColor="C00000")
border = Border(*[Side("thin")] * 4)

def make_sheet(ws, headers, rows, widths):
    ws.append(headers)
    for c in ws[1]:
        c.font = hdr_font; c.fill = hdr_fill; c.border = border
        c.alignment = Alignment(horizontal="center", vertical="center")
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    for r in rows:
        ws.append(r)
        for c in ws[ws.max_row]:
            c.border = border
            c.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = "A2"

# ============ 1. 域名资产 ============
ws = wb.active; ws.title = "域名资产"
domains = [
    ("<客户域名>", "中国官网", "FOFA domain", "✅ 在线,主站"),
    ("<客户域名>", "供应商门户(马来西亚)", "FOFA cert", "✅ <IP>,核心"),
    ("<客户域名>", "<客户集团>芳餐饮", "FOFA cert", "⚠️ www被博彩挂马"),
    ("<客户域名>", "E-Invoicing SaaS", "FOFA cert+WS", "✅ 供应商平台"),
    ("<客户域名>", "国际站", "FOFA cert", "Coming Soon"),
    ("<客户域名>", "精密机械(台湾)", "FOFA cert", "✅ cPanel暴露"),
    ("<客户域名>", "精密机械(台湾)", "FOFA cert", "✅ 同服务器"),
    ("<客户域名>", "机械(台湾)", "FOFA cert", "✅ 同服务器"),
    ("<客户域名>", "信贷(马来)", "FOFA cert", "⚠️ 访问block"),
    ("<客户域名>", "台湾站", "FOFA cert", "待确认"),
    ("<客户域名>", "全球站", "FOFA cert", "待确认"),
    ("<客户域名>", "中国区", "FOFA cert", "待确认"),
    ("<客户域名>", "SCM入口(历史)", "WebSearch", "❌ 已停用,查历史解析"),
    ("<客户域名>", "供应商富基旋风", "WS+FOFA", "✅ mail/fjxt在线"),
]
make_sheet(ws, ["域名", "归属", "发现途径", "状态"], domains, [26, 28, 16, 42])

# ============ 2. Web系统矩阵 ============
ws = wb.create_sheet("Web系统矩阵")
webs = [
    ("<客户域名>", "<客户集团>权限管理系统", "<IP>", "⭐ 权限中心"),
    ("<客户域名>", "SCM供应链系统", "<IP>", "⭐ 供应链核心"),
    ("<客户域名>", "租赁小程序管理后台", "<IP>", "⭐ 业务后台"),
    ("<客户域名>", "O2O对账系统", "<IP>", "⭐ 对账"),
    ("<客户域名>", "<客户品牌>-HR 人事", "<IP>", "HR系统"),
    ("<客户域名>", "HR测试环境", "<IP>", "⚠️ 测试环境"),
    ("<客户域名>", "ERP服务", "<IP>", "ERP"),
    ("<客户域名>", "手机开单管理系统(dev)", "<IP>", "POS开发"),
    ("<客户域名>", "运营中心/商城", "<IP>", "商城"),
    ("<客户域名>", "运营中心", "<IP>", "移动商城"),
    ("<客户域名>", "运营中心后台", "<IP>", "后台"),
    ("<客户域名>", "会员系统", "<IP>", "会员"),
    ("<客户域名>", "支付", "<IP>", "支付系统"),
    ("<客户域名>", "支付2", "<IP>", "支付"),
    ("<客户域名>", "微信推广", "<IP>", "微信"),
    ("<客户域名>", "溯源", "<IP>", "供应商"),
    ("<客户域名>", "Kibana日志", "<IP>", "⚠️ 401需授权"),
    ("<客户域名>", "API网关", "<IP>", "⭐ API集中"),
    ("<客户域名>", "开发服务器", "<IP>", "⚠️ 开发环境"),
    ("<客户域名>", "业务系统", "<IP>", "待确认"),
    ("<客户域名>", "OpenResty默认页", "<IP>", "⚠️ 默认页"),
    ("<客户域名>", "MinIO对象存储", "<IP>", "⭐ MinIO 9443"),
    ("<客户域名>", "邮件系统", "<IP>", "邮箱"),
    ("<客户域名>", "对象存储", "113.113.100.42等", "Tengine OSS"),
]
make_sheet(ws, ["域名", "系统", "IP", "备注"], webs, [28, 30, 18, 34])

# ============ 3. 人员信息 ============
ws = wb.create_sheet("人员信息")
persons = [
    ("张瑞雄", "<客户集团>商业集团CEO", "新闻", "零售运营/供应商关系"),
    ("顾经理", "2025合同及资产系统改造采购联系", "招标公告", "<客户集团>北楼"),
    ("联系人(上海)", "上海<客户集团>", "公开信息", "<电话>,淮海中路918号"),
    ("联系人(北京)", "北京<客户集团>", "公开信息", "<电话>,建国路89号"),
    ("IT/信息部门", "待确认", "待挖", "<客户域名>.cn邮箱反查"),
]
make_sheet(ws, ["人员", "角色", "来源", "信息"], persons, [24, 34, 16, 40])

# ============ 4. 供应链供应商 ============
ws = wb.create_sheet("供应链供应商")
suppliers = [
    ("亿博士收银系统", "收银/POS", "官网列<客户集团>为客户", "⭐ 核心系统供应商"),
    ("科脉凌云 POS/ERP", "百货POS/ERP", "科脉官网<客户集团>衣恋mall", "⭐ 潜在"),
    ("北京富基旋风(efuture)", "SCM供应链", "合资富基盛佳", "<客户域名>在线"),
    ("群脉SCRM", "会员/SCRM", "2023接入", "-"),
    ("有赞", "小程序商城", "<客户集团>快闪店技术支持", "-"),
    ("DespaQ", "E-Invoicing", "<客户品牌>/dev/einv多环境", "<客户域名>在线"),
    ("IP ServerOne", "域名注册商", "<客户域名>", "-"),
]
make_sheet(ws, ["供应商", "业务", "关系", "备注"], suppliers, [26, 20, 36, 30])

# ============ 5. 招投标线索 ============
ws = wb.create_sheet("招投标线索")
bids = [
    ("2025合同及资产管理系统改造", "2025-11发标", "<客户集团>北楼,顾经理", "合同+资产系统+RFID盘点", "⭐ 内部系统名+联系人"),
    ("<客户集团>e-SCM项目", "2000年", "富基盛佳", "SCM供应链平台", "历史,<客户域名>"),
    ("<客户集团>SCM二期", "-", "富基", "20门店+上千供应商在线", "平台规模"),
]
make_sheet(ws, ["项目", "时间", "甲方/乙方", "内容", "价值"], bids, [30, 14, 26, 34, 26])

# ============ 6. 高价值资产 ============
ws = wb.create_sheet("高价值资产")
assets = [
    ("<IP>", "443/80/21/990", "供应商门户3.3.0.1", "IIS10", "⭐ 核心+FTP"),
    ("<IP>", "443/1194/992/5555/1701", "SoftEther VPN", "VPN", "⭐ VPN+SSH"),
    ("<IP>", "80/443", "权限/租赁/对账/kibana/api", "nginx", "⭐ 核心业务集群"),
    ("<IP>/24", "443", "HR/手机开单/PBS/ERP", "nginx", "⭐ 裸IP段"),
    ("<IP>", "443/9443/5000", "MinIO+OpenResty", "-", "⭐ 对象存储+Docker"),
    ("<客户域名>", "2083/2087/2096", "cPanel/WHM/Webmail", "Apache", "管理面板暴露"),
    ("<IP>", "80/443", "mail邮件系统", "nginx", "邮箱服务器"),
    ("<IP>", "80/443", "SCM供应链", "-", "供应链核心IP"),
]
make_sheet(ws, ["IP/域名", "端口", "服务", "指纹", "备注"], assets, [22, 26, 32, 12, 40])

# ============ 7. 攻击线索 ============
ws = wb.create_sheet("攻击线索")
todos = [
    ("⭐⭐⭐", "<客户域名> SCM系统", "供应链核心,Error页可能漏配置"),
    ("⭐⭐⭐", "<客户域名> 权限管理系统", "弱口令/未授权"),
    ("⭐⭐⭐", "<客户域名> 供应商门户", "3.3.0.1默认口令+FTP匿名"),
    ("⭐⭐⭐", "rentaladmin 租赁后台+reconciliation对账", "业务数据,未授权探测"),
    ("⭐⭐", "<客户域名>", "401但可能默认口令"),
    ("⭐⭐", "MinIO 9443(kmstock)", "对象存储配置不当"),
    ("⭐⭐", "cposdev/hrerptest/devsvr 测试环境", "弱口令+错误报告"),
    ("⭐⭐", "SoftEther VPN默认配置", "未加固"),
    ("⭐", "<客户域名> 邮箱", "邮箱爆破/反查人员"),
    ("⭐", "<客户域名> 挂马子域", "弱管理信号"),
]
make_sheet(ws, ["优先级", "目标", "攻击点"], todos, [10, 42, 50])

wb.save(OUT)
print(f"✅ 完整总表: {OUT}")
print(f"   大小: {round(OUT.stat().st_size/1024,1)} KB")
