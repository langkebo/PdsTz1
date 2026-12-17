"""解析 swagger api-docs，找 auth/login 接口定义"""
import json, sys, urllib.request

url = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010/v3/api-docs"
try:
    with urllib.request.urlopen(url, timeout=8) as r:
        d = json.loads(r.read().decode())
except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)

print(f"=== Swagger: {url} ===")
print(f"Title: {d.get('info', {}).get('title', '?')}")
print(f"版本: {d.get('info', {}).get('version', '?')}")

for path, methods in d.get('paths', {}).items():
    if any(k in path.lower() for k in ['auth', 'login', 'user', 'admin']):
        print(f"\nPath: {path}")
        for m, spec in methods.items():
            summary = spec.get('summary', '')
            req = spec.get('requestBody', {})
            reqs = []
            if req:
                content = req.get('content', {})
                for ct, c in content.items():
                    schema = c.get('schema', {})
                    ref = schema.get('$ref', '')
                    if ref:
                        # 解析 schema 字段
                        name = ref.split('/')[-1]
                        sch = d.get('components', {}).get('schemas', {}).get(name, {})
                        props = list(sch.get('properties', {}).keys())
                        reqs.append(f"{ct}({props})")
                    else:
                        reqs.append(ct)
            print(f"  {m.upper()} {summary}  body: {reqs}")
