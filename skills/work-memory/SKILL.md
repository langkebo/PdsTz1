---
name: work-memory
description: "会话开局、落库前、或对环境有疑问时加载:铁律速查 + 落库速查 + Kali 平台端口 + MCP 工具总索引,防跨会话遗忘。"
---

# 工作记忆库 (Work Memory · Kali/Linux)

> 跨会话防遗忘总速查。本 skill 是「索引 + 铁律」层，细节指向关联 skill。

## 环境速查
| 项 | Kali/Linux 当前值 |
|---|---|
| 工作区 | `/root/Desktop/PdsTz` |
| 后端 | `/root/Desktop/PdsTz/pdstz`，`:8787`（兼容 `:8080`，traffic 代理 `:8789`） |
| 数据库 | PostgreSQL 18 `127.0.0.1:5433`，库 `pdstz` |
| 代理池 | `python3 resources/proxy-pool/pool-engine.py --port 19991` |
| C2 | 默认 `PdsTz_C2_BACKEND=vshell`；`c2-vshell/vshell`（`:8095`）+ 免登录代理 `:8096` |
| DSH 宿主 | `node scripts/dsh-linux/dsh-host.mjs`（`:43110`），状态文件 `data/dsh-linux.json`/`dsh-port.json`（0600） |
| 启动/安装 | `scripts/start-linux.sh` / `scripts/install-linux.sh` / `scripts/precheck-linux.sh` |
| 技能库 | `/root/Desktop/PdsTz/skills/`（源 `components/skills/`；DSH 运行时 `dsh-home/skills/`） |
| MCP 源码 | `mcp-servers/workflow-pipeline/`、`mcp-servers/pentrack/`、`resources/pentrack/`、`mcp-servers/vshell_mcp/` |
| 浏览器 | `/usr/bin/chromium` 或 `/usr/bin/google-chrome`；调试实例 `--remote-debugging-port=9222 --user-data-dir=/root/.chromium-debug` |
| Python | `/usr/bin/python3` 或项目 venv（PEP 668；`scripts/requirements-linux.txt`） |

## 关键环境变量
- `PdsTz_PG_DSN`、`PdsTz_SKILL_DIR=/root/Desktop/PdsTz/skills`、`PdsTz_DSH_HOME=/root/Desktop/PdsTz`
- `PdsTz_C2_BACKEND=vshell`、`PdsTz_VSHELL_USER/PdsTz_VSHELL_PASS`（优先于 `config.json` 的 `deshell` 字段）
- `PdsTz_DSH_EXE` 仅历史便携链生效，Kali 忽略

## 落库/API 速查
- 健康检查：`curl -s http://127.0.0.1:8787/api/health`
- 自检：`curl -s http://127.0.0.1:8787/api/dsh/selfcheck`（期望 `overall=ok`，`platform=linux`）
- 落库前确认项目上下文与字段；账号/Token/password 不明文写入 skill 或日志。
- MCP 工具异常时先查进程/端口，再 stdio 直连验证；详见 `mcp-server-deployment`、`hermes-mcp-diagnostics`。

## 铁律
- 不破坏运行服务；改配置/二进制前备份并确认空闲。
- 命令/脚本统一用 Kali 路径与 `/usr/bin/python3`；脚本语法用 `sh -n` 校验。
- 凭据、状态文件、运行日志不入库、不外传；状态文件权限保持 0600。
- 写文档/提示词/skill 不得引入旧平台路径或命令。
