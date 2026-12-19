#!/usr/bin/env python3
"""让 dsh-home/profiles/desktop/cordis.patch.yml 在 Linux 上可用（幂等）。

- PTC_NODE_LAUNCH_V1：ptc-runtime 的 executable 原先固定指向随包
  resources/runtime/primary-runtime/dependencies/node/bin/node.exe（Windows PE）。
  改为：win32 保持原逻辑；其他平台用 DSH_DESKTOP_NODE_EXECUTABLE（node 启动器会设）
  或 process.execPath（宿主 node）。

用法：
  python3 scripts/dsh-linux/patch-profile-linux.py [<PdsTz 根目录>]
"""
import os
import re
import shutil
import sys

root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", ".."))
p = os.path.join(root, "dsh-home", "profiles", "desktop", "cordis.patch.yml")
if not os.path.exists(p):
    print("missing:", p)
    sys.exit(1)

s = open(p, encoding="utf-8").read()
if "DSH_DESKTOP_NODE_EXECUTABLE" in s:
    print("already patched:", p)
    sys.exit(0)

pat = re.compile(
    r"      executable: !!js \"process\.env\.DSH_HOME\.replace\(.*?dependencies/node/bin/node\.exe'\"",
    re.S,
)
new = (
    "      executable: !!js \"process.platform === 'win32' ? "
    "process.env.DSH_HOME.replace(/[\\\\\\\\/]$/, '').replace(/[\\\\\\\\/][^\\\\\\\\/]*$/, '') + "
    "'/resources/runtime/primary-runtime/dependencies/node/bin/node.exe' : "
    "(process.env.DSH_DESKTOP_NODE_EXECUTABLE || process.execPath)\""
)
ns, n = pat.subn(lambda _m: new, s, count=1)
if n != 1:
    print("pattern not found (1 expected, got %d)" % n)
    sys.exit(2)
bak = p + ".bak-linux"
if not os.path.exists(bak):
    shutil.copy2(p, bak)
open(p, "w", encoding="utf-8", newline="\n").write(ns)
print("patched:", p)
