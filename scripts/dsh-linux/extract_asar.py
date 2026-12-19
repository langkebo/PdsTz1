#!/usr/bin/env python3
"""从 resources/app.asar 提取 DSH 运行时（dsh/ 子树）到独立目录，供 Linux 用系统 node 启动。

用法：
  python3 scripts/dsh-linux/extract_asar.py <resources 目录> <输出目录>

- 只提取 app.asar 里的 `dsh/` 子树（@deepseek-ai/dsh 运行时 + 依赖）。
- 头部标记 unpacked 的文件改从 <resources>/app.asar.unpacked/dsh/ 读取（原生模块等）。
- 产物结构：<输出目录>/node_modules/... package.json desktop-runtime.json
  （即与 Electron 主进程传给 desktop-host 的 runtimeDir 同构）
"""
import json
import os
import shutil
import struct
import sys


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    resources = os.path.abspath(sys.argv[1])
    out = os.path.abspath(sys.argv[2])
    asar = os.path.join(resources, "app.asar")
    unpacked_root = os.path.join(resources, "app.asar.unpacked", "dsh")
    with open(asar, "rb") as f:
        head = f.read(16)
        header_size = struct.unpack("<I", head[4:8])[0]
        json_len = struct.unpack("<I", head[12:16])[0]
        header = json.loads(f.read(json_len).decode("utf-8"))
    base = 8 + header_size
    dsh = header["files"]["dsh"]["files"]

    os.makedirs(out, exist_ok=True)
    counts = {"files": 0, "bytes": 0, "unpacked": 0}

    def extract(node, rel, f):
        if "files" in node:
            os.makedirs(os.path.join(out, rel), exist_ok=True)
            for name, child in node["files"].items():
                extract(child, os.path.join(rel, name) if rel else name, f)
            return
        target = os.path.join(out, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if node.get("unpacked"):
            src = os.path.join(unpacked_root, rel)
            if not os.path.exists(src):
                print("  [warn] unpacked 源缺失: " + rel)
                return
            shutil.copy2(src, target)
            counts["unpacked"] += 1
        else:
            f.seek(base + int(node["offset"]))
            with open(target, "wb") as w:
                remaining = int(node["size"])
                while remaining > 0:
                    chunk = f.read(min(remaining, 1 << 20))
                    if not chunk:
                        break
                    w.write(chunk)
                    remaining -= len(chunk)
        counts["files"] += 1
        counts["bytes"] += int(node.get("size", 0))

    with open(asar, "rb") as f:
        for name, node in dsh.items():
            extract(node, name, f)
    print("extracted files=%d bytes=%d (%.1f MB) unpacked=%d -> %s" % (
        counts["files"], counts["bytes"], counts["bytes"] / 1048576.0, counts["unpacked"], out))


if __name__ == "__main__":
    main()
