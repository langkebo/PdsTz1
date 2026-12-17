#!/usr/bin/env python3
"""Get full container IDs and try working Docker exec"""
import os
import json, urllib.request, time

BASE = os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")

def api(method, path, data=None):
    req = urllib.request.Request(f"{BASE}{path}", method=method)
    if data is not None:
        body = json.dumps(data)
        req.data = body.encode()
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        return f"ERROR: {e.code} {e.read()[:500]}".encode()
    except Exception as e:
        return str(e).encode()

# 1. Get all containers with full IDs
cs = json.loads(api("GET", "/containers/json"))
print(f"Total running: {len(cs)}")
for c in cs:
    img = c["Image"]
    ports = [(p.get("PublicPort","?"), p["PrivatePort"]) for p in c.get("Ports",[])]
    print(f"  {c['Id'][:12]} | {img:40s} | ports: {ports}")
    if "redis" in img.lower():
        FULL_ID = c["Id"]
        print(f"\n>>> REDIS FULL ID: {FULL_ID}")

# 2. Try simple exec on any Java container first
if cs:
    target = cs[0]  # first container
    tid = target["Id"]
    print(f"\n--- Testing exec on: {target['Image']} ({tid[:12]}) ---")
    exec_body = {"Cmd": ["whoami"], "AttachStdout": True, "AttachStderr": True}
    print(f"Sending: {json.dumps(exec_body)}")
    raw = api("POST", f"/containers/{tid}/exec", exec_body)
    print(f"Exec create response: {raw.decode('utf-8','replace')[:300]}")
    try:
        create_resp = json.loads(raw)
        eid = create_resp.get("Id","")
        if eid:
            time.sleep(1)
            start_body = json.dumps({"Detach": False, "Tty": False}).encode()
            req = urllib.request.Request(f"{BASE}/exec/{eid}/start", data=start_body, method="POST")
            req.add_header("Content-Type", "application/json")
            resp = urllib.request.urlopen(req, timeout=10)
            raw_resp = resp.read()
            print(f"Exec start response ({len(raw_resp)} bytes):")
            # Parse multiplexed streams
            pos = 0
            while pos + 8 <= len(raw_resp):
                sid = raw_resp[pos]
                plen = int.from_bytes(raw_resp[pos+4:pos+8], 'big')
                payload = raw_resp[pos+8:pos+8+plen]
                print(f"  stream={sid} len={plen}: {payload.decode('utf-8','replace')}")
                pos += 8 + plen
    except Exception as e:
        print(f"Exec failed: {e}")
