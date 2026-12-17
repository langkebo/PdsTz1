"""
_browse_targets.py — 主线程遍历辅助工具

功能：
  1. 将HTTP目标列表分成 3-5个一组
  2. 记录已浏览的 .done 标记（断点续传）
  3. 产出 _browse_report.json（每个目标的框架判断、页面标题、页面URL数）

主线程用法：
  python _browse_targets.py group     # 列出待浏览的分组
  python _browse_targets.py done <url> # 标记某个URL已完成
  python _browse_targets.py status    # 看浏览进度
  python _browse_targets.py report    # 看汇总
"""
import os, sys, json, time, glob
from datetime import datetime
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(BASE, "results")
BROWSE_MARK_DIR = os.path.join(BASE, "_browse_marks")
os.makedirs(BROWSE_MARK_DIR, exist_ok=True)

GROUP_SIZE = 4  # 3-5个一组

def get_http_targets():
    """从 url.txt 或 _http_urls.txt 读目标列表，去重"""
    urls = set()
    for src in ['_http_urls.txt', 'url.txt']:
        p = os.path.join(BASE, src)
        if os.path.exists(p):
            with open(p, 'r') as f:
                for line in f:
                    u = line.strip()
                    if u and u.startswith('http'):
                        urls.add(u)
    return sorted(urls, key=lambda u: (
        0 if ':80' in u or ':443' in u else
        1 if ':808' in u or ':800' in u else
        2 if '15672' in u else 3,
        u
    ))

def is_done(url):
    """检查URL是否已浏览过"""
    safe = url.replace('http://','').replace('https://','').replace(':','_').replace('/','_')
    return os.path.exists(os.path.join(BROWSE_MARK_DIR, f"{safe}.done"))

def mark_done(url):
    """标记URL已完成"""
    safe = url.replace('http://','').replace('https://','').replace(':','_').replace('/','_')
    with open(os.path.join(BROWSE_MARK_DIR, f"{safe}.done"), 'w') as f:
        f.write(json.dumps({
            "url": url,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }))
    print(f"[browse] ✅ {url}")

def get_groups():
    """分组输出，供主线程逐组处理"""
    targets = get_http_targets()
    pending = [t for t in targets if not is_done(t)]
    done_count = len(targets) - len(pending)
    groups = []
    for i in range(0, len(pending), GROUP_SIZE):
        groups.append(pending[i:i+GROUP_SIZE])
    return groups, done_count, len(targets)

def cmd_group():
    groups, done, total = get_groups()
    print(f"[browse] 共 {total} 个目标，已完成 {done}，待浏览 {total-done}")
    print(f"[browse] 按 {GROUP_SIZE} 个一组，共 {len(groups)} 组")
    print()
    for i, g in enumerate(groups):
        print(f"  Group {i+1}:")
        for u in g:
            print(f"    {u}")
        print()
    print("主线程执行流程:")
    print("  python _browse_targets.py group  → 看分组")
    print("  navigate_page URL → 点击菜单 → 等Yakit录制")
    print("  python _browse_targets.py done <URL>  → 标记完成")
    print("  python _browse_targets.py status  → 看进度")
    if groups:
        print(f"\n下一组 ({len(groups[0])} 个):")
        for u in groups[0]:
            print(f"  MCP: navigate_page({u})")

def cmd_done(url):
    mark_done(url)

def cmd_status():
    groups, done, total = get_groups()
    print(f"[browse] 进度: {done}/{total} ({int(done/total*100) if total else 0}%)")
    if done < total:
        print(f"[browse] 待浏览: {total-done} 个")
        for g in groups[:2]:
            for u in g:
                print(f"  ⟳ {u}")
    else:
        print("[browse] 🎉 全部浏览完成!")
        print("[browse] 下一步: 发射 Agent 消费 Yakit 流量")

def cmd_report():
    """生成浏览报告（给Agent分配用）"""
    targets = get_http_targets()
    report = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total": len(targets),
        "done": sum(1 for t in targets if is_done(t)),
        "targets": targets,
        "done_list": [t for t in targets if is_done(t)],
        "pending_list": [t for t in targets if not is_done(t)],
    }
    with open(os.path.join(BASE, "_browse_report.json"), 'w') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    print(f"[browse] 报告已写入 _browse_report.json")

def cmd_assign():
    """浏览完后分配 Agent（按目标分组，3-5个/AI）"""
    targets = get_http_targets()
    done_list = [t for t in targets if is_done(t)]
    # 按端口范围分组
    agents = {}
    for i, url in enumerate(done_list):
        agent_id = (i // 4) + 1
        agents.setdefault(f"agent{agent_id}", []).append(url)
    assign = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "note": "每个Agent只query_http_flow(status_code=200, url_contains=自己目标的端口)",
        "assignment": agents
    }
    with open(os.path.join(BASE, "_agent_assignment.json"), 'w') as f:
        json.dump(assign, f, indent=2, ensure_ascii=False)
    print("[browse] 分配已写入 _agent_assignment.json")
    for agent, urls in agents.items():
        print(f"  {agent}: {len(urls)} 个目标")
        for u in urls:
            print(f"    - {u}")

def cmd_reset():
    """清除所有浏览标记（重新遍历）"""
    for f in glob.glob(os.path.join(BROWSE_MARK_DIR, "*.done")):
        os.remove(f)
    print("[browse] 已清除所有浏览标记")

if __name__ == '__main__':
    if len(sys.argv) < 2:
        cmd_group()
    elif sys.argv[1] == 'group':
        cmd_group()
    elif sys.argv[1] == 'done' and len(sys.argv) > 2:
        cmd_done(sys.argv[2])
    elif sys.argv[1] == 'status':
        cmd_status()
    elif sys.argv[1] == 'report':
        cmd_report()
    elif sys.argv[1] == 'assign':
        cmd_assign()
    elif sys.argv[1] == 'reset':
        cmd_reset()
    else:
        print("用法: python _browse_targets.py [group|done|status|report|assign|reset]")
