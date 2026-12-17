---
name: desredteam-external-mcp-troubleshoot
description: "DesRedTeam 平台外部 MCP 报『客户端不存在』或 disconnected 时用:错误语义归因、只读诊断步骤(每步 ≤30s)、便携包路径下的修复动作。"
---

# DesRedTeam 平台外部 MCP 连接诊断与修复

## 触发条件
DesRedTeam 平台(8080)里外部 MCP 服务器(gsl5 / pentrack / workflow-pipeline / chrome)
状态 disconnected、tool_count=0、调用 `gsl5::xxx` 等返回 `外部MCP客户端不存在: <name>`、
或平台侧 MCP 工具全部失败时。gsl5 具体 shell 操作见 `gsl5-mcp-webshell` skill。

## 关键事实(2026-08-15 实测; 2026-09-14 路径复核更新)
- 平台根目录: `C:\app\drt\platform\`(重组后布局: `config.yaml` / `data` / `mcp` / `gsl5` / `agents` / `web`)
- 平台程序: `C:\app\drt\platform\desredteam-enc-v3.exe --http`(旧称 `desredteam.exe`, 已改名)
- 平台配置: `C:\app\drt\platform\config.yaml`(`external_mcp.servers.<name>` 段, 含 headers/url)
- 平台 DB: `C:\app\drt\platform\data\conversations.db`(表 `tool_executions`/`tool_stats` 记录每次外部 MCP 调用)
- gsl5 服务: `C:\app\drt\platform\gsl5\`(jre8 + gsl5.jar + license.lic + profile/mcp.token), 端口 9123
- 旧 `C:\app\start_*.bat` 指向 C:\app\gsl5 / C:\app\DesRedTeam(已不存在,勿信其路径)

## 错误语义("外部MCP客户端不存在: <name>" 的根因)
平台 `ExternalMCPManager.connectClient` 只有 **Initialize 成功后才把客户端注册进 clients map**;
初始连接失败(connection refused / 401)只记日志,**不注册、不自动重试**
(`scheduleReconnect` 仅由 `markClientDisconnected` 触发,只救"已注册后断连"的客户端)。
典型触发: 平台比目标 MCP 服务先启动(一键启动.bat 顺序=平台先、GSL5 最后,
JVM 数秒后才监听 9123)→ 初始拨号被拒 → 永久 "客户端不存在" 直到手动触发重连。
注意: 此错误 **不等于 token 错**——token 错(401)和连接被拒都走同一路径,需直连服务区分。

## 诊断步骤(每步 ≤30s,只读)
1. **直连目标 MCP 服务**判断服务本身是否 OK(gsl5 例):
   `POST http://127.0.0.1:9123/message` JSON-RPC initialize + tools/list,Header
   `Authorization: Bearer <token>`;202+工具列表=服务 OK,401=token 错,拒绝连接=服务没起
2. **查平台 DB 证据**: conversations.db
   `select tool_name,status,error,created_at from tool_executions where tool_name like 'gsl5::%' order by created_at desc`
   + `tool_stats` 表(success_calls/failed_calls/last_call_time)→ 失败起止时间线
3. **netstat 看现状**: `netstat -ano | findstr 9123` —— 平台 PID 有 ESTABLISHED = 已连上
4. **对照配置一致性**: 平台 config.yaml 的 headers 与 gsl5 profile/mcp.token、服务端实际校验
   (见下方脱敏坑)

## 修复
- **免重启(已验证)**: 平台登录后
  `POST /api/external-mcp/<name>` body `{"config":{...完整配置...}}`
  → AddOrUpdateConfig → `go connectClient` 立即重连;
  或 `POST /api/external-mcp/<name>/start`(StartClient,后台连)。
  验证: netstat 出现平台→服务 ESTABLISHED,再调一次工具变 completed
- **持久化(防重启复发)**: 修启动顺序——先起 MCP 服务,`netstat -ano | findstr ":9123" |
  findstr LISTENING` 循环等待就绪,再起平台(desredteam.exe --http)
- 平台 API 全部要登录(auth,401 "未授权访问,请先登录"),无静态 token 时走登录会话

## 坑
- **Hermes 输出会脱敏已知密钥**: gsl5 token `<REDACTED-GSL5-TOKEN>` 在工具
  输出里显示为 `gsl5-a...22e2`!读配置里的 Authorization 行看到省略号**不代表文件被掩码**;
  用 `txt.count('gsl5-a33832...')` 或字节 hex 比对判断真实内容,勿信打印显示
  (曾把正确 token 误判为掩码占位符,绕大圈)
- 平台 saveConfig(如 pentrack/workflow-pipeline 的 upsert)会整体重写 config.yaml,
  排查时反复读同一文件可能看到不同状态——以字节级 count 为准
- 本机无 Git Bash: 用 execute_code 里 subprocess 直调,powershell 输出 GBK
  需 `decode('gbk', errors='replace')`(详见 `windows-no-bash` skill)

## 关联
- 完整取证实录(时间线/命令/代码证据): `references/gsl5-2026-08-15-case.md`
- gsl5-mcp-webshell(用户自有): gsl5 服务启动、shell 增删改查、NPE 排障
- desredteam-dev(用户自有): 发布包三服务验证、DesShell C2 集成
