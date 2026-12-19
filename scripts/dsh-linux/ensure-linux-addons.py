#!/usr/bin/env python3
"""确保 DSH 在 Linux 上所需的可选原生包就位（幂等）。

背景：从 Electron asar 抽出的 dsh-linux/node_modules 只带 win32 原生包，
Linux 需要对应的可选平台包（如 @deepseek-ai/node-addon-system-linux-x64，
提供 flock/landlock 原生能力）。缺失时，DSH 启动不报错，但恢复/选择会话
（selectModel → resolveAgent → flock）会抛：
  Cannot find module '@deepseek-ai/node-addon-system-linux-x64/package.json'
表现为渗透 Bot 打不开、模型/思考强度不显示。

脚本读取 @deepseek-ai/node-addon-system/package.json 的 optionalDependencies，
对当前平台（linux-x64 / linux-arm64）缺失的包用 npm pack 拉取并解包到 node_modules；
离线或 npm 不可用时给出明确警告并以非 0 退出（调用方按 warning 处理）。

用法：
  python3 scripts/dsh-linux/ensure-linux-addons.py [<PdsTz 根目录>]
"""
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile

root = os.path.abspath(
    sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "..")
)
node_modules = os.path.join(root, "dsh-linux", "node_modules")
if not os.path.isdir(node_modules):
    print("missing:", node_modules)
    sys.exit(1)

arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(
    platform.machine().lower(), platform.machine().lower()
)
if not sys.platform.startswith("linux"):
    print("skip: non-linux platform")
    sys.exit(0)

required = {}
parent = os.path.join(node_modules, "@deepseek-ai", "node-addon-system", "package.json")
if os.path.exists(parent):
    try:
        deps = json.load(open(parent, encoding="utf-8")).get("optionalDependencies") or {}
        for name, ver in deps.items():
            if name.endswith("-linux-" + arch):
                required[name] = ver
    except Exception as e:
        print("warn: read optionalDependencies failed:", e)

# 兜底：即使父包结构变化也保证关键包存在（版本与 0.3.0-rc.4 配套）
required.setdefault("@deepseek-ai/node-addon-system-linux-" + arch, "~0.1.2")

missing = []
for name, ver in required.items():
    dest = os.path.join(node_modules, *name.split("/"))
    if os.path.exists(os.path.join(dest, "package.json")):
        print("ok:", name)
        continue
    missing.append((name, ver, dest))

if not missing:
    sys.exit(0)

npm = shutil.which("npm")
for name, ver, dest in missing:
    if not npm:
        print("missing (no npm):", name)
        continue
    tmp = tempfile.mkdtemp(prefix="dsh-addon-")
    try:
        spec = "%s@%s" % (name, ver)
        r = subprocess.run(
            [npm, "pack", spec, "--silent"],
            cwd=tmp,
            capture_output=True,
            text=True,
            timeout=120,
        )
        out = (r.stdout or "").strip().splitlines()
        tgz = os.path.join(tmp, out[-1]) if out else ""
        if r.returncode != 0 or not tgz or not os.path.exists(tgz):
            print("fetch failed:", spec, (r.stderr or r.stdout or "").strip()[:200])
            continue
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        os.makedirs(dest, exist_ok=True)
        with tarfile.open(tgz) as tf:
            for m in tf.getmembers():
                parts = m.name.split("/", 1)
                if len(parts) < 2 or not parts[1]:
                    continue
                target = os.path.join(dest, *parts[1].split("/"))
                if m.isdir():
                    os.makedirs(target, exist_ok=True)
                elif m.isfile():
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    src = tf.extractfile(m)
                    if src is not None:
                        with open(target, "wb") as f:
                            f.write(src.read())
                        os.chmod(target, m.mode)
        print("installed:", name, ver)
    except Exception as e:
        print("install failed:", name, e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

still = [name for name, _ver, dest in missing if not os.path.exists(os.path.join(dest, "package.json"))]
if still:
    print("still missing:", ", ".join(still))
    sys.exit(2)
sys.exit(0)
