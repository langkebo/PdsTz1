#!/usr/bin/env python3
"""通过 Docker API exec 进 Redis 容器 dump key"""
import os
import json, urllib.request, time

BASE = os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")

def api(method, path, data=None):
    req = urllib.request.Request(f"{BASE}{path}", method=method)
    if data is not None:
        req.data = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode("utf-8-sig")
    except Exception as e:
        return f"ERROR: {e}"

# 1. 找 Redis 容器
containers = json.loads(api("GET", "/containers/json?all=true"))
redis_id = None
for c in containers:
    if "redis" in c["Image"].lower():
        redis_id = c["Id"]
        break

if not redis_id:
    print("NO_REDIS_CONTAINER")
    exit()

print(f"REDIS_CONTAINER: {redis_id[:12]}")

# 2. exec redis-cli KEYS *
exec_data = {"Cmd": ["redis-cli", "KEYS", "*"], "AttachStdout": True, "AttachStderr": True}
exec_resp = json.loads(api("POST", f"/containers/{redis_id}/exec", exec_data))
exec_id = exec_resp.get("Id", "")
print(f"EXEC_ID: {exec_id}")

if exec_id:
    # start exec
    sock_data = json.dumps({"Detach": False, "Tty": False}).encode()
    req = urllib.request.Request(f"{BASE}/exec/{exec_id}/start", data=sock_data, method="POST")
    req.add_header("Content-Type", "application/json")
    resp = urllib.request.urlopen(req, timeout=15)
    raw = resp.read()
    # strip Docker exec header (8 bytes per frame)
    result = ""
    for chunk in [raw[i:i+4096] for i in range(0, len(raw), 4096)]:
        # Docker exec multiplexed: [stream_id (1B) + reserved (3B) + len (4B)] + payload
        while len(chunk) > 8:
            hdr = chunk[:8]
            payload_len = int.from_bytes(hdr[4:8], 'big')
            payload = chunk[8:8+payload_len]
            if hdr[0] == 0:  # stdin
                result += payload.decode("utf-8", errors="replace")
            elif hdr[0] == 1:  # stdout
                result += payload.decode("utf-8", errors="replace")
            elif hdr[0] == 2:  # stderr
                result += "\n[STDERR] " + payload.decode("utf-8", errors="replace")
            chunk = chunk[8+payload_len:]
    print(f"\n=== REDIS KEYS ===")
    print(result.strip())

    # 3. GET a few sample keys if any
    keys = [k.strip() for k in result.split("\n") if k.strip() and not k.startswith("[STDERR]")]
    for k in keys[:5]:
        exec_data2 = {"Cmd": ["redis-cli", "GET", k], "AttachStdout": True}
        exec_resp2 = json.loads(api("POST", f"/containers/{redis_id}/exec", exec_data2))
        eid2 = exec_resp2.get("Id", "")
        if eid2:
            req2 = urllib.request.Request(f"{BASE}/exec/{eid2}/start", data=sock_data, method="POST")
            req2.add_header("Content-Type", "application/json")
            resp2 = urllib.request.urlopen(req2, timeout=10)
            raw2 = resp2.read()
            val = ""
            while len(raw2) > 8:
                plen = int.from_bytes(raw2[4:8], 'big')
                val += raw2[8:8+plen].decode("utf-8", errors="replace")
                raw2 = raw2[8+plen:]
            print(f"\n  [{k}] = {val[:200]}")
