---
name: drt-portable-ops
description: "PdsTz/DesRedTeam 日常运维时用:服务重启、MCP 同步、DSH 转发、端口排障与凭据管理(Kali/Linux)。"
---

# PdsTz/DesRedTeam 运维 (服务重启 / MCP 同步 / DSH / 端口)

## 触发条件
- 需要重启后端/DSH/代理池/代理/vshell
- MCP 双写不生效或改过 `mcp-servers/` 代码
- 排查端口、进程、日志，或凭据/key 管理

## 快速命令
- 一键启动（幂等）：`cd /root/Desktop/PdsTz && bash scripts/start-linux.sh`（`--daemon` 后台）
- 预检：`bash scripts/precheck-linux.sh`
- 自检：`curl -s http://127.0.0.1:8787/api/health && echo && curl -s http://127.0.0.1:8787/api/dsh/selfcheck`
- 端口：`ss -ltnp | grep -E '8787|8080|8789|8095|8096|19991|43110|5433'`
- 进程：`ps -ef | grep -E 'pdstz|dsh-host|pool-engine|vshell|postgres' | grep -v grep`
- 日志目录：`/root/Desktop/PdsTz/logs/`（或启动脚本/daemon 重定向位置）

## 组件说明
- 后端 `pdstz`：`:8787`，兼容 `:8080`，traffic 代理 `:8789`
- PostgreSQL：`:5433`；确认 `pg_isready -h 127.0.0.1 -p 5433`
- 代理池：`python3 resources/proxy-pool/pool-engine.py --port 19991`
- C2：`PdsTz_C2_BACKEND=vshell`；`c2-vshell/vshell`（`:8095`，`conf/setting.conf` 0600）+ 免登录代理 `:8096`
- DSH：`node scripts/dsh-linux/dsh-host.mjs`（`:43110`），不要重复拉起导致端口冲突

## 重启与排障纪律
- 重启前确认没有进行中的渗透任务；先 `curl /api/health` 记录旧状态。
- 用 `scripts/start-linux.sh` 或 systemd；不要直接 `kill -9` 非本平台进程。
- 修改 `mcp-servers/` 后重启对应 MCP 或后端，并做 stdio 直连验证。
- 凭据只放环境变量或 0600 配置文件，不写入仓库、日志、skill。
- 改前端 `web/` 后：`NEXT_EXPORT=1 npx next build`，输出到 `server/webui/dist` 再重启后端。
