#!/usr/bin/env python3
"""Extract strings from class files inside JAR to find API params"""
import json, urllib.request, time, os, re, base64

BASE = os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")

def exec_cmd(cid, cmd):
    cr = json.loads(api("POST", f"/containers/{cid}/exec", {"Cmd": cmd, "AttachStdout": True, "AttachStderr": True}))
    eid = cr["Id"]
    time.sleep(0.3)
    sock = json.dumps({"Detach": False, "Tty": False}).encode()
    req = urllib.request.Request(f"{BASE}/exec/{eid}/start", data=sock, method="POST")
    req.add_header("Content-Type", "application/json")
    raw = urllib.request.urlopen(req, timeout=15).read()
    out = []
    while len(raw) > 8:
        pl = int.from_bytes(raw[4:8], "big")
        out.append(raw[8:8+pl].decode("utf-8","replace"))
        raw = raw[8+pl:]
    return "".join(out)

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

def extract_class_strings(data):
    # Extract readable ASCII strings >= 3 chars from binary class data
    strings = re.findall(r'[\x20-\x7e]{3,}', data)
    return strings

def get_jar_class(cid, class_path):
    data = api("GET", f"/containers/{cid}/archive?path=/app/app.jar")
    # Can't directly extract from archive endpoint easily
    return None

CONTAINERS = {
    "46625f912813": "shield",
    "24095e45a679": "star",
    "47bf6cb482b7": "aurora",
    "42291272cfcf": "beidou",
    "6f451e4cdb0d": "heating",
}

for cid, label in CONTAINERS.items():
    print(f"\n{'='*60}")
    print(f"=== {label.upper()} ===")

    # Extract specific class files via unzip to stdout
    class_paths = {
        "shield": "BOOT-INF/classes/com/target/shield/controller/AdminController.class",
        "star": "BOOT-INF/classes/com/target/star/controller/LoginController.class",
        "aurora": "BOOT-INF/classes/com/target/aurora/controller/AuthController.class",
        "beidou": "BOOT-INF/classes/com/target/beidou/controller/AdminController.class",
        "heating": "BOOT-INF/classes/com/target/heating/controller/CustomerController.class",
    }

    cp = class_paths.get(label)
    if cp:
        raw = exec_cmd(cid, ["unzip", "-p", "/app/app.jar", cp])
        if raw and "caution" not in raw[:20] and len(raw) > 100:
            strings = extract_class_strings(raw)
            interesting = [s for s in strings if any(x in s.lower() for x in ["password", "token", "jwt", "secret", "auth", "login", "user", "admin", "add", "list", "api", "key", "sign", "encrypt", "username", "role", "create", "delete", "update", "get", "post", "put", "request", "path", "value", "param", "model"]) or s.startswith("/")]
            if interesting:
                # Deduplicate
                seen = set()
                unique = []
                for s in interesting:
                    if s not in seen and len(s) > 2:
                        seen.add(s)
                        unique.append(s)
                print(f"  Controller strings ({len(unique)}):")
                for s in unique:
                    print(f"    {s}")

    # Also extract spring configuration metadata if exists
    additional = exec_cmd(cid, ["unzip", "-p", "/app/app.jar", "META-INF/spring-configuration-metadata.json", "2>/dev/null"])
    if additional and "caution" not in additional[:20] and len(additional) > 10:
        print(f"  Spring config metadata found ({len(additional)} bytes)")
        try:
            meta = json.loads(additional)
            props = meta.get("properties", [])
            for p in props:
                if any(x in p.get("name","").lower() for x in ["password", "secret", "key", "jdbc", "datasource", "jwt"]):
                    print(f"    {p.get('name')}: {p.get('defaultValue','')}")
        except:
            print(f"  (raw): {additional[:500]}")
