# 反沙箱规范（Anti-Sandbox）

> 来源：《反沙箱》《木马免杀四步》"沙箱检测与绕过"整理。
> 适用：build.py `--antidebug`/`--antisanbox`（Go 加载器预置检测），或 AI 现场生成 C/Go 加载器时参考。

## 1. 为什么要反沙箱

杀软本地/云端都有沙箱：把 exe 丢进隔离虚拟机跑一遍，看它做什么（注册表/进程/网络/文件），
有恶意行为就判毒。沙箱环境与真实主机有差异 → 利用这些差异让样本在沙箱里"什么都不做 / 直接退出"。

## 2. 检测清单（用任意 2–3 项组合，别全用同一项）

| # | 检测项 | 触发"沙箱/可疑"的条件 | 实现 API |
|---|---|---|---|
| 1 | **语言** | 系统 UI 语言不是中文 | `GetUserDefaultUILanguage()`，`PRIMARYLANGID == 0x04` |
| 2 | **开机时间** | `GetTickCount() < 10*60*1000`（刚启动的沙箱） | `GetTickCount` |
| 3 | **CPU 核心** | `dwNumberOfProcessors < 4` | `GetSystemInfo` |
| 4 | **物理内存** | 总内存 < 8G（沙箱常 2–4G） | `GlobalMemoryStatusEx` → `ullTotalPhys` |
| 5 | **进程数** | `CreateToolhelp32Snapshot` 进程 < 60 | `Process32First/Next` |
| 6 | **调试器** | `IsDebuggerPresent` / `CheckRemoteDebuggerPresent` 为真 | kernel32 |
| 7 | **沙箱 DLL** | 加载了 `Cuckoo`/`SandboxieDll`/`snxhk`/`dbghelp`/`vmcheck` 等 | `GetModuleHandle` |
| 8 | **虚拟机进程** | 进程名含 `vmtoolsd.exe`/`vmwareuser.exe`/`vmtacthlp.exe`/`VBoxService.exe` | 进程枚举比对 |
| 9 | **延迟执行** | `Sleep(8000)` 前后 `GetTickCount` 差 ≈ 8000（沙箱会快进时间） | `Sleep` + `GetTickCount` |
| 10 | **网络** | TCP 连不上公网（断网/沙箱） | `net.DialTimeout`（build.py 已内置） |
| 11 | **强参数** | 命令行参数 `argv[1]` 不等于指定口令 | `os.Args` |
| 12 | **用户名** | 用户名为 `admin`/`sandbox`/`user` 等默认 | `GetUserName` / `os.Getenv("USERNAME")` |

> 与既有 build.py 联网检测互补：联网检测是最便宜的第一道闸；建议至少再叠加 1–2 项环境检测。

## 3. Go 加载器预置的 `--antisanbox` 组合

`scripts/build.py --antisanbox` 会在 `main()` 开头生成 `sandboxGuard()`（全部通过才继续，否则 `os.Exit(0)`）：

```go
// 1) 语言：系统 UI 语言必须中文（非中文 = 可能是海外沙箱）
//    GetUserDefaultUILanguage 返回 LANGID，低 10 位 PRIMARYLANGID 必须 == 0x04
// 2) 开机时间：GetTickCount() 必须 > 10 分钟
// 3) 调试器：IsDebuggerPresent 为真直接退出
```

`--antidebug` 单独只加调试器检测（更轻，适合不想误杀正常用户的场景）。

## 4. 另一套常用表达（C 版参考，来自《反沙箱》）

```c
bool isSherlock() {                       // 综合检测，任一命中即沙箱
    return IsDebuggerPresent()
        || checkCpuVirtualization()       // __cpuid(1) ECX bit31 = 支持虚拟化
        || checkStartTime()               // GetTickCount() < 10*60*1000
        || checkLan()                     // PRIMARYLANGID != LANG_CHINESE
        || checkProcessCount()            // 进程数 < 60
        || checkSandboxDlls()             // GetModuleHandle(Cuckoo/SandboxieDll/...)
        || checkCpuCount();               // dwNumberOfProcessors < 4
}
```

## 5. 延迟/等待技巧（对抗云沙箱限时）

- `Sleep(8000)` + `GetTickCount()` 差值校验（沙箱会"快进" Sleep，差值不匹配 → 退出）；
- `WaitForSingleObject(GetCurrentProcess(), 8000)` 也可作延时；
- 越长的延迟越能超出沙箱分析窗口（沙箱通常 5–60 秒），但会拖慢真实上线 → 控制在 5–10 秒。

## 6. 强参数启动

```go
if len(os.Args) < 2 || os.Args[1] != "dabaige" { os.Exit(0) }
```

`os.Args[0]` 是 exe 路径；参数错误就退出，沙箱"无参运行"永远看不到行为。
**注意**：有的杀软对命令行参数做拉黑（如 mimikatz 的 `sekurlsa`），必要时先用 donut 把目标转 shellcode。

## 7. 反沙箱误伤注意

- 不要用"用户名必须等于某个值"等过窄条件；
- 语言检测会误伤外文系统用户 → 优先级放后，或做成"仅在中文系统跳过检测"的反向；
- 不要叠加太多检测导致普通机器被拒 → 建议 2–3 项足够，且优先选环境差异大的（内存/CPU/进程数/联网）。
