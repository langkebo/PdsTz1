#!/usr/bin/env python3
"""Extract ALL API endpoints from all microservice JARs"""
import os
import json, urllib.request, time, re

BASE = os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")
TARGETS = {
    "46625f912813": "shield",
    "24095e45a679": "star",
    "47bf6cb482b7": "aurora",
    "42291272cfcf": "beidou",
    "6f451e4cdb0d": "heating",
}

def api(m,p,d=None):
    r=urllib.request.Request(BASE+p,method=m)
    if d: r.data=json.dumps(d).encode(); r.add_header('Content-Type','application/json')
    with urllib.request.urlopen(r,timeout=15) as x: return x.read()

def run(cid,cmd):
    e=json.loads(api('POST',f'/containers/{cid}/exec',{'Cmd':cmd,'AttachStdout':True,'AttachStderr':True}))['Id']
    time.sleep(0.3)
    raw=urllib.request.urlopen(urllib.request.Request(BASE+f'/exec/{e}/start',data=json.dumps({'Detach':False,'Tty':False}).encode(),method='POST',headers={'Content-Type':'application/json'}),timeout=15).read()
    out=[]
    while len(raw)>8:
        pl=int.from_bytes(raw[4:8],'big')
        out.append(raw[8:8+pl].decode('utf-8','replace'))
        raw=raw[8+pl:]
    return ''.join(out)

for cid, label in TARGETS.items():
    print(f"\n=== {label.upper()} (container {cid[:12]}) ===")
    # List ALL controller classes
    listing = run(cid, ["unzip", "-l", "/app/app.jar"])
    controllers = [l for l in listing.split("\n") if "controller" in l.lower() and ".class" in l]

    for ctrl in controllers:
        parts = ctrl.split()
        if not parts: continue
        class_path = parts[-1]
        # Convert path like BOOT-INF/classes/com/target/star/controller/LoginController.class
        raw_class = run(cid, ["unzip", "-p", "/app/app.jar", class_path])
        if not raw_class or "caution" in raw_class[:20] or len(raw_class) < 100:
            continue

        # Extract readable strings and find URL mappings
        strings = re.findall(r'[\x20-\x7e]{3,}', raw_class)

        # Look for @RequestMapping, @PostMapping, @GetMapping values
        apis = []
        for s in strings:
            # Spring Boot annotations store URL values as strings
            if s.startswith("/") and len(s) >= 4 and not s.startswith("/host"):
                apis.append(s)
            # Also look for endpoint names
            if s in ["api", "admin", "user", "login", "auth", "device", "customer", "sms", "upload", "add", "list", "register", "delete", "update", "get", "create", "info"]:
                apis.append(s)

        # Look for RequestMapping annotations
        request_mappings = re.findall(r'RequestMapping|PostMapping|GetMapping|DeleteMapping|PutMapping', "|".join(strings))

        # Get class name
        class_name = class_path.split("/")[-1].replace(".class", "")

        # Try to find actual method signatures with endpoint paths
        # The path is usually stored in a constant pool or as a string literal
        # Let's look for consecutive strings that look like path segments
        path_segments = []
        for i, s in enumerate(strings):
            if s in ["GET", "POST", "PUT", "DELETE", "PATCH"]:
                look_back = strings[i-1] if i > 0 else ""
                look_forward = strings[i+1] if i+1 < len(strings) else ""
                if look_back.startswith("/"):
                    path_segments.append(f"[{s}] {look_back}")
                elif look_forward.startswith("/"):
                    path_segments.append(f"[{s}] {look_forward}")

        if apis or request_mappings:
            print(f"  {class_name}:")
            if path_segments:
                for ps in path_segments:
                    print(f"    {ps}")
            if not path_segments and apis:
                print(f"    strings: {apis[:15]}")
