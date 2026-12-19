---
name: desredteam-external-mcp-troubleshoot
description: "PdsTz/DesRedTeam 平台外部 MCP 报『客户端不存在』或 disconnected 时用:错误语义归因、只读诊断步骤(每步 ≤30s)、Kali/Linux 下的修复动作。"
---

# DesRedTeam/PdsTz 平台外部 MCP 连接诊断与修复

## 触发条件
平台(:8787，兼容 :8080)里外部 MCP 服务器(gsl5 / pentrack / workflow-pipeline / chrome)
状态 disconnected、tool_count=0、调用 `gsl5::xxx` 等返回 `外部MCP客户端不存在: <name>`、
或平台侧 MCP 工具全部失败时。gsl5 具体 shell 操作见 `gsl5-mcp-webshell` skill。

## 关键事实(Kali/Linux 主用)
- 平台根目录: `/root/Desktop/PdsTz/`（`config.json` / `data/` / `mcp-servers/` / `resources/` / `web/` / `scripts/`）
- 后端程序: `/root/Desktop/PdsTz/pdstz`（默认 `:8787`，兼容 `:8080`，traffic 代理 `:8789`；`scripts/start-linux.sh` 拉起）
- 配置文件: `/root/Desktop/PdsTz/config.json`；MCP 配置也支持由环境变量注入（见 `server/mcp_server.go` 及 `config.json` 的 mcp 段）
- 数据库: PostgreSQL `127.0.0.1:5433`，库 `pdstz`，连接串见 `config.json` / `PdsTz_PG_DSN`
- Python 环境: 系统 `/usr/bin/python3` 或项目 venv（PEP 668；依赖见 `scripts/requirements-linux.txt`）
- DSH 宿主: 纯 Node 进程 `node scripts/dsh-linux/dsh-host.mjs`，端口 `:43110`，状态文件 `data/dsh-linux.json`/`dsh-port.json`（0600）
- gsl5 服务（如已部署）: `cd gsl5 && java -jar gsl5.jar mcp 9123`，端口 9123

## 典型触发
平台比目标 MCP 服务先启动（`scripts/start-linux.sh` 顺序=PG 检测→代理池→vshell→后端；MCP 服务需在其之前或通过平台按需拉起）。
诊断时不要只重复点平台按钮，先确认对应 MCP 进程/端口与配置项是否就绪。

## 只读诊断步骤（每步 ≤30s）
1. 查服务与端口：`ss -ltnp | grep -E '8787|8080|43110|9123|19991|8095|8096'`
2. 查进程：`ps -ef | grep -E 'pdstz|dsh-host|gsl5|pool-engine' | grep -v grep`
3. 查平台自检：`curl -s http://127.0.0.1:8787/api/dsh/selfcheck`
4. 查 MCP 配置是否含目标 server，以及 command/args 是否为 Kali 绝对路径：
   `python3 -c "import json;d=json.load(open('/root/Desktop/PdsTz/config.json'));print(list((d.get('mcp') or {}).keys()))"`
5. 直接 stdio 验证 MCP server（先绕过平台）：
   `python3 /root/Desktop/PdsTz/mcp-servers/pentrack/mcp_server.py --help`（按实际 server 调整）
6. 若日志显示 `外部MCP客户端不存在`，重启后端使配置重载：`scripts/start-linux.sh`（或 `systemctl restart pdstz`）。

## 修复动作
- 配置路径/命令错误：使用 Kali 绝对路径（`/usr/bin/python3`、`/usr/bin/node`、仓库内 `mcp-servers/...`）。
- 依赖缺失：按 `scripts/requirements-linux.txt` 在 venv 安装，不要污染系统 Python。
- 端口冲突：用 `ss -ltnp` 查占用，禁止直接 kill 非本平台进程。
- 所有命令输出按 UTF-8 处理；Kali 默认 locale 非 UTF-8 时显式 `LANG=C.UTF-8`。
- 需要重启服务前先确认当前任务空闲，避免打断运行中的扫描/会话。
