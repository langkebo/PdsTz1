"""MCP连通性测试 - 模拟stdio JSON-RPC通信"""
import os, sys, json, subprocess, threading, time

MCP_SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mcp_server.py")

def test_mcp():
    proc = subprocess.Popen(
        [sys.executable, MCP_SCRIPT],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, bufsize=1
    )

    def reader(stream, label):
        for line in stream:
            print(f"[{label}] {line.strip()}")

    threading.Thread(target=reader, args=(proc.stdout, "STDOUT"), daemon=True).start()
    threading.Thread(target=reader, args=(proc.stderr, "STDERR"), daemon=True).start()

    # 1. 发送 initialize
    init = {
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "test-client", "version": "1.0"}
        }
    }
    proc.stdin.write(json.dumps(init) + "\n")
    proc.stdin.flush()
    time.sleep(1)

    # 2. 发送 tools/list
    list_req = {
        "jsonrpc": "2.0", "id": 2, "method": "tools/list",
        "params": {}
    }
    proc.stdin.write(json.dumps(list_req) + "\n")
    proc.stdin.flush()
    time.sleep(3)

    # 3. 发送 notified/initialized
    notif = {"jsonrpc": "2.0", "method": "notifications/initialized"}
    proc.stdin.write(json.dumps(notif) + "\n")
    proc.stdin.flush()
    time.sleep(1)

    # 4. 发送 workflow_check(mode=verify)
    call_req = {
        "jsonrpc": "2.0", "id": 3, "method": "tools/call",
        "params": {
            "name": "workflow_check",
            "arguments": {"mode": "verify"}
        }
    }
    proc.stdin.write(json.dumps(call_req) + "\n")
    proc.stdin.flush()
    time.sleep(15)

    proc.terminate()
    proc.wait(timeout=5)
    print("\n=== MCP测试完成 ===")

if __name__ == "__main__":
    test_mcp()
