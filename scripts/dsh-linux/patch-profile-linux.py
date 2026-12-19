#!/usr/bin/env python3
"""让 dsh-home/profiles/desktop/cordis.patch.yml 在 Linux 上可用（幂等）。

执行内容：
- PTC_NODE_LAUNCH_V1：ptc-runtime 的 executable 原先固定指向随包
  resources/runtime/primary-runtime/dependencies/node/bin/node.exe（Windows PE）。
  改为：win32 保持原逻辑；其他平台用 DSH_DESKTOP_NODE_EXECUTABLE（node 启动器会设）
  或 process.execPath（宿主 node）。
- 停用与 DSH 0.3.0-rc.4 不兼容的插件行（重复执行不会重复注释）：
    * dsh-desktop-preset-transfer（依赖已移除的 @deepseek-ai/dsh-agent-presets）
    * dsh-ppt-composer（@0.1.1-rc.2 要求 @deepseek-ai/dsh-invariants ^0.1.2-alpha.4）
    * drt-fpguard4（@0.1.0 要求 engines.dsh ^0.2.1-alpha.2）
- 停用 preset-pentest 中的 tool-subagent-list-agents 插件行（重复执行不会重复注释）：
    DSH 0.3.0-rc.4 已把 list_agents 并入 @deepseek-ai/dsh-tool-subagent-control
    主入口（不再导出 ./list-agents 子路径）；保留该行会让 preset 校验失败
    （agent-preset/invalid: tool-subagent-list-agents ... never started），
    导致所有走默认 pentest preset 的会话无法创建（渗透 Bot 不能新建/打开会话）。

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

orig = open(p, encoding="utf-8").read()
s = orig
applied = []

# 1) PTC_NODE_LAUNCH_V1
if "DSH_DESKTOP_NODE_EXECUTABLE" in s:
    print("skip (already patched): PTC_NODE_LAUNCH_V1")
else:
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
    s, n = pat.subn(lambda _m: new, s, count=1)
    if n != 1:
        print("PTC_NODE_LAUNCH_V1: pattern not found (1 expected, got %d)" % n)
        sys.exit(2)
    applied.append("PTC_NODE_LAUNCH_V1")

# 2) 停用与 DSH 0.3.0-rc.4 不兼容的插件（注释掉对应插件行）
INCOMPATIBLE = [
    (
        "dsh-desktop-preset-transfer",
        re.compile(
            r"(?m)^- insert:\n"
            r"    - id: dsh-desktop-preset-transfer\n"
            r"      name: dsh-desktop-preset-transfer\n"
        ),
    ),
    (
        "dsh-ppt-composer",
        re.compile(
            r"(?m)^    - id: dsh-ppt-composer\n"
            r"      name: 'dsh-ppt-composer'\n"
            r"      config:\n"
            r"        root: !!js dshHomePath\('kimi-ppt'\)\n"
        ),
    ),
    (
        "drt-fpguard4",
        re.compile(
            r"(?m)^- insert:\n"
            r"    - id: drt-fpguard4\n"
            r"      name: dsh-drt-fpguard4\n"
        ),
    ),
]

for plugin_id, pat in INCOMPATIBLE:
    m = pat.search(s)
    if not m:
        print("skip (already disabled or absent): %s" % plugin_id)
        continue
    lines = m.group(0).splitlines(keepends=True)
    commented = "".join("#" + line for line in lines)
    marker = "# Linux DSH 0.3.0-rc.4 不兼容，已由 patch-profile-linux.py 停用：%s\n" % plugin_id
    s = s[: m.start()] + marker + commented + s[m.end() :]
    applied.append("disable:%s" % plugin_id)

# 3) preset-pentest 中已失效的 list-agents 子路径插件行（缩进不定，按行匹配）
LIST_AGENTS = re.compile(
    r"(?m)^(?P<indent>[ \t]*)- id: tool-subagent-list-agents\n"
    r"(?P=indent)  name: '@deepseek-ai/dsh-tool-subagent-control/list-agents'\n"
)
m = LIST_AGENTS.search(s)
if not m:
    print("skip (already disabled or absent): tool-subagent-list-agents")
else:
    lines = m.group(0).splitlines(keepends=True)
    commented = "".join("#" + line for line in lines)
    marker = (
        "# Linux DSH 0.3.0-rc.4: list_agents 已并入主入口，"
        "保留该行会导致 agent-preset/invalid、会话无法创建；已由 patch-profile-linux.py 停用\n"
    )
    s = s[: m.start()] + marker + commented + s[m.end() :]
    applied.append("disable:tool-subagent-list-agents")

if s != orig:
    bak = p + ".bak-linux"
    if not os.path.exists(bak):
        shutil.copy2(p, bak)
    open(p, "w", encoding="utf-8", newline="\n").write(s)
    print("patched (%s): %s" % (", ".join(applied), p))
else:
    print("already patched (no changes):", p)
