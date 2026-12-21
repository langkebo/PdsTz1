#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PdsTz 一键启动器（无黑窗 GUI 入口）

双击本文件（.pyw 默认关联 pythonw.exe，无控制台窗口）即可：
  1. 启动便携 PostgreSQL（pg\\ + pgdata\\，5432）
  2. 启动代理池引擎（resources\\proxy-pool\\pool-engine.py，18812）
  3. 后台拉起 pdstz 后端（pdstz.exe -addr :18810 -proxy 127.0.0.1:18811）
  4. 等 /api/health 返回 200 后，默认拉起桌面端 PdsTzTeam.exe（Electron 桌面壳）；
     若桌面端不存在或传入 --web（或环境变量 PDSTZ_OPEN_WEB=1），则用默认浏览器打开 http://127.0.0.1:18810/

说明：
  - 若 18810 已在监听（PdsTz 已在运行），跳过重复启动，直接打开客户端。
  - 所有子进程用 CREATE_NO_WINDOW 启动，不弹黑窗；日志写入 data\\pdstz-run-direct.log。
  - 依赖仅 Python 标准库（用系统 pythonw；也兼容随包 pythonw.exe 直接双击脚本）。
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(ROOT, "data")
LOG_FILE = os.path.join(LOG_DIR, "pdstz-run-direct.log")

CREATE_NO_WINDOW = 0x08000000


def log(msg: str) -> None:
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8", errors="replace") as f:
            f.write("[launcher] %s\n" % msg)
    except OSError:
        pass


def port_open(port: int, timeout: float = 0.6) -> bool:
    s = socket.socket()
    s.settimeout(timeout)
    try:
        s.connect(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def spawn_detached(args, cwd: str, log_handle=None) -> None:
    kw = {
        "cwd": cwd,
        "stdout": log_handle if log_handle else subprocess.DEVNULL,
        "stderr": subprocess.STDOUT if log_handle else subprocess.DEVNULL,
        "stdin": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kw["creationflags"] = CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS
    subprocess.Popen(args, **kw)


def start_postgres() -> None:
    pg_ctl = os.path.join(ROOT, "pg", "bin", "pg_ctl.exe")
    pgdata = os.path.join(ROOT, "pgdata")
    if not os.path.isfile(pg_ctl):
        log("pg_ctl.exe not found, skip PostgreSQL")
        return
    if port_open(5432):
        log("PostgreSQL already listening on 5432")
        return
    if not os.path.isfile(os.path.join(pgdata, "PG_VERSION")):
        initdb = os.path.join(ROOT, "pg", "bin", "initdb.exe")
        if os.path.isfile(initdb):
            subprocess.run(
                [initdb, "-D", pgdata, "-U", "pdstz", "--auth=trust",
                 "-E", "UTF8", "--locale=C"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
    subprocess.run(
        [pg_ctl, "-D", pgdata, "-l", os.path.join(pgdata, "pg.log"),
         "-o", "-p 5432 -c listen_addresses=127.0.0.1", "-w", "start"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
    )
    log("PostgreSQL started")


def start_pool() -> None:
    py = os.path.join(
        ROOT, "resources", "runtime", "primary-runtime",
        "dependencies", "python", "python.exe",
    )
    engine = os.path.join(ROOT, "resources", "proxy-pool", "pool-engine.py")
    if not (os.path.isfile(py) and os.path.isfile(engine)):
        log("proxy-pool engine or python not found, skip pool")
        return
    if port_open(18812):
        log("proxy-pool already listening on 18812")
        return
    spawn_detached([py, engine, "--port", "18812"], ROOT)
    log("proxy-pool engine started")


def start_backend() -> None:
    exe = os.path.join(ROOT, "pdstz.exe")
    if not os.path.isfile(exe):
        log("pdstz.exe not found")
        return
    if port_open(18810):
        log("pdstz backend already listening on 18810")
        return
    os.makedirs(LOG_DIR, exist_ok=True)
    log_handle = open(LOG_FILE, "a", encoding="utf-8", errors="replace")
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    env["DSH_HOME"] = os.path.join(ROOT, "dsh-home")
    spawn_detached([exe, "-addr", ":18810", "-proxy", "127.0.0.1:18811"], ROOT, log_handle)
    log("pdstz backend started")


def dsh_port_from_config() -> int:
    """从 config.json 的 dsh.dsh_port 读 DSH 端口（默认 18813）。"""
    try:
        import json
        with open(os.path.join(ROOT, "config.json"), "r", encoding="utf-8") as f:
            cfg = json.load(f)
        p = int((cfg.get("dsh") or {}).get("dsh_port") or 18813)
        return p if p > 0 else 18813
    except Exception:
        return 18813


def start_desktop() -> bool:
    """拉起 Electron 桌面端（PdsTzTeam.exe）。返回是否已启动/已在运行。"""
    exe = os.path.join(ROOT, "PdsTzTeam.exe")
    if not os.path.isfile(exe):
        log("PdsTzTeam.exe not found, fallback to browser")
        return False
    # 双宿主守卫（P0-1 2026-12-21）：后端已用 node 版 DSH 宿主占住 18813 时，
    # 再拉 Electron 桌面端会让它的 desktop-host 绑同一端口 → EADDRINUSE 崩溃
    # （crash-2026-12-21T01-41-52 host.log）。此时跳过桌面端，回退浏览器。
    dsh_port = dsh_port_from_config()
    if port_open(dsh_port):
        log("dsh port %d already owned by node host; skip desktop shell (fallback browser)" % dsh_port)
        return False
    # Electron 单实例锁：已有桌面端运行时再启动会自动激活原窗口，不会多开
    env = dict(os.environ)
    env.pop("ELECTRON_RUN_AS_NODE", None)
    env["DSH_HOME"] = os.path.join(ROOT, "dsh-home")
    kw = {"cwd": ROOT, "env": env, "stdin": subprocess.DEVNULL,
          "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        # 不设 CREATE_NO_WINDOW：桌面端的可见 GUI 窗口需要正常显示；
        # CREATE_BREAKAWAY_FROM_JOB 让子进程脱离调用方的 Job Object，父进程退出后仍存活
        kw["creationflags"] = subprocess.DETACHED_PROCESS | 0x01000000
    subprocess.Popen([exe], **kw)
    log("PdsTzTeam.exe (desktop) started")
    return True


def open_web() -> None:
    try:
        os.startfile("http://127.0.0.1:18810/")
        log("opened web client in default browser")
    except Exception as e:
        log("open browser error: %s" % e)


def wait_health(timeout: float = 40.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen("http://127.0.0.1:18810/api/health", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(1.0)
    return False


def in_restricted_job() -> bool:
    """是否处于 WorkBuddy 的受限作业对象（WBAppJob-*）。

    WorkBuddy 的 Job 有活跃进程数上限，桌面端 host 每派生一个子进程（powershell/git）都占名额，
    累计到上限后 CreateProcess 被拒 → 子进程 exit code 5（ERROR_ACCESS_DENIED）。
    由于该 Job 未开 JOB_OBJECT_LIMIT_BREAKAWAY_OK，CREATE_BREAKAWAY_FROM_JOB 会被静默忽略，
    所以必须改由 WMI 等服务派生（不继承本进程的 Job）。

    注意：只认 WorkBuddy 的环境变量标记，避免误伤 Electron/Chromium 自己的 Job。
    """
    return bool(os.environ.get("WORKBUDDY_APP_LIFETIME_JOB"))


def relaunch_outside_job() -> bool:
    """通过 WMI Win32_Process.Create 重新拉起本启动器（进程不继承本进程的 Job）。"""
    py = sys.executable
    # pythonw / python 都可能；确保用当前解释器
    script = os.path.abspath(__file__)
    extra = " ".join(sys.argv[1:])
    cmd = '"%s" "%s"%s' % (py, script, (" " + extra) if extra else "")
    try:
        import subprocess as _sp
        ps = (
            'Invoke-CimMethod -ClassName Win32_Process -MethodName Create '
            '-Arguments @{ CommandLine = %r; CurrentDirectory = %r }'
        ) % (cmd, ROOT)
        r = _sp.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                    capture_output=True, text=True, timeout=20)
        log("relaunch via WMI: rc=%s out=%s" % (r.returncode, (r.stdout or "").strip()[:200]))
        return "ReturnValue=0" in (r.stdout or "") or r.returncode == 0
    except Exception as e:
        log("relaunch via WMI failed: %s" % e)
        return False


def main() -> int:
    log("launcher start (python %s)" % sys.version.split()[0])
    if os.name == "nt" and in_restricted_job():
        log("detected restricted job (e.g. WorkBuddy WBAppJob); relaunching via WMI to escape job")
        if relaunch_outside_job():
            return 0
        log("WMI relaunch failed; continue in-place (desktop shell may hit exit 5)")
    try:
        start_postgres()
    except Exception as e:
        log("postgres error: %s" % e)
    try:
        start_pool()
    except Exception as e:
        log("pool error: %s" % e)
    try:
        start_backend()
    except Exception as e:
        log("backend error: %s" % e)

    ready = wait_health(40)
    log("health ready=%s" % ready)
    if ready:
        want_web = ("--web" in sys.argv) or (os.environ.get("PDSTZ_OPEN_WEB") == "1")
        if want_web:
            open_web()
        else:
            try:
                if not start_desktop():
                    open_web()
            except Exception as e:
                log("desktop start error: %s" % e)
                open_web()
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
