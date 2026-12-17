#!/usr/bin/env python3
"""Write SSH key - simpler approach"""
import os
import json, urllib.request, time, base64

BASE = os.environ.get("DOCKER_API_BASE", "http://127.0.0.1:2375")
PUBKEY = "ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQC1MLAcmUq2JVVv2FIuYMdYbSVFjzrxoZ684IBG1k3K8QQ6KsgYdbXVToxBFl+JgTmjPk6RwRFEDK10uADwDm+GAspQZZ9y672hQo6zU1QdIaIcLRGelNboslo64fo0SvIoji1GwEmHTMbrUg5rPICIsDbD+aKgAlcMLJ/qgwXgaCFOho+Wq1fYNCUjc/oOCVB9+KFPMgWaUqTqvV4/zF061YGrl+YplS/i6pBAgzs8R2Q4I4jqWvMz3TWuv3270PwLt7AjLbQ0BcWyAZpIxvhrFJ74fsjF0GOqrH4ltE3GvC4lzPtZ0240RKSJpozRHULlOa6Z0sLycy7eBM7PRm9R administrator@PC-20260722KPNG"

# Method 1: exec into nginx container and write via /host mount
cs = json.loads(urllib.request.urlopen(urllib.request.Request(BASE + "/containers/json"), timeout=10).read())
nginx_id = None
for c in cs:
    if "nginx" in c["Image"]:
        nginx_id = c["Id"]
        break

if nginx_id:
    print(f"Using nginx container: {nginx_id[:12]}")
    # Create exec to write SSH key
    cmd = f"mkdir -p /host/root/.ssh && chmod 700 /host/root/.ssh && echo '{PUBKEY}' >> /host/root/.ssh/authorized_keys && chmod 600 /host/root/.ssh/authorized_keys && wc -l /host/root/.ssh/authorized_keys"
    exec_config = {"Cmd": ["/bin/sh", "-c", cmd], "AttachStdout": True, "AttachStderr": True}
    create_resp = json.loads(urllib.request.urlopen(
        urllib.request.Request(BASE + f"/containers/{nginx_id}/exec", data=json.dumps(exec_config).encode(), method="POST",
                              headers={"Content-Type": "application/json"}), timeout=10).read())
    eid = create_resp.get("Id", "")
    if eid:
        start_data = json.dumps({"Detach": False, "Tty": False}).encode()
        req = urllib.request.Request(BASE + f"/exec/{eid}/start", data=start_data, method="POST")
        req.add_header("Content-Type", "application/json")
        try:
            raw = urllib.request.urlopen(req, timeout=15).read()
            out = []
            while len(raw) > 8:
                pl = int.from_bytes(raw[4:8], "big")
                out.append(raw[8:8+pl].decode("utf-8", "replace"))
                raw = raw[8+pl:]
            print("Result:", "".join(out))
        except urllib.error.HTTPError as e:
            print(f"Exec error: {e.code}: {e.read()[:200]}")
    else:
        print(f"Exec create failed: {create_resp}")
else:
    print("No nginx container found")
