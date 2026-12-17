#!/usr/bin/env python3
"""Extract secrets from Java heap dump"""
import re, os

path = r"C:\Users\Administrator\Desktop\最新版本部署教程\patc0725\desworkflow\results\shiro_heapdump.hprof"
size = os.path.getsize(path)
print(f"File size: {size:,} bytes ({size/1024/1024:.1f} MB)")

# Read in chunks and extract strings
patterns = [
    (r'(?:password|passwd|pwd|secret)\s*[:=]\s*["\']?([^"\'&\s,;}]{4,60})["\']?', "PASSWORD"),
    (r'(?:jdbc|datasource|spring\.datasource)\S*', "JDBC"),
    (r'(?:shiro\.rememberMe\.cipherKey|cipherKey|rememberMeKey)\s*[:=]\s*["\']?([^"\'&\s,;}]{4,})["\']?', "SHIRO_KEY"),
    (r'(?:redis|mongodb|mysql)://\S+', "DB_URL"),
    (r'[A-Za-z0-9+/]{40,}={0,2}', "BASE64_LONG"),
    (r'(?:password|secret|token|key)\s*[:=]\s*\S{10,}', "CREDENTIAL"),
]

import io
found = set()
with open(path, "rb") as f:
    # Sample chunks at regular intervals
    chunk_size = 5 * 1024 * 1024  # 5MB
    for offset in range(0, size, chunk_size):
        chunk = f.read(min(chunk_size, size - offset))
        try:
            text = chunk.decode("utf-8", errors="replace")
        except:
            text = chunk.decode("latin-1", errors="replace")

        for pat, label in patterns:
            for m in re.finditer(pat, text, re.IGNORECASE):
                match_str = m.group().strip()
                if len(match_str) < 4 or len(match_str) > 200:
                    continue
                key = f"[{label}] {match_str[:150]}"
                if key not in found:
                    found.add(key)
                    print(key)

print(f"\n=== Total unique findings: {len(found)} ===")

# Also try to find Shiro key specifically
with open(path, "rb") as f:
    content = f.read()
    # Classic Shiro keys in base64
    known_keys = ["kPH+bIxk5D2deZiIxcaaaA==", "2AvVhdsgUs0FSA3SDFAdag==", "4AvVhmFLUs0KTA3Kprsdag==",
                  "3AvVhmFLUs0KTA3Kprsdag==", "wGiHplamyXlVB11UXWol8g==", "Z3VucwAAAAAAAAAAAAAAAAAA",
                  "L7fUFO2sGp8gn3lCopf3Tg==", "f/SYk2g87kCEz7UlY1MiCg=="]
    for k in known_keys:
        if k.encode() in content:
            print(f"\n*** FOUND SHIRO KEY: {k} ***")
