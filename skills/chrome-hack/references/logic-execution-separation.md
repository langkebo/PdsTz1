---
name: logic-execution-separation
description: 逻辑与执行分离铁律 — 非平凡代码逻辑禁以内联字符串传给任何命令行解释器，逻辑必须寄宿独立脚本文件，命令行只负责启动
metadata: 
  node_type: memory
  type: feedback
  originSessionId: <SESSION_ID>
  modified: 2026-08-03T09:23:37.588Z
---

**核心铁律：逻辑与执行分离**

任何非平凡的代码逻辑，禁止以内联字符串的形式传递给任何命令行解释器（`powershell -Command "..."`、`cmd /c "..."`、`bash -c "..."`、`python -c "..."` 等）。逻辑必须寄宿在独立的脚本文件中，命令行仅负责启动该文件。

**Why:**
- 不拼字符串 → 就没有转义问题（引号地狱）。
- 不依赖解析器的多层嵌套 → 就没有行为不确定性。

**How to apply:**
1. **逻辑外提**：一旦想写 `-Command "..."` 后面跟一大串代码，立即把那段代码原封不动写入 `.ps1` / `.py` / `.sh` 文件。
2. **启动调用**：命令行只负责启动脚本，参数通过 `args` 安全传入，例如 `powershell -ExecutionPolicy Bypass -File "script.ps1" "arg"`。

**触发条件反射**：看到「内联代码字符串 + 命令行解释器」的结构，立即报警，把它移到文件里。

参见 [[10s-timeout-global-rule]]。
