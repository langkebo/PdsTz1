# -*- coding: utf-8 -*-
"""
desredteam_sync.py — pentrack → DesRedTeam 双写同步钩子 (2026-08-11)

让 Hermes 引擎的落库(pentrack)自动同步到 DesRedTeam 平台, 实现
"爱马仕兼容 DesRedTeam": AI 说"已落库"时, DesRedTeam 项目里也能看到。

配置(环境变量或 pentrack 配置):
  DESREDTEAM_BASE_URL   e.g. http://127.0.0.1:8080  (默认 http://127.0.0.1:8080)
  DESREDTEAM_TOKEN      DesRedTeam 登录 token (POST /api/auth/login 获取)
  DESREDTEAM_PROJECT    DesRedTeam 项目 ID; 留空则尝试按 pentrack 项目名查找/创建
  DESREDTEAM_SYNC       "1"/"true" 开启双写 (默认关, 不影响纯本地使用)

幂等: 本地落库失败不影响 DesRedTeam 同步(各自独立); 同步失败仅告警不抛错。
"""
import json
import os
import urllib.request
import urllib.error


def _env(key: str, default: str = "") -> str:
    """环境变量读取: 进程环境优先, Windows 回退注册表 HKCU\\Environment
    (setx 写入注册表但已在运行的进程环境不更新 — 兜底保证双写即时生效, 无需重启)"""
    v = os.environ.get(key)
    if v is not None and str(v).strip():
        return str(v).strip()
    if os.name == "nt":
        try:
            import subprocess
            r = subprocess.run(
                ["reg", "query", "HKCU\\Environment", "/v", key],
                capture_output=True, timeout=5)
            out = (r.stdout or b"").decode("gbk", errors="replace")
            for line in out.splitlines():
                line = line.strip()
                if line.startswith(key):
                    parts = line.split("REG_SZ", 1)
                    if len(parts) == 2:
                        return parts[1].strip()
        except Exception:
            pass
    return default


def _bootstrap_base_url() -> str:
    """平台地址解析链：环境变量 → .drt_config.json → .drt-paths.json → 出厂默认。

    为什么加后两级（2026-09-20）：客户机上平台未必在 8080，
    而 `discover_paths.py` 从 cordis.patch.yml 的 MCP env（权威值）
    已经探到了真实地址，这里直接复用，避免写死。
    """
    v = _env("DESREDTEAM_BASE_URL", "")
    if v:
        return v
    _root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    for name, key in ((".drt_config.json", "url"), (".drt-paths.json", "platform_url")):
        try:
            with open(os.path.join(_root, name), encoding="utf-8") as f:
                got = str(json.load(f).get(key) or "").strip()
            if got:
                return got
        except Exception:
            continue
    return "http://127.0.0.1:8080"


BASE_URL = _bootstrap_base_url().rstrip("/")
# ⚠️ 2026-08-11: TOKEN/ENABLED 必须调用时再读(setx 刷新注册表后, 运行中的进程立即生效)。
# 模块级常量只作默认值; 各函数统一走 _current_token()/_current_enabled()。
TOKEN = _env("DESREDTEAM_TOKEN", "")
PROJECT = _env("DESREDTEAM_PROJECT", "")
ENABLED = _env("DESREDTEAM_SYNC", "").lower() in ("1", "true", "yes", "on")

# ── 用户名/密码通道（2026-09-19 补）──────────────────────────────────────
#
# 为什么需要：原来只有 TOKEN 一条路，而 `_current_enabled()` 要求
# `SYNC=1` **且** `TOKEN 非空`。随包分发时 Token 无从获得（它是登录后的
# 会话凭据，会过期），于是 `enabled()` 恒为 False ⇒ 所有 sync_* **静默
# return**，表现是"落库了但平台看不到"，且没有任何报错。
#
# 现在支持两种凭据，任取其一即可启用：
#   ① DESREDTEAM_TOKEN                 —— 已有固定 token（运维场景）
#   ② DESREDTEAM_USER + _PASSWORD      —— 用账号密码换 token（随包默认）
#
# Desktop 通过 MCP 的 env 注入 ②（见 src/main/index.ts 的 ensureMcpPatch）。
# 同目录 `.drt_config.json` 仍然优先（客户自定义平台地址/口令时用）。
#
# ⚠️ 默认口令只用于**自愈登录时**的兜底，**不**参与 `enabled()` 判定 ——
#    否则 `enabled()` 会恒为 True（默认值总有内容），语义从"显式配置才启用"
#    退化成"永远启用并尝试连接"，会在未配置的客户机上产生无谓的网络等待。
_DEFAULT_USER = "admin"
_DEFAULT_PASSWORD = "admin123"


def _current_user() -> str:
    v = _env("DESREDTEAM_USER", "")
    if v:
        return v
    try:
        with open(_peer_file(".drt_config.json"), encoding="utf-8") as f:
            u = str(json.load(f).get("username") or "").strip()
            if u:
                return u
    except Exception:
        pass
    return _DEFAULT_USER


def _peer_file(name: str) -> str:
    """定位 pentrack 包根下的同名文件（.drt_config.json / .drt-paths.json）。"""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", name)


def _drt_paths() -> dict:
    """读 `.drt-paths.json`（由 discover_paths.py 生成）；**缺失则就地自动探测**。

    为什么需要（2026-09-20 实测）：客户机上平台地址/DB 路径随安装目录变，
    写死 127.0.0.1:8080 只在"平台恰好也在 8080"时对。探测脚本从
    cordis.patch.yml 的 MCP env（Desktop 自动生成的**权威值**）取路径，
    这里直接复用 —— 不猜、不全盘搜。

    为什么带自动探测：`.drt-paths.json` 含**本机绝对路径**，
    绝不能随包分发（分发了就是把构建机的路径带给客户机）。
    所以它必须每台机器自己生成 —— 这里做"首次使用时自动生成"，
    不依赖 AI 记得去跑脚本，也不依赖任何安装步骤。
    """
    p = _peer_file(".drt-paths.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        pass
    # 缺失/损坏 → 就地探测一次（静默，失败不影响本地落库）
    try:
        import subprocess
        script = _peer_file("discover_paths.py")
        if os.path.isfile(script):
            subprocess.run([sys.executable, script], capture_output=True, timeout=60)
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _explicit_password() -> str:
    """读取显式配置的口令：环境变量 → .drt_config.json（无兜底默认值）。

    与 `_current_password()` 的区别：这个用于 `enabled()` 判定，
    必须区分"用户配了"和"用了默认值"。

    ⚠️ 2026-09-20 修复：本函数的注释一直写着"环境变量或 .drt_config.json"，
    但实现**只读了环境变量** —— 于是随包预置的 .drt_config.json 不生效，
    enabled() 恒为 False，所有 sync_* 静默 return（本地写成功、平台空白）。
    现按注释兑现：两处都读。
    """
    v = _env("DESREDTEAM_PASSWORD", "")
    if v:
        return v
    try:
        with open(_peer_file(".drt_config.json"), encoding="utf-8") as f:
            return str(json.load(f).get("password") or "")
    except Exception:
        return ""


def _current_password() -> str:
    """登录实际使用的口令：显式配置优先，否则用平台默认（自愈兜底）。"""
    return _explicit_password() or _DEFAULT_PASSWORD


def _current_token() -> str:
    """调用时读 token: 进程环境优先, 其次同目录 .drt_config.json 的服务 token。"""
    v = _env("DESREDTEAM_TOKEN", "")
    if v:
        return v
    try:
        with open(_peer_file(".drt_config.json"), encoding="utf-8") as f:
            return str(json.load(f).get("token") or "")
    except Exception:
        return ""


def _current_enabled() -> bool:
    """启用条件（两个都给）：开关打开 且 显式提供了凭据（token 或口令）。

    ⚠️ 不能只要求 token —— 随包分发拿不到 token（见上方注释）。
    但也**不能**用 `_current_password()`（它有默认值 ⇒ 恒真）；
    必须用 `_explicit_password()`，这样"没配置"仍是明确的不启用。

    开关的判定（2026-09-20 扩展，最小改动）：
      · `DESREDTEAM_SYNC=0/false/no/off` → **明确关闭**（保留运维关闭能力）
      · `DESREDTEAM_SYNC=1/true/yes/on` → 打开
      · 未设 → **包内存在 `.drt_config.json` 即视为打开**

    为什么加最后一条：Desktop 把 `DESREDTEAM_SYNC=1` 注入到 **MCP 的 env**，
    但用户直接跑脚本 / 插件侧调用 / MCP 配置丢了时就没有这个 env ⇒ 即使
    包内预置了 .drt_config.json，enabled() 仍是 False 且**完全静默**
    （本地库写成功、平台空白）—— 这正是"客户机双写查不出原因"的机制。
    随包预置该文件 = 明确表达"我要用平台"，语义上等价于显式配置。
    """
    sw = _env("DESREDTEAM_SYNC", "").strip().lower()
    if sw in ("0", "false", "no", "off"):
        return False
    if sw not in ("1", "true", "yes", "on"):
        # 未显式开启：仅当包内有 .drt_config.json 才视为开启
        if not os.path.isfile(_peer_file(".drt_config.json")):
            return False
    return bool(_current_token()) or bool(_explicit_password())


def _current_project() -> str:
    return _env("DESREDTEAM_PROJECT", "")


def enabled() -> bool:
    return _current_enabled()


def _auto_relogin() -> bool:
    """登录 DesRedTeam 换取新 token（401 自愈 / 首次启用）。

    凭据来源：`DESREDTEAM_USER`/`DESREDTEAM_PASSWORD` 环境变量
    （Desktop 注入），或同目录 `.drt_config.json` 覆盖。

    ⚠️ 旧版把口令**硬编码**在函数体里（一个与平台默认不同的固定串），
    而平台默认口令另有一份 ⇒ 自愈永远失败，且失败被静默吞掉。
    现已改为读配置，不再写死。

    新 token 写回注册表 HKCU\\Environment 与本进程环境（兼容 setx 热刷新）。
    返回是否成功。幂等安全: 登录失败返回 False, 不抛异常。"""
    try:
        import json as _json
        body = _json.dumps({
            "username": _current_user(),
            "password": _current_password(),
        }).encode()
        req = urllib.request.Request(BASE_URL + "/api/auth/login", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        resp = urllib.request.urlopen(req, timeout=10)
        d = _json.loads(resp.read().decode(errors="replace"))
        tok = (d.get("token") or "").strip()
        if not tok:
            return False
        # 写回注册表(用户级环境变量), 兼容 setx 热刷新
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, "DESREDTEAM_TOKEN", 0, winreg.REG_SZ, tok)
        except Exception:
            pass
        # 同时写进程环境变量 — _env 进程 env 优先, 不写则本进程后续调用仍用旧 token
        os.environ["DESREDTEAM_TOKEN"] = tok
        return True
    except Exception:
        return False


def _api(method: str, path: str, data: dict = None, _retry: bool = True) -> dict:
    """调 DesRedTeam API, 返回响应 JSON。401 时自动重登并重试一次(自愈)。"""
    token = _current_token()
    h = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
    }
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(BASE_URL + path, data=body, headers=h, method=method)
    try:
        resp = urllib.request.urlopen(req, timeout=10)
        raw = resp.read().decode(errors="replace")
        try:
            return json.loads(raw)
        except Exception:
            return {"_raw": raw[:200]}
    except urllib.error.HTTPError as e:
        # 401 自愈: 重登一次再重试(只重试一次, 避免风暴)
        if e.code == 401 and _retry and _auto_relogin():
            return _api(method, path, data, _retry=False)
        return {"error": f"HTTP {e.code}", "body": e.read(200).decode(errors="replace")[:200]}
    except Exception as e:
        return {"error": str(e)[:200]}


def _resolve_project(project_name: str) -> str:
    """按 pentrack 项目名在 DesRedTeam 查找项目 ID; 找不到则创建。"""
    project = _current_project()
    if project:
        return project
    if not project_name:
        return ""
    # 查项目列表
    r = _api("GET", "/api/projects?limit=200&offset=0")
    projects = r.get("projects") or r.get("items") or []
    for p in projects:
        if p.get("name") == project_name:
            return p.get("id", "")
    # 找不到则创建
    r = _api("POST", "/api/projects", {"name": project_name, "description": "由 Hermes/pentrack 双写自动创建"})
    return r.get("id") or r.get("data", {}).get("id") or ""


def _as_body_str(v) -> str:
    """把 pentrack 侧的结构化值转成平台要求的**字符串**。

    为什么必须转（2026-09-20 实测根因）：
      平台 POST /api/projects/:id/facts 的 `body` 字段类型是 **string**，
      传 dict 会直接 400：
        json: cannot unmarshal object into Go struct field
        upsertFactRequest.body of type string
      而 sync_fact 的签名虽写着 `body: str`，实际是**原样透传** ——
      services.fact_add 传进来的却是 dict ⇒ 每次带结构化 body 的事实
      都 400，被下方 except 吞掉 ⇒ **静默不同步**（本地库写成功、平台空白）。
      实测：body 传 dict → 400；传 json.dumps 后的字符串 → 成功落库。
    """
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    try:
        return json.dumps(v, ensure_ascii=False)
    except Exception:
        return str(v)


def sync_fact(project_name: str, fact_key: str, category: str, summary: str, body, confidence: str, source: str) -> None:
    if not enabled():
        return
    try:
        pid = _resolve_project(project_name)
        if not pid:
            return
        body_s = _as_body_str(body)
        payload = {
            "fact_key": fact_key,
            "category": category,
            "summary": summary or fact_key,
            "body": body_s,
            "confidence": confidence,
        }
        # 先查是否已存在 (幂等)
        # ⚠️ 平台 GET /api/projects/:id/facts 返回的是**列表**，不是 {"facts":[...]}
        #    旧版只按 dict 取 ⇒ facts 恒为空 ⇒ 幂等失效、每次插入新行（2026-09-20 实测）
        r = _api("GET", f"/api/projects/{pid}/facts")
        if isinstance(r, list):
            facts = r
        elif isinstance(r, dict):
            facts = r.get("facts") or r.get("items") or []
        else:
            facts = []
        for f in facts:
            if f.get("fact_key") == fact_key:
                # 已存在 → 更新 summary/body
                _api("PUT", f"/api/projects/{pid}/facts/{f.get('id')}", {
                    "summary": summary or fact_key, "body": body_s, "confidence": confidence,
                })
                return
        _api("POST", f"/api/projects/{pid}/facts", payload)
    except Exception as e:
        import sys
        print(f"[desredteam-sync] fact 同步失败(不阻断): {e}", file=sys.stderr)


def _ensure_conversation(project_id: str) -> str:
    """DesRedTeam 漏洞必填 conversation_id — 自动创建/复用专用会话。"""
    import hashlib
    name = "pentrack 同步会话"
    r = _api("GET", "/api/conversations?limit=50&offset=0")
    convs = r.get("conversations") or r.get("items") or []
    for c in convs:
        if c.get("title") == name:
            return c.get("id", "")
    r = _api("POST", "/api/conversations", {"title": name})
    return r.get("id") or r.get("data", {}).get("id") or ""


def sync_vuln(project_name: str, title: str, target: str, severity: str, vulnerability_type: str,
              preconditions: str, reproduction_steps: str, evidence: str, impact: str, status: str) -> None:
    if not enabled():
        return
    try:
        pid = _resolve_project(project_name)
        if not pid:
            return
        conv_id = _ensure_conversation(pid)
        payload = {
            "project_id": pid,
            "title": title,
            "target": target,
            "severity": severity,
            "type": vulnerability_type,
            # 同 sync_fact：平台这些字段都是 string，结构化值一律序列化
            # （不转则 400 且被 except 吞掉 ⇒ 漏洞静默不同步）
            "preconditions": _as_body_str(preconditions),
            "reproduction_steps": _as_body_str(reproduction_steps),
            "evidence": _as_body_str(evidence),
            "impact": _as_body_str(impact),
            "status": status,
        }
        if conv_id:
            payload["conversation_id"] = conv_id
        _api("POST", "/api/vulnerabilities", payload)
    except Exception as e:
        import sys
        print(f"[desredteam-sync] vuln 同步失败(不阻断): {e}", file=sys.stderr)


def sync_asset(project_name: str, host: str, domain: str, ip: str, port, service: str,
               source: str = "") -> None:
    if not enabled():
        return
    try:
        pid = _resolve_project(project_name)
        if not pid:
            return
        target = host or domain or ip or ""
        if not target:
            return
        _api("POST", "/api/assets/import", {
            # 透传原始 source(如 fofa/小蓝本); 空则回退 pentrack-sync
            "source": source or "pentrack-sync",
            "assets": [{
                "project_id": pid,
                "target": target,
                "host": host or target,
                "domain": domain,
                "ip": ip,
                "port": int(port) if str(port).isdigit() else 0,
                "protocol": "",
            }],
        })
    except Exception as e:
        import sys
        print(f"[desredteam-sync] asset 同步失败(不阻断): {e}", file=sys.stderr)


def sync_fact_edge(project_name: str, source_key: str, target_key: str, edge_type: str, confidence: str) -> None:
    """同步事实边(如股权穿透 contains 持股关系)到 DesRedTeam。
    POST /api/projects/:id/fact-edges; 幂等: 已存在同 源/目标/类型 边则跳过。"""
    if not enabled():
        return
    try:
        pid = _resolve_project(project_name)
        if not pid:
            return
        r = _api("GET", f"/api/projects/{pid}/fact-edges")
        edges = r if isinstance(r, list) else []
        for e in edges:
            if e.get("source_fact_key") == source_key and e.get("target_fact_key") == target_key \
                    and (e.get("edge_type") or e.get("type")) == edge_type:
                return
        _api("POST", f"/api/projects/{pid}/fact-edges", {
            "source_fact_key": source_key,
            "target_fact_key": target_key,
            "edge_type": edge_type,
            "confidence": confidence or "tentative",
        })
    except Exception as e:
        import sys
        print(f"[desredteam-sync] fact_edge 同步失败(不阻断): {e}", file=sys.stderr)
