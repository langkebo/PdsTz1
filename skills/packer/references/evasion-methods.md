# 免杀方法论总览（静态/动态/启发式 + 七类对抗手段）

> 来源：《4.杀软查杀方式和shellcode处理》《木马免杀四步》《谁说go过不了360》整理。
> 目的：让 `packer` 在生成/改造加载器时，清楚"杀软怎么查 → 我们对哪一层做变形"。

## 1. 杀软怎么判定恶意

| 层 | 手段 | 我们对抗的点 |
|---|---|---|
| 静态查杀 | 特征码/字符串/导入表/资源/文件名+MD5/数字签名/熵 | 加密编码 shellcode、混淆字符串、隐藏导入表、改资源、去签名/加壳 |
| 动态查杀 | 云沙箱/内核 hook 监控行为：注册表、进程、网络、敏感目录 | 反沙箱、延迟执行、环境检测、分离加载 |
| 启发式 | QVM 等"像不像正常软件"（体积、区段、编译特征、资源滥用） | 模拟正常程序：Win32 应用子系统、正常资源、控制体积与熵 |

**结论**：免杀 = 对「shellcode（数据）→ 内存分配（API）→ 执行（方式）」三步做变形 + 对「PE 文件本身」做伪装。

## 2. shellcode 层（数据）—— 必做第一步

| 手段 | 说明 | 兼容性 |
|---|---|---|
| 单字节 XOR | 最快最通用；key 1–255；被查杀可换 key 或二次 XOR（两次不同 key） | 任意 |
| 多字节 XOR | 随机 key 数组（如 10 字节），`sc[i] ^= KEY[i % len]`；每次生成随机 key | 任意 |
| AES-CBC/ECB | 16/24/32 字节 key；shellcode 需 16 倍数（不够补 0x90 NOP）；AES 后常叠加 XOR | 任意，但导入 crypto 会增体积 |
| SGN 多态编码 | 每次编码产物不同（特码失效）；`sgn -a 64 -c 1..3 -o out.bin payload.bin` | Windows x64 `.bin`；Linux 需换 `sgn` 构建 |
| Base64 / 资源/图片尾/网络分离 | 把 shellcode 从 exe 里拿走（本地文件/图片尾/HTTP 下载），对抗沙箱（沙箱没有 payload 文件） | 适合云沙箱场景 |
| UUID / IPv4 / MAC 编码 | 把 shellcode 转成 UUID 列表 / IPv4 字符串 / MAC 字符串，运行时用 `UuidFromStringA` / `RtlIpv4StringToAddressA` / `RtlEthernetStringToAddressA` 还原（`rpcrt4.dll` / `ntdll.dll`） | 运行时需对应 API；低熵、可绕过按 16 进制扫描 |

> `references/encryption.md` 里有本次快速版；更细的 `encrypt.py` 可生成多字节 XOR / AES 变体。

## 3. API 层（导入表 / 字符串）

| 手段 | 做法 | 备注 |
|---|---|---|
| `NewLazyDLL` / `LoadLibrary` + `GetProcAddress` | 不在导入表写 `VirtualAlloc`/`CreateThread` 等，改为运行时解析 | Go 用 `syscall.NewLazyDLL`（非 MustLoadDLL） |
| 字符串 XOR/编译期混淆 | DLL 名、API 名用 `fn_xor` 异或后动态还原（build.py 已做） | 别留明文 `kernel32.dll` |
| API Hash（APIHASH） | 遍历导出表按哈希找函数（`RtlMoveMemory` 等），二进制里不出现函数名 | 反分析更强，代码略多 |
| 延迟加载 DLL | `NewLazyDLL`（惰性）优于 `MustLoadDLL`/`LoadLibrary`（启动即加载，易被 hook） | `MustLoadDLL("ntdll.dll")` 已是常见特征，**要规避** |
| 第三方包替代 `syscall` | 用 `golang.org/x/sys/windows` 替代 `syscall`（两套都可用，可随机切换） | 换包/换写法也能改变编译特征 |

## 4. 执行层（注入方式）

一键 `build.py` 已覆盖 11 种（见 `techniques.md`）：
`createthread` / `fiber` / `remotethread` / `earlybird` / `mapping` / `apcself` / `callback` /
`threadpoolwait` / `timerqueue` / `syscallcall` / `funcpointer`。

知识库里另有 3 类按需生成：`heap`（堆分配，`RtlCreateHeap(EXECUTE)+RtlAllocateHeap`，SGN 不兼容需手动）、
`hollowing`（进程镂空，需 PE 载荷）、`uuid`（UUID 编码后 `UuidFromStringA` 还原执行）。

**选择建议**（详见 `packer提示词.md`）：默认 `createthread`；要最小特征 `syscallcall`；要干净导入表 `funcpointer`；
要规避线程监控 `fiber`/`threadpoolwait`/`timerqueue`；要绕回调用 `callback`/`apcself`。

## 5. 反沙箱（动态）

联网检测（已有）+ 环境检测 + 延迟执行 + 参数口令。完整清单与 Go 代码模板见 `references/anti-sandbox.md`：
- 语言必须是中文（`GetUserDefaultUILanguage` 主语言 ID = 0x04）；
- 开机时间 > 10 分钟（`GetTickCount >= 10*60*1000`）；
- CPU 核心 ≥ 4、物理内存 ≥ 8G（沙箱通常 1–2 核 / ≤4G）；
- 禁止调试器（`IsDebuggerPresent` / `CheckRemoteDebuggerPresent`）；
- 进程数 ≥ 60、无沙箱 DLL（Cuckoo/SandboxieDll/snxhk/dbghelp 等）；
- 延迟执行（Sleep + GetTickCount 校验，或 WaitForSingleObject 延时）；
- 强参数启动（`argv[1]` 必须等于指定口令，否则退出）；
- 联网到公网（已有）——断网/沙箱直接退出。

## 6. PE 文件层（编译器与 exe 处理）

- **编译器**：MSVC（`cl.exe /Ox /MT /GS- /DNDEBUG`，`/SUBSYSTEM:WINDOWS` 或 `-H windowsgui` 隐藏黑窗）、
  MinGW（`gcc -mwindows`、`-static` 避免缺 DLL）、Intel C++（特征更少）。
- **运行库** `/MT` 静态 vs `/MD` 动态：360 对 `/MT` hello-world 也直接杀 → 用 `/MD` 或加无意义代码改变特征。
- **去调试信息**：`/DEBUG:NONE /EMITPOGOPHASEINFO`、禁用 PDB 路径、去 debug 时间戳（pestudio 可疑点）。
- **加资源/图标/版本信息**：`Resource Hacker`；**数字签名**：`sigthief.py` 偷签名或自签（只用于模拟正常程序，非有效签名）。
- **加壳**：`upx -9`、Shielden、VMProtect（注意别让熵值过高）。
- **熵值控制**：合法软件 PE 熵值约 **4.8–7.2**，加壳/加密过度熵值过高会被启发式盯上 → 控制在区间内。

## 7. 常见误报/误判来源（排障先看）

1. 导入表里有 `VirtualAlloc`/`CreateThread` 明文（没隐藏）。
2. shellcode 是原始明文（没加密/没 SGN）。
3. 字符串里有 `shellcode` / `msf` / `cobaltstrike`。
4. 无数字签名、无版本信息、无图标 → QVM 直接报。
5. shellcode 用 `\xfc\x48\x83...` 经典特征头。
6. 文件名含 rlo 翻转或双扩展名 → 直接杀。

## 8. 一句话记忆

> **数据（shellcode）加密 → API/字符串隐藏 → 执行方式换一种 → 文件本身像正常软件 → 环境检测过沙箱。**
> 五层都不做就必杀；做其中 2–3 层通常就能"不掉线"。
