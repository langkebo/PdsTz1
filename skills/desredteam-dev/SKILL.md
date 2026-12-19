---
name: desredteam-dev
description: "PdsTz/DesRedTeam 平台开发与运维速查(Kali/Linux):构建、测试、启动、DSH/C2、PostgreSQL、MCP 与常见坑。"
---

# PdsTz/DesRedTeam 开发与运维 (Kali/Linux)

> 当前工作区 `/root/Desktop/PdsTz`，Go 后端 + Next.js 前端静态导出 + PostgreSQL + Python/Node MCP + DSH 纯 Node 宿主。
> 与 `pdstz-dev` 配套：日常开发/验证门禁以 `pdstz-dev` 和本技能为准。

## 目录结构
- `cmd/pdstz`, `server/`, `agent/`, `db/`, `internal/` — Go 后端与业务
- `web/` — Next.js 前端源码；`NEXT_EXPORT=1 npx next build` 输出 `web/out` → `server/webui/dist`
- `scripts/` — `start-linux.sh` / `install-linux.sh` / `precheck-linux.sh` / `package-linux.sh` / `test-linux.sh` / `egress-jail.sh`
- `dsh-linux/` + `scripts/dsh-linux/` — Linux 纯 Node DSH 宿主与补丁脚本
- `mcp-servers/`、`resources/` — MCP 源码（workflow-pipeline / pentrack / vshell_mcp）与资源
- `skills/`（源 `components/skills/`；DSH 运行时副本 `dsh-home/skills/`）
- `c2-vshell/` — Kali 默认 C2 后端（vshell + 免登录代理）
- `data/`、`logs/`、`config.json`、`output/` — 运行态与交付物，避免提交/打包进源码

## 构建
```bash
cd /root/Desktop/PdsTz
# 编译到临时路径，不覆盖运行中的二进制
go build -tags embedui -ldflags "-s -w -X main.version=0.3.0" -o /tmp/pdstz-check ./cmd/pdstz

# 前端
cd web && NEXT_EXPORT=1 npx next build && cd ..
# 同步静态产物到 server/webui/dist（按现有发布流程/脚本）
```

## 测试与门禁
```bash
go vet ./...
go test ./...
bash scripts/test-linux.sh        # 默认 8 包，每包独立临时库
bash scripts/precheck-linux.sh
for f in scripts/*.sh; do sh -n "$f"; done
python3 -m py_compile resources/proxy-pool/pool-engine.py
```
- Go 临时库测试不要指向正式库；`test-linux.sh` 每包独立临时库。
- `scripts/dev-eval.mjs` 仅用于旧开发平台历史环境，Kali 不要以其结果作为门禁。

## 启动与运行面
```bash
cd /root/Desktop/PdsTz
bash scripts/start-linux.sh          # 前台；--daemon 后台
# 或安装为 systemd（install-linux.sh 条件启用）
curl -fsS http://127.0.0.1:8787/api/health
curl -fsS http://127.0.0.1:8787/api/dsh/selfcheck
```
端口/组件：
- 后端 `pdstz`：`:8787`，兼容 `:8080`，traffic 代理 `:8789`
- PostgreSQL 18：`:5433`，库 `pdstz`
- 代理池：`:19991`（`python3 resources/proxy-pool/pool-engine.py --port 19991`）
- C2：`PdsTz_C2_BACKEND=vshell`，vshell `:8095` + 免登录代理 `:8096`
- DSH：`:43110`（`node scripts/dsh-linux/dsh-host.mjs`）

关键环境变量：
- `PdsTz_PG_DSN`、`PdsTz_SKILL_DIR=/root/Desktop/PdsTz/skills`、`PdsTz_DSH_HOME=/root/Desktop/PdsTz`
- `PdsTz_C2_BACKEND=vshell`、`PdsTz_VSHELL_USER`/`PdsTz_VSHELL_PASS`（优先于 `config.json` 的 `deshell` 字段；MCP 侧用 `VSHELL_USER`/`VSHELL_PASS`）
- `PdsTz_DSH_EXE` 仅历史便携链生效，Kali 忽略

## DSH Linux 链路
- 宿主：`scripts/dsh-linux/dsh-host.mjs` + `dsh-linux/` 纯 Node 运行时，不依赖 Electron/asar。
- 补丁：`scripts/dsh-linux/patch-profile-linux.py`、`scripts/fix-pnpm-link.mjs`、`scripts/patch-dsbot-dsh030.mjs`、`scripts/patch-dsh-pentest-dsh030.mjs`、`scripts/sanitize-seed.mjs`。
- `patch-dsbot-dsh030.mjs --check` 目标必须是 `dsh-home/profiles/desktop/node_modules/ds-bot`。
- 状态文件 `data/dsh-linux.json`、`data/dsh-port.json` 权限保持 0600；用户 Stop 后守护不重拉。
- 禁止手改 `dsh-linux/node_modules`；修改 profile/补丁后先跑对应 `--check` 再重启宿主。

## C2 与外部 MCP
- Kali 默认 C2 backend 为 vshell；`/api/deshell/status` 应返回 running；探活 vshell `:8095` 与免登录代理 `:8096`。
- `vshell` 配置 `conf/setting.conf` 0600；凭据不入库、不写日志。
- MCP 源码路径：`mcp-servers/workflow-pipeline/`、`mcp-servers/pentrack/`、`resources/pentrack/`、`mcp-servers/vshell_mcp/`；部署后做 stdio 直连验证（见 `mcp-server-deployment`）。

## 数据库与用户体系
- PostgreSQL 使用 `PdsTz_PG_DSN`（默认 `postgres://pdstz:pdstz@127.0.0.1:5433/pdstz?sslmode=disable`）。
- 迁移/种子在 `db/`；二开 Bot 种子在 `db/team_bots_dev_seed.go`，live 提示词在 `agent_prompts` 表（`agents.current_prompt_id` 指向当前版本）。
- 更新提示词遵循「新增版本 + 切换 current_prompt_id」，保留旧版可回滚。

## 铁律与常见坑
- **不动运行中的服务**：编译输出到 `/tmp`，确认后再替换并重启；重启前确认无进行中任务。
- **Shell 是 dash**：脚本用 `bash` 运行，提交前 `sh -n` 校验。
- **Python PEP 668**：依赖走 venv 或 `scripts/requirements-linux.txt`；使用 `/usr/bin/python3`。
- **UTF-8**：所有脚本/文件 IO 显式 UTF-8；Kali locale 异常时 `export LANG=C.UTF-8`。
- **路径**：统一 `/root/Desktop/PdsTz`，不引用旧开发机路径；运行态文件权限 0600。
- **测试隔离**：不要用正式库做破坏性测试；测试后清理临时目录。
- **日志/凭据**：日志与 `output/` 不提交；`config.json`、`.env`、`.drt_config.json`、`.credentials.yaml` 等敏感文件不打包。
