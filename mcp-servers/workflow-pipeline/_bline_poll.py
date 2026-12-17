"""
_bline_poll.py — B线轮询 + 智能摘要 v2（方向2改造版）

ScheduleWakeup 调此脚本 → 读实际产出文件 → 结构化摘要 + 下一步建议
输出格式：AI 直接可用的 actionable 建议，不是 "有/无新发现"

改造点：
  1. 不是简单查增量，而是读文件内容
  2. 分类产出（无认证API/敏感路径/管理后台/已解题）
  3. 按价值/成本排序的可行动建议
  4. 一条命令让 AI 知道"接下来该做什么"
"""
import os, sys, json, time, subprocess, re
from datetime import datetime
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(BASE, "results")
POLL_FILE = os.path.join(BASE, "_bline_polling.txt")
CHECK_SCRIPT = os.path.join(BASE, "_bline_check.py")
ATTACK_PLAN_FILE = os.path.join(BASE, "attack_plan.json")

KNOWN_HIGH_VALUE = [
    "login", "admin", "manage", "register", "signup", "upload",
    "backup", "dump", "sql", "config", "env", ".git", "swagger",
    "api", "doc", "webservice", "actuator", "druid", "phpinfo",
]

def get_tool_status():
    """从 _bline_status.py --json 实时检测"""
    try:
        r = subprocess.run(
            [sys.executable, '_bline_status.py', '--json'],
            capture_output=True, text=True, timeout=10, cwd=BASE
        )
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout)
    except Exception as e:
        pass
    return {"targets": [], "tools": {}, "summary": {"total": 0, "done": 0}}


def safe_name_under(url):
    """下划线格式 (route-scan产出): 47_108_93_190_8088_route.txt"""
    u = urlparse(url)
    port = u.port or 80
    return f"{u.hostname}_{port}".replace('.', '_')

def safe_name_dot(url):
    """点格式 (jjjjjjs/合并产出目录): x.x.x.x_8088/"""
    u = urlparse(url)
    port = u.port or 80
    return f"{u.hostname}_{port}"


def read_route_file(safe_under):
    """读 route-scan 产出，分类返回"""
    path = os.path.join(RESULTS_DIR, f"{safe_under}_route.txt")
    if not os.path.exists(path):
        return [], [], [], []

    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith(('#', 'Route', 'Framework', 'Found'))]

    high_value = []
    sensitive = []
    admin = []
    other = []

    for line in lines:
        line_lower = line.lower()
        if any(kw in line_lower for kw in ['backup.sql', 'dump.sql', '.git', '.env', 'config.php', 'phpinfo', 'web.config']):
            high_value.append(line)
        elif any(kw in line_lower for kw in ['admin', 'manage', 'login']):
            admin.append(line)
        elif any(kw in line_lower for kw in ['api/', 'rest/', 'swagger', 'doc', 'upload', 'export', 'import', 'webservice']):
            sensitive.append(line)
        else:
            other.append(line)

    return high_value, sensitive, admin, other


def read_jjjjjjs_apis(safe_dot):
    """读 jjjjjjs 的 API 产出，找出有价值的"""
    path = os.path.join(RESULTS_DIR, safe_dot, "_jjjjjs_apis.txt")
    if not os.path.exists(path):
        return [], []

    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        lines = [l.strip() for l in f if l.strip()]

    apis = []
    valid_roots = []
    # noise patterns from jjjjjjs false positives
    noise_patterns = ['js/', 'css/', 'fonts/', 'img/', 'assets/', '.js', '.css', '.png', '.jpg',
                      '.svg', '.ico', '.woff', '.ttf', '.eot', 'href', 'http-request', 'NO_BASE_URL',
                      'lineStyle', 'itemStyle', '/M/D/', '/0', '/all', 'script', 'dist/',
                      'g,s=', '/action']
    for line in lines:
        if line.startswith('[VALID]'):
            valid_roots.append(line.replace('[VALID] ', ''))
        elif line.startswith('[PATH]'):
            path_val = line.replace('[PATH] ', '')
            # 排除 noise
            if any(p in path_val for p in noise_patterns):
                continue
            if len(path_val) < 4:
                continue
            if path_val.startswith('/') and '/' in path_val[1:]:
                apis.append(path_val)

    return valid_roots, apis


def read_merged_apis(safe_dot):
    """读合并API列表"""
    path = os.path.join(RESULTS_DIR, safe_dot, "_merged_apis.txt")
    if not os.path.exists(path):
        return []
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        return [l.strip() for l in f if l.strip() and not l.startswith('#')]


def read_attack_plan():
    """读 attack_plan.json 取 critical 和 high_value"""
    if not os.path.exists(ATTACK_PLAN_FILE):
        return None, None, None
    try:
        with open(ATTACK_PLAN_FILE, 'r', encoding='utf-8', errors='ignore') as f:
            data = json.load(f)
        critical = data.get('critical', [])
        high_value = data.get('high_value', [])
        plan = data.get('attack_plan', [])
        return critical, high_value, plan
    except:
        return None, None, None


def classify_findings(route_high, route_sensitive, apis):
    """从原始数据中分类出可行动发现"""
    findings = {
        "confirmed_open_apis": [],       # 明确无认证/开放的（来自已知数据）
        "endpoints_to_test": [],         # 需要验证的端点
        "sensitive_exposures": [],       # 敏感信息泄露
        "admin_panels": [],              # 管理后台
        "attack_vectors": [],            # 攻击面
    }

    # API endpoints
    for api in apis:
        if api.startswith('/api/'):
            findings["endpoints_to_test"].append(api)

    # Routes
    for p in route_high:
        findings["sensitive_exposures"].append(p)
        if 'backup' in p or 'dump' in p:
            findings["attack_vectors"].append(f"尝试下载 {p} 检查是否可访问")
        if '.git' in p:
            findings["attack_vectors"].append(f"检查 {p} 是否泄露完整仓库")

    for p in route_sensitive:
        if 'api' in p or 'swagger' in p or 'doc' in p:
            findings["endpoints_to_test"].append(p)

    for p in route_high + route_sensitive:
        if any(kw in p.lower() for kw in ['login', 'admin', 'manage']):
            findings["admin_panels"].append(p)

    return findings


def generate_recommendations(findings, target_url, route_high, apis):
    """按价值/成本排序的建议"""
    recs = []

    # T0：明确可用的（秒级验证）
    recs.append({
        "priority": "T0",
        "action": "判断目标是否为 SPA（Vue/React），是则尝试前端绕过",
        "effort": "30秒",
        "command": "navigate_page + eval(vm.$router.beforeHooks=[])",
        "confidence": "高",
        "why": "SPA 常见 Vue __vue__ 运行时绕过，可跳过登录进后台"
    })

    # T0：检查已知开源项目
    recs.append({
        "priority": "T0",
        "action": "搜索目标是否基于已知开源项目（从标题/JS/webpack名判断）",
        "effort": "60秒",
        "command": "WebSearch + GitHub 拉源码找配置",
        "confidence": "高",
        "why": "开源项目源码中常有默认密码/secret/白名单"
    })

    # T1：无认证API
    if findings["endpoints_to_test"]:
        recs.append({
            "priority": "T1",
            "action": f"验证 {len(findings['endpoints_to_test'])} 个API端点是否无认证",
            "effort": "30秒",
            "command": f"curl 逐个测",
            "confidence": "中-高",
            "why": f"端点列表: {', '.join(findings['endpoints_to_test'][:5])}"
        })

    # T1：敏感文件泄露
    if route_high:
        recs.append({
            "priority": "T1",
            "action": f"验证 {len(route_high)} 个敏感文件是否可下载",
            "effort": "30秒",
            "command": f"curl -s -m 3 {route_high[0]}",
            "confidence": "中",
            "why": f"高价值路径: {', '.join(route_high[:3])}"
        })

    # T2：已收集到API → SQL注入
    if apis:
        recs.append({
            "priority": "T2",
            "action": f"对 {len(apis)} 个API端点测试 SQL 注入",
            "effort": "3分钟",
            "command": "Xray 被动扫描 或 curl 手工注入",
            "confidence": "低-中",
            "why": f"API端点可用，但注入成功率取决于后端框架"
        })

    # T2：管理后台
    if findings["admin_panels"]:
        recs.append({
            "priority": "T2",
            "action": f"验证 {len(findings['admin_panels'])} 个后台路径并尝试弱口令",
            "effort": "2分钟",
            "command": "逐个 navigate_page 查看",
            "confidence": "中",
            "why": f"后台路径: {', '.join(findings['admin_panels'][:3])}"
        })

    return recs


def format_summary_text(target_info, findings, recs, all_done):
    """生成人类可读的摘要文本"""
    lines = []
    lines.append("=" * 55)
    lines.append("B线 自动产出摘要")
    lines.append("=" * 55)

    # 工具状态
    for url, info in target_info.items():
        tools = info.get("tools", {})
        done = [t for t, s in tools.items() if s in ("DONE", "DONE-NOOP")]
        running = [t for t, s in tools.items() if s not in ("DONE", "DONE-NOOP")]
        lines.append(f"\n[{url}]")
        if done:
            lines.append(f"  ✓ 完成: {', '.join(done)}")
        if running:
            lines.append(f"  ⟳ 运行中: {', '.join(running)}")

    # 发现
    if findings.get("confirmed_open_apis"):
        lines.append(f"\n📌 明确开放API ({len(findings['confirmed_open_apis'])}个)")
        for a in findings["confirmed_open_apis"][:5]:
            lines.append(f"  ✅ {a}")

    if findings.get("endpoints_to_test"):
        lines.append(f"\n🔍 需验证的端点 ({len(findings['endpoints_to_test'])}个)")
        for a in findings["endpoints_to_test"][:5]:
            lines.append(f"  ? {a}")

    if findings.get("sensitive_exposures"):
        lines.append(f"\n⚠️ 敏感泄露 ({len(findings['sensitive_exposures'])}个)")
        for s in findings["sensitive_exposures"][:5]:
            lines.append(f"  ! {s}")

    if findings.get("admin_panels"):
        lines.append(f"\n🔐 管理后台 ({len(findings['admin_panels'])}个)")
        for a in findings["admin_panels"][:5]:
            lines.append(f"  🏛 {a}")

    # 建议
    if recs:
        lines.append(f"\n🎯 建议行动顺序")
        for i, r in enumerate(recs[:6], 1):
            lines.append(f"\n  [{r['priority']}] {r['action']}")
            lines.append(f"      耗时: {r['effort']}  |  成功率: {r['confidence']}")

    lines.append(f"\n---")
    lines.append(f"  all_done={all_done}")
    return "\n".join(lines)


def main():
    # 1. 读工具状态
    status = get_tool_status()
    targets = status.get("targets", [])
    tools_data = status.get("tools", {})
    summary = status.get("summary", {})
    total = summary.get("total", 0)
    done = summary.get("done", 0)

    all_done = total > 0 and done >= total

    # 2. 读 attack_plan
    critical, high_value, plan = read_attack_plan()

    # 3. 对每个目标，读实际产出
    target_info = {}
    all_findings = {"confirmed_open_apis": [], "endpoints_to_test": [],
                    "sensitive_exposures": [], "admin_panels": [], "attack_vectors": []}
    all_apis = set()
    all_route_high = set()

    for entry in targets:
        if isinstance(entry, dict):
            url = entry.get("target", "")
            t_data = entry.get("tools", {})
        else:
            url = str(entry)
            t_data = tools_data.get(url, {"fetch-js": "WAITING", "route-scan": "WAITING", "jjjjjjs": "WAITING"})
        if not url:
            continue
        safe_under = safe_name_under(url)  # x_x_x_x_8088 (route文件用)
        safe_dot = safe_name_dot(url)       # x.x.x.x_8088 (API目录用)
        # 把 DONE-NOOP 也当完成
        for tool_name in list(t_data.keys()):
            if t_data[tool_name] == "DONE-NOOP":
                t_data[tool_name] = "DONE"
        target_info[url] = {"tools": t_data}

        # Route scan
        rh, rs, ra, ro = read_route_file(safe_under)
        for p in rh:
            all_route_high.add(p)
        for p in rs:
            all_findings["sensitive_exposures"].append(p)
        for p in ra:
            all_findings["admin_panels"].append(p)

        # jjjjjjs APIs
        valid_roots, apis = read_jjjjjjs_apis(safe_dot)
        for a in apis:
            all_apis.add(a)
            all_findings["endpoints_to_test"].append(a)

        # merged APIs
        merged = read_merged_apis(safe_dot)
        for a in merged:
            if a.startswith('/api/') or a.startswith('/user/') or a.startswith('/role/'):
                all_apis.add(a)

    # 4. 从 attack_plan 提取 critical findings
    if critical:
        for c in critical[:5]:
            tag = c.get("tag", "")
            path = c.get("path", "")
            score = c.get("score", 0)
            if score >= 18:
                all_findings["attack_vectors"].append(f"{tag}: /{path} (score={score})")
            elif score >= 12:
                all_findings["sensitive_exposures"].append(f"/{path} [{tag}]")

    # 5. 去重
    all_findings["endpoints_to_test"] = list(set(all_findings["endpoints_to_test"]))
    all_findings["sensitive_exposures"] = list(set(all_findings["sensitive_exposures"]))
    all_findings["admin_panels"] = list(set(all_findings["admin_panels"]))

    # 6. 生成建议
    recs = generate_recommendations(all_findings, targets[0] if targets else "",
                                     list(all_route_high), list(all_apis))

    # 7. 构建结构化输出
    report = {
        "timestamp": time.time(),
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "all_done": all_done,
        "need_continue": not all_done,
        "summary": {
            "tools_total": total,
            "tools_done": done,
            "targets": list(target_info.keys()),
            "findings": {
                "open_apis": len(all_findings["confirmed_open_apis"]),
                "to_test_endpoints": len(all_findings["endpoints_to_test"]),
                "sensitive_exposures": len(all_findings["sensitive_exposures"]),
                "admin_panels": len(all_findings["admin_panels"]),
                "attack_vectors": len(all_findings["attack_vectors"]),
            }
        },
        "findings_detail": {
            "endpoints_to_test": all_findings["endpoints_to_test"][:10],
            "sensitive_exposures": all_findings["sensitive_exposures"][:10],
            "admin_panels": all_findings["admin_panels"][:10],
            "attack_vectors": all_findings["attack_vectors"][:10],
        },
        "recommendations": [
            {"priority": r["priority"], "action": r["action"],
             "effort": r["effort"], "confidence": r["confidence"]}
            for r in recs[:6]
        ],
        "text_summary": format_summary_text(target_info, all_findings, recs, all_done),
    }

    # 8. 写文件
    with open(POLL_FILE, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # 9. 打印（给ScheduleWakeup的输出）
    safe_text = report["text_summary"].encode('utf-8', errors='replace').decode('utf-8', errors='replace')
    sys.stdout.reconfigure(encoding='utf-8', errors='replace') if hasattr(sys.stdout, 'reconfigure') else None
    print(safe_text)

    # 也打印 JSON 块，AI 可以直接 json.loads
    print()
    print("---JSON_BLOCK---")
    print(json.dumps({
        "summary": report["summary"],
        "recommendations": report["recommendations"],
        "findings_detail": report["findings_detail"],
        "need_continue": report["need_continue"],
    }, ensure_ascii=False))
    print("---JSON_END---")


if __name__ == "__main__":
    main()
