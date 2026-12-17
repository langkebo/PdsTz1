#!/usr/bin/env python3
"""spawn_mcp_call.py — spawn a stdio MCP server, make ONE tools/call, print the result.

Deterministic verification of MCP servers without an agent session.
Cross-platform (Windows / Linux / macOS): reader thread + queue
(select.select on pipes raises WinError 10038 on Windows).

Usage:
  python spawn_mcp_call.py --cmd <interpreter> --server <server.py> --tool <name> \
      [--args '{"key":"value"}'] [--env KEY=VALUE ...] [--timeout 25]

Examples:
  # Windows:  --cmd "C:/app/hermes-venv/Scripts/python.exe"
  # Linux:    --cmd python3
  python spawn_mcp_call.py --cmd <python> \
      --server PKG/mcp/pentrack/mcp_server.py --tool project_list
  python spawn_mcp_call.py --cmd <python> \
      --server PKG/mcp/platform-vuln/platform_vuln_mcp.py --tool record_vulnerability \
      --args '{"project_id":"<uuid>","title":"t","severity":"info"}' \
      --env PLATFORM_DB=<path/to/conversations.db>

Notes:
- The server reads same-dir config (.drt_config.json) via __file__ — no cwd needed.
- A stdio server exiting rc=0 instantly on EOF stdin is NORMAL, not a crash.
"""
import argparse
import json
import os
import queue
import subprocess
import sys
import threading


def spawn_call(exe, server, tool, args, env=None, timeout=25):
    cmd = [exe, server]
    e = dict(os.environ)
    if env:
        e.update(env)
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, env=e)
    req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                      "params": {"name": tool, "arguments": args}},
                     ensure_ascii=False).encode("utf-8") + b"\n"
    p.stdin.write(req)
    p.stdin.flush()
    q = queue.Queue()

    def rd():
        try:
            q.put(p.stdout.readline())
        except Exception as ex:  # noqa: BLE001
            q.put(None)

    threading.Thread(target=rd, daemon=True).start()
    try:
        line = q.get(timeout=timeout)
    except queue.Empty:
        line = None
    p.kill()
    if not line:
        return {"error": "TIMEOUT after %ss" % timeout}
    try:
        r = json.loads(line)
        return json.loads(r["result"]["content"][0]["text"])
    except Exception as ex:  # noqa: BLE001
        return {"error": str(ex), "raw": (line or b"")[:300].decode("utf-8", "replace")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cmd", required=True, help="interpreter/exe (absolute path)")
    ap.add_argument("--server", required=True, help="mcp_server.py path (absolute)")
    ap.add_argument("--tool", required=True, help="tool name, e.g. project_list")
    ap.add_argument("--args", default="{}", help='tool arguments JSON, e.g. {"project_id":"x"}')
    ap.add_argument("--env", action="append", default=[], help="KEY=VALUE for server env")
    ap.add_argument("--timeout", type=int, default=25)
    a = ap.parse_args()
    try:
        tool_args = json.loads(a.args)
    except json.JSONDecodeError:
        sys.exit("--args must be valid JSON")
    env = {}
    for kv in a.env:
        k, _, v = kv.partition("=")
        env[k] = v
    print(json.dumps(spawn_call(a.cmd, a.server, a.tool, tool_args, env, a.timeout),
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
