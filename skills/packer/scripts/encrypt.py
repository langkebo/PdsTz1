#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Packer - shellcode 加密工具（多字节 XOR / AES-CBC）。

配合 `references/loader-tricks.md`（分离加载/加密）与 `references/evasion-methods.md`（数据层对抗）使用。

用法:
  python encrypt.py <shellcode.bin> --mode xor  --out payload.enc.bin [--key <hex 多字节>]
  python encrypt.py <shellcode.bin> --mode aes  --out payload.enc.bin [--key <16/24/32 hex>]
  python encrypt.py <shellcode.bin> --mode both --out payload  # 先 XOR 再 AES（链式）
  python encrypt.py <shellcode.bin> --mode none                # 仅校验/查看信息

输出:
  - 加密后的文件（*.enc.bin）
  - 同目录生成 `<out>.key.txt`：记录 key / iv / 模式 / 原始大小（供加载器内嵌使用）
  - 打印 Go 可直接粘贴的 KEY / ciphertext 字节数组（--print-go）

安全说明:
  仅用于授权渗透/靶场；本脚本不连接网络、不执行 shellcode。
"""
import argparse
import os
import random
import struct
import sys

try:
    from Crypto.Cipher import AES  # pycryptodome
    HAVE_AES = True
except Exception:  # pragma: no cover - 环境无 pycryptodome 时降级
    HAVE_AES = False


def rkey(n: int) -> bytes:
    """生成 n 字节随机 key（1..255，避免全 0）。"""
    return bytes(random.randint(1, 255) for _ in range(n))


def xor_bytes(data: bytes, key: bytes) -> bytes:
    """多字节循环 XOR（对称）。"""
    if not key:
        raise ValueError("key 不能为空")
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _pkcs7(data: bytes, block: int = 16) -> bytes:
    pad = block - (len(data) % block)
    return data + bytes([pad]) * pad


def _unpkcs7(data: bytes) -> bytes:
    if not data:
        return data
    pad = data[-1]
    return data[:-pad] if 1 <= pad <= 16 else data


def _aes_encrypt(data: bytes, key: bytes, iv: bytes, mode: str) -> bytes:
    if not HAVE_AES:
        raise RuntimeError("缺少 pycryptodome（pip install pycryptodome），无法用 AES")
    if len(key) not in (16, 24, 32):
        raise ValueError("AES key 必须 16/24/32 字节")
    data = _pkcs7(data, 16)
    if mode == "ecb":
        cipher = AES.new(key, AES.MODE_ECB)
        return cipher.encrypt(data)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return cipher.encrypt(data)


def _aes_decrypt(data: bytes, key: bytes, iv: bytes, mode: str) -> bytes:
    if not HAVE_AES:
        raise RuntimeError("缺少 pycryptodome，无法用 AES 解密")
    if mode == "ecb":
        cipher = AES.new(key, AES.MODE_ECB)
        out = cipher.decrypt(data)
    else:
        cipher = AES.new(key, AES.MODE_CBC, iv)
        out = cipher.decrypt(data)
    return _unpkcs7(out)


def to_go_bytes(data: bytes) -> str:
    return ",".join(f"0x{b:02X}" for b in data)


def parse_hex(s: str):
    s = s.strip().replace("0x", "").replace(",", "").replace(" ", "")
    if len(s) % 2:
        raise SystemExit("key 必须是偶数位 hex")
    return bytes.fromhex(s)


def main() -> int:
    ap = argparse.ArgumentParser(description="Packer shellcode 加密工具（多字节 XOR / AES）")
    ap.add_argument("input", help="shellcode 文件（.bin 或 .raw）")
    ap.add_argument("--mode", choices=["xor", "aes", "both", "none"], default="xor",
                    help="xor=多字节XOR / aes=AES-CBC(或ECB) / both=XOR后AES链式 / none=仅查看")
    ap.add_argument("--aes-mode", choices=["cbc", "ecb"], default="cbc")
    ap.add_argument("--out", default=None, help="输出文件（默认 <input>.enc.bin）")
    ap.add_argument("--key", default=None, help="hex key（不传则随机生成；aes 需 16/24/32 字节）")
    ap.add_argument("--iv", default=None, help="AES-CBC 的 16 字节 IV（hex；默认随机）")
    ap.add_argument("--print-go", action="store_true", help="打印 Go 可粘贴的字节数组")
    args = ap.parse_args()

    if not os.path.exists(args.input):
        print(f"[!] 找不到 {args.input}")
        return 1
    data = open(args.input, "rb").read()
    out = args.out or (args.input + ".enc.bin")
    notes = []

    if args.mode == "none":
        print(f"输入: {args.input} ({len(data)} bytes)")
        print(f"前 16 字节: {data[:16].hex(' ')}")
        return 0

    cipher = data
    if args.mode in ("xor", "both"):
        if args.key:
            key = parse_hex(args.key)
        else:
            key = rkey(random.choice([8, 10, 16]))
        cipher = xor_bytes(cipher, key)
        notes.append(f"xor_key_hex={key.hex()}")
        notes.append(f"xor_key_len={len(key)}")

    if args.mode in ("aes", "both"):
        if args.key:
            akey = parse_hex(args.key)
        else:
            akey = rkey(16)
        if len(akey) not in (16, 24, 32):
            print("[!] AES key 必须是 16/24/32 字节；请用 --key 指定 hex")
            return 1
        if args.iv:
            iv = parse_hex(args.iv)
            if len(iv) != 16:
                print("[!] IV 必须是 16 字节")
                return 1
        else:
            iv = rkey(16)
        cipher = _aes_encrypt(cipher, akey, iv, args.aes_mode)
        notes.append(f"aes_key_hex={akey.hex()}")
        notes.append(f"aes_iv_hex={iv.hex()}")
        notes.append(f"aes_mode={args.aes_mode}")

    open(out, "wb").write(cipher)
    print(f"[OK] {args.mode} 加密完成: {args.input} ({len(data)}B) -> {out} ({len(cipher)}B)")
    for n in notes:
        print("  " + n)

    # key 备注文件
    kf = out + ".key.txt"
    with open(kf, "w", encoding="utf-8") as f:
        f.write("input=%s\nsize=%d\nmode=%s\n" % (args.input, len(data), args.mode))
        f.write("\n".join(notes) + "\n")
    print(f"  key 备注: {kf}")

    if args.print_go:
        print("\n// Go: ciphertext")
        print("cipher := []byte{%s}" % to_go_bytes(cipher))
        for n in notes:
            if n.startswith("xor_key_hex="):
                print("xorKey := []byte{%s}" % to_go_bytes(bytes.fromhex(n.split("=")[1])))
            if n.startswith("aes_key_hex="):
                print("aesKey := []byte{%s}" % to_go_bytes(bytes.fromhex(n.split("=")[1])))
            if n.startswith("aes_iv_hex="):
                print("aesIV  := []byte{%s}" % to_go_bytes(bytes.fromhex(n.split("=")[1])))

    return 0


if __name__ == "__main__":
    sys.exit(main())
