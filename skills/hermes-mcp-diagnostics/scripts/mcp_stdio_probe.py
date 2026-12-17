#!/usr/bin/env python3
"""MCP stdio 直连探测脚本 — Hermes 工具调不了时验证 MCP server 是否健康。

用途(hermes-mcp-diagnostics skill):
  MCP 重载/gateway 重启后工具报 "not a deferrable tool" 或工具列表缺失时,
  用它直连 mcp_server.py 区分三种情况:
    - initialize 成功 + tools/call 成功   -> server 健康, 是 Hermes 会话工具列表问题
    - initialize 报 SyntaxError/EOF        -> 脚本本身坏了(路径/编码/语法)
    - tools/list 无目标工具                -> 工具未注册

用法:
  python mcp_stdio_probe.py <python_exe> <mcp_server.py> ['{"name":"tool名","arguments":{...}}']

  python mcp_stdio_probe.py C:\\app\\hermes-venv\\Scripts\\python.exe ^
      C:\\app\\encode\\DRT便携迁移包\\06-MCP\\pentrack\\mcp_server.py ^
      '{"name":"project_list","arguments":{}}'

输出: {0: initialize响应, 1: tools/call响应} 的 JSON(ensure_ascii=False)。

注意:
  - 铁律: 单次执行 <=30s(内部 timeout=25 兜底)
  - 探测进程独立启动, 不干扰 gateway 已拉起的 MCP 实例
  - 带中文参数时脚本用 utf-8 写 stdin, 与 mcp_server.py 的 UTF-8 包装兼容
"""
import json
import subprocess
import sys
import threading
import time


def probe(py: str, server: str, call: dict | None = None, timeout: int = 25) -> dict:
    """启动 stdio MCP server, 发 initialize + (可选) tools/call, 返回 {id: 响应}。"""
    p = subprocess.Popen(
        [py, server],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    calls = [call] if call else []

    def feed():
        p.stdin.write(json.dumps({
            "jsonrpc": "2.0", "id": 0, "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                       "clientInfo": {"name": "probe", "version": "1"}},
        }).encode() + b"\n")
        p.stdin.flush()
        p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        p.stdin.flush()
        for rid, c in enumerate(calls, start=1):
            p.stdin.write(json.dumps({
                "jsonrpc": "2.0", "id": rid, "method": "tools/call", "params": c,
            }).encode() + b"\n")
            p.stdin.flush()
        p.stdin.close()

    threading.Thread(target=feed, daemon=True).start()

    outs = {}
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = p.stdout.readline()
        if not line:
            break
        try:
            d = json.loads(line)
            if d.get("id") is not None:
                outs[d["id"]] = d
        except Exception:
            pass
        if len(outs) >= len(calls) + 1:
            break
    p.kill()
    return outs


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    py, server = sys.argv[1], sys.argv[2]
    call = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    result = probe(py, server, call)
    print(json.dumps(result, ensure_ascii=False, indent=1))
