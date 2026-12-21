---
name: packer
description: "Shellcode 免杀加载器一键打包（PdsTz 适配版）：把 .bin shellcode 打包成免杀 Windows exe；覆盖 11 种注入技术、SGN 多态编码、反沙箱/反调试、PE 加固（编译参数/资源/签名/加壳/熵值）与分离加载。仅限授权渗透/靶场/自有 C2 研究，需人工显式授权并遵守项目红线（不做持久化驻留、不做无授权分发）。"
license: 来源不明（见 references/overview.md 的许可说明）
metadata:
  pdstz:
    tags: [PdsTz, shellcode, 免杀, packer, loader, Windows, x64, authorized-only]
    scope: authorized-pentest-only
    default_visible: false
---

# Packer - Shellcode 免杀加载器一键打包（PdsTz 适配版）

> **授权与红线（必读，先于正文）**
> - 本 skill 仅用于**已授权的渗透测试 / 靶场演练 / 自有 C2 研究**；调用前须有人工显式授权。
> - 遵守 PdsTz 项目红线（`docs/DesRedTeam-技术文档及功能实现细节.md` §1.3）：**不做持久化驻留、不做无授权分发、不做未授权目标投递**。
> - 本 skill 在 PdsTz 中**默认对所有 agent 不可见**：需在「系统 → Skill」页手工勾选才可见（见 `server/skills_shipped_test.go` 约定）。
> - 产物（免杀 exe）只允许用于授权场景；禁止把 packer 加入 `dsh-home-seed` 出厂预设或其他默认交付面。

## 概述

本 skill 采用"入口文档 + 参考文档"结构。`SKILL.md` 只保留主流程与关键约束，详细实现、验证、排障下沉到 `references/`。

**首次使用建议先阅读：** `references/layout.md` → `references/techniques.md`

完整阅读路径见：`references/overview.md`

## 资源索引

- `tools/sgn.exe`、`tools/keystone.dll`：外部二进制工具（版本见 `tools/README.md`）
- `scripts/build.py`：**一键打包脚本（主入口，含验证、反沙箱/反调试开关）**
- `scripts/encrypt.py`：**shellcode 加密工具（多字节 XOR / AES-CBC，产出给分离加载用）** ★新增
- `references/overview.md`：文档导航与阅读路径
- `references/layout.md`：目录职责约定
- `references/techniques.md`：注入技术与 `SyscallN` 参数表
- `references/encryption.md`：SGN 编码与 shellcode 嵌入
- `references/evasion-methods.md`：**免杀方法论总览（静态/动态/启发式 + 七类对抗手段）** ★新增
- `references/anti-sandbox.md`：**反沙箱/反调试检测清单与 Go 预置组合** ★新增
- `references/pe-hardening.md`：**PE 加固（编译参数/资源/签名/加壳/熵值）** ★新增
- `references/loader-tricks.md`：**分离加载 / 字符串变形 / 强参数 / 外置编码** ★新增
- `references/netcheck.md`：联网检测实现规范
- `references/randomization.md`：随机化规范
- `references/verification.md`：编译前/编译后验证
- `references/troubleshooting.md`：故障排查总表

## 全局约束

1. 命令中的 Python 统一写作 `<python命令>`，先通过环境检查确定是 `python3` 还是 `python`。
2. Windows 环境默认输出目录使用项目内 `result/`，不使用 `/tmp/`。
3. `sgn.exe` 属于二进制工具，放 `tools/`；源码脚本放 `scripts/`（见 `references/layout.md`）。
4. **每次编译前必须清理上次运行残留的生成文件**（`result/*.go`、`result/*.exe`、`result/.eout.txt` 等），确保本次编译不受上次遗留文件干扰。上次产物在两次生成之间保留，方便排查失败原因。清理方式见 `references/verification.md`。
5. **Go 编译必须使用 `-trimpath -ldflags="-s -w -H windowsgui"`**。`-s` 去符号表、`-w` 去调试信息、`-H windowsgui` 隐藏控制台。

## 主流程

### Step 0: 环境检查

- 检测 Python（bash: `python3 --version || python --version` / CMD: `python --version`）
- 记录统一命令占位：`<python命令>`
- 检测 Go、依赖与 Windows 路径约束

### Step 1: 确认输入参数

- `.bin` 路径、输出目录（默认 `result/`）、可选模块

### Step 2: 嵌入式模式执行

**一键命令：**
```bash
# 默认：随机选 1 个注入技术
python <skill_dir>/scripts/build.py <shellcode.bin> [--output-dir result/]

# 指定技术
python <skill_dir>/scripts/build.py <shellcode.bin> --technique threadpoolwait

# 全部技术各生成一个
python <skill_dir>/scripts/build.py <shellcode.bin> --technique all

# 随机选 N 个技术
python <skill_dir>/scripts/build.py <shellcode.bin> -n 3

# 加反沙箱/反调试（2026-12-21 新增）
python <skill_dir>/scripts/build.py <shellcode.bin> --antisanbox
python <skill_dir>/scripts/build.py <shellcode.bin> --antidebug
```

**支持的注入技术（11 种，均为 SGN 兼容）：**
| 技术 | 说明 |
|------|------|
| `createthread` | VirtualAlloc + CreateThread |
| `fiber` | Fiber 执行，规避线程创建 |
| `remotethread` | 注入 explorer.exe 远程线程 |
| `earlybird` | 挂起进程 + APC 注入 |
| `mapping` | 文件映射注入，不走 VirtualAlloc |
| `apcself` | 当前线程 APC 自注入 |
| `callback` | 回调 API 执行（EnumSystemLocalesA） |
| `threadpoolwait` | 线程池等待回调执行 |
| `timerqueue` | 定时器队列回调执行 |
| `syscallcall` | 直接地址调用，API 最少 |
| `funcpointer` | 函数指针覆盖，无 VirtualAlloc |

> 完整 14 类注入技术知识库见 `references/techniques.md`（heap/hollowing/uuid 因 SGN 兼容或载荷格式限制未纳入一键打包，可由 AI 按知识库现场生成）。

不指定 `--technique` 时随机选 1 个。多技术模式下 SGN 编码只执行一次，产物命名为 `名称_技术.exe`。

脚本自动完成全流程（编译前清理 → SGN 编码 → 生成源码 → 编译 → 验证），每步实时输出进度。

**生成的 Go 源码执行顺序：**
1. **联网检测** — 尝试 TCP 连接公网目标，超时或失败则 `os.Exit(0)` 退出
2. **反沙箱/反调试**（可选 `--antisanbox` / `--antidebug`）— 语言/开机时间/调试器检测，命中即 `os.Exit(0)`
3. **注入执行** — 选定的加载技术执行 shellcode

详见 `references/encryption.md`、`references/techniques.md`、`references/netcheck.md`、`references/anti-sandbox.md`。

### Step 3: 报告结果

输出：产物路径/大小、使用的注入技术、模块状态、关键参数摘要，以及（建议）熵值检查结果（`references/pe-hardening.md` §5）。

## 进阶路线（知识库驱动，按需选择）

- **想更强免杀**：读 `references/evasion-methods.md` 选层（数据加密 → API 隐藏 → 执行方式 → PE 伪装 → 反沙箱）。
- **想绕 QVM/启发式**：`references/pe-hardening.md`（编译参数/资源/签名/加壳/熵值 4.8–7.2）。
- **想绕云沙箱**：`references/anti-sandbox.md` + `references/loader-tricks.md`（分离加载：图片尾/HTTP/本地文件）。
- **想隐藏 API 名**：`references/loader-tricks.md`（NewLazyDLL / 字符串异或 / API Hash）。
- **想加口令门**：`references/loader-tricks.md` §4 强参数启动。

## 故障排查入口

当出现"不上线"或行为异常时，按统一排障链路诊断。

详见：`references/troubleshooting.md`
## 变更记录

- **2026-12-21 v2**（PdsTz 适配）：新增 `evasion-methods.md` / `anti-sandbox.md` / `pe-hardening.md` / `loader-tricks.md`；`build.py` 增加 `--antisanbox` / `--antidebug`；新增 `scripts/encrypt.py`；`SKILL.md` 增加授权红线与 PdsTz 适配元数据。
- 基版：`sgn.exe` v2.0.1 + `keystone.dll`，11 种一键技术，SGN 多态编码 + 联网检测 + 隐藏控制台。
