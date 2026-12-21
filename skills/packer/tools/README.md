# tools 目录

本目录存放外部二进制工具与运行时依赖。

## 当前内容

| 文件 | 版本 | 用途 | 来源 |
|------|------|------|------|
| `sgn.exe` | v2.0.1 | SGN 多态编码器 | https://github.com/EgeBalci/sgn |
| `keystone.dll` | — | SGN 依赖的汇编引擎 | 随 sgn 发布 |

## 约定

- 二进制工具统一放 `tools/`，不放 `scripts/`
- 新增工具时同步更新此文件，记录版本和来源
- 升级工具时保留旧版本记录（不删除历史行，追加新行并标注"已替换"）

## 脚本依赖说明（scripts/encrypt.py）

| 依赖 | 用途 | 说明 |
|---|---|---|
| Python3 标准库 | 多字节 XOR 加密（`--mode xor`） | 无第三方依赖 |
| `pycryptodome`（`Crypto.Cipher.AES`） | AES-CBC/ECB 加密（`--mode aes`/`both`） | 随包 Python 自带；系统 Python 可 `pip install pycryptodome` |
