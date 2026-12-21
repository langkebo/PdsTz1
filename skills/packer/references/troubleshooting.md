# 故障排查

本文件承接 `SKILL.md` 中完整的诊断流程，覆盖嵌入式模式的常见问题。

---

## 诊断 1：进程是否存在

- **进程不存在** → 大概率崩溃，检查 API 调用参数数量（尤其是 NT API）
- **进程存在但不上线** → shellcode 没执行，检查内存权限和注入地址

常见崩溃原因：
- SyscallN 参数数量错误
- DLL 名/API 名 XOR 编码解码错误导致 LoadLibrary/GetProcAddress 返回 0
- VirtualAlloc 返回 0（内存分配失败，检查大小和权限参数）

## 诊断 2：检查内存权限

SGN 解码器是自修改代码，必须使用 RWX 权限。

- **VirtualAlloc 用了 PAGE_EXECUTE_READ (0x20)？** → 改为 `0x40` (PAGE_EXECUTE_READWRITE)
- **用了 HeapAlloc？** → HeapAlloc 不保证 RWX 权限，不兼容 SGN
- **内存分配器返回 0？** → 检查 VirtualAlloc 调用参数是否正确

对照 `references/techniques.md` 确认当前注入方式的内存权限要求。

## 诊断 3：检查 API 调用参数

嵌入式模式使用 `syscall.SyscallN` 调 Windows API，参数数量错误是常见崩溃原因。对照 `references/techniques.md` 确认每个 API 的参数数量。

## 诊断 4：检查 XOR 编码正确性

XOR 编码手算错误是导致不上线的最常见原因。

- 用 Python 验证 Go 源码中所有 XOR 编码是否能正确还原为目标合法字符串
- 手算 XOR 出错 → LoadLibrary/GetProcAddress 返回 0 → 程序静默退出
- **必须用脚本计算，禁止手算**
- 检查方式：运行编译前验证（见 `references/verification.md`）

## 诊断 5：检查 SGN 编码

- SGN 输出文件是否大于输入？（SGN 添加了解码 stub，应该更大）
- SGN 是否正常执行？检查 `sgn.exe` 路径和参数
- 架构是否匹配？确认使用 `-a 64`

---

## 诊断 6：嵌入式模式常见坑点（代码生成器相关）

以下是从实际调试中总结的、动态生成的 Go 代码中容易出错的点。

> 注：6A/6B 对应的 `mapping`、`processhollowing` 技术暂未纳入当前 build.py 支持列表（当前支持：createthread / threadpoolwait / timerqueue / syscallcall / funcpointer），仅作为未来扩展这些技术时的排障参考保留。

### 6A: MapViewOfFile 缺少执行权限

**现象：** `mapping` 模式进程不崩溃但不上线，CreateThread 静默失败。

**根因：** `MapViewOfFile` 的 `dwDesiredAccess` 参数用了 `FILE_MAP_WRITE (0x2)`，只有写权限没有执行权限。

**修复：** 使用 `FILE_MAP_WRITE | FILE_MAP_EXECUTE = 0x22`。

```go
// 错误
addr, _, _ := syscall.SyscallN(pMVF, hMap, 0x2, 0, 0, uintptr(size))
// 正确
addr, _, _ := syscall.SyscallN(pMVF, hMap, 0x22, 0, 0, uintptr(size))
```

### 6B: Process Hollowing — CONTEXT 结构体偏移错误

**现象：** `processhollowing` 模式进程不上线。

**两个 bug：**

1. **ContextFlags 写入偏移错误** — x64 CONTEXT 结构中 `ContextFlags` 字段在偏移 `0x30`，代码错误地写到了偏移 `0x00`（覆盖了 `P1Home`）。

2. **PEB 基址读取偏移错误** — 挂起进程的 x64 线程中，PEB 地址存储在 `Rdx` 寄存器（CONTEXT 偏移 `0x88`），代码错误地读取了 `Rcx`（偏移 `0x80`）。

**修复：**

```go
// 正确
*(*uint32)(unsafe.Pointer(&ctx[0x30])) = 0x10001F  // ContextFlags 正确偏移
syscall.SyscallN(pRPM, ..., uintptr(*(*uint64)(unsafe.Pointer(&ctx[0x88])))+0x10, ...)  // 读 Rdx
```

### 6C: User32 回调 API 与 GUI 子系统冲突

**现象：** `EnumWindows` / `EnumDisplayMonitors` 回调模式的 EXE 不上线。

**根因：** Go 编译使用了 `-H windowsgui`（GUI 子系统），程序没有消息队列和窗口站。`EnumWindows` 和 `EnumDisplayMonitors` 依赖 user32.dll 的窗口基础设施，在没有窗口站的进程中回调永远不会被触发。

**修复：** 回调执行技术应优先使用 kernel32.dll 的枚举 API（不依赖窗口站）：
- `EnumSystemLocalesW` — 系统区域枚举
- `EnumTimeFormatsW` — 时间格式枚举
- `EnumCalendarInfoW` — 日历信息枚举

这些 API 枚举的是系统全局数据，不需要窗口基础设施，在任何子系统中都能正常工作。
