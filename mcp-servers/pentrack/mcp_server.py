# -*- coding: utf-8 -*-
"""
mcp_server.py — pentrack MCP stdio server(JSON-RPC 2.0,纯标准库零依赖)

供 AI(Claude Code / Hermes / DesRedTeam external_mcp)通过 stdio 调用。
业务逻辑全部走 core.services 统一数据层(与 CLI 共用,杜绝逻辑漂移)。

支持的 MCP 协议子集:
  initialize          -> 握手,返回协议版本/能力/服务信息
  notifications/initialized -> 忽略
  tools/list          -> 返回工具定义列表(数量以 tools/list 实际返回为准)
  tools/call          -> 执行工具,result.content[0].text 为 JSON 字符串
  ping                -> pong
  未知方法            -> error -32601
  EOF(输入流结束)    -> 退出

传输: 输出 newline-delimited JSON(每行一条, 官方 mcp Python SDK 协议);
输入双兼容(Content-Length framing 或裸 JSON 行)。

当前项目机制: project_select 把项目 id 写入当前项目文件(services.CURRENT_FILE,
默认 ~/pentrack/.current,可用 PENTRACK_CURRENT 覆盖)。
数据库路径: core.db.DB_PATH(默认 ~/pentrack/pentrack.db,可用 PENTRACK_DB 覆盖)。
"""
import io
import os
import sys
import json
import time
import re
import uuid
import sqlite3
import urllib.request
import urllib.error

# Windows 管道默认按 locale(GBK)解码 stdin/stdout, Hermes MCP 客户端发 UTF-8
# 字节会乱码/产生孤立代理项。强制 UTF-8 + 容错(与 platform-vuln MCP 一致)。
if hasattr(sys.stdin, "buffer"):
    sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# ==== DesRedTeam 双写同步 (2026-08-12, fix.md #8 落盘) ====
# pentrack 资产落库后同步到 DesRedTeam 平台资产库(/api/assets/import),
# 持股边(fact_edge contains)同步到平台事实图。修复"资产从未同步到平台"死代码坑:
# 钩子必须在 result 捕获后、return 前调用(不能放 finally 之后)。
# 配置(环境变量, 均可选): PENTRACK_DRT_URL(默认 http://127.0.0.1:8080),
#   PENTRACK_DRT_TOKEN(固定 token)或 PENTRACK_DRT_USER/PASSWORD(登录换取, 默认 admin)。
# 平台不可达/无凭据/同步失败一律静默, 不阻断 pentrack 自身落库。

_DRT_URL = os.environ.get("PENTRACK_DRT_URL", "http://127.0.0.1:8080").rstrip("/")
_DRT_TOKEN = os.environ.get("PENTRACK_DRT_TOKEN", "")
_DRT_USER = os.environ.get("PENTRACK_DRT_USER", "admin")
_DRT_PASSWORD = os.environ.get("PENTRACK_DRT_PASSWORD", "")

# 同目录 .drt_config.json 优先(便携, 不依赖进程环境变量):
# {"url","username","password"} 或 {"url","token"}
try:
    _drt_cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".drt_config.json")
    with open(_drt_cfg_path, "r", encoding="utf-8") as _f:
        _drt_cfg = json.load(_f)
    _DRT_URL = (_drt_cfg.get("url") or _DRT_URL).rstrip("/")
    _DRT_TOKEN = _drt_cfg.get("token") or _DRT_TOKEN
    _DRT_USER = _drt_cfg.get("username") or _DRT_USER
    _DRT_PASSWORD = _drt_cfg.get("password") or _DRT_PASSWORD
except Exception:
    pass

# ── 运行态平台 URL 自愈(与 _drt_resolve_platform_db 同源) ─────────────
# 资产/事实/攻击链的 HTTP 双写原先只读固定 _DRT_URL(.drt_config.json 默认 8080),
# 不判断当前实际运行的 DesRedTeam 平台实例; 若平台换端口/多实例, 资产/事实/链会写错库或静默失败。
# 与漏洞直写 DB 一样(_drt_resolve_platform_db), 这里从「运行中平台自己的 config.yaml」读端口,
# 命中即用, 保证 HTTP 双写也落到当前真实平台(显式配置/环境变量仍优先, 探测不了才退回配置/8080)。
# 注: 不依赖 netstat/tasklist(该环境进程名过滤对这类 exe 常失效, python 子进程起 powershell 也被挡), 改用 socket 存活探测 + config 端口。


def _drt_sock_alive(port, host="127.0.0.1"):
    """socket 探测本机某端口是否在监听(轻量可靠, 无外部命令依赖)。"""
    import socket as _sk
    _s = _sk.socket(_sk.AF_INET, _sk.SOCK_STREAM)
    _s.settimeout(1.0)
    try:
        _s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        try:
            _s.close()
        except Exception:
            pass


# ── 运行中平台目录探测（2026-09-12 重写：高位端口稳定版）────────────────
# 旧实现用 `glob(r"<DRT_ROOT>\**\drt-lite.exe")` —— `<DRT_ROOT>` 是**未被替换的字面量占位符**，
# 永远 glob 不到任何文件 ⇒ 端口探测恒失败 ⇒ 只能退到写死的 8080。
# 后果：DRT Lite 桌面版一旦不用 8080（例：8080 被占则用 config.port.yaml 的高位端口），
# 双写就静默连不上/连错平台。
#
# 新实现不再猜目录、也不抢占固定端口，改为**按可信度依次读运行时真值**：
#   1. env DRT_PLATFORM_DIR / PLATFORM_DB 显式指定（最高优先）
#   2. 本机已知安装位置（桌面版 %APPDATA%\dsh-desktop-dev\drt-runtime 等）
#   3. 进程表找到运行中的 drt-lite.exe → 取其 exe 所在目录
# 端口来源（在目录内依次尝试）：
#   config.port.yaml > config.yaml > config.json  →  server.port
# 最后才用 socket 兜底扫端口，且不再假定 8080。


def _drt_candidate_dirs():
    """按可信度返回"可能的运行中平台目录"列表（存在才收录，去重保序）。"""
    import glob as _glob
    cands = []

    def _add(p):
        if not p:
            return
        try:
            p = os.path.normpath(p)
            if os.path.isdir(p) and p not in cands:
                # 只收含 drt-lite.exe 或 config*.y*ml / data 的目录，避免噪声
                if (os.path.exists(os.path.join(p, "drt-lite.exe"))
                        or os.path.exists(os.path.join(p, "config.yaml"))
                        or os.path.exists(os.path.join(p, "config.port.yaml"))
                        or os.path.exists(os.path.join(p, "data"))):
                    cands.append(p)
        except Exception:
            pass

    # 1. env 显式
    for _k in ("DRT_PLATFORM_DIR", "DRT_DIR", "DRT_ROOT", "PENTRACK_DRT_DIR"):
        _add(os.environ.get(_k, "").strip())
    _db_env = os.environ.get("PLATFORM_DB", "").strip()
    if _db_env:
        _add(os.path.dirname(os.path.dirname(_db_env)))  # .../data/conversations.db → ...

    # 2. 已知安装位置（桌面版 / 便携包 / 便携迁移包）
    _appdata = os.environ.get("APPDATA", "")
    _local = os.environ.get("LOCALAPPDATA", "")
    _home = os.path.expanduser("~")
    for _base in (
        os.path.join(_appdata, "dsh-desktop-dev", "drt-runtime"),
        os.path.join(_appdata, "dsh-desktop", "drt-runtime"),
        os.path.join(_appdata, "dsh-desktop-dev", "drt-runtime", "package", "bin"),
        os.path.join(_home, "drt-runtime"),
        os.path.join(_home, "AppData", "Roaming", "dsh-desktop-dev", "drt-runtime"),
    ):
        _add(_base)
    if _local:
        _add(os.path.join(_local, "dsh-desktop-dev", "drt-runtime"))

    # 3. 已知安装位置下的 drt-lite.exe（**精确路径，不做递归 glob**）
    #    ⚠️ 2026-09-12 修复（二次）: 先用了 `glob(os.path.join(_base,"**","drt-lite.exe"), recursive=True)`，
    #    在 %APPDATA% 下递归会遍历海量文件/踩符号链接循环 → **模块 import 直接卡死**
    #    （实测停在 glob 那一行 50s 不返回），MCP 客户端初始化超时、pentrack 全工具不可用。
    #    ⇒ 只查**枚举出来的确切位置**，零递归、零进程调用，毫秒级返回。
    for _d in (
        os.path.join(_appdata, "dsh-desktop-dev", "drt-runtime"),
        os.path.join(_appdata, "dsh-desktop", "drt-runtime"),
        os.path.join(_local, "dsh-desktop-dev", "drt-runtime"),
        os.path.join(_local, "dsh-desktop", "drt-runtime"),
    ):
        if os.path.exists(os.path.join(_d, "drt-lite.exe")):
            _add(_d)
    return cands


def _drt_read_port_from_dir(d):
    """在目录 d 中读端口: 优先 config.port.yaml(运行时生成) > config.yaml > config.json。
    返回 int 端口或 None。"""
    import re as _re
    if not d:
        return None
    for _name in ("config.port.yaml", "port.yaml", "config.yaml", "config.json"):
        _cp = os.path.join(d, _name)
        if not os.path.exists(_cp):
            continue
        try:
            _fc = open(_cp, encoding="utf-8", errors="replace").read()
        except Exception:
            continue
        if _name.endswith(".json"):
            try:
                _v = json.loads(_fc)
                _v = (_v.get("server") or {}).get("port") if isinstance(_v.get("server"), dict) else _v.get("port")
                if str(_v).isdigit():
                    return int(_v)
            except Exception:
                pass
            continue
        # YAML: 定位 server: 块下的 port（避免命中 exporter/otlp 等其它 port）
        _m = _re.search(r'^\s*server:\s*$(.*?)(?=^\S|\Z)', _fc, _re.M | _re.S)
        _blk = _m.group(1) if _m else _fc
        _pm = _re.search(r'^\s*port:\s*["\']?(\d{2,5})', _blk, _re.M)
        if not _pm:
            _pm = _re.search(r'^\s*port:\s*["\']?(\d{2,5})', _fc, _re.M)
        if _pm:
            _p = int(_pm.group(1))
            if 1 <= _p <= 65535:
                return _p
    return None


def _drt_platform_db_dir():
    """定位运行中平台目录(与漏洞 DB 探测同源): 返回其目录, 找不到返回 None。"""
    for _d in _drt_candidate_dirs():
        for _cand in (
            os.path.join(_d, "data", "conversations.db"),
            os.path.normpath(os.path.join(_d, "..", "data", "conversations.db")),
        ):
            if os.path.exists(_cand):
                return _d
    # 退一步: 只要含 drt-lite.exe 就算（DB 可能还没生成）
    for _d in _drt_candidate_dirs():
        if os.path.exists(os.path.join(_d, "drt-lite.exe")):
            return _d
    return None


def _drt_resolve_platform_url():
    """探测当前运行的 DesRedTeam/DRT Lite 平台端口, 返回 base URL。
    顺序: 显式目录(env) → 已知安装位置 → 进程表 exe 目录，逐个读 config*.y*ml 的 server.port；
    读到且 socket 在监听即用；否则对候选端口做存活确认；都失败返回 None(调用方退回显式配置)。
    注意: 不再假定 8080 —— DRT Lite 桌面版端口由 config.port.yaml 决定(高位)。"""
    _tried = []
    for _d in _drt_candidate_dirs():
        _p = _drt_read_port_from_dir(_d)
        if not _p:
            continue
        _tried.append((_d, _p))
        if _drt_sock_alive(_p):
            return f"http://127.0.0.1:{_p}"
    # 候选端口都不通 → 退回 8080(仅当确实在监听), 再退回任一候选(交给调用方判断)
    if _drt_sock_alive(8080):
        return "http://127.0.0.1:8080"
    if _tried:
        return f"http://127.0.0.1:{_tried[0][1]}"
    return None


# ── 显式配置优先（2026-09-12 修复）──────────────────────────────────────
# 原实现是"探测成功就**无条件覆盖** _DRT_URL"，与上方注释
# "显式配置/环境变量仍优先"**正好相反**。异地部署后果：
#   · 本机若也跑着平台实例 → 静默连错平台，数据写进别人的库且无任何报错
#   · 本机没跑             → 才 fallback 到 .drt_config.json
# 现改为：显式给了 url 就用它，本机探测**只做 fallback**。
#
# ⚠️ 同时修正优先级（2026-09-12 实测踩到）：
#   原第 61 行 `_DRT_URL = (_drt_cfg.get("url") or _DRT_URL)` 让**配置文件盖掉 env**。
#   异地部署若只改 env、包内 .drt_config.json 仍写着 127.0.0.1:8080，
#   就会被静默盖掉 → 连本机 → 写错库。**env 必须优先于包内文件**
#   （运维习惯是改 env；包内文件只是"出厂默认值"）。
# ── 优先级（2026-09-12 二次修正：高位端口稳定版）─────────────────────────
# 旧语义：`.drt_config.json` 写了 url ⇒ 视为"显式"，**跳过运行态探测**。
# 后果：DRT Lite 桌面版端口是高位（config.port.yaml 决定），而包内文件写着 8080，
#       于是双写永远打向 8080 —— 那里可能是**用户本机另一个平台实例**，
#       数据静默写错库；或根本没在监听 ⇒ `_drt_sync: failed`。
#
# 新语义（与「mcp 加一步端口探测」对齐）：
#   1. env PENTRACK_DRT_URL        → 最高（运维显式指定，不探测）
#   2. **运行态探测**（config.port.yaml / 已知安装位置 / 进程表）→ 命中即用
#   3. .drt_config.json 的 url     → 仅当探测不到时兜底（出厂默认值）
# 这样"本机跑着什么平台"永远优先于"包内写死的默认值"。
_DRT_URL_ENV = os.environ.get("PENTRACK_DRT_URL", "").strip()
_drt_cfg_url = ""
try:
    with open(_drt_cfg_path, "r", encoding="utf-8") as _f:
        _drt_cfg_url = str((json.load(_f).get("url") or "")).strip()
except Exception:
    pass

if _DRT_URL_ENV:
    _DRT_URL = _DRT_URL_ENV.rstrip("/")
    _drt_config_origin = "环境变量 PENTRACK_DRT_URL"
else:
    _drt_detected_url = None
    try:
        _drt_detected_url = _drt_resolve_platform_url()
    except Exception:
        _drt_detected_url = None
    if _drt_detected_url:
        _DRT_URL = _drt_detected_url.rstrip("/")
        _drt_config_origin = "本机探测(config.port.yaml/安装位置)"
    elif _drt_cfg_url:
        _DRT_URL = _drt_cfg_url.rstrip("/")
        _drt_config_origin = ".drt_config.json(兜底, 未探测到运行实例)"
    else:
        _drt_config_origin = "默认值(未探测到)"

_DRT_URL_EXPLICIT = bool(_DRT_URL_ENV)

# 双写同步状态（让"未同步"可见，不再纯静默）
_DRT_SYNC_LOG = []
_DRT_SYNC_LOG_MAX = 200


def _drt_note(ok, channel, detail=""):
    """记录一次双写结果。不抛异常 —— 记录本身绝不能影响落库。"""
    try:
        _DRT_SYNC_LOG.append({
            "t": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "ok": bool(ok),
            "channel": channel,
            "detail": str(detail)[:300],
            "project": "",
            "url": _DRT_URL,
        })
        del _DRT_SYNC_LOG[:-_DRT_SYNC_LOG_MAX]
    except Exception:
        pass


def drt_sync_status():
    """供 MCP 工具/自检调用：返回双写状态摘要（含未同步条数）。"""
    fails = [x for x in _DRT_SYNC_LOG if not x["ok"]]
    return {
        "url": _DRT_URL,
        "url_origin": _drt_config_origin,
        "platform_db": _DRT_PLATFORM_DB,
        "platform_db_exists": bool(_DRT_PLATFORM_DB and os.path.exists(_DRT_PLATFORM_DB)),
        "has_credentials": bool(_DRT_PASSWORD or _DRT_TOKEN),
        "total": len(_DRT_SYNC_LOG),
        "failed": len(fails),
        "recent_failures": fails[-5:],
    }

_drt_auth = {"token": _DRT_TOKEN, "expires": 0.0}


def _drt_login():
    # P2-9: 配置了 token（如 PdsTz 写入的短时服务 token）时优先直接使用，不再走口令登录覆盖
    if _drt_auth["expires"] >= time.time():
        return
    if _drt_auth.get("token"):
        _drt_auth["expires"] = time.time() + 6 * 3600
        return
    if not _DRT_PASSWORD:
        return
    try:
        req = urllib.request.Request(
            _DRT_URL + "/api/auth/login",
            data=json.dumps({"username": _DRT_USER, "password": _DRT_PASSWORD}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        if d.get("token"):
            _drt_auth["token"] = d["token"]
            _drt_auth["expires"] = time.time() + 6 * 3600
    except Exception:
        pass


def _drt_request(method, path, body=None):
    _drt_login()
    headers = {"Authorization": "Bearer " + _drt_auth["token"]}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(_DRT_URL + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=6) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


_drt_project_map = {}
_drt_map_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".drt_project_map.json")


def _drt_load_map():
    try:
        with open(_drt_map_file, "r", encoding="utf-8") as f:
            _drt_project_map.update(json.load(f))
    except Exception:
        pass


def _drt_save_map():
    try:
        with open(_drt_map_file, "w", encoding="utf-8") as f:
            json.dump(_drt_project_map, f, ensure_ascii=False)
    except Exception:
        pass


# ── DB fallback 门控（2026-09-12 新增）──────────────────────────────────
# 为什么需要门控：DB fallback 是"平台 API 不可达时直插平台 DB 建项目"的兜底。
# 它在本机场景有意义（平台就在本机，DB 就是平台的库）。
# 但在**异地部署**下有害：API 不可达通常意味着平台根本不在本机，
# 此时"写本机 DB"写进的是一个没有意义的文件（幽灵库的异地版），
# 会让"平台断了"看起来像"同步成功" —— 这比直接失败更危险。
#
# 判定：显式配了非本机 url ⇒ 视为异地 ⇒ 禁用；未显式配 ⇒ 本机场景 ⇒ 允许。
# 可用 PENTRACK_DRT_ALLOW_DB_FALLBACK 强制覆盖（1/0, true/false, yes/no）。
def _drt_allow_db_fallback():
    env = os.environ.get("PENTRACK_DRT_ALLOW_DB_FALLBACK", "").strip().lower()
    if env in ("1", "true", "yes", "on"):
        return True
    if env in ("0", "false", "no", "off"):
        return False
    # 自动判定：显式配置的 url 指向非本机 ⇒ 异地
    u = (_DRT_URL or "").lower()
    if any(h in u for h in ("127.0.0.1", "localhost", "::1")):
        return True
    if u:
        return False
    return True


def _drt_create_project_db_fallback(name):
    """平台 API 不可达时直插平台 DB 创建项目（连带字符 UUID, 幂等按名称查重）。

    纯 12 位 hex（查不到 pentrack 项目名的悬空 ID）直接拒绝, 防止垃圾项目。
    ⚠️ 异地部署下本函数默认被 _drt_allow_db_fallback() 禁用 —— 见其注释。
    """
    try:
        if not name or re.match(r"^[0-9a-f]{12}$", name):
            return ""
        if not _drt_allow_db_fallback():
            return ""
        if not _DRT_PLATFORM_DB or not os.path.exists(_DRT_PLATFORM_DB):
            return ""
        db = sqlite3.connect(_DRT_PLATFORM_DB, timeout=30)
        try:
            row = db.execute("SELECT id FROM projects WHERE name=?", (name,)).fetchone()
            if row:
                pid = row[0]
            else:
                pid = str(uuid.uuid4())
                now = time.strftime("%Y-%m-%d %H:%M:%S")
                db.execute(
                    "INSERT INTO projects (id, name, description, scope_json, status, pinned, created_at, updated_at, owner_user_id) VALUES (?,?,?,?,?,?,?,?,?)",
                    (pid, name, "pentrack 双写自动创建(DB fallback)", "{}", "active", 0, now, now, "admin"))
                db.commit()
            _drt_project_map[name] = pid
            _drt_save_map()
            return pid
        finally:
            db.close()
    except Exception:
        return ""


def _drt_project_id(pentrack_project):
    """pentrack 项目名 -> 平台 project_id: 同名复用, 无同名项目则**自动创建**
    (2026-08-12 用户明确: 资产必须按项目入库, 不绑定就创建项目)。
    映射缓存 .drt_project_map.json 防重复创建。
    2026-08-12 修复: 传入 12 位 ID 时先查 pentrack 库解析成项目名 —
    禁止拿 ID 当平台项目名(曾生成 2bf4c660a093 这类垃圾项目)。"""
    if not pentrack_project:
        # ── 2026-09-19 修复: 空 project_id 必须回退当前项目 ──────────────
        #
        # 症状（客户实报）：三条落库全返回
        #   `_drt_sync: "failed: 平台项目创建失败(API不可达)"`
        # 而**平台其实是好的**（实测 /api/auth/login 返回 HTTP 200）。
        #
        # 根因：常规用法是"一个会话 = 一个项目"，落库时**不传 project_id**
        # （`services.resolve_project(None)` 会自动回退当前项目）。
        # 但 6 个双写钩子写的是
        #     `pid = _drt_project_id(project_id)   # 回退逻辑在 _drt_project_id 内部（含"当前项目"兜底）`
        # 空值被**短路**成 ""，随即命中
        #     `if not pid: result["_drt_sync"] = "failed: 平台项目创建失败(API不可达)"`
        # ⇒ 报错文案把"没传 project_id"误诊成"平台挂了"，
        #   排查方向被带偏到查端口/地址（客户反馈里正是这么写的）。
        #
        # 修法：这里补回退，与 `services.resolve_project(None)` 行为对齐。
        # 两级兜底：① 当前项目（svc.project_current）② 库里唯一的活跃项目。
        try:
            _cur = svc.project_current()
            pentrack_project = str((_cur or {}).get("id") or "") if isinstance(_cur, dict) \
                else str(_cur or "")
        except Exception:
            pentrack_project = ""
        if not pentrack_project:
            # 兜底：单项目作业场景（只有一个项目时用它，避免又变成"不可达"假报错）
            try:
                _conn = db.get_conn()
                _rows = _conn.execute(
                    "SELECT id FROM projects ORDER BY updated_at DESC LIMIT 2").fetchall()
                _conn.close()
                if len(_rows) == 1 and _rows[0] and _rows[0][0]:
                    pentrack_project = str(_rows[0][0])
            except Exception:
                pass
        if not pentrack_project:
            return ""
    name = pentrack_project
    if re.match(r"^[0-9a-f]{12}$", pentrack_project):
        try:
            conn = db.get_conn()
            row = conn.execute("SELECT name FROM projects WHERE id=?", (pentrack_project,)).fetchone()
            conn.close()
            if row and row[0]:
                name = row[0]
        except Exception:
            pass
    if not _drt_project_map:
        _drt_load_map()
    if name in _drt_project_map:
        return _drt_project_map[name]
    pid = ""
    api_ok = False
    try:
        d = _drt_request("GET", "/api/projects")
        api_ok = True
        for p in (d.get("projects") or []):
            if p.get("name") == name:
                pid = p.get("id", "")
                break
        if not pid:
            try:
                d2 = _drt_request("POST", "/api/projects",
                                  {"name": name, "description": "pentrack 双写自动创建"})
                pid = (d2.get("project") or d2).get("id", "")
            except Exception:
                pid = ""
        if pid:
            _drt_project_map[name] = pid
            _drt_save_map()
    except Exception:
        pass
    # API 不可达时才考虑 DB fallback；异地部署下该 fallback 被门控禁用
    # （详见 _drt_allow_db_fallback 注释：异地写本机 DB = 写进幽灵库）
    if not pid and not api_ok:
        pid = _drt_create_project_db_fallback(name)
    return pid


def _drt_int(v):
    """port 字符串转 int(平台 Asset.Port 是 int, 字符串会 400)。"""
    try:
        return int(v or 0)
    except (ValueError, TypeError):
        return 0


def _drt_clean_asset(a):
    """把 pentrack 资产规范成平台可接受的字段(平台 normalizeAsset 会把 URL 型
    host 的 hostname 填进 domain, IP 型 hostname 过不了域名校验 -> 400):
    - host 剥 scheme、拆 :port; IP 一律进 ip 字段; 端口进 port(int)"""
    item = {"host": "", "domain": "", "ip": "", "port": 0,
            "service": "", "source": "pentrack"}
    h = str(a.get("host") or "").strip()
    if "://" in h:
        h = h.split("://", 1)[1].split("/", 1)[0]
    if h.count(":") == 1:
        hp, _, hp2 = h.rpartition(":")
        if hp2.isdigit():
            item["port"] = int(hp2)
            h = hp
    d = str(a.get("domain") or "").strip()
    ip = str(a.get("ip") or "").strip()
    if not ip and h:
        if re.match(r"^[\d.]+$", h) or ":" in h:
            ip = h
            h = ""
    item["host"] = h
    item["domain"] = d
    item["ip"] = ip
    if not item["port"]:
        item["port"] = _drt_int(a.get("port"))
    item["service"] = str(a.get("service") or "")
    item["source"] = str(a.get("source") or "") or "pentrack"
    return item


def _drt_sync_assets(project_id, assets, result):
    """资产双写到平台 /api/assets/import(仅新增项); 无凭据/失败静默。"""
    if (not _DRT_PASSWORD and not _DRT_TOKEN) or not assets or not isinstance(result, dict):
        if isinstance(result, dict):
            result["_drt_sync"] = "skipped: 无平台凭据(.drt_config.json 未配 password/token)"
        return
    added = result.get("added")
    if added is None:
        # asset_add 单条: duplicated=False 视为新增
        added = 0 if result.get("duplicated") else 1
    if not added:
        return
    try:
        pid = _drt_project_id(project_id)   # 回退逻辑在 _drt_project_id 内部（含"当前项目"兜底）
        items = []
        for a in assets:
            if not isinstance(a, dict):
                continue
            item = _drt_clean_asset(a)
            if pid:
                item["project_id"] = pid
            items.append(item)
        if items:
            _drt_request("POST", "/api/assets/import", {"assets": items})
    except Exception:
        pass


def _drt_sync_fact(project_id, fact, result):
    """事实双写到平台 project_facts 表 (POST /api/projects/:id/facts);
    无凭据/失败静默。2026-08-12: 纯转发模式下平台 AI 无 upsert_project_fact
    工具, pentrack fact_add 是唯一落库口, 必须双写平台黑板。"""
    # ── 返回值约定（2026-09-12 新增）────────────────────────────────────
    # True        写入成功
    # "skip: ..." 未满足前置条件（无凭据 / 无 pid / fact_key 非法）
    # "fail: ..." 实际失败（HTTP 异常 / 平台拒绝）
    # 为什么要返回值：本函数原先是**完全静默**的，复用它的调用方
    # （如漏洞 facts 通道）无法判断成败 —— 会误报"同步成功"。
    if (not _DRT_PASSWORD and not _DRT_TOKEN) or not fact or not isinstance(result, dict):
        if isinstance(result, dict):
            result["_drt_sync"] = "skipped: 无平台凭据(.drt_config.json 未配 password/token)"
        return "skip: 无平台凭据或无 fact"
    try:
        pid = _drt_project_id(project_id)   # 回退逻辑在 _drt_project_id 内部（含"当前项目"兜底）
        if not pid:
            # ⚠️ 文案必须**区分病因**（2026-09-19）：
            # 旧文案统一写 "平台项目创建失败(API不可达)"，
            # 但 pid 为空的原因和"平台不可达"完全无关 ——
            # 客户据此去查端口/地址，方向被带偏。
            # 现在按真实原因分流，并给出可操作提示。
            _hint = ("未指定 project_id 且未能回退到当前项目："
                     "请先用 pentrack project_create / project_select 建立或选择项目，"
                     "或在调用时显式传 project_id")
            if not project_id:
                if isinstance(result, dict):
                    result["_drt_sync"] = "skipped: 无项目上下文（%s）" % _hint
                return "skip: 无项目上下文"
            if isinstance(result, dict):
                result["_drt_sync"] = (
                    "failed: 项目 '%s' 无法在平台解析/创建（平台 %s）——"
                    "若平台地址或凭据有误请查 .drt_config.json / PENTRACK_DRT_URL"
                    % (str(project_id)[:60], _DRT_URL)
                )
            return "fail: 项目无法在平台解析/创建"
        fk = str(fact.get("fact_key") or "")
        if not fk or not re.match(r"^[A-Za-z0-9]", fk):
            if isinstance(result, dict):
                result["_drt_sync"] = "skipped: fact_key 非字母数字开头(平台约束)"
            return "skip: fact_key 非字母数字开头"  # 平台 fact_key 约束: 字母数字开头
        item = {
            "fact_key": fk,
            "category": str(fact.get("category") or "note"),
            "summary": str(fact.get("summary") or ""),
            "body": str(fact.get("body") or ""),
            "confidence": str(fact.get("confidence") or "tentative"),
        }
        # ⚠️ 必须捕获 _drt_request 的异常并**显式返回** ——
        # 原实现吞掉异常，调用方无从判断，是"假成功"的根源。
        _drt_request("POST", "/api/projects/%s/facts" % pid, item)
        if isinstance(result, dict):
            result["_drt_sync"] = "ok: project=%s fact_key=%s" % (pid, fk)
        return True
    except Exception as e:
        if isinstance(result, dict):
            result["_drt_sync"] = "failed: %s" % str(e)[:150]
        return "fail: %s" % str(e)[:150]


def _drt_sync_fact_edge(project_id, edge, result):
    """事实边双写到平台 project_fact_edges 表 (POST /api/projects/:id/fact-edges)。
    2026-08-12: 纯转发模式下平台 AI 无平台工具, pentrack fact_edge 是唯一连边口。"""
    if (not _DRT_PASSWORD and not _DRT_TOKEN) or not edge or not isinstance(result, dict):
        return
    try:
        pid = _drt_project_id(project_id)   # 回退逻辑在 _drt_project_id 内部（含"当前项目"兜底）
        if not pid:
            return
        sk = str(edge.get("source_key") or "")
        tk = str(edge.get("target_key") or "")
        et = str(edge.get("edge_type") or "related")
        if not sk or not tk or sk == tk:
            return  # 平台禁止自指边
        item = {
            "source_fact_key": sk,
            "target_fact_key": tk,
            "edge_type": et,
            "confidence": "high",
        }
        _drt_request("POST", "/api/projects/%s/fact-edges" % pid, item)
    except Exception:
        pass


# 攻击链边类型 -> 平台 fact-edge 白名单映射 (2026-08-12)
_DRT_EDGE_TYPE_MAP = {
    "exploit": "exploits",
    "exploits": "exploits",
    "pivot": "enables",
    "step": "leads_to",
    "leads_to": "leads_to",
    "enables": "enables",
    "depends_on": "depends_on",
    "contains": "contains",
    "part_of": "part_of",
    "supports": "supports",
    "related": "related",
    "uses": "uses",
    "parent": "parent",
    "child": "child",
    "discovered_on": "discovered_on",
}


def _drt_slug_key(name, prefix="chain"):
    """节点名 -> 平台 fact_key (仅字母数字 . _ / - 且字母数字开头)"""
    s = re.sub(r"[^a-z0-9._/-]+", "-", str(name or "").lower()).strip("-.")
    s = re.sub(r"[-]{2,}", "-", s)
    if not s or not s[0].isalnum():
        s = "n" + s
    if len(s) > 100:
        s = s[:100].rstrip("-.")
    return "%s/%s" % (prefix, s)


def _drt_sync_chain_node(project_id, node, result):
    """攻击链节点双写到平台 project_facts (category=chain, fact_key=chain/<slug>)。"""
    if (not _DRT_PASSWORD and not _DRT_TOKEN) or not node or not isinstance(result, dict):
        return
    try:
        pid = _drt_project_id(project_id)   # 回退逻辑在 _drt_project_id 内部（含"当前项目"兜底）
        if not pid:
            return
        name = str(node.get("node_name") or "")
        if not name:
            return
        fk = _drt_slug_key(name)
        item = {
            "fact_key": fk,
            "category": "chain",
            "summary": name,
            "body": str(node.get("metadata_json") or "{}"),
            "confidence": "confirmed",
        }
        _drt_request("POST", "/api/projects/%s/facts" % pid, item)
    except Exception:
        pass


def _drt_sync_chain_edge(project_id, edge, result):
    """攻击链边双写到平台 project_fact_edges (边类型映射到平台白名单)。"""
    if (not _DRT_PASSWORD and not _DRT_TOKEN) or not edge or not isinstance(result, dict):
        return
    try:
        pid = _drt_project_id(project_id)   # 回退逻辑在 _drt_project_id 内部（含"当前项目"兜底）
        if not pid:
            return
        sk = _drt_slug_key(edge.get("source_node") or "")
        tk = _drt_slug_key(edge.get("target_node") or "")
        if not sk or not tk or sk == tk:
            return
        raw = str(edge.get("edge_type") or "step").lower()
        et = _DRT_EDGE_TYPE_MAP.get(raw, "leads_to")
        item = {"source_fact_key": sk, "target_fact_key": tk, "edge_type": et, "confidence": "confirmed"}
        _drt_request("POST", "/api/projects/%s/fact-edges" % pid, item)
    except Exception:
        pass


# ==== 漏洞双写 (2026-08-17 修复, 2026-08-31 自愈升级) ====
# tool_vuln_add 曾无双写钩子: 漏洞只落本地 pentrack.db, 平台漏洞管理页缺失
# (2026-08-17 凌晨 4 条靠 platform-vuln record_vulnerability 手工补)。
# 平台无漏洞写 HTTP API, 直写平台 DB(与 platform-vuln MCP 同款逻辑)。
#
# 2026-08-31 自愈升级: 旧版硬编码 `_DRT_PLATFORM_DB` 指向一台已不运行的旧平台路径
# (C:\baidunetdiskdownload\V3\... 或 <DRT_ROOT> 而当前真实平台是
# DRT Lite 桌面版(drt-lite.exe), DB 在不同目录 → 漏洞静默落入"幽灵库", DRT Lite 平台
# vulnerabilities 表永远为空。改为运行态探测: env PLATFORM_DB > 运行中 drt-lite/desredteam
# 进程目录 > 已知 DRT Lite 便携包目录 > 兜底旧路径。保证直写 DB 一定命中当前真实平台。


# ── 画板镜像桥接（2026-09-12）──────────────────────────────────
# pentrack 写入成功后，把同一份数据镜像进画板库 u_pentest_*，
# 使「独立页（画板/资产/漏洞）」与「DRT 模式页」看到同一批数据。
# 失败绝不影响主写入：异常被吞、原因写进 result['_canvas_sync']。
try:
    from core import canvas_bridge as _canvas
except Exception:
    _canvas = None


def _drt_resolve_platform_db():
    """自愈: 探测当前真实运行的 DesRedTeam/DRT Lite 平台 DB 路径。
    返回存在的 conversations.db 路径, 找不到返回 (env 或旧路径兜底)。"""
    # 1. env PLATFORM_DB 最高优先(显式指定)
    env_db = os.environ.get("PLATFORM_DB", "").strip()
    if env_db and os.path.exists(env_db):
        return env_db
    # 2. 候选目录逐个找 data\conversations.db（env → 已知安装位置 → 进程表 exe 目录）
    for _d in _drt_candidate_dirs():
        for cand in (
            os.path.join(_d, "data", "conversations.db"),
            os.path.normpath(os.path.join(_d, "..", "data", "conversations.db")),
        ):
            if os.path.exists(cand):
                return cand
    # 4. 兜底已移除（2026-09-12 修复）
    #
    # 原实现在这里硬编码两条路径（含一条百度网盘路径 + 幽灵库
    # `...\desredteam\data\conversations.db`），**找不到就返回其中一条**。
    # 异地部署后果：路径必不存在，而"往不存在的路径写"不会报错 ——
    # 漏洞静默丢失，本地画板却显示正常。
    #
    # 现改为：探测不到就返回 None，**由调用方显式处理**（报错 / 进 pending）。
    # 显式配置（env PLATFORM_DB）仍为最高优先，且要求文件真实存在。
    if env_db:
        return env_db if os.path.exists(env_db) else None
    return None


_DRT_PLATFORM_DB = _drt_resolve_platform_db()
_DRT_VULN_OWNER = "admin"


def _drt_vuln_fact_key(title, severity):
    """由 severity + title 派生稳定的平台 fact_key（幂等 upsert 用）。

    平台 fact_key 约束: ^[A-Za-z0-9][A-Za-z0-9._/-]*$
    中文标题会被清洗成 '-'，因此追加 title 的 md5 前 8 位保证唯一 ——
    否则不同中文标题会清洗成同一个 key，平台 UNIQUE(project_id, fact_key)
    upsert 互相覆盖，漏洞丢失。
    """
    import hashlib as _hl
    base = re.sub(r"[^a-zA-Z0-9._/-]+", "-", str(title or "")).strip("-.")
    base = re.sub(r"[-]{2,}", "-", base)
    if not base or not base[0].isalnum():
        base = "v" + base
    h = _hl.md5(str(title or "").encode("utf-8")).hexdigest()[:8]
    sev = re.sub(r"[^a-zA-Z0-9]+", "", str(severity or "medium")).lower() or "medium"
    key = "vuln/%s/%s-%s" % (sev, base[:60].rstrip("-."), h)
    return key[:100].rstrip("-.")


def _drt_sync_vuln(project_id, args, result):
    """漏洞双写到平台 —— **facts 通道优先，DB 通道仅本机兜底**。

    ── 为什么要双通道（2026-09-12）──────────────────────────────────────────
    原实现只直写平台 sqlite。异地部署下平台 DB 不在本机 ⇒
    `os.path.exists(_DRT_PLATFORM_DB)` 为假 ⇒ **静默 return**，
    本地画板正常、平台空白、AI 毫无感知 —— 这是"写库失败影响体验"的真实形态。

    现改为：
      通道 A（优先）: 复用已验证的 `_drt_sync_fact` HTTP 通路，把漏洞写成
                     category=vuln 的 fact。**异地唯一可用通道**，
                     信息全字段保留在 body 里，数据不丢。
      通道 B（兜底）: 原 DB 直写，受 `_drt_allow_db_fallback()` 门控
                     （异地自动禁用：写本机 DB = 写进幽灵库）。

    无论成败都回写 `result["_drt_sync"]`，让"没同步"无法被忽略。
    """
    if not isinstance(result, dict) or not args:
        return
    if not _DRT_PASSWORD and not _DRT_TOKEN:
        result["_drt_sync"] = "skipped: 无平台凭据(.drt_config.json 未配 password/token)"
        return

    title = str(args.get("title") or "").strip()
    if not title:
        result["_drt_sync"] = "skipped: 无 title"
        return

    severity = str(args.get("severity") or "medium")
    pid = ""
    try:
        pid = _drt_project_id(project_id)   # 回退逻辑在 _drt_project_id 内部（含"当前项目"兜底）
    except Exception as e:
        result["_drt_sync"] = "failed: 平台项目解析异常 %s" % str(e)[:120]
        return

    # ── 通道 A：facts（HTTP，异地可用）──────────────────────────────────
    fk = _drt_vuln_fact_key(title, severity)
    fact = {
        "project_id": project_id,
        "fact_key": fk,
        "category": "vuln",
        "confidence": "high",
        "summary": "[%s] %s" % (severity, title[:120]),
        "body": json.dumps({
            "title": title,
            "severity": severity,
            "vulnerability_type": str(args.get("vulnerability_type") or ""),
            "target": str(args.get("target") or ""),
            "status": str(args.get("status") or "open"),
            "preconditions": str(args.get("preconditions") or ""),
            "reproduction_steps": str(args.get("reproduction_steps") or ""),
            "evidence": str(args.get("evidence") or ""),
            "impact": str(args.get("impact") or ""),
            "recommendation": str(args.get("recommendation") or ""),
        }, ensure_ascii=False),
        "source": "pentrack/vuln_add",
    }
    if pid:
        fact["project_id"] = pid
    # ⚠️ 必须按**返回值**判定（2026-09-12）：
    # `_drt_sync_fact` 不抛异常（内部吞掉），用 try/except 会**误报 ok** ——
    # 那比原来的"静默"更糟：静默只是没消息，误报是假消息。
    probe = {}
    fact_ret = _drt_sync_fact(project_id, fact, probe)
    if fact_ret is True:
        result["_drt_sync"] = "ok: 平台同步(facts通道) project=%s vuln_key=%s" % (pid or "-", fk)
        return
    http_err = str(fact_ret or probe.get("_drt_sync") or "未知")[:150]
    if not pid:
        result["_drt_sync"] = "failed: 平台项目创建失败(API不可达) %s" % http_err
        return

    # ── 通道 B：DB 直写（仅本机；异地被门控禁用）──────────────────────
    if not _drt_allow_db_fallback():
        result["_drt_sync"] = (
            "failed: facts通道未确认 + DB通道在异地被禁用"
            "(PENTRACK_DRT_ALLOW_DB_FALLBACK=1 可强制) %s" % http_err
        )
        return
    if not _DRT_PLATFORM_DB or not os.path.exists(_DRT_PLATFORM_DB):
        result["_drt_sync"] = "failed: 平台DB不存在 %s" % (_DRT_PLATFORM_DB or "(未解析到)")
        return
    try:
        db = sqlite3.connect(_DRT_PLATFORM_DB, timeout=30)
        try:
            dup = db.execute(
                "SELECT id FROM vulnerabilities WHERE project_id=? AND title=? LIMIT 1",
                (pid, title)).fetchone()
            if dup:
                result["_drt_sync"] = "ok: 平台已存在(幂等跳过, DB通道) project=%s" % pid
                return
            vid = uuid.uuid4().hex
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            db.execute(
                """INSERT INTO vulnerabilities
                   (id, conversation_id, conversation_tag, task_tag, title, description, severity, status,
                    vulnerability_type, target, preconditions, reproduction_steps, evidence, impact,
                    recommendation, retest_notes, created_at, updated_at, project_id, owner_user_id)
                   VALUES (?, '', '', '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (vid, title, str(args.get("description") or ""),
                 severity, str(args.get("status") or "open"),
                 str(args.get("vulnerability_type") or ""), str(args.get("target") or ""),
                 str(args.get("preconditions") or ""), str(args.get("reproduction_steps") or ""),
                 str(args.get("evidence") or ""), str(args.get("impact") or ""),
                 "", "", now, now, pid, _DRT_VULN_OWNER))
            db.commit()
        finally:
            db.close()
        result["_drt_sync"] = "ok: 平台同步(DB通道) project=%s" % pid
    except Exception as e:
        result["_drt_sync"] = "failed: %s" % str(e)[:150]


import datetime

# 保证 import core 可用
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import db
from core import services as svc


def _now_ts():
    """文件时间戳用,避免与 db.now() 格式混淆"""
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


# --- 工具实现(全部转发 services, 薄封装) ----------------------------------

def tool_project_create(args):
    """创建项目(自动设为当前项目)"""
    result = svc.project_create(args.get("name") or "", args.get("target") or "")
    # 2026-08-31 自愈修复("项目入库失败"根因):
    # 旧版 project_create 无任何 _drt_* 双写钩子 → 平台项目永远不建(平台靠后续
    # fact/asset/vuln 的 _drt_project_id 才自动建)。补: 落 pentrack 后立即调
    # _drt_project_id(result.id) 在平台创建同名项目, 使"项目入库"一步到位。
    # target 名(如域名/IP)也顺势带进 project 动态, 便于平台项目可读; 失败静默。
    try:
        pid = (result or {}).get("id") or result.get("project_id") if isinstance(result, dict) else None
        if pid:
            _drt_project_id(pid)
    except Exception:
        pass
    return result


def tool_project_list(args):
    return svc.project_list()


def tool_project_select(args):
    return svc.project_select(args.get("project_id") or "")


def tool_project_current(args):
    return svc.project_current()


def tool_project_delete(args):
    """级联删除项目(含全部关联数据);若为当前项目则清空记忆"""
    return svc.project_delete(args.get("project_id") or None)


def tool_project_export(args):
    """导出项目全量数据为 dict(备份/迁移)"""
    return svc.project_export(args.get("project_id") or None)


def tool_project_import(args):
    """导入 export 的 JSON 字符串,重建项目;重名自动加后缀"""
    raw = args.get("json_data") or ""
    try:
        data = json.loads(raw) if isinstance(raw, str) else raw
    except Exception:
        raise ValueError("json_data 不是合法 JSON")
    return svc.project_import(data, args.get("new_name") or None)


def tool_fact_add(args):
    result = svc.fact_add(
        args.get("project_id"), args.get("fact_key") or "",
        args.get("category") or "general", args.get("summary") or "",
        args.get("body") or "", args.get("confidence") or "medium",
        args.get("source") or "")
    # DesRedTeam 双写: result 捕获后、return 前调用(勿挪到 finally 后=死代码)
    try:
        _drt_sync_fact(args.get("project_id"), args, result)
    except Exception:
        pass
    # 镜像到画板库（独立页数据源）——失败不影响主写入
    try:
        if _canvas is not None:
            result["_canvas_sync"] = _canvas.mirror_fact(args.get("project_id"), result)
    except Exception:
        pass
    return result


def tool_fact_list(args):
    return svc.fact_list(args.get("project_id"), args.get("key") or None)


def tool_fact_search(args):
    return svc.fact_search(args.get("project_id"), args.get("keyword") or "",
                           args.get("limit") or 50)


def tool_fact_graph(args):
    return svc.fact_graph(args.get("project_id"))


def tool_fact_edge(args):
    result = svc.fact_edge(args.get("project_id"), args.get("source_key") or "",
                           args.get("target_key") or "",
                           args.get("edge_type") or "related")
    # DesRedTeam 双写: result 捕获后、return 前调用
    try:
        _drt_sync_fact_edge(args.get("project_id"), args, result)
    except Exception:
        pass
    return result


def tool_asset_add(args):
    project_id = args.get("project_id")
    asset = {
        "host": args.get("host") or "", "domain": args.get("domain") or "",
        "ip": args.get("ip") or "", "port": args.get("port") or "",
        "service": args.get("service") or "", "source": args.get("source") or "",
    }
    result = svc.asset_add(
        project_id, asset["host"], asset["domain"], asset["ip"],
        asset["port"], asset["service"], asset["source"])
    # DesRedTeam 双写: result 捕获后、return 前调用(勿挪到 finally 后=死代码)
    try:
        _drt_sync_assets(project_id, [asset], result)
    except Exception:
        pass
    # 镜像到画板库（独立页数据源）——失败不影响主写入
    try:
        if _canvas is not None:
            result["_canvas_sync"] = _canvas.mirror_asset(args.get("project_id"), args)
    except Exception:
        pass
    return result


def tool_asset_list(args):
    return svc.asset_list(args.get("project_id"))


def tool_asset_delete(args):
    return svc.asset_delete(args.get("project_id"), args.get("asset_id") or "")


def tool_asset_batch_add(args):
    project_id = args.get("project_id")
    assets = args.get("assets") or []
    result = svc.asset_batch_add(project_id, assets)
    # DesRedTeam 双写: result 捕获后、return 前调用(勿挪到 finally 后=死代码)
    try:
        _drt_sync_assets(project_id, assets, result)
    except Exception:
        pass
    # 镜像到画板库（独立页数据源）——失败不影响主写入
    try:
        if _canvas is not None:
            result["_canvas_sync"] = "; ".join(_canvas.mirror_asset(args.get("project_id"), a) for a in (args.get("assets") or []))[:400]
    except Exception:
        pass
    return result


def tool_vuln_add(args):
    result = svc.vuln_add(
        args.get("project_id"), args.get("title") or "",
        args.get("target") or "", args.get("severity") or "medium",
        args.get("vulnerability_type") or "", args.get("preconditions") or "",
        args.get("reproduction_steps") or "", args.get("evidence") or "",
        args.get("impact") or "", args.get("status") or "open")
    # DesRedTeam 双写: result 捕获后、return 前调用(勿挪到 finally 后=死代码)
    try:
        _drt_sync_vuln(args.get("project_id"), args, result)
    except Exception:
        pass
    # 镜像到画板库（独立页数据源）——失败不影响主写入
    try:
        if _canvas is not None:
            result["_canvas_sync"] = _canvas.mirror_finding(args.get("project_id"), args)
    except Exception:
        pass
    return result


def tool_vuln_list(args):
    return svc.vuln_list(args.get("project_id"), args.get("severity") or None)


def tool_vuln_delete(args):
    return svc.vuln_delete(args.get("project_id"), args.get("vuln_id") or "")


def tool_chain_node(args):
    result = svc.chain_node(
        args.get("project_id"), args.get("node_name") or "",
        args.get("node_type") or "info", args.get("risk_score") or 0,
        args.get("metadata_json") or "{}")
    # DesRedTeam 双写: result 捕获后、return 前调用
    try:
        _drt_sync_chain_node(args.get("project_id"), args, result)
    except Exception:
        pass
    return result


def tool_chain_edge(args):
    result = svc.chain_edge(
        args.get("project_id"), args.get("source_node") or "",
        args.get("target_node") or "", args.get("edge_type") or "step",
        args.get("weight") or 1)
    # DesRedTeam 双写: result 捕获后、return 前调用
    try:
        _drt_sync_chain_edge(args.get("project_id"), args, result)
    except Exception:
        pass
    return result


def tool_chain_list(args):
    return svc.chain_list(args.get("project_id"))


def tool_artifact_link(args):
    return svc.artifact_link(
        args.get("project_id"), args.get("file_path") or "",
        args.get("description") or "", args.get("conversation_id") or "")


def tool_artifact_list(args):
    return svc.artifact_list(args.get("project_id"))


def tool_report_generate(args):
    """生成 markdown 报告(template: full/simple)"""
    md, path = svc.report_generate(args.get("project_id"),
                                   args.get("template") or "full",
                                   args.get("out_path") or None)
    return {"report": md, "path": path}


# --- 工具定义(JSON Schema 简版) -------------------------------------------

def _props(desc_map):
    """desc_map: {字段名: 描述} -> JSON Schema properties"""
    return {k: {"type": "string", "description": v} for k, v in desc_map.items()}


TOOLS = [
    {"name": "project_create",
     "description": "创建项目并设为当前项目",
     "inputSchema": {"type": "object",
                     "properties": _props({"name": "项目名称(必填)", "target": "目标,如域名/IP"}),
                     "required": ["name"]}},
    {"name": "project_list",
     "description": "列出全部项目",
     "inputSchema": {"type": "object", "properties": _props({})}},
    {"name": "project_select",
     "description": "选择当前项目(后续工具缺省 project_id 时使用)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID(必填)"}),
                     "required": ["project_id"]}},
    {"name": "project_current",
     "description": "显示当前项目(无则 null)",
     "inputSchema": {"type": "object", "properties": _props({})}},
    {"name": "project_delete",
     "description": "级联删除项目及全部关联数据(事实/资产/漏洞/攻击链/产物)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目"})}},
    {"name": "project_export",
     "description": "导出项目全量数据为 JSON 对象(备份/迁移)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目"})}},
    {"name": "project_import",
     "description": "导入 project_export 的 JSON(字符串),重建项目;重名自动加后缀",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "json_data": "export 返回的 JSON 字符串(必填)",
                         "new_name": "可选: 覆盖导入后的项目名"}),
                     "required": ["json_data"]}},
    {"name": "fact_add",
     "description": "添加事实(图谱节点)",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "fact_key": "事实键(必填)",
                         "category": "分类,默认 general",
                         "summary": "摘要",
                         "body": "详情",
                         "confidence": "high/medium/low,默认 medium",
                         "source": "来源"}),
                     "required": ["fact_key"]}},
    {"name": "fact_list",
     "description": "列出项目事实(可按 fact_key 过滤)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目",
                                           "key": "按事实键过滤"})}},
    {"name": "fact_search",
     "description": "关键词搜索事实(fact_key/category/summary/body/source 模糊匹配)",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "keyword": "搜索关键词(必填)",
                         "limit": "返回上限,默认50,最大200"}),
                     "required": ["keyword"]}},
    {"name": "fact_graph",
     "description": "事实图谱:nodes=事实键列表,edges=事实边",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目"})}},
    {"name": "fact_edge",
     "description": "为两个事实键建边",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "source_key": "源事实键(必填)",
                         "target_key": "目标事实键(必填)",
                         "edge_type": "related/parent/child/uses,默认 related"}),
                     "required": ["source_key", "target_key"]}},
    {"name": "asset_add",
     "description": "添加单条资产(host/domain/ip/port/service 全字段去重,重复返回 duplicated=true)。注意: 批量落库请用 asset_batch_add 一次提交, 不要逐条调用本工具(避免几十次工具调用)",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "host": "主机名", "domain": "域名", "ip": "IP",
                         "port": "端口", "service": "服务", "source": "来源"})}},
    {"name": "asset_list",
     "description": "列出项目资产",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目"})}},
    {"name": "asset_delete",
     "description": "按 id 删除资产(项目内)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目",
                                           "asset_id": "资产ID(必填, 来自 asset_list)"}),
                     "required": ["asset_id"]}},
    {"name": "asset_batch_add",
     "description": "批量添加资产(一次多条, 自动去重, 落库首选!), 返回 added/duplicated 统计。收集到资产一次性批量提交, 不要逐条 asset_add(避免几十次工具调用)",
     "inputSchema": {"type": "object",
                     "properties": {
                         "project_id": {"type": "string", "description": "项目ID,缺省用当前项目"},
                         "assets": {"type": "array", "description": "资产列表, 每项 {host,domain,ip,port,service,source}",
                                    "items": {"type": "object"}}},
                     "required": ["assets"]}},
    {"name": "vuln_add",
     "description": "添加漏洞",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "title": "漏洞标题(必填)",
                         "target": "受影响目标",
                         "severity": "critical/high/medium/low/info,默认 medium",
                         "vulnerability_type": "漏洞类型",
                         "preconditions": "前置条件",
                         "reproduction_steps": "复现步骤",
                         "evidence": "证据",
                         "impact": "影响",
                         "status": "open/fixed,默认 open"}),
                     "required": ["title"]}},
    {"name": "vuln_list",
     "description": "列出项目漏洞(可按 severity 过滤)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目",
                                           "severity": "按严重程度过滤"})}},
    {"name": "vuln_delete",
     "description": "按 id 删除漏洞(项目内)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目",
                                           "vuln_id": "漏洞ID(必填, 来自 vuln_list)"}),
                     "required": ["vuln_id"]}},
    {"name": "chain_node",
     "description": "添加攻击链节点",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "node_name": "节点名(必填)",
                         "node_type": "info/asset/vuln/webshell/c2/domain,默认 info",
                         "risk_score": "风险分 0-100",
                         "metadata_json": "附加元数据 JSON"}),
                     "required": ["node_name"]}},
    {"name": "chain_edge",
     "description": "添加攻击链边",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "source_node": "源节点(必填)",
                         "target_node": "目标节点(必填)",
                         "edge_type": "step/exploit/pivot,默认 step",
                         "weight": "权重 1-10"}),
                     "required": ["source_node", "target_node"]}},
    {"name": "chain_list",
     "description": "列出攻击链(节点+边)",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目"})}},
    {"name": "artifact_link",
     "description": "链接产物文件,自动计算 sha256 与大小",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "file_path": "本地文件绝对路径(必填)",
                         "description": "产物说明",
                         "conversation_id": "会话ID"}),
                     "required": ["file_path"]}},
    {"name": "artifact_list",
     "description": "列出项目产物",
     "inputSchema": {"type": "object",
                     "properties": _props({"project_id": "项目ID,缺省用当前项目"})}},
    {"name": "report_generate",
     "description": "生成项目 markdown 报告(full 完整版/simple 精简版,均含风险统计)",
     "inputSchema": {"type": "object",
                     "properties": _props({
                         "project_id": "项目ID,缺省用当前项目",
                         "template": "full(默认)/simple",
                         "out_path": "可选: 覆盖输出文件路径"})}},
]

HANDLERS = {
    "project_create": tool_project_create,
    "project_list": tool_project_list,
    "project_select": tool_project_select,
    "project_current": tool_project_current,
    "project_delete": tool_project_delete,
    "project_export": tool_project_export,
    "project_import": tool_project_import,
    "fact_add": tool_fact_add,
    "fact_list": tool_fact_list,
    "fact_search": tool_fact_search,
    "fact_graph": tool_fact_graph,
    "fact_edge": tool_fact_edge,
    "asset_add": tool_asset_add,
    "asset_list": tool_asset_list,
    "asset_delete": tool_asset_delete,
    "asset_batch_add": tool_asset_batch_add,
    "vuln_add": tool_vuln_add,
    "vuln_list": tool_vuln_list,
    "vuln_delete": tool_vuln_delete,
    "chain_node": tool_chain_node,
    "chain_edge": tool_chain_edge,
    "chain_list": tool_chain_list,
    "artifact_link": tool_artifact_link,
    "artifact_list": tool_artifact_list,
    "report_generate": tool_report_generate,
}


# --- MCP 协议层 ------------------------------------------------------------

def _send(obj):
    """newline-delimited JSON 输出(每行一条, 官方 mcp Python SDK 协议)。

    Hermes/Claude Code 等客户端(mcp.client.stdio)按 \n 分行后逐行
    model_validate_json, 不能发 Content-Length framing(2026-08-09 实测踩坑:
    发 CL framing 导致 Hermes 端 'Failed to parse JSONRPC message' 工具 0 注册)。
    输入侧 _read_message 仍双兼容(Content-Length framing 或裸行均可读)。
    """
    try:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        sys.stdout.buffer.write(body + b"\n")
        sys.stdout.buffer.flush()
    except Exception:
        try:
            print(json.dumps(obj, ensure_ascii=False), flush=True)
        except Exception:
            pass


def handle_message(msg):
    """处理单条 JSON-RPC 消息,单条出错不影响主循环"""
    if not isinstance(msg, dict):
        raise ValueError("消息必须是 JSON 对象")
    method = msg.get("method")
    msg_id = msg.get("id")

    # 通知(无 id): 全部忽略(含 notifications/initialized)
    if msg_id is None and "method" in msg:
        return

    if method == "initialize":
        _send({"jsonrpc": "2.0", "id": msg_id,
               "result": {"protocolVersion": "2024-11-05",
                          "capabilities": {"tools": {}},
                          "serverInfo": {"name": "pentrack", "version": "0.2.0"}}})
    elif method == "notifications/initialized":
        pass
    elif method == "ping":
        _send({"jsonrpc": "2.0", "id": msg_id, "result": {}})
    elif method == "tools/list":
        _send({"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        params = msg.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict):
            arguments = {}
        handler = HANDLERS.get(name)
        if handler is None:
            _send({"jsonrpc": "2.0", "id": msg_id,
                   "error": {"code": -32602, "message": "未知工具: %s" % name}})
            return
        try:
            result = handler(arguments)
            text = json.dumps(result, ensure_ascii=False)
            _send({"jsonrpc": "2.0", "id": msg_id,
                   "result": {"content": [{"type": "text", "text": text}], "isError": False}})
        except Exception as e:
            err_text = json.dumps({"error": str(e)}, ensure_ascii=False)
            _send({"jsonrpc": "2.0", "id": msg_id,
                   "result": {"content": [{"type": "text", "text": err_text}], "isError": True}})
    else:
        _send({"jsonrpc": "2.0", "id": msg_id,
               "error": {"code": -32601, "message": "Method not found: %s" % method}})


def _read_message():
    """读一条消息:优先 Content-Length framing(遗留兼容),兼容裸 JSON 行(主流客户端)。"""
    if sys.stdin.buffer is None:
        return None
    line = sys.stdin.buffer.readline()
    if not line:
        return None
    line = line.rstrip(b"\r\n")
    if line.startswith(b"Content-Length:"):
        try:
            n = int(line.split(b":", 1)[1].strip())
        except ValueError:
            return line.decode("utf-8", "replace")
        while True:
            h = sys.stdin.buffer.readline()
            if h in (b"\r\n", b"\n", b""):
                break
        body = b""
        while len(body) < n:
            chunk = sys.stdin.buffer.read(n - len(body))
            if not chunk:
                break
            body += chunk
        return body.decode("utf-8", "replace")
    return line.decode("utf-8", "replace")


def main():
    while True:
        text = _read_message()
        if text is None:
            break  # EOF
        line = text.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            _send({"jsonrpc": "2.0", "id": None,
                   "error": {"code": -32700, "message": "Parse error"}})
            continue
        try:
            handle_message(msg)
        except Exception:
            _send({"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                   "error": {"code": -32603, "message": "Internal error"}})


if __name__ == "__main__":
    main()
