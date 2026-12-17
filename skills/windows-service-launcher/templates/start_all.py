# -*- coding: utf-8 -*-
"""DRT 便携包一键启动器 v3 (日志容错 + 端口去重; 2026-08-16 移除 3080 dsh——对话已由 Hermes UI 9119 替代, 保留 3081 dsh-flash/deepseek)
与便携包根目录 start_all.py 同步. 用法: python start_all.py
要点: 绝对路径 exe / 日志被占回退 DEVNULL / 端口去重幂等 / GSL5 先起平台后起
含 7 组件: Hermes gateway(8642) + Hermes dashboard Web UI(9119) + Edge(9222)
         + GSL5(9123) + DesShell(8095) + dsh-flash/deepseek(3081) + 平台(8080)
         [3080 dsh 已移除: 对话由 Hermes UI 9119 承担; dsh-flash 3081 直连 deepseek 保留]
跨平台: Windows 保留 DETACHED_PROCESS；Linux/macOS 使用 start_new_session 脱离终端。
"""
import subprocess, socket, os, sys, time, shutil

BASE = os.path.dirname(os.path.abspath(__file__))
IS_WIN = sys.platform == "win32"
if IS_WIN:
    DETACH_FLAGS = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
else:
    DETACH_FLAGS = 0
DETACH_START_KW = {"creationflags": DETACH_FLAGS} if IS_WIN else {"start_new_session": True}

def port_up(port, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=1)
            s.close()
            return True
        except OSError:
            time.sleep(0.5)
    return False

def logf(name):
    try:
        return open(os.path.join(BASE, name), "ab", buffering=0)
    except Exception as e:
        print(f"  (日志 {name} 被占用, 改丢弃: {e})")
        return subprocess.DEVNULL

def start(name, cwd_rel, cmd, logname, env_extra=None, port=None):
    if port and port_up(port):
        print(f"[SKIP] {name} 端口 {port} 已在监听")
        return None
    cwd = os.path.join(BASE, cwd_rel)
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    try:
        p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                             stdout=logf(logname), stderr=subprocess.STDOUT,
                             close_fds=True, **DETACH_START_KW)
        print(f"[OK] {name} PID={p.pid} -> {logname}")
        return p
    except Exception as e:
        print(f"[FAIL] {name}: {e}")
        return None

def find_exe(name, candidates):
    """优先环境变量/常见路径，其次 PATH。"""
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return shutil.which(name)

# 0) Hermes gateway (8642) —— 平台 AI 通道依赖, 必须最先就绪
if not port_up(8642, timeout=3):
    print("[INFO] Hermes gateway(8642) 未开, 启动中 ...")
    try:
        subprocess.run(["hermes", "gateway", "restart"], timeout=60)
        if port_up(8642, timeout=40):
            print("[OK] Hermes gateway 8642 就绪")
        else:
            print("[FAIL] Hermes gateway 40s 未就绪")
    except Exception as e:
        print(f"[FAIL] 启动 gateway 异常: {e}")
else:
    print("[SKIP] Hermes gateway 8642 已在监听")

# 0.5) Hermes dashboard Web UI 9119 —— 平台 AI 通道的管理界面 (依赖 web_dist/tui_dist 已构建, --skip-build)
if not port_up(9119, timeout=3):
    hermes_exe = os.environ.get("PDSTZ_HERMES_EXE") or find_exe("hermes", [
        r"C:\app\hermes-venv\Scripts\hermes.EXE",
        os.path.expanduser("~/.local/bin/hermes"),
    ])
    hermes_src = os.environ.get("PDSTZ_HERMES_SRC") or next(
        (d for d in [r"C:\app\hermes-agent-2026.8.3\hermes-agent-2026.8.3",
                     os.path.expanduser("~/hermes-agent")] if os.path.isdir(d)), "")
    if hermes_exe and hermes_src and os.path.exists(hermes_exe):
        try:
            subprocess.Popen([hermes_exe, "dashboard", "--skip-build", "--no-open"],
                             cwd=hermes_src, stdin=subprocess.DEVNULL,
                             stdout=logf("dashboard_start.log"),
                             stderr=subprocess.STDOUT, close_fds=True, **DETACH_START_KW)
            print("[OK] Hermes dashboard 9119 启动中 (--skip-build) -> dashboard_start.log")
        except Exception as e:
            print(f"[FAIL] Hermes dashboard 启动异常: {e}")
    else:
        print("[FAIL] hermes 可执行文件或源码目录缺失, dashboard 未启动")
else:
    print("[SKIP] Hermes dashboard 9119 已在监听")

edge = find_exe("msedge", [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/microsoft-edge", "/usr/bin/microsoft-edge-stable",
    "/usr/bin/google-chrome", "/usr/bin/chromium",
])
if edge:
    profile_dir = os.environ.get("PDSTZ_CHROME_PROFILE") or os.path.join(os.path.expanduser("~"), "chrome-mcp-platform")
    start("Edge", ".", [edge, "--remote-debugging-port=9222",
          "--user-data-dir=" + profile_dir,
          "--remote-allow-origins=*"], "browser.log", port=9222)

gsl5 = os.path.join(BASE, "05-GSL5", "jre8", "bin", "java.exe" if IS_WIN else "java")
if os.path.isfile(gsl5):
    start("GSL5", "05-GSL5", [gsl5, "-jar", "gsl5.jar", "mcp", "9123"], "gsl5.log", port=9123)
else:
    print(f"[FAIL] GSL5 java 缺失: {gsl5}")

start("DesShell", "04-DesShell", [os.path.join(BASE, "04-DesShell", "desshell-server-standalone-new.exe"),
      "-a", "0.0.0.0", "-p", "8095", "-ap", "8084", "-t", "des-redteam-2026"],
      "desshell.log", port=8095)

start("dsh-flash", "02-dsh", ["node", os.path.join("apps", "cli", "lib", "bin.js"), "web", "--port", "3081"],
      "dsh-flash.log", {"DSH_HOME": os.path.join(BASE, "03-dsh配置", ".dsh-flash")}, port=3081)

if port_up(9123, timeout=90):
    start("平台", "01-平台", [os.path.join(BASE, "01-平台", "desredteam.exe"), "--http"], "platform.log", port=8080)
else:
    print("[FAIL] GSL5 90s 未就绪, 平台未启动")
print("===== 启动流程提交完毕 =====")
