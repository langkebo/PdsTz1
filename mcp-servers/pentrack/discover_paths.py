# -*- coding: utf-8 -*-
"""
路径自主发现 —— 解决客户端移植的核心问题。

为什么需要：
  客户机上这些路径全都不一样，AI 不能假设、更不能猜：
    · $DSH_HOME       (.dsh / .dsh-flash / harness/profiles/web …)
    · pentest DB      在 cordis.patch.yml 里是 !!js 表达式，运行时才算
    · 技能             在**加密库内存里**，磁盘上根本没有
    · 平台 DB         drt-runtime/data/conversations.db
    · pentrack / 插件  位置随安装目录变

设计原则：**确定性探测链，每步都要来源，不许猜**。
  1) 环境变量
  2) cordis.patch.yml 的 MCP env   ← 最权威（Desktop 自动生成、本机真实值）
  3) 运行中进程命令行
  4) profile 的 node_modules
  5) 全盘兜底

输出: <本脚本目录>/.drt-paths.json —— 幂等，后续会话直接读，不再探测。

用法:
  python discover_paths.py            # 探测并写文件
  python discover_paths.py --print    # 只打印，不写
  python discover_paths.py --force    # 强制重探（忽略缓存）
"""
from __future__ import annotations

import json
import os
import re
import sys
import glob
import io

# Windows 控制台默认 GBK，打 ✅/⚠️ 会 UnicodeEncodeError 直接崩。
# 统一重绑定为 UTF-8 + replace，保证探测结果**一定能打出来**（排障靠的就是这些行）。
for _s in ("stdout", "stderr"):
    try:
        _stream = getattr(sys, _s)
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, ".drt-paths.json")


def _log(step: str, value, src: str) -> None:
    mark = "OK " if value else "-- "
    print(f"  [{mark}] {step:<22} {value if value else '(未找到)'}   <- {src}")


def _dsh_home() -> tuple[str, str]:
    """DSH 根目录。环境变量优先，再按候选顺序找真实存在的。"""
    env = os.environ.get("DSH_HOME")
    if env and os.path.isdir(env):
        return env, "env DSH_HOME"
    home = os.path.expanduser("~")
    for cand in (
        os.path.join(home, "AppData", "Roaming", "dsh-desktop-dev", "harness"),
        os.path.join(home, "AppData", "Roaming", "dsh-desktop", "harness"),
        os.path.join(home, ".dsh"),
        os.path.join(home, ".dsh-flash"),
    ):
        if os.path.isdir(cand):
            return cand, f"候选存在: {cand}"
    return "", "未找到"


def _profile_dir(dsh_home: str) -> tuple[str, str]:
    """Cordis profile 目录（cordis.patch.yml 所在）。"""
    if not dsh_home:
        return "", "DSH_HOME 未知"
    p = os.path.join(dsh_home, "profiles", "web")
    if os.path.isdir(p):
        return p, f"{p}"
    for d in glob.glob(os.path.join(dsh_home, "profiles", "*")):
        if os.path.isfile(os.path.join(d, "cordis.patch.yml")):
            return d, f"回退到含 patch 的 profile: {d}"
    return "", "profiles 下无 cordis.patch.yml"


def _parse_mcp_env(patch_path: str) -> tuple[dict, str]:
    """从 cordis.patch.yml 抽 MCP 的 env 键值。

    不依赖 pyyaml（客户机可能没装）—— 用行解析，只认 `KEY: "value"` 形态。
    这是**权威来源**：Desktop 按本机真实路径自动生成。
    """
    env: dict[str, str] = {}
    if not patch_path or not os.path.isfile(patch_path):
        return env, "patch 文件不存在"
    try:
        with open(patch_path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except Exception:
        return env, "patch 读取失败"
    for line in text.splitlines():
        m = re.match(r'\s*([A-Z][A-Z0-9_]{2,}):\s*"?([^"\r\n]*)"?\s*$', line)
        if m:
            k, v = m.group(1), m.group(2).strip()
            if v:
                env[k] = v
    return env, f"{patch_path}（{len(env)} 个 env）"


def _running_proc_paths() -> tuple[dict, str]:
    """从运行中的 python/node 进程命令行里捞 mcp_server.py / pentest 插件路径。"""
    out: dict[str, str] = {}
    try:
        import subprocess
        # 用 wmic 的替代（Win11 已移除）→ PowerShell CIM
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'mcp_server|dsh-pentest|pentrack' } | "
             "ForEach-Object { $_.CommandLine }"],
            capture_output=True, timeout=20, text=True, errors="replace",
        )
        for line in (r.stdout or "").splitlines():
            m = re.search(r'([A-Za-z]:[\\/][^\s]*mcp_server\.py)', line)
            if m and "pentrack_dir" not in out:
                out["pentrack_dir"] = os.path.dirname(m.group(1))
            m2 = re.search(r'([A-Za-z]:[\\/][^\s]*(dsh-pentest|@howmp)[^\s]*)', line)
            if m2 and "plugin_dir" not in out:
                out["plugin_dir"] = m2.group(1)
    except Exception as e:
        return out, f"进程扫描失败: {e}"
    return out, "运行中进程命令行"


def _find_in_tree(root: str, names: list[str], depth: int = 6) -> str:
    """在目录树里按名字找第一个命中（限制深度，防卡）。"""
    if not root or not os.path.isdir(root):
        return ""
    base_depth = root.rstrip("\\/").count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        if dirpath.count(os.sep) - base_depth > depth:
            dirnames[:] = []
            continue
        # 跳过重型目录
        dirnames[:] = [d for d in dirnames if d not in ("node_modules", ".git", "__pycache__")]
        for n in names:
            if n in filenames:
                return os.path.join(dirpath, n)
    return ""


def discover(force: bool = False, print_only: bool = False) -> dict:
    if not force and os.path.isfile(OUT):
        try:
            with open(OUT, encoding="utf-8") as f:
                cached = json.load(f)
            # 简单校验：关键路径仍存在
            if cached.get("dsh_home") and os.path.isdir(cached["dsh_home"]):
                print(f"[discover] 复用缓存 {OUT}")
                for k, v in cached.items():
                    print(f"    {k:<22} {v}")
                return cached
        except Exception:
            pass

    print("=" * 70)
    print("DRT 路径自主发现（确定性探测链，每步标注来源）")
    print("=" * 70)
    res: dict[str, str] = {}

    # 1) DSH_HOME
    dsh, src = _dsh_home()
    res["dsh_home"] = dsh
    _log("dsh_home", dsh, src)

    # 2) profile + cordis.patch.yml 的 env（权威）
    prof, psrc = _profile_dir(dsh)
    res["profile"] = prof
    _log("profile", prof, psrc)

    env, esrc = _parse_mcp_env(os.path.join(prof, "cordis.patch.yml") if prof else "")
    _log("mcp env 解析", f"{len(env)} 个键", esrc)
    if env.get("PENTRACK_DB"):
        res["pentrack_db"] = env["PENTRACK_DB"].replace("/", os.sep)
        _log("pentrack_db", res["pentrack_db"], "cordis.patch.yml env")
    if env.get("DESREDTEAM_BASE_URL"):
        res["platform_url"] = env["DESREDTEAM_BASE_URL"]
        _log("platform_url", res["platform_url"], "cordis.patch.yml env")

    # 3) 运行中进程
    proc, prsrc = _running_proc_paths()
    for k, v in proc.items():
        res[k] = v
        _log(k, v, prsrc)

    # 4) pentrack 包根：优先运行态，其次本包自己
    if not res.get("pentrack_dir") and os.path.isfile(os.path.join(HERE, "mcp_server.py")):
        res["pentrack_dir"] = HERE
        _log("pentrack_dir", HERE, "本脚本所在目录")

    # 5) 平台 DB —— 优先 MCP env 的 PLATFORM_DB，其次"安装目录\drt-runtime\data"，
    #    最后才树搜；且**排除 Temp**（实测会先撞上 drt_db_backup_*\conversations.db 这种备份）
    if env.get("PLATFORM_DB"):
        res["platform_db"] = env["PLATFORM_DB"].replace("/", os.sep)
        _log("platform_db", res["platform_db"], "cordis.patch.yml env PLATFORM_DB")
    if not res.get("platform_db"):
        # 本包(pentrack)通常位于 <安装目录>\resources\pentrack → 平台在 <安装目录>\drt-runtime\data
        bases = []
        pk = (res.get("pentrack_dir") or "").replace("/", os.sep)
        if pk:
            install = os.path.dirname(os.path.dirname(os.path.abspath(pk)))  # …\resources → 安装根
            bases += [os.path.join(install, "drt-runtime", "data", "conversations.db")]
        for c in bases:
            if os.path.isfile(c):
                res["platform_db"] = c
                _log("platform_db", c, "安装目录 drt-runtime/data")
                break
    if not res.get("platform_db"):
        for cand_root in (os.path.dirname(res.get("pentrack_dir", "")) or "", dsh):
            if not cand_root:
                continue
            hit = _find_in_tree(cand_root, ["conversations.db"], depth=5)
            if hit and "\\Temp\\" not in hit and "backup" not in hit.lower():
                res["platform_db"] = hit
                _log("platform_db", hit, f"树内搜索 @ {cand_root}")
                break
    if not res.get("platform_db"):
        _log("platform_db", "", "未找到（请检查平台是否随包分发）")

    # 6) pentest DB
    if dsh:
        for cand in (
            os.path.join(dsh, "storages", "pentest-sessions.db"),
            os.path.join(dsh, "pentest-sessions.db"),
        ):
            if os.path.isfile(cand):
                res["pentest_db"] = cand
                break
        if not res.get("pentest_db"):
            hit = os.path.join(dsh, "storages", "pentest-sessions.db")
            if os.path.isdir(os.path.dirname(hit)):
                res["pentest_db"] = hit   # 目录在，文件尚未创建也算（首次运行会建）
    _log("pentest_db", res.get("pentest_db", ""), "DSH_HOME/storages")

    # 7) 插件目录
    if prof:
        for mod in ("dsh-pentest-store", os.path.join("@howmp", "dsh-pentest")):
            p = os.path.join(prof, "node_modules", mod)
            if os.path.isdir(p):
                res["plugin_dir"] = p
                break
    _log("plugin_dir", res.get("plugin_dir", ""), "profile/node_modules")

    res["probe_source"] = "cordis.patch.yml + 运行态进程"
    res["_note"] = "自动生成；请勿手改。重探: python discover_paths.py --force"

    missing = [k for k in ("dsh_home", "pentrack_db", "platform_db") if not res.get(k)]
    print("-" * 70)
    if missing:
        print(f"⚠️ 关键路径缺失: {', '.join(missing)} —— 不要猜路径，先修探测链")
    else:
        print("✅ 关键路径全部找到")

    if not print_only:
        try:
            with open(OUT, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False, indent=2)
            print(f"已写入: {OUT}")
        except Exception as e:
            print(f"写入失败: {e}")
    return res


if __name__ == "__main__":
    discover(force="--force" in sys.argv, print_only="--print" in sys.argv)
