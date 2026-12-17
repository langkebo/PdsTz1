"""
MCP Workflow Server — pdstz workflow-pipeline（A线 + B线 + 打击流水线）

由 DSH `mcp-workflow`（@deepseek-ai/dsh-mcp-client, stdio）拉起：
  command = DSH_PYTHON
  args    = [<资源目录>/workflow/A线-workflow-pipeline/mcp_server.py]

注册 25 个 workflow_* 工具（A线8 + B线14 + 安装/接入/测试/落库）。
长任务后台异步（Windows 新控制台 / POSIX 独立会话），不阻塞 MCP 主线程。
所有输出兼容 JSON 解析。

pdstz 适配：无硬编码盘符；`python` 命令自动归一为当前解释器；进程探测按平台分派；
DESJS_DIR 支持环境变量覆盖，默认 ~/Downloads/desjs_auto。
"""

import json
import os
import re
import shlex
import subprocess
import sys
import time
import glob
import base64
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

# ── 自动安装 mcp 库 ──
try:
    from mcp.server.fastmcp import FastMCP
except ImportError:
    subprocess.run([sys.executable, "-m", "pip", "install", "mcp"], check=True)
    from mcp.server.fastmcp import FastMCP

# ── 路径与解释器 ──
IS_WIN = os.name == "nt"
_PYTHON = sys.executable
_PYQ = subprocess.list2cmdline([_PYTHON]) if IS_WIN else shlex.quote(_PYTHON)
WORK_DIR = Path(__file__).resolve().parent
BASE = str(WORK_DIR)
RESULTS_DIR = os.path.join(BASE, "results")
DESJS_DIR = os.environ.get("DESJS_DIR") or os.path.join(
    os.path.expanduser("~"), "Downloads", "desjs_auto")

mcp = FastMCP("workflow-pipeline", log_level="WARNING")


# ══════════════════════════════════════════════════════════════
#  公共工具函数
# ══════════════════════════════════════════════════════════════

def _norm_cmd(cmd):
    """把内部命令里的裸 `python` / `pip` 归一为当前解释器（跨平台、路径含空格也安全）"""
    cmd = re.sub(r'(?<![\w.\-/])python(?![\w.-])', lambda _m: _PYQ, cmd)
    cmd = re.sub(r'(^|[;&|]\s*)pip(?=\s)', lambda m: m.group(1) + _PYQ + " -m pip", cmd)
    return cmd


def _bg(title, cmd):
    """后台异步执行，不阻塞 MCP 主线程（Windows 新控制台窗口 / POSIX 独立会话）"""
    cmd = _norm_cmd(cmd)
    try:
        if IS_WIN:
            return subprocess.Popen(
                cmd, shell=True, cwd=BASE,
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return subprocess.Popen(
            cmd, shell=True, cwd=BASE, start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        return None


def _run(cmd, timeout=10):
    """同步执行命令，返回 (returncode, stdout, stderr)

    10 秒超时 — 超时立刻杀进程，不挂。
    """
    cmd = _norm_cmd(cmd)
    try:
        proc = subprocess.Popen(
            cmd, shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=BASE, encoding="utf-8", errors="replace",
        )
        out, err = proc.communicate(timeout=timeout)
        return proc.returncode, out or "", err or ""
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=3)
        return -1, "", "TIMEOUT_KILLED"
    except Exception as e:
        return -1, "", str(e)


def _is_running(name):
    """检查进程是否在运行（按命令行匹配，排除当前 mcp_server 自身进程）

    Windows: PowerShell CIM 查 python.exe 命令行（-EncodedCommand 避开引号转义问题）
    POSIX  : ps -eo args= 过滤脚本名
    """
    if not IS_WIN:
        try:
            out = subprocess.run(
                ["ps", "-eo", "args="], capture_output=True, text=True,
                timeout=8, encoding="utf-8", errors="replace").stdout or ""
            for line in out.splitlines():
                if name in line and "mcp_server.py" not in line:
                    return True
            return False
        except Exception:
            return False
    try:
        ps = (
            "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
            f"Where-Object {{ $_.CommandLine -like '*{name}*' -and "
            "$_.CommandLine -notlike '*mcp_server.py*' } | "
            "Select-Object -First 1"
        )
        enc = base64.b64encode(ps.encode("utf-16-le")).decode()
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", enc],
            capture_output=True, text=True, timeout=8,
            encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return bool(out.stdout.strip())
    except Exception:
        return False


def _read(path):
    """安全读文件"""
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _json(data):
    """返回 JSON 字符串（自动 ensure_ascii=False）"""
    return json.dumps(data, ensure_ascii=False, indent=2)


def _save_target(target):
    """记住最近一次目标"""
    tf = os.path.join(BASE, "_des_target.txt")
    with open(tf, "w") as f:
        f.write(target.strip())


def _load_target():
    """读最近一次目标"""
    tf = os.path.join(BASE, "_des_target.txt")
    if os.path.exists(tf):
        return open(tf).read().strip()
    return None


def _sanitize(url):
    """URL → 安全的文件名片段（无 scheme 的裸 IP/域名也兼容）"""
    u = urlparse(url)
    raw = f"{u.hostname}_{u.port}" if u.port else u.hostname
    if not raw:  # 裸 IP/域名（无 scheme）时 urlparse 拿不到 hostname
        raw = (url or "").split("/")[0].split(":")[0] or "unknown"
    return raw.replace(".", "_")


# ══════════════════════════════════════════════════════════════
#  B线产出验证引擎 — check时调用（v2 匹配真实产出结构）
# ══════════════════════════════════════════════════════════════

# 敏感关键词 — 命中即🔥
SENSITIVE_KEYWORDS = [
    "apiKey", "api_key", "apikey", "API_KEY",
    "token", "access_token", "refresh_token", "jwt", "JWT",
    "password", "passwd", "secret", "corpsecret",
    "sk-", "ark-", "ak-", "AKID", "secretId", "secretKey",
    "private_key", "ssh-rsa", "ssh-ed25519",
    "Authorization", "Bearer",
]

# 高危文件路径 — route-scan 命中即🔥
HIGH_RISK_PATHS = [
    ".env", ".git/config", ".git/HEAD", "backup.sql", "backup.zip", "backup.tar",
    "config.php", "config.json", "config.yaml", "config.yml",
    "wp-config.php", "database.yml", ".aws/credentials",
    "web.config", "appsettings.json",
    "phpinfo.php", "info.php", "server-status",
    "swagger.json", "swagger.yaml", "openapi.json",
    "/actuator/", "/actuator/env", "/actuator/heapdump",
]


def _curl_verify(url, timeout=4):
    """curl验证路径是否可达，返回 (status, body_snippet, body_len)"""
    try:
        proc = subprocess.Popen(
            f'curl -sk --max-time {timeout} "{url}" 2>&1',
            shell=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            encoding="utf-8", errors="replace",
        )
        out, _ = proc.communicate(timeout=timeout + 2)
        if proc.returncode == 0 and out:
            body = out[:500]
            return (200, body.strip()[:200], len(out))
        return (0, "", 0)
    except:
        return (-1, "", 0)


def _parse_route_file(route_path):
    """解析 route.txt，返回 [(path, base_url), ...]"""
    findings = []
    content = _read(route_path)
    if not content:
        return findings, None

    lines = content.split("\n")
    base_url = None

    # 第1行: Route Scan Results: http://target:port
    if lines and lines[0].startswith("Route Scan Results:"):
        url_part = lines[0].split(":", 1)[-1].strip()
        if url_part:
            base_url = url_part.rstrip("/")

    # 提取框架
    framework = "unknown"
    for line in lines:
        if line.startswith("Framework:"):
            framework = line.split(":", 1)[-1].strip()
            break

    # 找到 Found: N routes 后的路径行
    in_routes = False
    paths = []
    for line in lines:
        ls = line.strip()
        if ls.startswith("Found:"):
            in_routes = True
            continue
        if in_routes and ls and not ls.startswith(("Route", "Framework", "Found")):
            # 归一化路径：确保以 / 开头
            path = ls if ls.startswith("/") else "/" + ls
            paths.append(path)

    return paths, base_url, framework


def _find_route_file_for_target(target_name):
    """根据目标名找到对应的route.txt"""
    # target_name可能是 ip_port 或 domain
    safe = target_name.replace(".", "_").replace(":", "_")
    candidates = [
        os.path.join(RESULTS_DIR, f"{safe}_route.txt"),
        os.path.join(RESULTS_DIR, f"{safe.replace('_','')}_route.txt"),
    ]
    # 也尝试部分匹配
    for f in glob.glob(os.path.join(RESULTS_DIR, "*_route.txt")):
        base = os.path.basename(f)
        if safe in base:
            return f
    # 精确路径
    for c in candidates:
        if os.path.exists(c):
            return c
    return None


def _check_jjjjjjs_verify():
    """验证j jjjjjs产出的有效API路径（从根目录文件读）"""
    findings = []

    # jjjjjjs 产出可能在两个位置
    jjs_candidates = [
        os.path.join(BASE, "_jjjjjs_valid_apis.txt"),           # 根目录
        os.path.join(RESULTS_DIR, "_jjjjjs_valid_apis.txt"),    # results下
    ]
    for jjs_file in jjs_candidates:
        if os.path.exists(jjs_file) and os.path.getsize(jjs_file) > 10:
            content = _read(jjs_file)
            for line in content.split("\n"):
                ls = line.strip()
                if ls and not ls.startswith("#"):
                    # 格式可能是 "URL 路径" 或 "路径"
                    parts = ls.split()
                    path = parts[-1]
                    if not path.startswith("/"):
                        path = "/" + path
                    findings.append({
                        "rank": "⚠️",
                        "type": "jjjjjjs_found",
                        "path": path,
                        "source": jjs_file,
                        "action": "jjjjjjs有效路径，curl验证可达性"
                    })

    if not findings:
        findings.append({
            "rank": "ℹ️",
            "type": "jjjjjjs_none",
            "path": "",
            "action": "jjjjjjs无产出（可能目标无前端JS或无API调用）"
        })

    return findings


def _check_routescan_routes():
    """检查所有 route.txt 中的路由，标记高危路径，curl验证可达性"""
    results = {"low_hanging": [], "high_risk": [], "curl_verified": []}

    for route_file in glob.glob(os.path.join(RESULTS_DIR, "*_route.txt")):
        paths, base_url, framework = _parse_route_file(route_file)
        if not paths:
            continue

        # 解析目标名称（优先用route.txt头部的完整URL）
        target_name = base_url if base_url else os.path.basename(route_file).replace("_route.txt", "")

        for path in paths:
            path_lower = path.lower()

            # ① 高危文件匹配
            is_highrisk = any(hrp.lower() in path_lower for hrp in HIGH_RISK_PATHS)
            if is_highrisk:
                results["high_risk"].append({
                    "rank": "🔥",
                    "type": "route_highrisk",
                    "target": target_name,
                    "path": path,
                    "base_url": base_url,
                    "action": "高危敏感路径，立即curl验证"
                })
                continue

            # ② 低垂果实（无认证API/管理路径）
            is_low_hanging = any(kw in path_lower for kw in [
                "/api/", "/admin", "/login", "/register",
                "/swagger", "/docs", "/graphql",
                "/manage", "/console", "/dashboard",
                "/config", "/settings", "/upload",
            ])
            if is_low_hanging:
                results["low_hanging"].append({
                    "rank": "⚠️",
                    "type": "route_potential",
                    "target": target_name,
                    "path": path,
                    "base_url": base_url,
                    "action": "可能是管理路径或API端点，curl验证"
                })

    # ③ 对{🔥}高危路径 + ⚠️低垂路径做curl验证（5并发，泛解析检测覆盖全部）
    to_verify = []

    # 按base_url分组的低垂路径，每个目标最多采样3条进验证（用于泛解析判定）
    low_by_base = defaultdict(list)
    for lh in results["low_hanging"]:
        base = (lh.get("base_url") or "").rstrip("/")
        low_by_base[base].append(lh)
    for base, lh_list in low_by_base.items():
        for lh in lh_list[:3]:
            path = lh["path"] if lh["path"].startswith("/") else "/" + lh["path"]
            if base:
                to_verify.append((base + path, lh))

    for hr in results["high_risk"][:30]:
        base = hr.get("base_url", "").rstrip("/")
        path = hr["path"] if hr["path"].startswith("/") else "/" + hr["path"]
        if base:
            to_verify.append((base + path, hr))
        else:
            # 没base_url就标记为理论发现
            results["curl_verified"].append({**hr, "verified": "unknown", "reason": "无Base URL，手动确认"})

    if to_verify:
        # 泛解析指纹: {base_url: {fingerprint: [hr,...]}}
        # fingerprint = (body_len, body前80字符hash)。SPA fallback会让不同路径返回同指纹
        wildcard_groups = defaultdict(list)

        with ThreadPoolExecutor(max_workers=5) as executor:
            future_map = {}
            for url, hr in to_verify:
                future_map[executor.submit(_curl_verify, url)] = (url, hr)

            for future in as_completed(future_map):
                url, hr = future_map[future]
                try:
                    status, snippet, body_len = future.result()
                    if status == 200:
                        # 扫敏感词
                        matched = [kw for kw in SENSITIVE_KEYWORDS if kw.lower() in snippet.lower()]
                        hr["verified"] = "reachable"
                        hr["status"] = status
                        hr["body_len"] = body_len
                        hr["snippet"] = snippet[:150]
                        if matched:
                            hr["rank"] = "🔥"
                            hr["matched"] = matched[:3]
                        results["curl_verified"].append(hr)

                        # 记录指纹用于泛解析判定
                        base = hr.get("base_url", "").rstrip("/") or url
                        fingerprint = (body_len, hash(snippet[:80]))
                        wildcard_groups.setdefault(base, {}).setdefault(fingerprint, []).append(hr)
                    elif status == 0:
                        hr["verified"] = "empty_response"
                        results["curl_verified"].append(hr)
                except:
                    hr["verified"] = "error"
                    results["curl_verified"].append(hr)

        # 泛解析剔除：同base_url下 ≥3条不同路径指纹相同 → SPA fallback假阳性
        if wildcard_groups:
            for base, fp_groups in wildcard_groups.items():
                for fingerprint, hrs in fp_groups.items():
                    if len(hrs) >= 3:
                        # 确认这组确实是不同路径（排除重复路径）
                        paths = {h.get("path", "") for h in hrs}
                        if len(paths) >= 3:
                            print(f"  [WILDCARD] {base}: {len(hrs)}条路径同指纹 → SPA泛解析剔除")
                            for h in hrs:
                                h["verified"] = "wildcard"
                                h["rank"] = "ℹ️"
                                h["wildcard"] = True
                                h["snippet"] = (h.get("snippet", "")[:40])
                                h["reason"] = "SPA泛解析（多路径返回相同页面），非真实路径"

    return results


def _check_merged_and_roots():
    """检查 _merged_apis.txt 和 _api_roots.txt 中的有效路径"""
    findings = []
    total_merged = 0
    total_roots = 0

    for target_dir in glob.glob(os.path.join(RESULTS_DIR, "*")):
        if not os.path.isdir(target_dir) or os.path.basename(target_dir) in ("logs", "reports"):
            continue

        # _merged_apis.txt
        merged_file = os.path.join(target_dir, "_merged_apis.txt")
        if os.path.exists(merged_file) and os.path.getsize(merged_file) > 50:
            content = _read(merged_file)
            lines = [l.strip() for l in content.split("\n") if l.strip() and not l.startswith("#")]
            api_paths = [l for l in lines if l.startswith("/") or "://" in l]
            if api_paths:
                total_merged += len(api_paths)

        # _api_roots.txt
        roots_file = os.path.join(target_dir, "_api_roots.txt")
        if os.path.exists(roots_file) and os.path.getsize(roots_file) > 10:
            content = _read(roots_file)
            roots = [l.strip() for l in content.split("\n") if l.strip() and not l.startswith("#")]
            total_roots += len(roots)

    if total_merged > 0:
        findings.append({
            "rank": "⚠️",
            "type": "merged_apis",
            "count": total_merged,
            "action": f"_merged_apis.txt 中 {total_merged} 条路由，curl验证"
        })
    if total_roots > 0:
        findings.append({
            "rank": "⚠️",
            "type": "api_roots",
            "count": total_roots,
            "action": f"_api_roots.txt 中 {total_roots} 个API根，进一步探测"
        })
    if not findings:
        findings.append({
            "rank": "ℹ️",
            "type": "merged_empty",
            "action": "三路融合无产出（route-scan/jjjjjjs/mcp_collector 均0结果）"
        })

    return findings


def _check_desjs():
    """尝试读 DesJsFinder 产出（目录可能不存在）"""
    findings = []
    desjs_dirs = [
        DESJS_DIR,
        os.path.expanduser("~/Downloads/desjs_auto"),
        os.path.join(BASE, "DesJsFinder-main"),
    ]
    desjs_dir = None
    for d in desjs_dirs:
        if os.path.exists(d):
            desjs_dir = d
            break

    if not desjs_dir:
        # 搜全局
        for p in glob.glob(os.path.join(BASE, "*DesJsFinder*")):
            if os.path.isdir(p):
                desjs_dir = p
                break

    if not desjs_dir:
        findings.append({
            "rank": "ℹ️",
            "type": "desjs_not_found",
            "action": "DesJsFinder未运行，安装后自动分析JS响应体"
        })
        return findings

    # 找报告文件
    reports = sorted(glob.glob(os.path.join(desjs_dir, "*_hits.txt")), reverse=True)
    reports += sorted(glob.glob(os.path.join(desjs_dir, "*hits*")), reverse=True)

    if not reports:
        findings.append({
            "rank": "ℹ️",
            "type": "desjs_no_report",
            "action": f"DesJsFinder目录存在({desjs_dir})但无_ hits.txt报告"
        })
        return findings

    for report_path in reports[:3]:
        name = os.path.basename(report_path)
        content = _read(report_path)
        lines = [l.strip() for l in content.split("\n") if l.strip()][:50]

        sensitive_hits = []
        for line in lines:
            matched = [kw for kw in SENSITIVE_KEYWORDS if kw.lower() in line.lower()]
            if matched:
                sensitive_hits.append({"line": line[:200], "matched": matched[:3]})

        if sensitive_hits:
            findings.append({
                "rank": "🔥",
                "type": "desjs_sensitive",
                "report": name,
                "hits": sensitive_hits[:10],
                "total_hits": len(sensitive_hits),
                "action": "DesJsFinder发现敏感字段，手动确认Key有效性"
            })
        else:
            findings.append({
                "rank": "ℹ️",
                "type": "desjs_no_sensitive",
                "report": name,
                "total_lines": len(lines),
                "action": "DesJsFinder有产出但无敏感关键词"
            })

    return findings


def _check_bline_outputs():
    """全量检查B线产出：route高危 + jjjjjjs路径 + merged接口 + desjs敏感词"""
    result = {"findings": [], "summary": {"🔥": 0, "⚠️": 0, "ℹ️": 0}}

    # 1. route-scan 路由验证（主要产出）
    route_results = _check_routescan_routes()
    for item in route_results.get("high_risk", []):
        result["findings"].append(item)
        result["summary"][item["rank"]] = result["summary"].get(item["rank"], 0) + 1
    for item in route_results.get("curl_verified", []):
        if item not in result["findings"]:
            result["findings"].append(item)
            result["summary"][item["rank"]] = result["summary"].get(item["rank"], 0) + 1
    for item in route_results.get("low_hanging", []):
        result["findings"].append(item)
        result["summary"][item["rank"]] = result["summary"].get(item["rank"], 0) + 1

    # 2. jjjjjjs 验证
    jjs_findings = _check_jjjjjjs_verify()
    result["findings"].extend(jjs_findings)
    for f in jjs_findings:
        result["summary"][f["rank"]] = result["summary"].get(f["rank"], 0) + 1

    # 3. 三路融合检查
    merged = _check_merged_and_roots()
    result["findings"].extend(merged)
    for f in merged:
        result["summary"][f["rank"]] = result["summary"].get(f["rank"], 0) + 1

    # 4. desjs 检查
    desjs = _check_desjs()
    result["findings"].extend(desjs)
    for f in desjs:
        result["summary"][f["rank"]] = result["summary"].get(f["rank"], 0) + 1

    return result


def _bline_schedule_hint(urls):
    """返回 ScheduleWakeup 提示文本，AI直接复制用"""
    url_count = len(urls)
    return {
        "schedule_required": True,
        "reason": f"B线已启动（{url_count}个目标），需自动轮询查增量",
        "recommended": {
            "type": "ScheduleWakeup",
            "delaySeconds": 120,
            "reason": f"B线首轮收割 {url_count}个目标",
            "prompt": f"cd {BASE} && {_PYQ} _bline_feeder.py --all && echo '读 _bline_feeds.json 分配Agent验证'",
        },
        "fallback": {
            "type": "ScheduleWakeup",
            "delaySeconds": 270,
            "reason": "B线次轮收割",
            "prompt": f"cd {BASE} && {_PYQ} _bline_feeder.py --all && {_PYQ} _bline_poll.py",
        },
        "rules": [
            "B线启动后3秒内必须设置ScheduleWakeup，否则视为违规",
            "收到HAS_NEW后立即处理增量，处理完重新ScheduleWakeup",
            "每3个浏览器操作后调用一次 workflow_check(mode=verify)",
            "all_done=true时停止轮询，做一次最终verify",
        ],
    }


# ══════════════════════════════════════════════════════════════
#  MCP 工具 — 管线类
# ══════════════════════════════════════════════════════════════

def _parse_filtered_targets(path):
    """解析 filtered_targets.txt，按分级返回 URL 列表"""
    levels = {"CRITICAL": [], "HIGH": [], "MEDIUM": [], "LOW": [], "INFO": []}
    current_level = None
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            ls = line.strip()
            if not ls or ls.startswith(("---", "===", "SPRAY")):
                continue
            for lk in levels:
                if ls.startswith(f"[{lk}]"):
                    current_level = lk
                    break
            if current_level is None:
                continue
            if ls.startswith(tuple(f"[{k}]" for k in levels)):
                continue
            for part in ls.split():
                if part.startswith("http"):
                    levels[current_level].append(part)
                    break
    return levels


@mcp.tool()
def workflow_bline_entry() -> str:
    """生成B线入口：spray code200(已过滤泛解析) ∪ fs url.txt 去重

    返回: 去重后的 URL 列表，并写入 bline_targets.txt 供 B线启动
    """
    from urllib.parse import urlparse

    ft = os.path.join(BASE, "filtered_targets.txt")
    urls_txt = os.path.join(BASE, "url.txt")

    # 1. spray code200（filtered_targets.txt 已含泛解析过滤）
    spray_urls = []
    if os.path.exists(ft) and os.path.getsize(ft) > 10:
        levels = _parse_filtered_targets(ft)
        for lk in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
            spray_urls.extend(levels.get(lk, []))
    print(f"[bline_entry] spray code200: {len(spray_urls)}")

    # 2. fs url.txt（补充 spray 未覆盖的端口）
    # 已知非HTTP端口：SSH/FTP/RPC/Redis/Docker/MySQL/Postgres等，B线跑它们无意义
    NON_HTTP_PORTS = {21, 22, 23, 25, 53, 110, 111, 135, 139, 143, 389, 445, 465,
                      514, 513, 543, 544, 554, 873, 1080, 1099, 1433, 1521, 1723,
                      2049, 2121, 3306, 3389, 5432, 5900, 6379, 2375}

    def _is_http_port(u):
        p = urlparse(u)
        port = p.port or 80
        # 有路径的（如 /login）一定是HTTP探测结果，保留
        if p.path and p.path != "/":
            return True
        return port not in NON_HTTP_PORTS

    fs_urls = []
    if os.path.exists(urls_txt):
        with open(urls_txt, "r", encoding="utf-8", errors="ignore") as f:
            fs_urls = [l.strip() for l in f if l.strip()]
    # fs url 也过滤非HTTP端口
    fs_urls = [u for u in fs_urls if _is_http_port(u)]
    print(f"[bline_entry] fs url: {len(fs_urls)} (非HTTP端口已滤)")

    # 3. 合并去重：按 (host, port, path) 归一化
    seen = set()
    merged = []
    for u in spray_urls + fs_urls:
        p = urlparse(u)
        host_port = f"{p.hostname}:{p.port or 80}"
        path = p.path or "/"
        key = f"{host_port}{path}"
        if key in seen:
            continue
        seen.add(key)
        merged.append(u)

    # 4. 写入 bline_targets.txt
    bt = os.path.join(BASE, "bline_targets.txt")
    with open(bt, "w", encoding="utf-8") as f:
        for u in merged:
            f.write(u + "\n")

    # 5. 端口汇总
    from collections import defaultdict
    by_port = defaultdict(list)
    for u in merged:
        p = urlparse(u)
        by_port[f"{p.hostname}:{p.port or 80}"].append(p.path or "/")

    return _json({
        "section": "bline_entry",
        "spray_code200": len(spray_urls),
        "fs_urls": len(fs_urls),
        "merged_total": len(merged),
        "targets": merged,
        "by_port": {k: len(v) for k, v in by_port.items()},
        "next": "调 workflow_launch_b(urls) 或 workflow_attack(urls) 启动B线",
    })


@mcp.tool()
def workflow_scan_a(targets: list) -> str:
    """A线扫描：fscan → url提取 → spray目录爆破 → ehole指纹（异步弹窗）

    Args:
        targets: 目标IP列表，如 ["192.168.80.133", "192.168.80.134"]
    """
    if not targets:
        return _json({"error": "请至少提供一个目标IP"})

    _save_target(targets[0])
    _bg("A线扫描", f'python _launcher.py {" ".join(targets)}')

    # 2026-08-07: 记录本次 A 线启动时刻, 供 workflow_check 区分历史/当前 B 线批次
    try:
        with open(os.path.join(BASE, "_bline_epoch.json"), "w", encoding="utf-8") as _f:
            json.dump({
                "ts": time.time(),
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "targets": targets,
                "from": "workflow_scan_a",
            }, _f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    return _json({
        "status": "launched",
        "targets": targets,
        "check": "调用 workflow_status 查看进度",
        "next": "A线出结果后 → workflow_candidates 分组"
    })


@mcp.tool()
def workflow_launch_b(urls: list) -> str:
    """B线启动：fetch-js + route-scan + api-docs + login-surface（异步弹窗，0阻塞；jjjjjjs已退役，CDP提取替代）

    Args:
        urls: 目标URL列表，如 ["http://192.168.80.133:8001", "http://192.168.80.133:8003"]
    """
    if not urls:
        return _json({"error": "请提供URL列表"})

    _save_target(urls[0])

    # 写目标文件
    bline_txt = os.path.join(BASE, "bline_targets.txt")
    with open(bline_txt, "w") as f:
        for u in urls:
            f.write(u + "\n")

    # 写轮询标记
    poll_file = os.path.join(BASE, "_bline_polling.txt")
    with open(poll_file, "w") as f:
        json.dump({
            "ts": time.time(),
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "targets": urls,
            "mode": "bline",
            "need_continue": True,
            "has_new_findings": False,
            "all_done": False,
        }, f, ensure_ascii=False, indent=2)

    _bg("B线启动", f'python _launch_b.py {" ".join(urls)}')

    schedule = _bline_schedule_hint(urls)

    return _json({
        "status": "launched",
        "count": len(urls),
        "urls": urls,
        "check": "workflow_check 查增量 | workflow_poll 轮询",
        "verify": "B线产出跑完后调 workflow_check(mode=verify) 验证路径",
        "schedule": schedule,
        "message": "B线已异步启动，3秒内设 ScheduleWakeup 自动轮询"
    })


@mcp.tool()
def workflow_attack(targets: list) -> str:
    """完整攻击管线：A线扫描 → B线启动 → 轮询标记（一键全管线）

    Args:
        targets: 目标，支持IP和URL混合，如 ["192.168.80.133"]
                 或 ["http://192.168.80.133:8001", "192.168.80.133:8003"]
    """
    if not targets:
        return _json({"error": "请至少提供一个目标"})

    _save_target(targets[0])

    # 分离裸IP和带端口URL
    bare_ips = [t for t in targets if ":" not in t and not t.startswith(("http://", "https://"))]
    bline_urls = [t for t in targets if t.startswith(("http://", "https://"))]
    bline_urls += [f"http://{t}" for t in targets if ":" in t and not t.startswith(("http://", "https://"))]

    result = {"status": "launched", "targets": targets, "phases": []}

    if bare_ips:
        _bg("A线扫描", f'python _launcher.py {" ".join(bare_ips)}')
        result["phases"].append({
            "phase": "A线",
            "targets": bare_ips,
            "next": "workflow_status 看进度 → workflow_candidates 分组"
        })

    if bline_urls:
        # 写B线目标
        with open(os.path.join(BASE, "bline_targets.txt"), "w") as f:
            for u in bline_urls:
                f.write(u + "\n")
        _bg("B线启动", f'python _launch_b.py {" ".join(bline_urls)}')
        result["phases"].append({
            "phase": "B线",
            "targets": bline_urls,
            "next": "workflow_poll 轮询 | workflow_check 查增量"
        })

    # 写轮询标记
    poll_file = os.path.join(BASE, "_bline_polling.txt")
    with open(poll_file, "w") as f:
        json.dump({
            "ts": time.time(),
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "targets": targets,
            "bline_launched": bool(bline_urls),
            "mode": "attack",
            "need_continue": True,
            "has_new_findings": False,
            "all_done": False,
        }, f, ensure_ascii=False, indent=2)

    result["message"] = "全管线已异步启动"
    result["schedule"] = _bline_schedule_hint(bline_urls) if bline_urls else {
        "schedule_required": False,
        "message": "仅有A线，无B线无需轮询",
    }

    return _json(result)


# ══════════════════════════════════════════════════════════════
#  MCP 工具 — 状态/检查类
# ══════════════════════════════════════════════════════════════

@mcp.tool()
def workflow_status() -> str:
    """查看A线+B线整体状态（产出文件 + 进程检测）"""
    result = {
        "section": "pipeline_status",
        "timestamp": datetime.now().isoformat(),
        "aline": {},
        "bline": {},
    }

    # A线产出文件
    for label, f in [
        ("fscan_result", "result.txt"),
        ("urls", "url.txt"),
        ("http_urls", "_http_urls.txt"),
        ("spray_result", "res.json"),
        ("filtered_targets", "filtered_targets.txt"),
        ("ehole_result", "ehole_result.json"),
    ]:
        fp = os.path.join(BASE, f)
        exists = os.path.exists(fp)
        size = os.path.getsize(fp) if exists else 0
        result["aline"][label] = {"exists": exists, "size": size}

    # B线状态文件
    status_file = os.path.join(BASE, "_bline_status.json")
    if os.path.exists(status_file):
        try:
            with open(status_file, "r", encoding="utf-8", errors="replace") as f:
                st = json.load(f)
            result["bline"]["status_file"] = st
            tools = st.get("tools", {})
            total_tasks = sum(len(v) for v in tools.values())
            done_tasks = sum(1 for vv in tools.values() for v in vv.values() if v in ("DONE", "DONE-NOOP"))
            result["bline"]["progress"] = f"{done_tasks}/{total_tasks}"
        except Exception as e:
            result["bline"]["error"] = str(e)

    # B线进程
    running = any(_is_running(p) for p in ["fetch-js", "route-scan"])
    result["bline"]["running"] = running

    # Polling 标记
    poll_file = os.path.join(BASE, "_bline_polling.txt")
    if os.path.exists(poll_file):
        try:
            result["bline"]["polling"] = json.loads(_read(poll_file))
        except:
            pass

    # 存档
    archives = sorted(glob.glob(os.path.join(RESULTS_DIR, "2*")), reverse=True)
    result["latest_archive"] = os.path.basename(archives[0]) if archives else None

    # 总摘要
    has_aline = any(v.get("exists") for v in result["aline"].values())
    result["summary"] = "A线有产出" if has_aline else "A线无产出"
    if result["bline"].get("running"):
        result["summary"] += " | B线运行中"
    elif result["bline"].get("status_file"):
        result["summary"] += " | B线已完成"
    else:
        result["summary"] += " | B线未启动"

    return _json(result)


def _mark_bline_freshness(result, status_data):
    """2026-08-07: 判断 B 线状态是否为历史批次(非本次 A 线触发), 防止 AI 误用旧结果"""
    try:
        epoch_file = os.path.join(BASE, "_bline_epoch.json")
        epoch = None
        if os.path.exists(epoch_file):
            try:
                epoch = json.loads(_read(epoch_file))
            except Exception:
                pass
        batch_start = status_data.get("started_at") or ""
        result["bline_batch"] = batch_start
        if epoch:
            result["aline_started_at"] = epoch.get("time", "")
            # 批次时间早于 A 线启动 → 历史批次
            try:
                import re as _re
                def _to_ts(s):
                    if not s:
                        return None
                    s = str(s).replace("年", "-").replace("月", "-").replace("日", " ").strip()
                    m = _re.match(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})", s)
                    if m:
                        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)),
                                        int(m.group(4)), int(m.group(5)), int(m.group(6))).timestamp()
                    # 无年份格式: MM-DD HH:MM:SS → 默认当年
                    m2 = _re.match(r"(\d{2})-(\d{2})[ T](\d{2}):(\d{2}):(\d{2})", s)
                    if m2:
                        now = datetime.now()
                        return datetime(now.year, int(m2.group(1)), int(m2.group(2)),
                                        int(m2.group(3)), int(m2.group(4)), int(m2.group(5))).timestamp()
                    return None
                bt = _to_ts(batch_start)
                at = _to_ts(epoch.get("time", ""))
                if bt is not None and at is not None and bt < at:
                    result["stale"] = True
                    result["stale_reason"] = (
                        f"B线状态为历史批次({batch_start}), 早于本次A线启动({epoch.get('time','')}), "
                        "非本次触发的结果。若需本次B线产出, 请先 workflow_launch_b 重新启动B线。"
                    )
                else:
                    result["stale"] = False
            except Exception:
                pass
    except Exception:
        pass


@mcp.tool()
def workflow_check(mode: str = "new") -> str:
    """查B线增量产出或状态，或验证B线产出价值

    Args:
        mode: new=查增量（自动消费删除）
              status=看各目标进度
              all=看整体状态
              verify=验证B线产出价值（curl有效路径+desjs扫Key+route高危）
    """
    result = {
        "section": "bline_check",
        "timestamp": datetime.now().isoformat(),
        "mode": mode,
    }

    # 🔴 优先读文件，不调脚本（防卡死）
    finding_file = os.path.join(BASE, "_new_finding.json")
    if os.path.exists(finding_file):
        try:
            result["new_finding"] = json.loads(_read(finding_file))
            # 消费删除
            os.remove(finding_file)
        except:
            pass

    if mode == "verify":
        # 🔥 核心：验证B线产出价值
        _sf = os.path.join(BASE, "_bline_status.json")
        if os.path.exists(_sf):
            try:
                _mark_bline_freshness(result, json.loads(_read(_sf)))
            except Exception:
                pass
        verified = _check_bline_outputs()
        result["verified_findings"] = verified["findings"]
        result["summary"] = verified["summary"]

        # 按等级聚合
        hot = [f for f in verified["findings"] if f.get("rank") == "🔥"]
        warn = [f for f in verified["findings"] if f.get("rank") == "⚠️"]
        info = [f for f in verified["findings"] if f.get("rank") == "ℹ️"]

        result["ranked"] = {
            "fire_count": len(hot),
            "warn_count": len(warn),
            "info_count": len(info),
        }

        if hot:
            result["action_required"] = "🔥 发现高危敏感信息，立即处理"
        elif warn:
            result["action_required"] = "⚠️ 发现可疑路径，进一步测试"
        else:
            result["action_required"] = "ℹ️ 无有效发现，继续监视"

        # 没有发现时给出提示
        if not verified["findings"]:
            result["hint"] = "B线暂无有价值产出，继续手工测试"

    elif mode == "status":
        status_file = os.path.join(BASE, "_bline_status.json")
        if os.path.exists(status_file):
            try:
                status_data = json.loads(_read(status_file))
                tools = status_data.get("tools", {})
                total = sum(len(v) for v in tools.values())
                done = sum(1 for vv in tools.values() for v in vv.values() if v in ("DONE", "DONE-NOOP"))
                result["status_file"] = status_data
                result["progress"] = f"{done}/{total}"
                # 2026-08-07: 历史/当前批次边界检测
                _mark_bline_freshness(result, status_data)
            except:
                pass

    elif mode == "all":
        # 合并 status + 文件检查
        status_file = os.path.join(BASE, "_bline_status.json")
        if os.path.exists(status_file):
            try:
                _sd = json.loads(_read(status_file))
                result["status_file"] = _sd
                _mark_bline_freshness(result, _sd)
            except:
                pass
        # 查 jjjjjjs 产出
        jjs_files = glob.glob(os.path.join(RESULTS_DIR, "*", "_jjjjjs_apis.txt"))
        for p in jjs_files:
            try:
                content = _read(p)
                apis = [l.strip() for l in content.split("\n") if l.strip().startswith("[")]
                result.setdefault("apis", []).extend(apis)
            except:
                pass

    else:
        # mode = new 或 其他：纯增量
        # 2026-08-07: 同样标记历史批次
        _sf2 = os.path.join(BASE, "_bline_status.json")
        if os.path.exists(_sf2):
            try:
                _mark_bline_freshness(result, json.loads(_read(_sf2)))
            except Exception:
                pass
        # 同时查一下验证结果（但不阻塞）
        try:
            verified = _check_bline_outputs()
            if verified["findings"]:
                hot = [f for f in verified["findings"] if f.get("rank") == "🔥"]
                result["verify_hint"] = f"B线有{len(hot)}个高危发现，调 workflow_check(mode=verify) 查看详情"
        except:
            pass

    # B线是否还在跑
    result["bline_running"] = any(
        _is_running(p) for p in ["fetch-js", "route-scan"]
    )

    return _json(result)


@mcp.tool()
def workflow_poll() -> str:
    """轮询一次B线进度（供 ScheduleWakeup 自动调用）

    返回 JSON，AI 根据 need_continue 决定是否继续轮询。
    """
    poll_file = os.path.join(BASE, "_bline_polling.txt")

    # 🔴 先调 _bline_poll.py 刷新数据，再读文件（修复：之前先读再刷，永远拿旧数据）
    _run("python _bline_poll.py", timeout=3)

    if os.path.exists(poll_file):
        try:
            data = json.loads(_read(poll_file))
        except:
            data = {}
    else:
        data = {}

    need_continue = data.get("need_continue", False)
    has_new = data.get("has_new_findings", False)
    all_done = data.get("all_done", False)

    # 检查 _new_finding.json
    finding_file = os.path.join(BASE, "_new_finding.json")
    new_finding = None
    if os.path.exists(finding_file):
        try:
            new_finding = json.loads(_read(finding_file))
            has_new = True
        except:
            pass

    # 检查 B线进程是否还在跑
    bline_running = any(
        _is_running(p) for p in ["fetch-js", "route-scan"]
    )

    if all_done or (not need_continue and not bline_running):
        action = "STOP_POLLING — B线已完结"
        # 追加最终验证提示
        try:
            final_check = _check_bline_outputs()
            hot_count = len([f for f in final_check["findings"] if f.get("rank") == "🔥"])
            action += f" | 调 workflow_check(mode=verify) 查看最终验证结果（{hot_count}个高危）"
        except:
            pass
    elif has_new:
        action = "HAS_NEW — 先处理增量再继续轮询"
        # 增量来了也要调 verify
        action += " | 调 workflow_check(mode=verify) 验证产出价值"
    elif bline_running:
        action = "CONTINUE_POLLING — B线运行中"
    else:
        action = "WAITING — 状态未知"

    return _json({
        "section": "bline_poll",
        "timestamp": datetime.now().isoformat(),
        "need_continue": need_continue,
        "has_new_findings": has_new,
        "all_done": all_done,
        "bline_running": bline_running,
        "new_finding": new_finding,
        "action": action,
    })


@mcp.tool()
def workflow_candidates() -> str:
    """读A线 filtered_targets.txt，按 CRITICAL/HIGH/MEDIUM/LOW 优先级分组

    返回4组 URL，供 MCP navigate_page 分批打开。
    每组之间必须调 workflow_check 查增量。
    """
    ft = os.path.join(BASE, "filtered_targets.txt")
    if not os.path.exists(ft) or os.path.getsize(ft) < 10:
        return _json({
            "error": "A线无产出",
            "next": "先调 workflow_scan_a 扫描目标"
        })

    # 解析分级
    levels = {"CRITICAL": [], "HIGH": [], "MEDIUM": [], "LOW": [], "INFO": []}
    current_level = None
    with open(ft, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            ls = line.strip()
            if not ls or ls.startswith("---") or ls.startswith("===") or ls.startswith("SPRAY"):
                continue
            for lk in levels:
                if ls.startswith(f"[{lk}]"):
                    current_level = lk
                    break
            if current_level is None:
                continue
            if ls.startswith(tuple(f"[{k}]" for k in levels)):
                continue
            for part in ls.split():
                if part.startswith("http"):
                    levels[current_level].append(part)
                    break

    # 去重合并
    seen = set()
    ordered = []
    for level_name in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
        for url in levels.get(level_name, []):
            key = url.split("?")[0]
            if key not in seen:
                seen.add(key)
                ordered.append({"level": level_name, "url": url})

    if not ordered:
        return _json({"error": "filtered_targets.txt 中无可用URL"})

    # 分组（每3个一组）
    groups = [ordered[i:i+3] for i in range(0, len(ordered), 3)]

    result = {
        "section": "candidates",
        "total": len(ordered),
        "groups": [],
    }

    for gi, group in enumerate(groups, 1):
        urls_in_group = [{"level": item["level"], "url": item["url"]} for item in group]
        result["groups"].append({
            "group": gi,
            "count": len(group),
            "urls": urls_in_group,
        })

    result["rule"] = "每组开完后必须 workflow_check 查增量"
    return _json(result)


# ══════════════════════════════════════════════════════════════
#  MCP 工具 — 分析类
# ══════════════════════════════════════════════════════════════

@mcp.tool()
def workflow_summary(target: str = "") -> str:
    """汇总报告（HIT已去重，异步弹窗不阻塞）

    Args:
        target: 目标IP或域名，留空自动使用上次目标
    """
    if not target:
        target = _load_target()
    if not target:
        return _json({"error": "请提供目标，或先调 workflow_scan_a"})

    _save_target(target)

    # 🔴 异步弹窗，不阻塞
    _bg("summary", f'python attack_summary.py {target}')

    # 先看看已存在的 JSON
    json_path = os.path.join(BASE, f"attack_summary_{_sanitize(target)}.json")
    if os.path.exists(json_path):
        try:
            summary = json.loads(_read(json_path))
            brief = {"target": target, "active_ports": summary.get("active_ports", 0)}
            if "priorities" in summary:
                brief["priorities"] = summary["priorities"][:3]
            return _json(brief)
        except:
            pass

    return _json({"target": target, "status": "async", "message": "attack_summary.py 已异步启动"})


@mcp.tool()
def workflow_plan(target: str = "") -> str:
    """生成攻击决策（B线三路融合）

    Args:
        target: 目标IP或域名，留空自动使用上次目标
    """
    if not target:
        target = _load_target()
    if not target:
        return _json({"error": "请提供目标，或先调 workflow_scan_a"})

    _save_target(target)
    # 🔴 异步弹窗不阻塞
    _bg("plan", f'python _attack_plan.py --target {target}')

    return _json({
        "target": target,
        "status": "async",
        "message": "_attack_plan.py 已异步启动",
    })


@mcp.tool()
def workflow_desjs(target: str = "", list_only: bool = False) -> str:
    """读 DesJsFinder 产出报告

    Args:
        target: 目标过滤（文件名含关键词），留空=全部
        list_only: 只列出报告文件，不读内容
    """
    if not target:
        target = _load_target()

    reports = []
    if os.path.exists(DESJS_DIR):
        # 文件名格式: http___192_168_1_5_8002_时间_r1_hits.txt（下划线分隔）
        # target 可能是 IP/URL，需转成下划线风格再匹配
        tkey = target
        if tkey:
            tkey = tkey.replace("http://", "").replace("https://", "").rstrip("/")
            tkey = tkey.replace("/", "_").replace(":", "_").replace(".", "_")
        all_files = sorted(glob.glob(os.path.join(DESJS_DIR, "*_hits.txt")), reverse=True)
        if tkey:
            reports = []
            for f in all_files:
                name = os.path.basename(f)
                if tkey in name:
                    sz = os.path.getsize(f)
                    reports.append({"file": name, "size": sz})
            # 过滤后无报告 → 回退全部（避免默认target误过滤）
            if not reports:
                reports = [{"file": os.path.basename(f), "size": os.path.getsize(f)} for f in all_files]
        else:
            reports = [{"file": os.path.basename(f), "size": os.path.getsize(f)} for f in all_files]

    if not reports:
        return _json({"error": f"无 DesJsFinder 产出{' (filter: '+target+')' if target else ''}"})

    if list_only:
        return _json({"section": "desjs", "total": len(reports), "reports": reports[:30]})

    # 读最新报告内容
    latest = reports[0]["file"]
    content = _read(os.path.join(DESJS_DIR, latest))
    lines = [l.strip() for l in content.split("\n") if l.strip()][:50]

    return _json({
        "section": "desjs",
        "total": len(reports),
        "latest_file": latest,
        "latest_content_lines": lines,
    })


# ══════════════════════════════════════════════════════════════
#  MCP 工具 — 工具类
# ══════════════════════════════════════════════════════════════

@mcp.tool()
def workflow_brute(url: str, user: str = "admin", method: str = "json", passlist: str = "") -> str:
    """密码爆破（异步弹窗，5分钟超时）

    Args:
        url: 登录接口完整URL
        user: 用户名（默认admin）
        method: json / form / get
        passlist: 逗号分隔密码列表（留空=默认30组）
    """
    cmd = f'python _brute_runner.py "{url}" --user {user} --method {method}'
    if passlist:
        cmd += f' --passlist "{passlist}"'

    _bg(f"A-brute_{user}", cmd)

    return _json({
        "status": "launched",
        "url": url,
        "user": user,
        "method": method,
        "message": "爆破已异步启动，5分钟自动超时",
        "result_file": "_brute_results.json",
        "check": "读 _brute_results.json 查看结果"
    })


@mcp.tool()
def workflow_fuzz(url: str, params: str = "") -> str:
    """参数模糊测试

    Args:
        url: 目标URL
        params: 指定参数（逗号分隔），留空自动发现
    """
    extra = f' --params {params}' if params else ""
    code, out, err = _run(f'python param-fuzz.py {url}{extra}', timeout=10)

    if code == -1 and "TIMEOUT" in err:
        # 超时 → 异步弹窗兜底
        _bg("fuzz", f'python param-fuzz.py {url}{extra}')
        return _json({
            "url": url,
            "status": "async (10s timeout, now running in background)",
        })

    return _json({
        "url": url,
        "stdout": out.strip()[:2000] if out else "",
        "stderr": err[:500] if err else "",
    })


@mcp.tool()
def workflow_extract(target: str, subcmd: str = "scan") -> str:
    """URI/参数提取

    Args:
        target: 目录路径或URL
        subcmd: scan / extract-params / html-params
    """
    if subcmd not in ("scan", "extract-params", "html-params"):
        subcmd = "scan"
    code, out, err = _run(f'python uri-extract.py {subcmd} {target}', timeout=10)

    if code == -1 and "TIMEOUT" in err:
        _bg("extract", f'python uri-extract.py {subcmd} {target}')
        return _json({
            "target": target,
            "status": "async (10s timeout)"
        })

    return _json({
        "target": target,
        "subcmd": subcmd,
        "stdout": out.strip()[:2000] if out else "",
    })


@mcp.tool()
def workflow_browse(urls: list) -> str:
    """输出开浏览器的 MCP JSON 模板

    Args:
        urls: URL列表，如 ["http://192.168.80.133:8001"]
    """
    if not urls:
        return _json({"error": "请提供URL"})

    commands = []
    for u in urls:
        commands.append({"tool": "navigate_page", "args": {"url": u}})

    return _json({
        "section": "browse",
        "commands": commands,
        "message": "用 Chrome DevTools MCP 的 navigate_page 打开"
    })


# ══════════════════════════════════════════════════════════════
#  MCP 工具 — Agent 管理
# ══════════════════════════════════════════════════════════════

def _format_harvest(feeds):
    """结构化格式输出收割结果"""
    summary = []
    for target, data in feeds.get("targets", {}).items():
        routes = data.get("routes", [])
        apis = data.get("apis", [])
        if routes or apis:
            summary.append(f"{target}: {len(routes)}条路径 + {len(apis)}个API")

    # 收割完成后建议验证
    verify_hint = "收割完成 → 调 workflow_check(mode=verify) 验证产出价值"

    return _json({
        "section": "bline_harvest",
        "total_with_findings": len(summary),
        "summary": summary,
        "targets": feeds.get("targets", {}),
        "next_step": verify_hint,
    })

@mcp.tool()
def workflow_harvest_bline(reset: bool = False) -> str:
    """收割B线产出（读 route.txt + jjjjjjs API 列表）

    Args:
        reset: 是否重置已处理记录（重新收割全部）
    """
    if reset:
        seen = os.path.join(BASE, "_bline_feeder_seen.json")
        if os.path.exists(seen):
            os.remove(seen)

    feed_file = os.path.join(BASE, "_bline_feeds.json")

    # 🆕 优先读已有文件（waiter 完成时会自动跑 feeder）
    if os.path.exists(feed_file) and not reset:
        try:
            feeds = json.loads(_read(feed_file))
            # 检查是否已过期（>5分钟）
            ts = feeds.get("generated_at", "")
            if ts:
                return _format_harvest(feeds)
        except:
            pass

    # 文件不存在或过期 -> 跑 feeder（10s 超时降级）
    code, out, err = _run("python _bline_feeder.py --all", timeout=10)

    if code == -1:
        _bg("harvest", "python _bline_feeder.py --all")
        return _json({"message": "harvest 已异步启动（10s超时降级）"})

    if not os.path.exists(feed_file):
        return _json({"message": "暂无B线产出"})

    try:
        feeds = json.loads(_read(feed_file))
    except:
        return _json({"error": "读取 feeds 失败"})

    return _format_harvest(feeds)


@mcp.tool()
def workflow_assign_agent() -> str:
    """分配Agent目标（按B线发现分组，3个一组）"""
    feed_file = os.path.join(BASE, "_bline_feeds.json")
    if not os.path.exists(feed_file):
        return _json({"error": "请先调 workflow_harvest_bline"})

    try:
        feeds = json.loads(_read(feed_file))
    except:
        return _json({"error": "读取 feeds 失败"})

    targets = [(k, v) for k, v in feeds.get("targets", {}).items()
               if v.get("routes") or v.get("apis")]

    if not targets:
        return _json({"error": "没有目标有B线发现"})

    assignment = {}
    for i, (url, data) in enumerate(targets):
        agent_key = f"agent{(i // 3) + 1}"
        if agent_key not in assignment:
            assignment[agent_key] = []

        routes = data.get("routes", [])
        apis = data.get("apis", [])
        hints = []
        if routes:
            hints.append(f"路径: {' '.join(routes[:5])}")
        if apis:
            hints.append(f"API: {' '.join(apis[:8])}")

        assignment[agent_key].append({
            "url": url,
            "bline_hints": "; ".join(hints)
        })

    assign_file = os.path.join(BASE, "_agent_assignment.json")
    with open(assign_file, "w", encoding="utf-8") as f:
        json.dump(assignment, f, indent=2, ensure_ascii=False)

    return _json({
        "section": "agent_assign",
        "assignment": assignment,
        "total_targets": len(targets),
        "agents": len(assignment),
        "message": "分配已写入 _agent_assignment.json",
        "next": "每个agent单URL验证，prompt自带B线发现"
    })


@mcp.tool()
def workflow_mark_browsed(url: str, action: str = "") -> str:
    """标记URL已完成浏览器浏览 — 🔥必须带手工验证动作

    强制要求：Chrome MCP 手工是主战场，每个目标必须实际做过手工验证动作
    （提交表单/改参数/点功能/测接口/看响应）才允许标记。仅打开页面不算完成。

    Args:
        url: 已浏览完的URL
        action: 对该目标实际执行的手工验证动作描述（必须非空，且含具体动作）
    """
    # 校验：必须带动作描述，且不能是"打开/浏览/查看"这类被动描述
    action = action.strip()
    if not action:
        return _json({
            "status": "rejected",
            "url": url,
            "error": "缺少手工验证动作",
            "reason": "Chrome MCP 手工是主战场，仅打开页面不算完成。必须描述对该目标做过的实际手工动作（提交表单/改参数/点功能/测接口/看响应），例如: '填写admin/123456提交登录→302跳转; 去掉Cookie重放/api/users→仍200返回数据'",
            "example": "mark_browsed(url, action=\"登录表单提交弱口令→记录响应; 改page参数重放接口\")"
        })

    # 被动动作检测：只描述"打开/看/浏览"而无实际交互 → 拒绝
    passive_kws = ["打开", "浏览", "查看", "看一眼", "刷新", "open", "browse", "view"]
    action_lower = action.lower()
    # 提取实际动作特征词
    active_kws = ["提交", "填写", "点击", "输入", "重放", "改", "测试", "注入", "遍历",
                  "登录", "注册", "上传", "删除", "search", "submit", "click", "fill",
                  "login", "post", "get", "fuzz", "参数", "接口", "响应",
                  "读取", "提取", "解析", "复制", "访问", "请求", "构造",
                  "密钥", "凭据", "密码", "secret", "credential", "token",
                  "extract", "parse", "read", "fetch", "request", "exploit"]
    has_active = any(kw in action_lower for kw in active_kws)
    if not has_active:
        return _json({
            "status": "rejected",
            "url": url,
            "error": "动作描述过于被动",
            "reason": "需要描述实际执行的手工交互动作（提交/填写/点击/改参数/测接口/读取提取密钥），而非仅'打开/浏览/查看'",
        })

    safe = url.replace("http://", "").replace("https://", "").replace(":", "_").replace("/", "_")
    marks_dir = os.path.join(BASE, "_browse_marks")
    os.makedirs(marks_dir, exist_ok=True)

    done_file = os.path.join(marks_dir, f"{safe}.done")
    with open(done_file, "w", encoding="utf-8") as f:
        f.write(_json({
            "url": url,
            "action": action,
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }))

    return _json({
        "status": "done",
        "url": url,
        "action": action,
        "note": "已记录手工验证动作，完成标记",
    })


# ══════════════════════════════════════════════════════════════
#  MCP 工具 — 浏览器地毯扫荡（3个一组）
# ══════════════════════════════════════════════════════════════

BROWSE_MARKS_DIR = os.path.join(BASE, "_browse_marks")

def _get_browse_state():
    """读扫荡状态文件"""
    state_file = os.path.join(BROWSE_MARKS_DIR, "_state.json")
    if os.path.exists(state_file):
        try:
            return json.loads(_read(state_file))
        except:
            pass
    return {"urls": [], "batch_size": 3, "done_urls": [], "completed": False}


def _save_browse_state(state):
    """写扫荡状态文件"""
    os.makedirs(BROWSE_MARKS_DIR, exist_ok=True)
    state_file = os.path.join(BROWSE_MARKS_DIR, "_state.json")
    with open(state_file, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


@mcp.tool()
def workflow_browse_init(urls: str) -> str:
    """初始化浏览器地毯扫荡：注册一批URL，3个一组分批打开

    用法: 传入空格或换行分隔的URL列表，工具自动分组。
    每批打开3个，用 workflow_browse_next 取下一批。
    每批打开后调 workflow_mark_browsed 标记已完成。
    全部覆盖完后自动重置。

    Args:
        urls: URL列表，空格/换行分隔。如 "http://a:8001 http://b:8002 http://c:8080"
    """
    # 解析URL
    url_list = [u.strip() for u in urls.replace("\n", " ").split() if u.strip().startswith("http")]
    if not url_list:
        return _json({"error": "未提供有效URL"})

    # 去重
    seen = set()
    unique_urls = []
    for u in url_list:
        if u not in seen:
            seen.add(u)
            unique_urls.append(u)

    # 清空旧的done标记
    import shutil
    if os.path.exists(BROWSE_MARKS_DIR):
        shutil.rmtree(BROWSE_MARKS_DIR)
    os.makedirs(BROWSE_MARKS_DIR, exist_ok=True)

    state = {
        "urls": unique_urls,
        "batch_size": 3,
        "done_urls": [],
        "current_batch": 0,
        "total_batches": (len(unique_urls) + 2) // 3,
        "completed": False,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    _save_browse_state(state)

    # 返回第一组
    batch = unique_urls[:3]
    remaining = unique_urls[3:]

    return _json({
        "section": "browse_sweep",
        "action": "init",
        "total_urls": len(unique_urls),
        "total_batches": state["total_batches"],
        "current_batch": 1,
        "batch": batch,
        "remaining": len(remaining),
        "next": "3个一起打开后，对每个目标做实际手工验证动作（提交/改参/点功能/测接口），做完带action标记+下一组",
        "methodology": "Chrome MCP 手工是主战场。每个目标必须实际执行手工动作，AI 自由推理（改参/提交/点功能/注入），不限制具体步骤，但禁止'仅打开页面'",
        "checklist": [
            "有登录页 → 填表单提交，测弱口令/默认凭据，记录跳转与错误响应",
            "有表单 → 填数据提交，观察提交后响应与数据变化",
            "有列表/API → 改参数(page/size/id/搜索词)重放，观察返回差异，测越权",
            "有上传 → 仅探测校验逻辑（类型/大小/路径），不落地webshell",
            "有API文档 → 从定义提取新接口，浏览器打开验证",
            "每个目标至少完成1个手工动作才允许 mark_browsed(url, action=...)",
        ],
        "rules": [
            "一组3个一起 navigate_page 打开",
            "对每个目标必须实际执行≥1个手工验证动作（提交表单/改参数/点功能/测接口）",
            "每个目标用 workflow_mark_browsed(url, action=\"具体动作描述\") 标记，无动作被拒绝",
            "每个动作后调 workflow_check(mode=verify) 查B线增量",
            "调 workflow_browse_next 取下一组",
            "重复直到 completed=true",
        ],
    })


@mcp.tool()
def workflow_browse_next() -> str:
    """取下一批3个URL进行浏览器浏览

    自动从扫荡状态中获取未完成的URL，3个一组。
    返回下一批URL列表，或提示已全部完成。
    每次调此工具都会自动推进批次计数器。
    """
    state = _get_browse_state()
    if not state.get("urls"):
        return _json({"error": "未初始化扫荡队列，先调 workflow_browse_init"})

    if state.get("completed"):
        return _json({
            "section": "browse_sweep",
            "action": "completed",
            "message": "🎉 全部URL已浏览完毕",
            "total": len(state["urls"]),
        })

    # 计算已完成
    done_set = set()
    for f in glob.glob(os.path.join(BROWSE_MARKS_DIR, "*.done")):
        try:
            content = json.loads(_read(f))
            done_set.add(content.get("url", ""))
        except:
            done_set.add(os.path.basename(f).replace(".done", "").replace("_", ":", 2))

    # 也支持状态文件中的记录
    done_set.update(state.get("done_urls", []))

    # 找未完成的
    remaining = [u for u in state["urls"] if u not in done_set]

    if not remaining:
        state["completed"] = True
        _save_browse_state(state)
        return _json({
            "section": "browse_sweep",
            "action": "completed",
            "message": "🎉 全部URL已浏览完毕",
            "total": len(state["urls"]),
        })

    # 取下一组（3个）
    batch = remaining[:3]
    after = remaining[3:]
    batch_num = state["current_batch"] + 1
    state["current_batch"] = batch_num
    _save_browse_state(state)

    return _json({
        "section": "browse_sweep",
        "action": "next_batch",
        "batch_number": batch_num,
        "total_batches": state["total_batches"],
        "batch": batch,
        "remaining": len(after),
        "remaining_urls": after[:6],
        "mark_instruction": "打开每个URL后调 workflow_mark_browsed 标记完成",
        "verify_instruction": "每批打开后调 workflow_check(mode=verify) 查B线增量",
        "methodology": "有前端看功能翻JS点注册，纯API看返回包测参数，不限制具体步骤",
    })


@mcp.tool()
def workflow_browse_status() -> str:
    """查看浏览器地毯扫荡进度

    显示已完成/未完成的URL列表，当前进度百分比。
    """
    state = _get_browse_state()
    if not state.get("urls"):
        return _json({"error": "未初始化扫荡队列", "hint": "先调 workflow_browse_init"})

    done_set = set()
    for f in glob.glob(os.path.join(BROWSE_MARKS_DIR, "*.done")):
        try:
            content = json.loads(_read(f))
            done_set.add(content.get("url", ""))
        except:
            pass
    done_set.update(state.get("done_urls", []))

    remaining = [u for u in state["urls"] if u not in done_set]
    total = len(state["urls"])
    done_count = len(done_set)
    pct = round(done_count / total * 100) if total > 0 else 0

    return _json({
        "section": "browse_sweep",
        "action": "status",
        "progress": f"{done_count}/{total} ({pct}%)",
        "done_count": done_count,
        "total": total,
        "done": list(done_set),
        "remaining": remaining[:10],
        "remaining_count": len(remaining),
        "completed": state.get("completed", False) or len(remaining) == 0,
        "current_batch": state.get("current_batch", 0),
    })


# ══════════════════════════════════════════════════════════════
#  MCP 工具 — 安装/部署
# ══════════════════════════════════════════════════════════════

@mcp.tool()
def workflow_install(
    workspace: str = "",
    mirror: str = "https://pypi.tuna.tsinghua.edu.cn/simple",
    edge_path: str = "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    start_browser: bool = True,
    register_mcp: bool = True
) -> str:
    """一键安装/部署 Des_workflow 渗透作业系统

    自动完成：检查依赖 → 安装Python库 → 部署工具箱 → 配置Chrome MCP → 启动浏览器

    Args:
        workspace: 工作目录路径，留空自动设为 Desktop\\Des_workflow
        mirror: PyPI 镜像源，默认清华源
        edge_path: Edge 浏览器路径，留空自动检测
        start_browser: 是否自动启动 Edge 远程调试
        register_mcp: 是否生成并注册 MCP 配置
    """
    import shutil

    result = {"section": "install", "steps": [], "status": "in_progress"}
    errors = []

    # ── 确定路径 ──
    if not workspace:
        workspace = os.path.expanduser("~/Desktop/Des_workflow")
    script_dir = WORK_DIR  # mcp_server.py 所在目录
    workspace = os.path.abspath(workspace)

    result["workspace"] = workspace

    # ── Step 1: 检查依赖 ──
    step = {"step": 1, "name": "检查前置依赖", "status": "running"}
    deps_ok = True
    for cmd, label in [("python --version", "Python"), ("node --version", "Node.js"), ("npx --version", "npx")]:
        rc, out, _ = _run(cmd, timeout=5)
        if rc != 0:
            errors.append(f"缺少 {label}")
            deps_ok = False
    # 检测 Edge/Chromium
    if not os.path.exists(edge_path) and os.path.basename(edge_path).lower().startswith("msedge"):
        alt_paths = [
            "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
            "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
            "/usr/bin/microsoft-edge",
            "/usr/bin/microsoft-edge-stable",
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]
        found = False
        for ap in alt_paths:
            if os.path.exists(ap):
                edge_path = ap
                found = True
                break
        if not found:
            import shutil as _sh
            for cand in ("msedge", "microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
                w = _sh.which(cand)
                if w:
                    edge_path = w
                    found = True
                    break
        if not found:
            errors.append("未找到 Edge/Chrome/Chromium 浏览器，请安装后传入 edge_path")
            deps_ok = False
    if not deps_ok:
        step["status"] = "failed"
        step["errors"] = errors.copy()
        result["steps"].append(step)
        result["status"] = "failed"
        return _json(result)
    step["status"] = "ok"
    step["edge_path"] = edge_path
    result["steps"].append(step)

    # ── Step 2: 安装 Python 库 ──
    step = {"step": 2, "name": "安装 Python 依赖", "status": "running", "mirror": mirror}
    rc, out, err = _run(f'pip install -i "{mirror}" mcp requests urllib3', timeout=120)
    if rc != 0:
        # 尝试默认源
        rc2, out2, err2 = _run("pip install mcp requests urllib3", timeout=120)
        if rc2 != 0:
            step["status"] = "failed"
            step["error"] = (err or "") + (err2 or "")
            errors.append("Python 库安装失败")
            result["steps"].append(step)
            result["status"] = "failed"
            return _json(result)
    step["status"] = "ok"
    result["steps"].append(step)

    # ── Step 3: 部署工具箱 ──
    step = {"step": 3, "name": "部署工具箱和知识库", "status": "running"}
    os.makedirs(workspace, exist_ok=True)
    os.makedirs(os.path.join(workspace, "memory"), exist_ok=True)
    os.makedirs(os.path.join(workspace, "skills"), exist_ok=True)

    copied = {"py": 0, "exe": 0, "bat": 0, "json": 0, "md": 0}
    # 复制 toolkit 全部内容
    for f in os.listdir(script_dir):
        src = os.path.join(script_dir, f)
        dst = os.path.join(workspace, f)
        if os.path.isfile(src):
            shutil.copy2(src, dst)
            ext = os.path.splitext(f)[1].lower()
            if ext in copied:
                copied[ext] += 1
            else:
                copied[ext] = 1
            step["copied_file"] = f
    # 复制 memories
    mem_src = os.path.join(os.path.dirname(script_dir), "memories")
    if os.path.exists(mem_src):
        for f in os.listdir(mem_src):
            if f.endswith(".md"):
                shutil.copy2(os.path.join(mem_src, f), os.path.join(workspace, "memory", f))
                copied["md"] = copied.get("md", 0) + 1
    # 复制 skills
    skills_src = os.path.join(os.path.dirname(script_dir), "skills")
    if os.path.exists(skills_src):
        for f in os.listdir(skills_src):
            if f.endswith(".md"):
                shutil.copy2(os.path.join(skills_src, f), os.path.join(workspace, "skills", f))

    step["copied"] = copied
    step["status"] = "ok"
    result["steps"].append(step)

    # ── Step 4: 配置 Chrome/Edge 持久 Profile ──
    step = {"step": 4, "name": "配置浏览器持久 Profile", "status": "running"}
    profile_dir = os.path.expanduser("~/.claude/edge-profile")
    os.makedirs(profile_dir, exist_ok=True)
    step["profile_dir"] = profile_dir
    step["status"] = "ok"
    result["steps"].append(step)

    # ── Step 5: 启动 Edge 远程调试 ──
    if start_browser:
        step = {"step": 5, "name": "启动 Edge 远程调试 (端口 9222)", "status": "running"}
        # 先检查是否已在运行
        import socket
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        already_running = sock.connect_ex(("127.0.0.1", 9222)) == 0
        sock.close()

        if not already_running:
            _bg("Edge-Debug",
                f'"{edge_path}" --remote-debugging-port=9222 --user-data-dir="{profile_dir}" --no-first-run --no-default-browser-check about:blank')
            time.sleep(4)
            # 二次验证
            sock2 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            started = sock2.connect_ex(("127.0.0.1", 9222)) == 0
            sock2.close()
            if started:
                step["status"] = "ok"
                step["message"] = "Edge 已启动在 127.0.0.1:9222"
            else:
                step["status"] = "warn"
                step["message"] = "Edge 启动命令已执行，请稍后验证端口 9222"
        else:
            step["status"] = "ok"
            step["message"] = "Edge 已在运行 (9222)"
        result["steps"].append(step)

    # ── Step 6: 注册 MCP 配置 ──
    if register_mcp:
        step = {"step": 6, "name": "生成 MCP 注册配置", "status": "running"}
        mcp_config = {
            "mcpServers": {
                "chrome-devtools": {
                    "command": "npx",
                    "args": [
                        "-y", "chrome-devtools-mcp@latest",
                        "--executable-path", edge_path,
                        "--user-data-dir", profile_dir,
                        "--accept-insecure-certs",
                        "--viewport", "1280x720",
                        "--no-usage-statistics"
                    ]
                },
                "workflow-pipeline": {
                    "command": "python",
                    "args": [os.path.join(workspace, "mcp_server.py").replace("\\", "\\\\")],
                    "env": {}
                }
            }
        }
        claude_mcp = os.path.expanduser("~/.claude/mcp.json")
        try:
            with open(claude_mcp, "w", encoding="utf-8") as f:
                json.dump(mcp_config, f, indent=2, ensure_ascii=False)
            step["config_path"] = claude_mcp
            step["status"] = "ok"
        except Exception as e:
            # 写入本地作为替代
            local_config = os.path.join(workspace, "mcp.json")
            with open(local_config, "w", encoding="utf-8") as f:
                json.dump(mcp_config, f, indent=2, ensure_ascii=False)
            step["config_path"] = local_config
            step["status"] = "warn"
            step["message"] = f"写入 ~/.claude/mcp.json 失败: {e}，已生成到 {local_config}"
        result["steps"].append(step)

    # ── 创建 CLI 启动脚本（Windows: des.bat；POSIX: des） ──
    if IS_WIN:
        cli_wrapper = os.path.join(workspace, "des.bat")
        with open(cli_wrapper, "w", encoding="utf-8") as f:
            f.write('@echo off\r\npython "%~dp0des.py" %*\r\n')
    else:
        cli_wrapper = os.path.join(workspace, "des")
        with open(cli_wrapper, "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\nexec {shlex.quote(_PYTHON)} "$(dirname "$0")/des.py" "$@"\n')
        try:
            os.chmod(cli_wrapper, 0o755)
        except Exception:
            pass

    # 尝试加入 PATH（Windows 写用户 PATH；POSIX 仅提示）
    if IS_WIN:
        try:
            cur_path = subprocess.run(
                'powershell -NoProfile [Environment]::GetEnvironmentVariable("Path","User")',
                capture_output=True, text=True, shell=True, timeout=5
            ).stdout.strip()
            if workspace not in cur_path:
                subprocess.run(
                    f'powershell -NoProfile [Environment]::SetEnvironmentVariable("Path","{workspace};$env:Path","User")',
                    shell=True, timeout=5
                )
                step = {"step": 7, "name": "添加 PATH", "status": "ok", "message": f"{workspace} 已加入用户 PATH"}
            else:
                step = {"step": 7, "name": "添加 PATH", "status": "ok", "message": "已在 PATH 中"}
        except Exception as e:
            step = {"step": 7, "name": "添加 PATH", "status": "warn", "message": f"PATH 添加失败: {e}，手动添加 {workspace}"}
    else:
        step = {"step": 7, "name": "添加 PATH", "status": "skipped",
                "message": f"POSIX 环境请自行把 {workspace} 加入 PATH（或直接运行 {cli_wrapper}）"}
    result["steps"].append(step)

    # ── 汇总 ──
    result["status"] = "ok" if not errors else "warn"
    result["summary"] = {
        "workspace": workspace,
        "des_cli": f"cd {workspace} && {_PYQ} des.py help",
        "mcp_ready": register_mcp,
        "browser": f"浏览器远程调试端口 9222" if start_browser else "未启动",
        "next": "调 workflow_status 验证 | 调 workflow_scan_a(targets=[\"目标IP\"]) 开始扫描",
    }

    return _json(result)


# ══════════════════════════════════════════════════════════════
#  目标打击流水线 (2026-08-10 固化: CDP提取→测试→止损判定→落库建议)
# ══════════════════════════════════════════════════════════════

def _cdp_dump_script():
    """定位 chrome-hack 技能的 cdp_dump_scripts.py（优先 DSH_HOME，其次用户目录，跨平台）"""
    hits = []
    dsh = os.environ.get("DSH_HOME")
    cands = []
    if dsh:
        cands.append(os.path.join(dsh, "skills", "chrome-hack", "scripts", "cdp_dump_scripts.py"))
    home = os.path.expanduser("~")
    cands += [
        os.path.join(home, ".dsh", "skills", "chrome-hack", "scripts", "cdp_dump_scripts.py"),
        os.path.join(home, "AppData", "Local", "hermes", "skills", "chrome-hack", "scripts", "cdp_dump_scripts.py"),
        os.path.join(home, "AppData", "Roaming", "dsh-desktop", "harness", "skills", "chrome-hack", "scripts", "cdp_dump_scripts.py"),
    ]
    for c in cands:
        if os.path.exists(c):
            return c
    if dsh:
        hits = glob.glob(os.path.join(dsh, "skills", "*", "scripts", "cdp_dump_scripts.py"))
        if hits:
            return hits[0]
    hits = glob.glob(os.path.join(home, "AppData", "Local", "hermes", "skills", "*", "scripts", "cdp_dump_scripts.py"))
    return hits[0] if hits else None


@mcp.tool()
def workflow_engage(url: str) -> str:
    """目标接入: CDP 打开页面 + 内存全量 JS 提取落盘 (0.7b 固化流程)

    Args:
        url: 目标 URL, 如 http://159.75.146.138/ 或 IP 关键字 159.75.146.138
    """
    try:
        # 1) CDP 开 tab
        import urllib.parse
        import urllib.request
        clean = url if url.startswith("http") else "http://" + url
        new_req = urllib.request.Request(
            "http://127.0.0.1:9222/json/new?" + urllib.parse.quote(clean, safe=""),
            method="PUT", headers={"User-Agent": "Mozilla/5.0"})
        info = json.loads(urllib.request.urlopen(new_req, timeout=5).read().decode())
        page_url = info.get("url", clean)
        time.sleep(5)  # 等页面加载
        # 2) CDP 全量 JS 提取
        key = re.sub(r"https?://", "", page_url).split("/")[0].split(":")[0]
        script = _cdp_dump_script()
        if not script:
            return _json({"status": "opened", "url": page_url,
                          "error": "cdp_dump_scripts.py 未找到, 已开页面未提取"})
        out_dir = os.path.join(BASE, "js_dump_" + key.replace(".", "_"))
        r = _run(f'"{sys.executable}" "{script}" "{key}" "{out_dir}"', timeout=60)
        out_txt = (r[1] if isinstance(r, tuple) and len(r) > 1 else str(r))[-400:]
        return _json({"status": "engaged", "url": page_url, "key": key,
                      "dump": out_dir, "output": out_txt,
                      "next": "调 workflow_test 测未授权"})
    except Exception as e:
        return _json({"status": "error", "error": str(e)[:200]})


@mcp.tool()
def workflow_test(target_key: str, out_dir: str = "", base_url: str = "", desjs: bool = True) -> str:
    """目标测试: 落盘 JS 提取 API → 批量未授权探测 → 错误码语义分类

    Args:
        target_key: 目标 IP/域名关键字 (与 workflow_engage 一致)
        out_dir: JS 落盘目录 (空则自动找 js_dump_<key>)
        base_url: 目标 URL 前缀 (空则 http://<key>)
    """
    try:
        if not out_dir:
            out_dir = os.path.join(BASE, "js_dump_" + target_key.replace(".", "_"))
        if not os.path.isdir(out_dir):
            return _json({"status": "error", "error": "目录不存在: %s (先调 workflow_engage)" % out_dir})
        if not base_url:
            base_url = "http://" + target_key
        import urllib.request
        # 1) 提取 API
        apis = set()
        for fn in os.listdir(out_dir):
            if not fn.endswith(".js"):
                continue
            try:
                t = open(os.path.join(out_dir, fn), encoding="utf-8", errors="replace").read()
                for m in re.finditer(r'["\'`](/(?:api|admin|auth|django|prod-api|user|system|v1)[a-zA-Z0-9_\-./${}?=&]{2,80})["\'`]', t):
                    p = m.group(1)
                    if p.startswith("/api/") or p.startswith("/admin") or p.startswith("/auth") or \
                       p.startswith("/django") or p.startswith("/prod-api") or "login" in p.lower() or "user" in p.lower():
                        apis.add(p)
                for m in re.finditer(r'baseURL\s*[:=]\s*["\']([^"\']+)["\']', t):
                    apis.add("BASE:" + m.group(1))
            except Exception:
                pass
        # 1.5) 消费 desjs 产出 (DESJS_DIR/*_hits.txt) 并入探测清单
        if desjs:
            try:
                tkey = target_key.replace("http://", "").replace("https://", "").rstrip("/")
                tkey = tkey.replace("/", "_").replace(":", "_").replace(".", "_")
                for df in sorted(glob.glob(os.path.join(DESJS_DIR, "*_hits.txt")), reverse=True):
                    if tkey not in os.path.basename(df):
                        continue
                    for line in open(df, encoding="utf-8", errors="replace"):
                        line = line.strip()
                        if line.startswith("/") and len(line) > 3:
                            apis.add("DESJS:" + line)
            except Exception:
                pass
        # 2) 批量探测 + 错误码语义分类
        hits, auth_req, mechanism, freq, notfound = [], [], [], [], []
        valid_apis = []
        for p in sorted(apis)[:40]:
            if p.startswith("BASE:"):
                continue
            probe_p = p.split(":", 1)[1] if p.startswith("DESJS:") else p
            for method in ("GET", "POST"):
                try:
                    body = b"{}" if method == "POST" else None
                    rq = urllib.request.Request(base_url + p, method=method, data=body,
                        headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
                    resp = urllib.request.urlopen(rq, timeout=5)
                    b = resp.read(200).decode("utf-8", "replace")
                    if resp.status == 200 and "html" not in b[:10].lower() and len(b) > 3:
                        hits.append((method, p, b[:80]))
                        valid_apis.append(probe_p)
                        break
                except Exception as e:
                    code = getattr(e, "code", "ERR")
                    if code == 401:
                        auth_req.append((method, p)); break
                    elif code in (405, 404):
                        notfound.append((method, p, code))
                    elif code in (428, 403):
                        mechanism.append((method, p, code)); break
                    elif code == 429:
                        freq.append(p); break
        # 写兼容 _jjjjjs_valid_apis.txt 格式 (jjjs 退役后下游仍可消费)
        try:
            if valid_apis:
                vf = os.path.join(RESULTS_DIR, "_jjjjjs_valid_apis.txt")
                with open(vf, "w", encoding="utf-8") as f:
                    f.write("\n".join(valid_apis))
        except Exception:
            pass
        return _json({
            "status": "tested",
            "target": target_key,
            "apis_found": len(apis),
            "unauth_hits": hits[:10],
            "need_auth": auth_req[:10],
            "mechanism_wall": mechanism[:5],
            "rate_limited": freq[:5],
            "semantic": "405/404=换方法路径 | 428/403=机制层3连即停 | 401=口令层 | 429=立即停",
            "param_hint": "路由参数{param}/${param}已提取, 填参测试用 workflow_extract(target, extract-params) 深挖",
            "next": "命中→调 workflow_log 落库 | 全401→止损落库",
        })
    except Exception as e:
        return _json({"status": "error", "error": str(e)[:200]})


@mcp.tool()
def workflow_log(target: str, stage: str, summary: str, evidence: str = "") -> str:
    """落库建议: 按四段 fact_key 规范生成 pentrack 落库指引

    Args:
        target: 目标标识, 如 159.75.146.138
        stage: 阶段 (extract=提取 / tested=测试结果 / stopped=止损 / vuln=漏洞)
        summary: 结论一句话
        evidence: 证据片段(请求/响应/数据样例)
    """
    key_map = {"extract": "-extract", "tested": "-tested", "stopped": "-stopped", "vuln": ""}
    suffix = key_map.get(stage, "")
    fact_key = "target/%s%s" % (target, suffix)
    return _json({
        "status": "log_guide",
        "fact_key": fact_key,
        "category": "recon" if stage != "vuln" else "vuln",
        "summary": summary,
        "evidence": evidence[:500],
        "action": "调 pentrack MCP: fact_add(fact_key=%s, project_id=<项目id>) 或 vuln_add(severity=...)" % fact_key,
    })



# ══════════════════════════════════════════════════════════════
#  启动
# ══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    mcp.run(transport="stdio")