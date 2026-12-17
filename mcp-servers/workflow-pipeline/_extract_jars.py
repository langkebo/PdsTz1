#!/usr/bin/env python3
"""Extract config files from Spring Boot JARs via Docker exec"""
import os
import json, urllib.request, time, os, re

BASE = os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")
TARGETS = {
    "46625f912813": "shield",
    "24095e45a679": "star",
    "47bf6cb482b7": "aurora",
    "42291272cfcf": "beidou",
    "6f451e4cdb0d": "heating",
}

def api(method, path, data=None):
    req = urllib.request.Request(f"{BASE}{path}", method=method)
    if data is not None:
        req.data = json.dumps(data).encode()
        req.add_header("Content-Type", "application/json")
    for a in range(3):
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            return f"HTTPERR:{e.code}:{e.read()[:300]}".encode()
        except Exception as e:
            if a < 2: time.sleep(1)
            else: return str(e).encode()

def exec_cmd(cid, cmd):
    try:
        cr = json.loads(api("POST", f"/containers/{cid}/exec", {"Cmd": cmd, "AttachStdout": True, "AttachStderr": True}))
        eid = cr["Id"]
    except Exception as e:
        return f"CREATE_FAIL: {e}"
    time.sleep(0.3)
    sock = json.dumps({"Detach": False, "Tty": False}).encode()
    req = urllib.request.Request(f"{BASE}/exec/{eid}/start", data=sock, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        raw = urllib.request.urlopen(req, timeout=15).read()
    except urllib.error.HTTPError as e:
        return f"START_ERR:{e.code}"
    out = []
    while len(raw) > 8:
        pl = int.from_bytes(raw[4:8], "big")
        out.append(raw[8:8+pl].decode("utf-8","replace"))
        raw = raw[8+pl:]
    return "".join(out)

for cid, label in TARGETS.items():
    print(f"\n{'='*60}")
    print(f"=== {label.upper()} ({cid[:12]}) ===")
    print(f"{'='*60}")

    # List all files in JAR
    r = exec_cmd(cid, ["unzip", "-l", "/app/app.jar"])
    if r:
        # Find config and controller files
        lines = r.split("\n")
        config_files = [l for l in lines if any(x in l.lower() for x in [".properties", ".yml", ".yaml", ".xml", ".json"]) and "pom.xml" not in l]
        controller_files = [l for l in lines if "controller" in l.lower() or "service" in l.lower() or "dao" in l.lower() or "repository" in l.lower()]
        print(f"  Config files ({len(config_files)}):")
        for f in config_files[:10]:
            parts = f.split()
            if parts:
                print(f"    {parts[-1]}")
        print(f"  Controller/Service files ({len(controller_files)}):")
        for f in controller_files[:10]:
            parts = f.split()
            if parts:
                print(f"    {parts[-1]}")

    # Extract application.properties
    for path in ["BOOT-INF/classes/application.properties", "BOOT-INF/classes/application.yml", "application.properties"]:
        r = exec_cmd(cid, ["unzip", "-p", "/app/app.jar", path])
        if r and "caution" not in r[:20] and len(r) > 10:
            # Mask any obvious passwords but show the structure
            masked = re.sub(r'(password|secret|key|token|pwd)=([^\n]+)', r'\1=***MASKED***', r)
            print(f"\n  [{path}]:\n{masked[:2000]}")
            break

    # Extract admin controller source
    ctrl = exec_cmd(cid, ["unzip", "-p", "/app/app.jar", "BOOT-INF/classes/com/shield/controller/AdminController.class"])
    if ctrl and "caution" not in ctrl[:20]:
        # Strings from class file
        strings = re.findall(r'[\x20-\x7e]{4,}', ctrl)
        interesting = [s for s in strings if any(x in s.lower() for x in ["password", "token", "jwt", "secret", "auth", "login", "user", "admin"])]
        if interesting:
            print(f"\n  AdminController strings: {interesting[:20]}")

    # Try other ways to find endpoint info
    r = exec_cmd(cid, ["unzip", "-p", "/app/app.jar", "BOOT-INF/classes/application.properties"])
    if r and "caution" not in r[:20]:
        # Also show the raw content
        pass

    # Check BOOT-INF/lib for any extra info
    r = exec_cmd(cid, ["unzip", "-p", "/app/app.jar", "META-INF/MANIFEST.MF"])
    if r and "caution" not in r[:20]:
        print(f"\n  MANIFEST.MF:\n{r[:500]}")
