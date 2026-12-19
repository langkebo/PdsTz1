---
name: pdstz-dev
description: "在 Kali Linux 上二开/维护 PdsTz 项目自身时用：改 Go 后端、Next 前端、DSH Linux 宿主/插件/profile 补丁、vshell C2 与 Linux 启动/打包链；含改动前必读清单、允许/禁止目录、必跑校验命令、常见坑与回滚方式。"
version: 1.1.0
author: pdstz
license: MIT
platforms: [linux]
prerequisites:
  commands: [go, node, npm, python3, psql, sh]
metadata:
  pdstz:
    tags: [PdsTz, 二开, 维护, dev, Linux, Kali]
---

# pdstz-dev — PdsTz 项目二开/维护技能（Kali Linux）

> 本技能是**开发态专用**：只用于「改 PdsTz 项目本身」，**不面向渗透作业**。
> 目标：让任意 agent 在 Kali Linux 上协助二开时知道**必须读什么、能改哪里、改完必须跑什么、踩过的坑**。
> 当前环境：Kali Linux（`sh` 为 dash；工作区根目录通常为 `/root/Desktop/PdsTz`；PostgreSQL 常用 `127.0.0.1:5433`）。

## When to Use

- 要修改 `/root/Desktop/PdsTz` 下的 Go 后端（`server/`、`db/`、`config/`、`cmd/`、`agent/`、`guard/`）；
- 要修改 Next 前端（`web/`）；
- 要动 DSH 侧：`scripts/dsh-linux/dsh-host.mjs`、`scripts/dsh-linux/patch-profile-linux.py`、`dsh-home/profiles/desktop/cordis.patch.yml`、`scripts/patch-*.mjs`、`scripts/fix-pnpm-link.mjs`、`dsh-linux/`；
- 要动 C2 vshell 集成：`server/c2.go`、`c2-vshell/`、`c2-vshell/conf/setting.conf`（含口令，权限须 600）；
- 要改 Linux 启动/交付链：`scripts/start-linux.sh`、`precheck-linux.sh`、`install-linux.sh`、`package-linux.sh`、`test-linux.sh`、`egress-jail.sh`、`scripts/systemd/pdstz.service`、`scripts/config.linux.example.json`、`scripts/requirements-linux.txt`；
- 要改 Python/Node 组件：`mcp-servers/`、`resources/pentrack/`、`resources/proxy-pool/`。

**不要用**：渗透作业（那是 7 Bot 团队 / `pentest` 预设的活）。

## 改动前必读（按顺序）

1. `docs/优化方案-2026-12-18.md` —— 问题清单 + 优化方案 + **「三·补、二开经验与教训」**（注意其中部分命令/路径属于旧开发平台时代，Kali 上以本技能清单为准）。
2. `docs/跨平台兼容与C2替换方案-2026-12-19.md` —— Linux 运行面、C2/DSH 替换、交付清单与 §6.2 全面审查修复验证。
3. `docs/现状-0.3.0.md` —— 当前架构与 §七 全面审查修复记录。
4. `docs/开发方案.md` §十「关键风险与注意事项」与 §5.3。
5. 本次要动的那块：DSH 相关看 `docs/DSH内核接入方案.md`，界面看 `docs/界面修复完善计划.md`，打包/安装看 `docs/跨平台兼容与C2替换方案-2026-12-19.md` §6.3。

## 允许 / 禁止目录（红线）

- **允许**：`server/`、`db/`、`config/`、`cmd/`、`agent/`、`guard/`、`web/`、`scripts/`、`docs/`、`skills/`、`tools/`、`reference/`、`mcp-servers/`、`resources/pentrack/`、`resources/proxy-pool/`（以及二开 Bot 的 prompt）。
- **谨慎**（改了必须说明原因并跑校验）：`scripts/dsh-linux/`、`dsh-home/profiles/desktop/cordis.patch.yml`（优先用 `patch-profile-linux.py`，勿手改）、`scripts/{start,precheck,install,package,egress-jail}-linux.sh`、`scripts/systemd/pdstz.service`、`config.json`、`c2-vshell/conf/setting.conf`（600，不提交/不外发）、`dsh-linux/`。
- **禁止**：改 `dsh-home-seed/`（出厂 7 Bot 渗透预设，交付给客户保持不变）；改渗透 Bot 的 instructions / 红线；把 `dsh-home/**`、`pgdata/**`、`data/**`、`c2-vshell/db/**`、`*.log`、`.drt_config.json`、`.credentials.yaml`、`__pycache__`、`*.pyc` 等运行态数据/凭据提交或外发（`.drt_config.json` 只使用短时服务 token，权限 0600）。
- **禁止**：全局放宽鉴权（`PDSTZ_NOAUTH_*` 只能放行 loopback 且保留标记可审计；不要削弱登录失败限流与 JWT `pwd_ver` 改密失效机制）。
- **禁止**：手改 `dsh-linux/node_modules`；不要为了 Linux 问题去改历史便携链的 Electron asar / PE / 批处理文件（Kali 不加载它们；相关补丁脚本仅按需维护历史兼容）。

## 改动后必跑校验（Kali 基线，缺一不可）

```sh
# Go 后端
gofmt -l server db config cmd agent guard
go vet ./...
go build -tags embedui -ldflags "-s -w -X main.version=0.3.0" -o /tmp/pdstz-check ./cmd/pdstz
go test ./server/ -count=1
sh scripts/test-linux.sh          # 默认 8 包（db/config/toolguard/sandbox/dockerproxy/intercept/agent/server），每包独立临时库

# 脚本 / Python / Node 语法
sh -n scripts/start-linux.sh scripts/precheck-linux.sh scripts/install-linux.sh scripts/package-linux.sh scripts/test-linux.sh scripts/egress-jail.sh
python3 -m py_compile mcp-servers/vshell_mcp/server.py mcp-servers/workflow-pipeline/mcp_server.py mcp-servers/workflow-pipeline/_launcher.py resources/pentrack/platform_vuln_mcp.py resources/proxy-pool/pool-engine.py
node --check scripts/dsh-linux/dsh-host.mjs

# DSH / 种子 / pnpm 校验
node scripts/fix-pnpm-link.mjs --check
node scripts/sanitize-seed.mjs --check
node scripts/patch-dsbot-dsh030.mjs --check dsh-home/profiles/desktop/node_modules/ds-bot
node scripts/patch-dsh-pentest-dsh030.mjs --check /root/Desktop/PdsTz
python3 scripts/dsh-linux/patch-profile-linux.py /root/Desktop/PdsTz   # 幂等，保留 .bak-linux

# 环境/交付预检
sh scripts/precheck-linux.sh --root /root/Desktop/PdsTz
```

> 前端改动还要：`cd web && NEXT_EXPORT=1 npx next build` → 把 `web/out` 内容复制到 `server/webui/dist` → 重新 `go build -tags embedui -ldflags "-s -w -X main.version=0.3.0" -o pdstz ./cmd/pdstz`（覆盖根 `pdstz` 前先备份，重启后端后生效；否则页面 404）。
> 启动/运行后自检：`GET /api/health` 返回 200；受保护接口无 token 返回 401、带 token 返回 200；`GET /api/dsh/selfcheck` 为 `overall=ok`；`data/dsh-linux.json`、`data/dsh-port.json` 权限为 `0600`。
> 打包验证：`sh scripts/package-linux.sh --version 0.3.0 --skip-build` → `cd output/pdstz-linux-0.3.0 && sha256sum -c SHA256SUMS`；新包可解压后用 `install-linux.sh --prefix /tmp/... --no-systemd --no-start --skip-pip` 验证（勿覆盖或中断现有服务）。
> 注意：`scripts/dev-eval.mjs` 目前只适用于旧开发平台（Go 与二进制路径为旧平台硬编码），Kali 上以本清单为准，不要因它失败而误判。

## 常见坑（踩过的，务必注意）

- **Kali 不依赖历史便携链**：不存在历史便携执行链（PE/批处理/Electron asar）；DSH 由 `node scripts/dsh-linux/dsh-host.mjs` 承载；后端 `pdstz` 默认 `:8787`，vshell 为 `c2-vshell/vshell`（`:8095`），免登录代理 `:8096`，代理池 `:19991`，DSH `:43110`，PG `:5433`。
- **`sh` 是 dash**：脚本用 `set -eu`，不要用 `[[ ]]`、数组、花括号展开等 bash 扩展；改完必须 `sh -n`。
- **DSH 生命周期**：`data/dsh-linux.json` 是 Linux 状态权威文件，缺失会被判定未运行；`dsh-host.mjs` 原子写 0600、退出/信号同步清理、保留退出码、防重入 shutdown；用户 Stop 后 `dsh_guard` 不自动重拉；不要用 `node -e "import('./scripts/dsh-linux/dsh-host.mjs')"` 试跑（会缺环境变量并留脏状态）；停 DSH 用后端 `/api/dsh/stop` 或按进程组清理，别只杀父进程。
- **C2 vshell**：`server/c2.go` 已修复 Start 自死锁与 Stop 锁内阻塞；`c2-vshell/conf/setting.conf` 含账号/口令/license，权限必须 600 且不能外发；Linux 口令读取顺序为 env > config > `setting.conf`。
- **pip / PEP668**：Kali 系统 Python 受 PEP668 管理，需 venv 或 `--break-system-packages`/`--user`；依赖见 `scripts/requirements-linux.txt`；不要在 Python 模块 import 期执行 pip 安装。
- **PostgreSQL 测试**：多包共用库/并行跑会互相污染，用 `sh scripts/test-linux.sh`（每包独立临时库）；连接串 `postgres://pdstz:pdstz@127.0.0.1:5433/pdstz?sslmode=disable`，需要时用 `PG_ADMIN_DSN` / `PdsTz_PG_DSN` 覆盖。
- **Node / 前端**：用 `node`/`npx`，不要假设 Electron；`fix-pnpm-link.mjs` 修复 pnpm 的 `require.resolve`；前端静态导出用 `NEXT_EXPORT=1 npx next build`，复制 `web/out` 到 `server/webui/dist` 后必须重编 Go 二进制。
- **鉴权 / 凭据**：0.3.0 DSH 用 `dsh-desktop-session` cookie；JWT 校验 `pwd_ver`；`data/dsh-port.json` 与 `.drt_config.json` 为 0600；不要在日志/提交中打印 token、口令或 `setting.conf` 内容。
- **egress-jail**：`scripts/egress-jail.sh` 会改 iptables 规则，非必要不要执行 apply/verify，避免断开现有网络；改动先做 `sh -n` 与规则审查。
- **运行中服务**：端口可能已被 `8787/8095/8096/43110/19991/5433` 占用；不要直接覆盖运行中的 `pdstz`（先构建到临时路径，备份后替换并重启）；测试用临时 prefix/端口，`precheck-linux.sh` 会对占用端口给 WARN。
- **跨平台 Go 代码**：平台差异放构建标签/条件文件（如 `server/deshell_other.go` / `server/deshell_windows.go`），避免在公共文件写平台专属 syscall。
- **交付包剥离**：打包剔除 `.drt_config.json`、`.credentials.yaml`、`__pycache__`、`*.pyc`、日志、`mcp-servers` 下旧平台可执行文件、DSH 历史运行时缓存；不要绕过打包脚本手工塞回。

## 回滚

- 若目录是 git 仓库：`git diff` / `git log` 查看，`git checkout -- <file>` 回退；当前 Kali 工作区若非 git 仓库，改前用 `cp -a <file> <file>.bak-$(date +%m%d%H%M)` 备份，保留 `.bak-*`。
- 危险操作前先备份 `dsh-home/**`、`c2-vshell/conf/`、`config.json`、`data/` 状态文件；`patch-profile-linux.py` 会保留 `cordis.patch.yml.bak-linux`。
- 运行态数据（`dsh-home/**`、`data/**`）改动前先 `cp -a` 到临时目录；停止 DSH 后再清理 `data/dsh-linux.json` / `data/dsh-port.json`，避免状态不一致。

## 输出要求

改完给结论时说明：改了哪些文件、跑了哪些校验及结果、有没有踩到坑/需要人工确认的点。
