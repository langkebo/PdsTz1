"""
_bline_feeder.py — B线增量收割机

ScheduleWakeup 每 2 分钟调一次：
  1. 检查 B 线有没有新完成的 route.txt / _jjjjjs_apis.txt
  2. 读内容，按目标打包成 JSON
  3. 写 _bline_feeds.json（主线读取后塞给 Agent）

主线用法：
  python _bline_feeder.py        # 收割一次增量
  python _bline_feeder.py --all  # 收割全部已完成的
"""
import os, sys, json, time, glob
from datetime import datetime
from urllib.parse import urlparse

BASE = os.path.dirname(os.path.abspath(__file__))
RESULTS_DIR = os.path.join(BASE, "results")
FEED_FILE = os.path.join(BASE, "_bline_feeds.json")
SEEN_FILE = os.path.join(BASE, "_bline_feeder_seen.json")

def get_safe_names():
    """扫描 results/ 下所有已完成的 B线产出，返回 {safe: {source: {key: value}}}"""
    results = {}

    # 已处理文件记录
    seen = {}
    if os.path.exists(SEEN_FILE):
        try:
            with open(SEEN_FILE) as f:
                seen = json.load(f)
        except: pass

    # 1. route-scan 产出: results/*_route.txt
    for fpath in glob.glob(os.path.join(RESULTS_DIR, "*_route.txt")):
        fname = os.path.basename(fpath)
        if fname in seen.get("routes", []):
            continue  # 已处理过
        safe = fname.replace("_route.txt", "")
        lines = []
        with open(fpath, 'r', encoding='utf-8', errors='ignore') as f:
            lines = [l.strip() for l in f if l.strip() and not l.startswith(('#', 'Route', 'Framework', 'Found'))]
        high_value = [l for l in lines if any(k in l.lower() for k in ['backup', '.git', '.env', 'config.', 'admin/login', 'swagger', 'api/'])]
        if safe not in results:
            results[safe] = {"routes": []}
        results[safe]["routes"] = high_value if high_value else lines[:10]

    # 2. jjjjjjs API 产出: results/{safe}/_jjjjjs_apis.txt
    for fpath in glob.glob(os.path.join(RESULTS_DIR, "*", "_jjjjjs_apis.txt")):
        if fpath in seen.get("apis", []):
            continue
        # 从路径提取 safe name
        parts = fpath.replace(RESULTS_DIR, "").strip(os.sep).split(os.sep)
        safe = parts[0]  # x.x.x.x_8088 或 x_x_x_x_8088
        api_lines = []
        noise = ['js/', 'css/', 'fonts/', 'img/', 'assets/', '.js', '.css',
                 'href', 'http-request', 'NO_BASE_URL', 'lineStyle', 'itemStyle',
                 'g,s=', '/action', '/all', 'script', 'dist/']
        with open(fpath, 'r', encoding='utf-8', errors='ignore') as f:
            for line in f:
                line = line.strip()
                if line.startswith('[PATH]'):
                    p = line.replace('[PATH] ', '')
                    if any(n in p for n in noise):
                        continue
                    if p.startswith('/') and '/' in p[1:]:
                        api_lines.append(p)
        if api_lines and safe:
            if safe not in results:
                results[safe] = {}
            results[safe]["apis"] = api_lines[:15]

    # 3. 更新已处理记录
    new_seen = seen.copy()
    for fpath in glob.glob(os.path.join(RESULTS_DIR, "*_route.txt")):
        new_seen.setdefault("routes", []).append(os.path.basename(fpath))
    for fpath in glob.glob(os.path.join(RESULTS_DIR, "*", "_jjjjjs_apis.txt")):
        new_seen.setdefault("apis", []).append(fpath)
    with open(SEEN_FILE, 'w') as f:
        json.dump(new_seen, f, indent=2)

    return results


def format_prompt(target_url, feeds):
    """为某个目标生成包含 B线发现的 prompt 片段"""
    u = urlparse(target_url)
    port = u.port or 80
    # 匹配 safe name（可能有下划线或点两种格式）
    safe_under = f"{u.hostname}_{port}".replace('.', '_')
    safe_dot = f"{u.hostname}_{port}"

    data = feeds.get(safe_under, {}) or feeds.get(safe_dot, {})
    if not data:
        return ""

    parts = []
    routes = data.get("routes", [])
    apis = data.get("apis", [])
    if routes:
        parts.append("B线 route-scan 发现以下敏感路径（可优先验证）：")
        for r in routes[:6]:
            parts.append(f"  · {r}")
    if apis:
        parts.append("B线 jjjjjjs 提取到 API 端点（参考方向）：")
        for a in apis[:8]:
            parts.append(f"  · {a}")
    return "\n".join(parts)


def safe_to_url(safe: str) -> str:
    """把 safe name 解析回 URL。

    支持两种 safe 格式：
      - 192_168_1_5_8080（IP用下划线分隔，末段为端口）
      - 192.168.1.5_8080（IP用点分，端口用下划线）
      - 192_168_1_5 / 192.168.1.5（纯IP，默认80）
    """
    parts = safe.split('_')
    # 格式1: x.x.x.x_port（点分IP + 下划线端口）
    if len(parts) == 2 and parts[0].count('.') == 3 and parts[1].isdigit():
        return f"http://{parts[0]}:{parts[1]}"
    # 格式2: x_x_x_x_port（全下划线，末段为端口；纯4段=无端口）
    if len(parts) >= 4 and all(p.isdigit() for p in parts):
        if len(parts) >= 5:
            return f"http://{'.'.join(parts[:-1])}:{parts[-1]}"
        return f"http://{'.'.join(parts)}:80"
    # 格式3: 纯点分IP
    if parts[0].count('.') == 3:
        return f"http://{parts[0]}:80"
    # 兜底
    return f"http://{safe.replace('_', '.')}"


def main():
    mode_all = "--all" in sys.argv

    feeds = get_safe_names()
    if not feeds:
        print("[feeder] 暂无新 B线产出")
        with open(FEED_FILE, 'w') as f:
            json.dump({}, f)
        return

    # 写出全量 feed
    output = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "targets": {}
    }
    for safe, data in feeds.items():
        output["targets"][safe_to_url(safe)] = data

    with open(FEED_FILE, 'w') as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    # 打印摘要
    print(f"[feeder] {len(feeds)} 个目标有新产出:")
    for safe, data in feeds.items():
        routes = len(data.get("routes", []))
        apis = len(data.get("apis", []))
        print(f"  {safe}: {routes}条路径 + {apis}个API")
    print(f"[feeder] 详情: _bline_feeds.json")


if __name__ == '__main__':
    main()
