---
name: desredteam-hermes-deploy
description: "在全新 Windows 机器上部署 Hermes × DesRedTeam 配合环境时用:核心拓扑、分步安装、异地重装的铁律与坑。"
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [windows]
metadata:
  hermes:
    tags: [deploy, desredteam, pentrack, mcp, windows, drt]
---

# DesRedTeam × Hermes 配合环境部署(异地重装)

## 触发条件
新机器部署 Hermes + DesRedTeam 配合环境;或适配包(<PKG>,含 skills/ mcp/ MCP配置模板.yaml MANIFEST.sha256.json)解压后初始化。

## 核心拓扑
- 落库:pentrack MCP(项目/事实/资产)→ 双写钩子(_drt_sync_*)自动同步平台 HTTP API
- 漏洞:platform-vuln MCP 直写平台 SQLite(必须与平台同机)
- 转发:平台 config.yaml hermes-engine 频道 → 本机 Hermes API Server :8642(/v1/chat/completions,Bearer key)

## 步骤

### 1. 完整性校验
python -c "import json,hashlib,os; m=json.load(open('<PKG>/MANIFEST.sha256.json')); bad=[x['path'] for x in m if hashlib.sha256(open(x['path'],'rb').read()).hexdigest()!=x['sha256']]; print('OK' if not bad else bad)"
必须输出 OK。

### 2. skills 拷贝
把 <PKG>/skills/* 拷到 ~/AppData/Local/hermes/skills/(保留两层结构,如 pentest-discipline/blackboard-discipline)。逐个确认 SKILL.md;重点 8 个:desredteam-dev、pentrack-drt-dualwrite、desforhermes、equity-supply-pentrack、xiaolanben、pentest-discipline、windows-no-bash、chrome-hack。

### 3. MCP 注册(4 个)
用正规命令,不手改 config.yaml:
  hermes mcp add <name> --command <exe> --connect-timeout N --args ... 
⚠️ add 会弹 "Enable all N tools? [Y/n/select]",stdin 非交互会默认取消→ 必须喂 "Y\n"(subprocess input)。
- chrome:  --command "<nodejs>\npx.CMD" --args -y chrome-devtools-mcp@latest --browser-url=http://localhost:9222
- pentrack: --command <hermes-venv>\Scripts\python.exe --args <PKG>\mcp\pentrack\mcp_server.py
- workflow-pipeline: 同 python --args <PKG>\mcp\desworkflow\mcp_server.py
- platform-vuln: 同 python --args <PKG>\mcp\platform-vuln\platform_vuln_mcp.py,注册后补 env:
  hermes config set mcp_servers.platform-vuln.env.PLATFORM_DB "<平台 data\conversations.db 绝对路径>"
验证:hermes mcp list 4 个 enabled;hermes mcp add 过程本身就做连接+工具发现。

### 4. pentrack 双写配置
- <PKG>/mcp/pentrack/.drt_config.json:{"url":"http://<平台IP>:8080","username":"admin","password":"<问用户,别猜>"}(同机可用 127.0.0.1)
- .drt_project_map.json 必须置空 {} 再验证!源机旧 UUID 在异地平台 DB 不存在,双写会写空;备份后置空,让双写按项目名自动匹配/创建。
- pentrack DB 默认 ~/pentrack/pentrack.db(环境变量 PENTRACK_DB 可覆盖),异地自动新建空库,包内 pentrack.db 是源机遗留勿用。

### 5. .env API Server(平台→Hermes 转发)
.env 加:API_SERVER_ENABLED=true / API_SERVER_KEY=<与平台 config.yaml hermes-engine 频道 api_key 完全一致> / API_SERVER_PORT=8642 / API_SERVER_HOST=127.0.0.1(平台同机只绑回环;绑 0.0.0.0 会触发 unsandboxed 警告,有暴露风险)。
守卫:key 需 ≥16 位且非空,否则 api_server 平台不启动。验证:curl -H "Authorization: Bearer <key>" http://localhost:8642/v1/models → 200;无 key → 401。

### 6. gateway
hermes gateway restart(未运行时会引导装计划任务 Hermes_Gateway,开机自启)。重启后 netstat 确认 8642 只监听 127.0.0.1。

### 7. 落库链路验证(每步平台 API 回查,测完清理)
平台 API:POST /api/auth/login 拿 token(200=密码对);GET /api/projects、GET /api/projects/:id/facts、GET /api/assets?project_id=、GET /api/vulnerabilities。注意部分接口直接返回数组(list),解析要兼容 dict/list。
- 项目:pentrack project_create → GET /api/projects 出现同名(双写自动建)→ 记 platform UUID
- 事实:fact_add(test/xxx) → GET /api/projects/:uuid/facts 可见
- 资产:asset_batch_add(domain=...) → GET /api/assets?project_id=:uuid 可见
- 漏洞:platform-vuln record_vulnerability(project_id=平台UUID) → GET /api/vulnerabilities 可见
清理:DELETE /api/vulnerabilities/:id、DELETE /api/projects/:uuid、pentrack project_delete、映射文件还原 {}。
双写 401 排查:curl POST /api/auth/login 裸测 HTTP code 区分"没数据"vs"密码失效"。

### 8. 平台侧收尾
- 平台 config.yaml 的 external_mcp.servers 路径常是源机路径(MISSING)→ 改成 <PKG> 实际路径,command 用 hermes venv python 绝对路径(npx 同理)。改前备份。
- .drt_config.json 明文密码 → icacls 收紧:icacls <file> /inheritance:r /grant:r "Administrators:F" "SYSTEM:F"

### 推理透传修复(平台对话时间线无「推理过程/AI思考」块)
链路:deepseek reasoning_content → Hermes agent → API Server SSE → 平台 Eino → 前端 timeline(chat.js:3434 / monitor.js:2525)。任一环断即不显示。
⚠️ 关键认知:平台 hermes-engine 频道配了 reasoning: mode:auto / profile:deepseek_compat 也不够——Hermes /v1 出口不透传,平台(OpenAI 标准客户端)就拿不到。实测判据:平台 DB messages.reasoning_content 行数=0 即断在 Hermes 出口。

2026.8.3 版源码:断点1(agent/chat_completion_helpers.py 流式解析 model_extra fallback、_fire_reasoning_delta、agent.reasoning_callback 机制)已内置,只需改 gateway/platforms/api_server.py 9 处:
1. stream 分支加 def _on_reasoning(text): _stream_q.put(("reasoning", text))(锚点要带后续注释,chat/completions 与 responses 两处 _on_delta 相同)
2. stream 分支 _run_agent 调用加 reasoning_callback=_on_reasoning
3. _run_agent 签名加 reasoning_callback=None
4. _run_agent 内 _create_agent 调用处加 reasoning_callback=reasoning_callback ⚠️只加签名不加调用处=白改
5. _create_agent 签名加 reasoning_callback=None
6. agent_kwargs dict 加 "reasoning_callback": reasoning_callback
7. _emit 加分支:("reasoning", text) → SSE choices[0].delta.reasoning_content(放 __tool_progress__ 分支后、else 前)
8. 非流式:构造 response_data 前反向遍历 result["messages"],取最后一条 assistant 的 reasoning_content/reasoning(过滤空串/空格 pad)塞进 message.reasoning_content
改前备份 backup_fix_reasoning/<file>.<ts>.bak;py_compile 校验;改完 hermes gateway restart。
验证:curl stream 数 reasoning_content delta(实测 72 个);平台 POST /api/eino-agent/stream 的 data 块含 reasoning/thinking(实测 116/148);前端时间线出现推理块。本机 2026-08-13 已实施。

## 铁律与坑
- 单次 execute_code 不超 1 分钟;长任务拆小步或后台+30s 轮询。
- 无 Git for Windows 时 terminal/read_file/search_files 全挂(Git Bash not found)→ 一切用 execute_code 纯 Python(os/shutil/subprocess/urllib)。
- Windows 中文环境:netstat/icacls/wmic 输出 GBK → subprocess capture bytes 后 decode("gbk", errors="replace")。
- select.select 不能用于 Windows 管道(WinError 10038)→ 读子进程输出用 threading+queue+timeout。
- MCP 服务器 stdin EOF 会 rc=0 干净退出(正常,非崩溃);测试要保持 stdin 打开。
- 验证"平台对话→Hermes":POST /api/eino-agent {"message":"..."} + admin token,response 字段即 Hermes 回复。
- desworkflow mcp_server.py 内 DESJS_DIR 硬编码源机路径,workflow_desjs 类工具需改成本机 desjs_auto 路径。
- 平台登录密码/API key 一律问用户,不猜;不回传明文。
