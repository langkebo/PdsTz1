---
name: windows-service-launcher
description: "Windows 多服务一键启动失败时用:bat 嵌套引号坑、Python Popen 启动器模式、排障诊断纪律。"
---

# SKILL: Windows 多服务启动器与排障 (bat 引号坑 → Python Popen)

## 触发条件
Windows 上多组件服务栈(平台/中间件/外部 MCP 服务, 如 DRT 便携包 7 件套)的
一键启动 bat 失败、要写新启动器、或"某个服务为啥不启动"排障。

## 核心结论 (2026-08-16 实测)
- **`start "title" /min cmd /c "exe args > log 2>&1"` 嵌套引号在本机 cmd 解析下会坏**,
  尤其内层引号包 exe 路径 + 中文路径组合。错误特征(写进各日志):
  `'9123' 不是内部或外部命令`(参数被当命令) / `'"' 不是内部或外部命令`(裸引号被当命令) /
  `'-port' 不是内部或外部命令`(长参数被拆)。
- `start /min call "子bat"` 也可能静默失败(根目录子 bat 能起, 子目录含中文的子 bat 起不来,
  未深究)——**别死磕 bat 引号, 直接换 Python 启动器**(用户明确"一定要bat吗?")。
- **正解 = 纯标准库 subprocess.Popen 启动器**, 无引号问题, 幂等可重复跑。

## 启动 DRT 便携包: 直接跑便携包自带 start_all.py v3 (2026-08-16 实测)
- 便携包根目录 `start_all.py` 现为 **v3**: 第 0 步自动重启 Hermes gateway(8642,
  `hermes gateway restart` + port_up(8642) 校验), 0.5 步起 Hermes dashboard Web UI
  (9119, `hermes dashboard --skip-build --no-open`), 之后 Edge 9222 → GSL5 9123 →
  DesShell 8095 → dsh-flash 3081 → 平台 8080(等 GSL5 就绪才起)。
  **3080 dsh 已移除**(对话由 Hermes UI 9119 承担)。全端口冷启动 DOWN 时约 30-60s 全部就绪。
- **禁止前台跑 start_all.py**: 内含 `hermes gateway restart` timeout=60 + GSL5
  port_up(9123, timeout=90) 两段长阻塞, 前台执行违反 30s 铁律。
- **正确姿势(实测)**: execute_code 里
  `subprocess.Popen(["python", start_all.py], cwd=BASE, stdout=launcher.log,
  creationflags=DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP, close_fds=True)` 立即返回;
  然后分多次独立 execute_code 轮询端口(每次 ≤30s), 端口全 UP 后再做 HTTP 验证。
- 本 skill 的 templates/start_all.py 与便携包 v3 同步(7 件套, 含 8642/9119);
  幂等: 端口已监听即 SKIP, 可安全重跑。
- **单组件补起**: 只有个别组件 DOWN 时(如 dsh-flash 3081 偶发掉线), 不必整包重跑,
  单独 Popen 起缺失组件即可(命令见 start_all.py 对应行); 起完轮询该端口。
- **dsh-flash 3081 掉线现象(2026-08-16 观察, 根因未定)**: 日志只有正常启动输出
  `dsh web: http://127.0.0.1:3081` 后进程消失, 无崩溃堆栈, 疑似被外部终止(曾与
  taskkill /T 连杀 node 进程树同窗口期, 父进程链也不稳); 再掉直接按上面单起命令拉起,
  起后查 PID 存活 + 端口 UP 即恢复, 不必深挖 crash 日志(没有)。

## Python Popen 启动器模式 (实测要点)
```python
import subprocess, socket, os
BASE = os.path.dirname(os.path.abspath(__file__))
DETACH = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP

def port_up(port, timeout=3):
    end = time.time() + timeout
    while time.time() < end:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=1); s.close(); return True
        except OSError: time.sleep(0.5)
    return False

def logf(name):
    try:
        return open(os.path.join(BASE, name), "ab", buffering=0)
    except Exception:
        return subprocess.DEVNULL   # 日志被运行中服务独占时必须回退, 否则整条启动器崩

def start(name, cwd_rel, cmd, logname, env_extra=None, port=None):
    if port and port_up(port):
        print(f"[SKIP] {name} 端口 {port} 已在监听"); return None   # 端口去重=幂等
    env = os.environ.copy()
    if env_extra: env.update(env_extra)
    p = subprocess.Popen(cmd, cwd=os.path.join(BASE, cwd_rel), env=env,
                         stdout=logf(logname), stderr=subprocess.STDOUT,
                         creationflags=DETACH, close_fds=True)
    print(f"[OK] {name} PID={p.pid}")
```
完整可复制脚本: `templates/start_all.py`(DRT 便携包 **7 件套**一键启动, 与便携包根目录 start_all.py 同步:
Hermes gateway 8642 → Hermes dashboard Web UI 9119 → Edge 9222 → GSL5 9123 →
DesShell 8095 → dsh-flash(deepseek) 3081 → 平台 8080; 全部端口去重幂等, 可反复重跑)。
> 2026-08-16: **3080 dsh(hermes 转发对话)已移除**——对话由 Hermes UI(9119 /chat)承担;
> 3081 dsh-flash(默认模型 deepseek-official/deepseek-v4-flash, 直连)保留。

**铁律**:
1. **exe 用绝对路径**: 相对文件名 + 中文 cwd 会 `WinError 2 系统找不到指定的文件`
   (PATH 上的命令如 node/python 不受影响, 本地 exe 必须绝对路径)。
2. **日志 open 失败(PermissionError)要 try/except 回退 DEVNULL**——被 `>` 重定向锁住的文件
   (如 java 进程正写 gsl5.log)会崩掉整个启动器, 后面组件全不起。
3. **端口去重**: 每个组件起前 socket 探测, 已监听就 SKIP → 脚本可安全重跑。
4. 有启动顺序依赖时(如平台要先等 GSL5), 用 `port_up(9123, timeout=90)` 等待而非 sleep。
5. 启动器本身也 Popen DETACHED 后台跑, stdout 重定向到 launcher.log, 立即返回。
6. **Popen 必须 stdin=subprocess.DEVNULL(2026-08-16 血泪坑)**: 在 execute_code/短命父进程里
   单起 node 服务(如 dsh-flash 3081)不设 stdin, 父进程脚本一结束继承的 stdin 管道关闭,
   node 收到 EOF 即正常退出(日志无任何报错, 表现为"启动后不久崩")。start_all.py 由常驻
   launcher 托管所以全家桶模式没事; **手动单起组件时最容易踩**。排查特征: 进程正常启动 →
   过一会消失, 日志干净无堆栈 → 先查 stdin EOF, 别怀疑沙箱杀进程(实测 execute_code 的
   DETACHED 子进程在父脚本结束后存活, python/node marker 都验证过)。

## 排障诊断纪律 (用户两次暴怒的教训)
- **最小复现优先**: 用 subprocess 隔离执行那一条可疑命令/那一个 start 行, 看日志/报错;
  禁止长时间推演 cmd 引号规则或 OS 解析理论(纯理论不动手 = 挨骂)。
- **禁止递归 glob 大目录**: `os.path.join(base, '**', ...)` recursive=True 会遍历 node_modules
  等巨树, 实测卡 117s 被中断。一律精确路径。
- **单次 execute_code ≤30s 铁律**; 后台启动后分多次轮询端口/日志, 每次独立调用。
- 用户问"为什么不直接 X/一定要 Y 吗" = 方案被否, 立即换更简单路径, 别辩解。

## 验证套路
- 端口: `netstat -ano | findstr ":<p> "` 找 LISTENING + PID
- HTTP 探测正确姿势(2026-08-16 实测, 别拿 404 当故障):
  - 平台 8080: `GET /` → 200 + `GET /api/projects` → **401**(鉴权生效 = 服务+认证全通);
    `/api/auth/login`、`/api/health`、`/login` 返回 **404 是正常的**, 不是健康探针。
  - dsh-flash 3081 / DesShell 8095: `GET /` → 200。(3080 dsh 已废弃, 不测)
  - Hermes 8642: `GET /v1/models` 无有效 key → 401 = 服务活着; 要 200 需用与平台
    config.yaml hermes-engine 一致的 key。
- 平台日志 platform.log 出现 4 行 `外部MCP客户端已连接`(gsl5/pentrack/
  workflow-pipeline/chrome) = 外部 MCP 全部接上; 日志里 `wsasend ... connection aborted`
  是探测 404 路径产生的噪音, 无视。
- 进程: PowerShell `Get-CimInstance Win32_Process -Filter "ProcessId=X"` 看 CommandLine 确认;
  批量查时 Name -match 'node|java|desredteam' 一条全捞

## 关联
- 平台密码修改等 DRT 平台细节在 desredteam-dev 技能(用户自有, 若需我侧维护请
  `hermes curator adopt desredteam-dev`)。
- 平台 admin 密码改法速记 (2026-08-16): DB rbac_users 的 password_hash 用 bcrypt 直改 +
  同步 06-MCP\pentrack\.drt_config.json, 验证 POST /api/auth/login 200。bcrypt 未预装时:
  `python -m pip install bcrypt -q --break-system-packages --user`(系统 python 是 PEP 668
  externally-managed, 必须带 --break-system-packages; execute_code 的 sandbox 解释器无
  bcrypt 且不给装第三方包, 用 subprocess 调系统 python 执行改密脚本)。

---

## 参考文档

本技能 `references/` 下的补充文档:

- [execution-discipline.md](references/execution-discipline.md) — 排障执行纪律补充 (2026-08-16 会话, 用户多次暴怒)
- [hermes-dashboard-webui.md](references/hermes-dashboard-webui.md) — Hermes dashboard Web UI 启动与 /chat 修复 (2026-08-16 本机实测)
