#!/usr/bin/env python3
"""Find actual credentials in heap dump - filter out Java noise"""
import re, os

path = r"C:\Users\Administrator\Desktop\最新版本部署教程\patc0725\desworkflow\results\shiro_heapdump.hprof"

def extract_ascii_strings(data, min_len=6):
    """Extract ASCII strings from binary data"""
    result = []
    current = []
    for byte in data:
        if 32 <= byte <= 126:
            current.append(chr(byte))
        else:
            if len(current) >= min_len:
                result.append(''.join(current))
            current = []
    if len(current) >= min_len:
        result.append(''.join(current))
    return result

# Read file
with open(path, "rb") as f:
    data = f.read()

# Known Shiro keys to search
known_keys = [
    b"kPH+bIxk5D2deZiIxcaaaA==", b"2AvVhdsgUs0FSA3SDFAdag==",
    b"4AvVhmFLUs0KTA3Kprsdag==", b"3AvVhmFLUs0KTA3Kprsdag==",
    b"wGiHplamyXlVB11UXWol8g==", b"Z3VucwAAAAAAAAAAAAAAAAAA",
    b"L7fUFO2sGp8gn3lCopf3Tg==", b"f/SYk2g87kCEz7UlY1MiCg==",
    b"6ZmI6I2j5Y+R5aSn5ZOlAA==", b"1QvU9C3z1Pi7qS/GwR3S3Q==",
    b"5OqJ8Bf/OdNsP9K3IxlvNg==", b"a3dvcmtfY2xvdWRfXw==",
]

print("=== Searching for known Shiro keys ===")
for key in known_keys:
    if key in data:
        print(f"  *** FOUND: {key.decode()} ***")

# Also search for base64 keys in 16-128 char range without "class" in context
text = data.decode("utf-8", errors="replace")

# Patterns for real credential values
patterns = [
    (r'(?:jdbc:mysql|mysql://|jdbc:postgresql|jdbc:oracle)\S+', "JDBC URL"),
    (r'(?:spring\.datasource\.|datasource\.)(?:username|password|url)\s*=\s*\S+', "Spring DS"),
    (r'password\s*[:=]\s*["\']?([^"\'&\s,;}]{6,40})["\']?', "PASSWORD"),
    (r'(?:redis|mongodb)://(?:\w+:\w+@)?[\w.-]+:\d+', "DB URL"),
    (r'[A-Za-z0-9+/]{20,}={0,2}', "BASE64"),
    (r'(?:shiro|cipher|remember)[Mm]e?(?:Key|key|Secret|secret)\s*[:=]\s*\S+', "SHIRO"),
    (r'(?:secret|token|api[_-]?key)\s*[:=]\s*["\']([^"\'&\s]{10,})["\']', "SECRET"),
    (r'\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b', "EMAIL"),
    (r'(?:admin|root|user)\s*[:/\s]\s*(?:admin|password|123456|\w+[_-]\w+)', "CREDENTIAL"),
]

seen = set()
for pat, label in patterns:
    for m in re.finditer(pat, text, re.IGNORECASE):
        val = m.group().strip()
        # Filter Java class noise
        if any(x in val.lower() for x in ['org.springframework', 'java.lang', 'javax.', 'class ', '.class', 'org.apache',
                                           '/usr/', '/tmp/', 'sun.', 'ch.qos', 'com.fasterxml', 'com.zaxxer']):
            continue
        if len(val) < 6 or len(val) > 300:
            continue
        key = f"[{label}] {val[:200]}"
        if key not in seen:
            seen.add(key)
            print(key)

# Also look for IP:port patterns that look like internal services
ip_pattern = r'\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}):\d{2,5}\b'
for m in re.finditer(ip_pattern, text):
    val = m.group()
    if val not in seen:
        seen.add(val)
        print(f"[INTERNAL_IP] {val}")

print(f"\n=== Total non-noise findings: {len([x for x in seen if not x.startswith('INTERNAL_IP')])} ===")
