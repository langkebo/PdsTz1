# Packer — Shellcode 免杀打包使用提示词

> 把 `.bin` 格式的 shellcode 打包成免杀 Windows exe 时,直接复制对应提示词发给 AI 即可。

---

## 一、最简用法(不指定技术)

```
把 xxx.bin 打包成免杀 exe
```
AI 会自动**随机选 1 种**注入技术完成打包(SGN 多态编码 + 联网检测 + 隐藏控制台)。

## 二、指定技术

```
把 xxx.bin 打包成免杀 exe,使用创建线程
```

---

## 三、全部注入技术速查(14 种)

> **打包方式说明:**
> - `🖥 一键` = build.py 内置,直接 `--technique 参数` 生成(11 种)
> - `🧠 AI生成` = 由 AI 根据 `references/techniques.md` 知识库现场编写 Go 加载器(3 种,有特殊限制)

| # | 技术 | 提示词/参数 | 执行方式 | SGN | 打包 |
|---|------|------------|---------|-----|------|
| 1 | **创建线程** | `createthread` | VirtualAlloc + CreateThread 新线程执行 | ✅ | 🖥 一键 |
| 2 | **Fiber 执行** | `fiber` | ConvertThreadToFiber + CreateFiber + SwitchToFiber | ✅ | 🖥 一键 |
| 3 | **远程线程注入** | `remotethread` | 注入 explorer.exe:OpenProcess + VirtualAllocEx + WriteProcessMemory + CreateRemoteThread | ✅ | 🖥 一键 |
| 4 | **Early Bird APC** | `earlybird` | 挂起进程 + WriteProcessMemory + QueueUserAPC + ResumeThread | ✅ | 🖥 一键 |
| 5 | **进程镂空** | `hollowing` | 替换挂起进程镜像(需 PE 载荷,非 shellcode) | ⚠️ | 🧠 AI生成 |
| 6 | **映射注入** | `mapping` | CreateFileMapping + MapViewOfFile + CreateThread | ✅ | 🖥 一键 |
| 7 | **堆执行** | `heap` | RtlCreateHeap(EXECUTE) + RtlAllocateHeap | ❌ | 🧠 AI生成 |
| 8 | **UUID 混淆** | `uuid` | UuidFromStringA 解码 + 回调/Fiber 执行 | ✅ | 🧠 AI生成 |
| 9 | **回调执行** | `callback` | 枚举 API 回调触发(46 种,冷门优先) | ✅ | 🖥 一键 |
| 10 | **APC 自注入** | `apcself` | 当前线程 QueueUserAPC + SleepEx(RWX 变体) | ✅ | 🖥 一键 |
| 11 | **线程池等待** | `threadpoolwait` | CreateThreadpoolWait + SetEvent 触发回调 | ✅ | 🖥 一键 |
| 12 | **定时器队列** | `timerqueue` | CreateTimerQueueTimer 延迟回调 | ✅ | 🖥 一键 |
| 13 | **直接地址调用** | `syscallcall` | 直接调用内存地址,API 最少 | ✅ | 🖥 一键 |
| 14 | **函数指针覆盖** | `funcpointer` | 覆盖函数指针,无 VirtualAlloc | ✅ | 🖥 一键 |

---

## 四、选择建议

| 场景 | 推荐技术 |
|------|---------|
| 默认/通用 | 创建线程(createthread) |
| 追求最小特征 | 直接地址调用(syscallcall) |
| 导入表最干净 | 函数指针覆盖(funcpointer) |
| 规避线程创建监控 | Fiber / 线程池等待 / 定时器队列 |
| 规避远程线程/进程注入 | 回调执行 / APC 自注入 / Fiber |
| 注入到其他进程(横向) | 远程线程注入 / Early Bird APC |
| 高度混淆(熵值低) | UUID 混淆(AI 生成) |

---

## 五、一键技术使用示例(build.py)

| 需求 | 命令 |
|------|------|
| 指定技术 | `python build.py xxx.bin --technique fiber` |
| 全部技术各生成一个 | `python build.py xxx.bin --technique all` |
| 随机选 3 种 | `python build.py xxx.bin -n 3` |
| 指定输出目录 | `python build.py xxx.bin --output-dir result2/` |

## 六、非一键技术使用方式(仅 3 种)

表格中标注 `🧠 AI生成` 的技术仅剩:进程镂空、堆执行、UUID 混淆(有载荷格式/SGN 兼容限制)。
需要时直接让 AI 做:
```
用 <技术名> 技术,根据 techniques.md 把 xxx.bin 打包成免杀 exe
```
AI 会按 `references/techniques.md` 中的 API 调用链现场编写 Go 加载器并编译。

---

## 七、打包后自动完成的事情

1. **SGN 多态编码** — shellcode 每次形态不同,特征码查杀失效
2. **联网检测** — 先探测公网,断网/沙箱环境自动退出
3. **字符串混淆** — DLL 名/API 名全部 XOR 加密动态解析
4. **编译加固** — `-trimpath -ldflags="-s -w -H windowsgui"`,无控制台窗口、去符号

产物输出在 `result/` 目录:`xxx.exe`(最终产物)+ `loader.go`(可审计源码)。
