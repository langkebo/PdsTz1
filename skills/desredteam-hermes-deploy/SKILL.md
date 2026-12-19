---
name: desredteam-hermes-deploy
description: "在 Kali/Linux 上部署 PdsTz/DesRedTeam × Hermes 配合环境时用:核心拓扑、一键安装、异地重装的铁律与坑。"
version: 1.1.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [deploy, desredteam, pdstz, pentrack, mcp, linux, drt]
---

# DesRedTeam/PdsTz × Hermes 配合环境部署(异地重装)

## 触发条件
新 Kali/Linux 机器部署 PdsTz + Hermes 配合环境；或适配包解压后初始化。

## 核心拓扑
- 工作区：`/root/Desktop/PdsTz`
- 后端：`/root/Desktop/PdsTz/pdstz`（`:8787`，兼容 `:8080`，traffic 代理 `:8789`）
- PostgreSQL 18：`:5433`，库 `pdstz`
- 代理池：`python3 resources/proxy-pool/pool-engine.py --port 19991`
- C2：默认 `PdsTz_C2_BACKEND=vshell`，`c2-vshell/vshell`（`:8095`）+ 免登录代理 `:8096`；目标为其他平台时可选 DesShell
- DSH 宿主：`node scripts/dsh-linux/dsh-host.mjs`（`:43110`，状态文件 `data/dsh-linux.json`/`dsh-port.json` 0600）
- MCP：`mcp-servers/workflow-pipeline/`、`mcp-servers/pentrack/`、`mcp-servers/vshell_mcp/`、`resources/pentrack/`

## 分步安装（Kali）
1. 安装依赖：`bash scripts/install-linux.sh`（建库/配置/依赖/systemd 条件启用/启动/预检；可重复执行）
2. 手动或开发场景：`cd /root/Desktop/PdsTz && bash scripts/start-linux.sh`（`--daemon` 可后台）
3. 预检：`bash scripts/precheck-linux.sh`；自检：`curl -s http://127.0.0.1:8787/api/dsh/selfcheck`
4. 技能目录：`/root/Desktop/PdsTz/skills/`（`PdsTz_SKILL_DIR`），保持 `<skill>/SKILL.md` 两层结构；DSH 另有 `dsh-home/skills/` 运行时副本，修改源后同步。
5. MCP 注册：按各 server 实际路径写入配置；Python 统一 `/usr/bin/python3` 或 venv，Node 用 `/usr/bin/node`。

## 环境变量（建议写入 shell/systemd）
- `PdsTz_PG_DSN=postgres://pdstz:pdstz@127.0.0.1:5433/pdstz?sslmode=disable`
- `PdsTz_SKILL_DIR=/root/Desktop/PdsTz/skills`
- `PdsTz_DSH_HOME=/root/Desktop/PdsTz`
- `PdsTz_C2_BACKEND=vshell`
- `PdsTz_VSHELL_USER` / `PdsTz_VSHELL_PASS`（优先于 `config.json` 的 `deshell.vshell_user/vshell_pass`，注意不要提交到仓库）
- MCP 侧 vshell 使用 `VSHELL_USER`/`VSHELL_PASS`

## 铁律与坑
- `sh` 在 Kali 默认是 dash：所有脚本改动后用 `sh -n scripts/*.sh` 检查语法。
- Python 受 PEP 668 管理：装依赖用 `python3 -m venv` 或 `pipx`，不要 `pip install` 到系统环境。
- MCP 子进程必须用绝对路径与正确工作目录；日志按 UTF-8 处理。
- 不动运行中的二进制：Go 编译输出到 `/tmp/pdstz-check`，确认后再替换根目录 `pdstz` 并重启。
- DSH 状态文件保持 0600；不要手改 `dsh-linux/node_modules`。
- 需要重启服务前确认当前没有运行中的渗透任务；优先 `scripts/start-linux.sh` 或 systemd。
