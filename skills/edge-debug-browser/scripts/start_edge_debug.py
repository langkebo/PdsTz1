"""启动 Edge 调试实例供 Hermes Chrome MCP 使用 (本机无 Chrome, 必须走 Edge + 9222)。

用法: python start_edge_debug.py [url]   (默认 https://www.baidu.com)
已就绪时直接退出; 否则拉起 Edge 并轮询 9222 直到就绪 (约 3s)。
"""
import os, subprocess, sys, time, urllib.request

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PROFILE = r"C:\Users\Administrator\.hermes-edge-debug"
PORT = 9222


def port_ready(timeout=15):
    for _ in range(timeout):
        try:
            with urllib.request.urlopen(f"http://localhost:{PORT}/json/version", timeout=2) as r:
                return r.read().decode("utf-8", "replace")[:120]
        except Exception:
            time.sleep(1)
    return None


if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "https://www.baidu.com"
    if port_ready(2):
        print(f"port {PORT} already up")
        sys.exit(0)
    os.makedirs(PROFILE, exist_ok=True)
    cmd = [EDGE, f"--remote-debugging-port={PORT}", f"--user-data-dir={PROFILE}",
           "--no-first-run", "--no-default-browser-check",
           "--disable-features=msEdgeSidebarV2", url]
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    info = port_ready(15)
    print("Edge PID:", p.pid, "| ready:", info if info else "TIMEOUT")
