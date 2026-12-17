# -*- coding: utf-8 -*-
"""
db.py — pentrack 数据层(纯标准库,零依赖)

单文件 SQLite 存储。所有表带 project_id 隔离,AI/人按项目作业。
schema 对齐 DesRedTeam 精华:facts(事实图谱)/assets(资产去重)/
vulnerabilities(证据结构)/attack_chain(攻击链)/artifacts(产物索引)。
"""
import os
import sqlite3
import uuid
import datetime

# 默认数据库路径解析（2026-09-19 客户机化改造，四级优先）
#
# ══════════════════════════════════════════════════════════════════════════
# 为什么不能用「包内 DB」（2026-09-19 实测，三个客户机级缺陷）
# ══════════════════════════════════════════════════════════════════════════
#
# 旧版把数据落在 `<包>/pentrack.db`，在**开发机**上没问题，发到客户机上出事：
#
#   ① 【最危险】升级会覆盖客户作业数据
#      客户升级的常规操作 = 解压新版覆盖到同一目录；7z/WinRAR 遇同名文件
#      直接替换 ⇒ 客户积累的渗透数据被包里的 dev 数据**静默覆盖**。
#
#   ② 只读安装目录下直接崩
#      解压到 `C:\Program Files\...` 时包目录不可写 → 回退分支
#      **没有 makedirs** ⇒ `sqlite3.connect` 抛
#      `OperationalError: unable to open database file`（实测复现）。
#
#   ③ 包内 DB = 数据泄露
#      交付包里带着构建者的真实作业成果（项目名/目标 IP/漏洞标题）。
#
# ⇒ 结论：**pentrack 库绝不该放包内**。
#
# ══════════════════════════════════════════════════════════════════════════
# 现在的解析顺序
# ══════════════════════════════════════════════════════════════════════════
#
#   1. env `PENTRACK_DB`                —— 显式指定（Desktop 走这条，见下）
#   2. Desktop userData                 —— `<APPDATA>\<app>\harness\pentrack\`
#                                          与 DSH 会话(sessions/)、画板库(storages/)
#                                          同级：可写、按用户隔离、升级不覆盖、
#                                          备份/卸载/重置思路统一
#   3. `<包>/pentrack.db`               —— 仅当**包目录可写**且目录 2 不可用时
#                                          （便携/绿色运行兜底；已可写说明非只读安装）
#   4. `~/pentrack/pentrack.db`         —— 最后兜底（开发机历史位置）
#
# 任何一级都**先 makedirs 父目录**再造库 —— 这是旧版崩溃的直接原因。
#
# ⚠️ 与打包的关系：`package.json` 的 pentrack extraResources filter 已排除
#    `*.db`（`!pentrack.db` / `!*.db`），所以包里**不会**带 DB。
#    Desktop 侧通过 MCP 的 env 注入 `PENTRACK_DB`（见 ensureMcpPatch）。
# ══════════════════════════════════════════════════════════════════════════
_HERE = os.path.dirname(os.path.abspath(__file__))          # ...\pentrack\core
_PKG_DIR = os.path.dirname(_HERE)                            # ...\pentrack
_PKG_DB = os.path.join(_PKG_DIR, "pentrack.db")
_LEGACY_DB = os.path.join(os.path.expanduser("~"), "pentrack", "pentrack.db")


def _desktop_userdata_db():
    """Desktop userData 下的 pentrack 库路径；探测不到返回 None。

    与 DSH 的其他数据同级：
        %APPDATA%\\<app>\\harness\\pentrack\\pentrack.db
    `<app>` = 开发构建 `dsh-desktop-dev` / 发布构建 `dsh-desktop`。
    """
    appdata = os.environ.get("APPDATA", "").strip()
    if not appdata:
        return None
    for app in ("dsh-desktop-dev", "dsh-desktop"):
        h = os.path.join(appdata, app, "harness", "pentrack")
        # 目录已存在 → 直接用
        if os.path.isdir(h):
            return os.path.join(h, "pentrack.db")
    # 都不存在时：若 Desktop 的 harness 目录存在，说明就是 Desktop 环境，
    # 选开发构建那个（与 running instance 一致），否则返回 None 走包内兜底
    for app in ("dsh-desktop-dev", "dsh-desktop"):
        if os.path.isdir(os.path.join(appdata, app, "harness")):
            return os.path.join(appdata, app, "harness", "pentrack", "pentrack.db")
    return None


def _pkg_writable():
    """包目录是否可写（只读安装 → False）。"""
    try:
        probe = os.path.join(_PKG_DIR, ".__w")
        with open(probe, "w") as f:
            f.write("1")
        os.remove(probe)
        return True
    except Exception:
        return False


def _pick_db_path():
    env = os.environ.get("PENTRACK_DB", "").strip()
    if env:
        return env, "env:PENTRACK_DB"
    ud = _desktop_userdata_db()
    if ud:
        return ud, "desktop-userdata"
    if _pkg_writable():
        return _PKG_DB, "package-dir"
    return _LEGACY_DB, "home-fallback"


DB_PATH, DB_ORIGIN = _pick_db_path()

# ★ 关键修复：无论走哪一级都先建父目录。
#   旧版缺这一步 ⇒ 只读安装 + 无 ~/pentrack/ 时 sqlite3.connect 直接抛
#   `unable to open database file`（客户机上表现为 pentrack MCP 全挂）。
try:
    if os.path.dirname(DB_PATH):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
except Exception:
    # 建不了目录也不能在这里炸 —— 让后续 connect 报出真实错误，更好诊断
    pass

DEFAULT_DB = _LEGACY_DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    target TEXT DEFAULT '',
    status TEXT DEFAULT 'active',
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS facts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    fact_key TEXT NOT NULL,
    category TEXT DEFAULT 'general',
    summary TEXT DEFAULT '',
    body TEXT DEFAULT '',
    confidence TEXT DEFAULT 'medium',
    source TEXT DEFAULT '',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS fact_edges (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    target_key TEXT NOT NULL,
    edge_type TEXT DEFAULT 'related',
    confidence TEXT DEFAULT 'medium',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    host TEXT DEFAULT '',
    domain TEXT DEFAULT '',
    ip TEXT DEFAULT '',
    port TEXT DEFAULT '',
    service TEXT DEFAULT '',
    dedup_key TEXT,
    source TEXT DEFAULT '',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS vulnerabilities (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    title TEXT NOT NULL,
    target TEXT DEFAULT '',
    severity TEXT DEFAULT 'medium',
    vulnerability_type TEXT DEFAULT '',
    preconditions TEXT DEFAULT '',
    reproduction_steps TEXT DEFAULT '',
    evidence TEXT DEFAULT '',
    impact TEXT DEFAULT '',
    status TEXT DEFAULT 'open',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS attack_chain_nodes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    node_type TEXT DEFAULT 'info',
    node_name TEXT NOT NULL,
    risk_score INTEGER DEFAULT 0,
    metadata_json TEXT DEFAULT '{}',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS attack_chain_edges (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    source_node TEXT NOT NULL,
    target_node TEXT NOT NULL,
    edge_type TEXT DEFAULT 'step',
    weight INTEGER DEFAULT 1,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    conversation_id TEXT DEFAULT '',
    file_path TEXT NOT NULL,
    description TEXT DEFAULT '',
    sha256 TEXT DEFAULT '',
    size_bytes INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_facts_project ON facts(project_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_assets_proj_dedup ON assets(project_id, dedup_key);
CREATE INDEX IF NOT EXISTS idx_assets_project ON assets(project_id);
CREATE INDEX IF NOT EXISTS idx_vulns_project ON vulnerabilities(project_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_project ON artifacts(project_id);
"""


def now():
    """当前时间字符串(本地时区 ISO)"""
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def new_id():
    """UUID 短 id"""
    return uuid.uuid4().hex[:12]


# schema 版本: 用 PRAGMA user_version 记录, 升级时按版本执行迁移
SCHEMA_VERSION = 2


def migrate(conn):
    """执行数据库迁移: 从当前 user_version 逐步升到 SCHEMA_VERSION"""
    cur = conn.execute("PRAGMA user_version").fetchone()[0]
    if cur < 2:
        # v2: assets.dedup_key 从全局 UNIQUE 改为 (project_id, dedup_key) 复合唯一。
        # 旧库直接重建表迁移(数据保留, dedup_key 仍唯一则项目内唯一)。
        conn.executescript("""
            ALTER TABLE assets RENAME TO assets_v1;
            CREATE TABLE assets (
                id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL,
                host TEXT DEFAULT '',
                domain TEXT DEFAULT '',
                ip TEXT DEFAULT '',
                port TEXT DEFAULT '',
                service TEXT DEFAULT '',
                dedup_key TEXT,
                source TEXT DEFAULT '',
                created_at TEXT
            );
            INSERT INTO assets (id, project_id, host, domain, ip, port, service,
                                dedup_key, source, created_at)
                SELECT id, project_id, host, domain, ip, port, service,
                       dedup_key, source, created_at FROM assets_v1;
            DROP TABLE assets_v1;
            CREATE UNIQUE INDEX IF NOT EXISTS idx_assets_proj_dedup
                ON assets(project_id, dedup_key);
            CREATE INDEX IF NOT EXISTS idx_assets_project ON assets(project_id);
        """)
        cur = 2
    conn.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
    conn.commit()


def get_conn():
    """获取数据库连接(自动建目录/建表/迁移)"""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    migrate(conn)
    return conn


def db_path():
    """返回数据库文件路径(供 CLI/MCP 显示)"""
    return DB_PATH


if __name__ == "__main__":
    # 冒烟测试: 初始化数据库
    conn = get_conn()
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    print("DB:", DB_PATH)
    print("TABLES:", ", ".join(tables))
    conn.close()
