# 参考文档导航

本目录包含 packer skill 的全部参考文档，按阅读顺序排列。

## 阅读路径

### 新手路径（首次使用）
1. `layout.md` — 理解目录结构
2. `techniques.md` — 了解可用的注入技术
3. `evasion-methods.md` — **免杀方法论总览（先建立五层对抗心智模型）** ★
4. `randomization.md` — 掌握代码随机化规则

### 日常使用
5. `encryption.md` — SGN 编码与 shellcode 嵌入方式
6. `anti-sandbox.md` — **反沙箱/反调试检测清单** ★
7. `pe-hardening.md` — **PE 加固：编译参数/资源/签名/加壳/熵值** ★
8. `loader-tricks.md` — **分离加载 / 字符串变形 / 强参数 / 外置编码** ★
9. `netcheck.md` — 联网检测实现规范
10. `verification.md` — 编译前/编译后验证清单

### 排障
11. `troubleshooting.md` — 完整诊断流程

## 文档概览

| 文件 | 职责 | 依赖 |
|------|------|------|
| `layout.md` | 目录职责约定 | 无 |
| `techniques.md` | 14 类注入技术 API 调用链 + SyscallN 参数表（含 UUID 编码） | 无 |
| `randomization.md` | 代码随机化规范 | 无 |
| `encryption.md` | SGN 编码与 shellcode 嵌入方式 | 无 |
| `evasion-methods.md` | 免杀方法论总览（静态/动态/启发式 + 七类对抗手段）★ | 无 |
| `anti-sandbox.md` | 反沙箱/反调试检测清单与 Go 预置组合 ★ | 无 |
| `pe-hardening.md` | PE 加固：编译参数/资源/签名/加壳/熵值 ★ | 无 |
| `loader-tricks.md` | 分离加载 / 字符串变形 / 强参数 / 外置编码 ★ | `techniques.md` |
| `netcheck.md` | 联网检测（TCP 拨号，失败退出） | 无 |
| `verification.md` | 编译前验证 + 编译后 PE 验证 | `techniques.md` |
| `troubleshooting.md` | 诊断 1-6 + 常见问题 | `verification.md` |

## 许可与来源说明

- 本 skill 的 `SKILL.md` 原文未标注 license/author；随 PdsTz 入库前请确认归属。
- 外部二进制 `tools/sgn.exe` 来自 [EgeBalci/sgn](https://github.com/EgeBalci/sgn)（MIT），`keystone.dll` 为 SGN 依赖的汇编引擎（BSD）。
- 参考文档中标注"来源：《…》"的内容整理自 `K:\学习资料` 的免杀课程资料（大白哥免杀课），仅用于授权安全研究与培训。

## 变更记录

- **2026-12-21 v2**：新增 `evasion-methods.md` / `anti-sandbox.md` / `pe-hardening.md` / `loader-tricks.md`；补充本许可说明与阅读路径。
- 基版：`layout`/`techniques`/`randomization`/`encryption`/`netcheck`/`verification`/`troubleshooting`。
