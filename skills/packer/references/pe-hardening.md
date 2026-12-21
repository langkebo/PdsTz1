# PE 文件层加固（编译参数 / 资源 / 签名 / 加壳 / 熵值）

> 来源：《6.编译器和exe文件处理》《木马免杀四步》"免杀第四步，辅助手段"整理。
> 目标：让产物在静态查杀里"看起来像正常软件"，同时避免 QVM 启发式误报。

## 1. 编译器与编译参数

### Go（build.py 默认）

```
go build -trimpath -ldflags="-s -w -H windowsgui"
```

- `-trimpath`：去掉源码绝对路径（避免 pdb/路径特征）；
- `-s` 去符号表、`-w` 去调试信息；
- `-H windowsgui`：隐藏控制台（GUI 子系统）。

可选（Windows 交叉编译时）：`GOOS=windows GOARCH=amd64`（build.py 已设）。

### MSVC（cl.exe，若用 C/C++ 加载器）

```
cl.exe /nologo /Ox /MT /W0 /GS- /DNDEBUG /Tcimplant.cpp /link /OUT:implant.exe /SUBSYSTEM:WINDOWS /MACHINE:x64
```

| 参数 | 含义 |
|---|---|
| `/Ox` | 最大优化 |
| `/MT` | 静态链接 CRT（无 dll 依赖，体积大）— **注意 360 对 MT 编译的 hello world 也杀** |
| `/MD` | 动态链接 CRT（体积小，目标机需带 dll；连 hello world 也能过） |
| `/W0` | 关警告 |
| `/GS-` | 关缓冲区安全检查 |
| `/DNDEBUG` | 关调试信息 |
| `/SUBSYSTEM:WINDOWS` | 隐藏控制台（GUI 子系统），建议配合 Win32/MFC 项目 |

**去调试信息**：`/DEBUG:NONE /EMITPOGOPHASEINFO`、取消 PDB 路径、去 debug 时间戳（pestudio 会标红这些）。
**小技巧**：用 `Win32_Application`（子系统 WINDOWS）而不是 Console 项目，QVM 误报率更低；
项目里删掉默认 UI 绘制代码即可无窗口。

### MinGW / gcc

```
gcc test.c -mwindows -o test.exe          # -mwindows 隐藏黑窗
x86_64-w64-mingw32-gcc hello.c -o hello.exe -static   # Linux 交叉编 Windows
```

### 其他编译器

- **Intel C++**：同样代码编译出的特征更少，VT 查杀更低（装 VS2019+ 后在 VS 上切换 Intel C++ 编译器即可）。
- 用不同编译器（MSVC / MinGW / Intel）对比查杀效果，选"查杀最少"的那个。

## 2. 资源 / 版本信息 / 图标

- 用 `Resource Hacker` 添加图标、产品名、版本号、公司名、语言、版权 → 不再是"裸 exe"。
- **从真实程序偷资源**：Resource Hacker → 操作 → 从资源文件添加（选一个正常 exe 的版本信息）。
- **注意**：Console 类型程序加过多资源反而会被 360 QVM 误报 → GUI 程序再加，或在项目里自定义资源。

## 3. 数字签名

- `sigthief.py -i 签名文件.exe -t 样本.exe -o 输出.exe` → 复制一个**无效**签名（只用于模拟正常程序）。
- 自签证书：
  ```
  makecert -r -pe -n "CN=..." -ss CA -sr CurrentUser -a sha256 -cy authority -sky signature -sv Microsoft.pvk Microsoft.cer
  certutil -user -addstore Root Microsoft.cer
  makecert -pe -n "CN=..." -a sha256 -cy end -sky signature -ic Microsoft.cer -iv Microsoft.pvk -sv Microsoft.pvk Microsoft.cer
  pvk2pfx -pvk Microsoft.pvk -spc Microsoft.cer -pfx Microsoft.pfx
  signtool sign /f Microsoft.pfx /t http://timestamp.digicert.com /fd SHA256 样本.exe
  ```
- 说明：**无效签名仅用于"让文件看起来有签名"**，不是真信任；部分杀软对无效签名也会怀疑。

## 4. 加壳

| 工具 | 用法 | 说明 |
|---|---|---|
| UPX | `upx -9 main.exe` | 压缩壳，减小体积；`-9` 最大压缩 |
| Safengine Shielden | GUI 加壳 | 虚拟机代码保护 |
| VMProtect | GUI 加壳 | 防护加壳（俗称 vmp） |

**注意**：加壳后文件熵值会升高，过高反而被启发式盯上 → 用下面的熵值检查收尾。

## 5. 熵值检查（建议每次产物都查）

- 合法 PE 熵值约 **4.8–7.2**；超过 7.2 可能被"高熵/加壳"启发式判可疑。
- 检查方法（Python，字节频次熵）：
  ```python
  import math, collections
  def entropy(path):
      d = open(path, 'rb').read()
      c = collections.Counter(d); n = len(d)
      return -sum((v/n) * math.log2(v/n) for v in c.values())
  print(entropy('out.exe'))
  ```
- 过高 → 减小加密/压缩强度（如 SGN `-c 1` 或不用加壳），过低（<4.8）→ 可能太"干净"不像正常软件。

## 6. 隐藏控制台/窗口

- Go：`-ldflags="-H windowsgui"`（build.py 已内置）。
- C：`#pragma comment(linker,"/subsystem:\"Windows\" /entry:\"mainCRTStartup\"")` 或 `/SUBSYSTEM:WINDOWS`。
- MinGW：`-mwindows`。
- 或创建程序后手动 `ShowWindow(GetConsoleWindow(), SW_HIDE); FreeConsole();`。

## 7. 检查工具速查

| 工具 | 用途 |
|---|---|
| `pestudio` | 看 PE 可疑点（导入表/资源/调试信息/熵值） |
| `dumpbin /exports|imports|headers a.dll/exe` | 看导出/导入/头 |
| `Resource Hacker` | 改资源/版本信息/图标 |
| `VirusTotal` / `virustotal.com` / `virscan.org` | 多引擎云查杀 |
| 微步云沙箱 `s.threatbook.com` | 云沙箱行为报告 |
| `sigthief.py` | 偷签名 |
| `upx -9` | 压缩壳 |
| `entropy` 脚本 | 熵值检查 |

## 8. 收尾检查清单

- [ ] 编译参数含 `-trimpath`、`-s -w -H windowsgui`（Go）或 `/SUBSYSTEM:WINDOWS`（C）
- [ ] 无源码绝对路径（`trimpath` / 无 PDB 路径）
- [ ] 无调试信息（去 debug 时间戳）
- [ ] 有图标/版本信息（GUI 程序）
- [ ] 熵值 4.8–7.2
- [ ] 导入表不含明文敏感 API（`VirtualAlloc`/`CreateThread` 等）
- [ ] 已测 VT 查杀
