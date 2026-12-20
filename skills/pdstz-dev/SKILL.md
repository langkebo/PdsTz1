---
name: pdstz-dev
description: "在 Kali Linux 上二开/维护 PdsTz 项目自身时用：改 Go 后端、Next 前端、DSH Linux 宿主/插件/profile 补丁、vshell C2 与 Linux 启动/打包链；含自改进闭环（dev-loop 隔离 worktree / dev-guard 红线守门 / dev-eval 门禁 / dev-archive 档案）、必读清单、允许/禁止目录、必跑校验、常见坑与回滚。"
version: 1.2.0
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
2. `docs/优化方案-2026-12-20-二开团队自改进.md` —— 二开自改进闭环：父代选择、隔离 worktree、机器守门、评估门禁与入档。
3. `docs/跨平台兼容与C2替换方案-2026-12-19.md` —— Linux 运行面、C2/DSH 替换、交付清单与 §6.2 全面审查修复验证。
4. `docs/现状-0.3.0.md` —— 当前架构与 §七 全面审查修复记录。
5. `docs/开发方案.md` §十「关键风险与注意事项」与 §5.3。
6. 本次要动的那块：DSH 相关看 `docs/DSH内核接入方案.md`，界面看 `docs/界面修复完善计划.md`，打包/安装看 `docs/跨平台兼容与C2替换方案-2026-12-19.md` §6.3。

## 允许 / 禁止目录（红线）

- **允许**：`server/`、`db/`、`config/`、`cmd/`、`agent/`、`guard/`、`web/`、`scripts/`、`docs/`、`skills/`、`tools/`、`reference/`、`mcp-servers/`、`resources/pentrack/`、`resources/proxy-pool/`（以及二开 Bot 的 prompt）。
- **谨慎**（改了必须说明原因并跑校验）：`scripts/dsh-linux/`、`dsh-home/profiles/desktop/cordis.patch.yml`（优先用 `patch-profile-linux.py`，勿手改）、`scripts/{start,precheck,install,package,egress-jail}-linux.sh`、`scripts/systemd/pdstz.service`、`config.json`、`c2-vshell/conf/setting.conf`（600，不提交/不外发）、`dsh-linux/`。
- **禁止**：改 `dsh-home-seed/`（出厂 7 Bot 渗透预设，交付给客户保持不变）；改渗透 Bot 的 instructions / 红线；把 `dsh-home/**`、`pgdata/**`、`data/**`、`c2-vshell/db/**`、`*.log`、`.drt_config.json`、`.credentials.yaml`、`__pycache__`、`*.pyc` 等运行态数据/凭据提交或外发（`.drt_config.json` 只使用短时服务 token，权限 0600）。
- **禁止**：全局放宽鉴权（`PDSTZ_NOAUTH_*` 只能放行 loopback 且保留标记可审计；不要削弱登录失败限流与 JWT `pwd_ver` 改密失效机制）。
- **禁止**：手改 `dsh-linux/node_modules`；不要为了 Linux 问题去改历史便携链的 Electron asar / PE / 批处理文件（Kali 不加载它们；相关补丁脚本仅按需维护历史兼容）。
- **机器守门**：`scripts/dev-policy.json` 定义 protected（评测器/策略/门禁测试，候选禁止改）、forbidden（运行态/凭据/出厂种子，候选禁碰）、sensitive（敏感路径，合并需人工复核）；候选改动必须通过 `node scripts/dev-guard.mjs --base <ref>`，代码层强制，不靠提示词自觉。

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
> 注意：`scripts/dev-eval.mjs` 在 Windows 与 Kali 均可运行（自动探测 Go 路径），当前为 12 项加权门禁（含 eval-lock、eval-behavior、eval-integrity）；改写后跑 `node scripts/dev-eval.mjs --root <项目根> --json`，应输出 `score` 字段且全绿。

## 自改进闭环（dev-loop / dev-guard / 隔离 worktree）

> 参考 `facebookresearch/HyperAgents` 的「选父代 → 沙箱改写 → 冻结评估 → 入档晋升」，映射到 PdsTz 的可控版本；详细方案见 `docs/优化方案-2026-12-20-二开团队自改进.md`。

- **不直接改主工作区**：先 `node scripts/dev-loop.mjs prepare --task "<任务>" --agent <team_dev_app|team_dev_dsh>`；脚本按 `docs/dev-archive.jsonl` 的 `score_child_prop` 选父代、基于当前 `HEAD` 建 `dev/genN` 分支与 `../PdsTz-worktrees/genN` 隔离 worktree，并打印任务包。主工作区需已提交（已跟踪文件干净）。
- **只改 worktree**：在任务包给出的 worktree 内改文件；运行期目录通过链接/复制注入（`dsh-home`、`dsh-home-seed`、`resources`、`web/node_modules` 为链接，`server/webui/dist` 为副本），不要手改它们。
- **守门（红线）**：`node scripts/dev-guard.mjs --base <base>` 检查候选 diff；命中 protected/forbidden 退出码 1，必须回退；sensitive 仅提示人工复核。主控收口用 `node scripts/dev-loop.mjs collect --gen N`（内部用主工作区的可信策略跑 guard 与 dev-eval，保存补丁到 `docs/dev-loop-patches/genN.patch`，写 `docs/dev-archive.jsonl`）。
- **评测器锁定（eval-lock）**：`scripts/dev-lock.json` 记录 protected 评测脚本/策略/门禁测试的 sha256，`dev-eval` 首项 `eval-lock` 校验；直接改评估器而未更新锁会立即失败。人工确需修改时：改文件 → `node scripts/dev-lock.mjs update` → 随基线一起提交（`scripts/dev-lock.mjs`、`dev-lock.json`、`dev-backlog.mjs` 自身也在 protected 列表）。
- **任务队列（backlog）**：`node scripts/dev-backlog.mjs refresh` 从 `data/selfcheck.json` 失败项与最近档案的失败门禁生成待办（`docs/dev-backlog.json`）；`list --status open` / `next` 查看，`add --title "..."` 手工加入。派单可 `node scripts/dev-loop.mjs prepare --from-backlog --agent <...>`（自动取最优先 open 项并标记 in_progress）；`collect` 全绿自动把该待办标记 done、失败退回 open。
- **评估器保护**：`scripts/dev-eval.mjs`、`dev-guard.mjs`、`dev-loop.mjs`、`dev-improve.mjs`、`dev-policy.json`、`dev-lock.mjs`、`dev-lock.json`、`dev-backlog.mjs`、`dev-meta.mjs`、`dev-behavior.mjs`、`dev-sync.mjs`、`dev-sandbox.mjs`、`dev-sandbox-offline.mjs`、`Dockerfile.dev-sandbox` 与门禁测试是 protected，候选改动一律拒绝；
- **加权连续分（12 项）**：权重在 `scripts/dev-policy.json` 的 `eval.weights`（go-build/go-test=3、eval-behavior=2、go-vet=2，其余 1）；`score=通过权重/总权重`，`gate = score≥0.999 且 required（eval-lock/eval-integrity/go-vet/go-build/go-test/eval-behavior）全过`；`eval-integrity` 校验门禁集合/权重/门槛不得被删减。`valid_parent` 改为 `gate`（非 1 分候选不进父代抽样）。
- **隐藏行为测试**：`scripts/dev-behavior.mjs`（`eval-behavior`）检查 seed 提示词不得引用幽灵工具（asset_neighbors / asset_batch_add / spawn_task 及非 update_skill_file 的写法）、二开脚本 `node --check` 与关键测试存在、锁定清单一致。
- **审批与审计 UI（P2）**：前端 `/system/dev-loop`（侧边栏「二开审批审计」）读取只读 API `GET /api/dev/status`（需鉴权），汇总档案（dev-archive 最近 20 条、门禁 PASS/FAIL、分数、需复核、沙箱/降级标记）、待办队列（open/in_progress）、待收口 worktree、补丁与 PR 草稿列表、最近自检与沙箱就绪状态（docker 可用性/镜像存在性）。后端实现见 `server/dev_loop_api.go`（只读、不执行容器与脚本）。
- **Web 审批动作（P2，人工触发写操作）**：页面每行提供「批准合并 / 拒绝 / 清理」按钮，对应 `POST /api/dev/approve`、`/api/dev/reject`、`/api/dev/cleanup`（`server/dev_approval.go`，受 requireAuth 保护）：approve 先校验 gate（eval.gate 优先，缺省 valid_parent；meta 记录不限）、`review_required` 需显式 `allow_unsafe:true`、补丁 sha256 与档案一致、主工作区已跟踪文件干净、`git apply --check` 通过后才应用补丁，默认随后调用 `dev-loop cleanup --gen N`；reject 只记审计并清理；结果追加 `docs/dev-approval-audit.jsonl`。合并后仍需人工 `git diff` 复核并 `git commit`/`git push`（不自动提交、不自动发布）。
- **Docker 隔离沙箱（P2）**：`node scripts/dev-sandbox.mjs check` 检查 docker/镜像/`--network none`；`build` 构建 `pdstz-dev-sandbox:latest`（无网络时用 `node scripts/dev-sandbox-offline.mjs --base <本地 glibc 镜像>` 离线构建）；`verify --root <worktree>` 在一次性容器内跑 dev-eval —— 无网络、只读挂载源码与运行期资源（dsh-home / server/webui/dist / resources/app.asar / reference，不挂 data 与凭据）、`--memory 2g --cpus 2 --pids-limit 256`、超时 240s、跑完 `--rm` 销毁。`dev-loop collect --sandbox`（或 `PDSTZ_DEV_SANDBOX=1`）走沙箱校验；不可用时默认报错，不静默降级；`--allow-local` 仅用于临时本机校验且结果标记 `degraded`。
- **双端同步（Windows ↔ Kali）**：`node scripts/dev-sync.mjs`（默认 `--direction both` 先 pull 后 push）把 `docs/dev-archive.jsonl`（按 genid 并集）、`docs/dev-backlog.json`（按 id 合并、updatedAt 新者为准）、`docs/dev-loop-patches/**`、`docs/dev-loop-pr/**`、`data/dev-loop/**`（genN.json / meta/genN.json）在两端对齐；`--dry-run` 只报告动作，`--host`/`--remote` 可覆盖 SSH 别名与远端仓库路径；两端内容不同不覆盖、记为 CONFLICT（退出码 1）。
- **PR 草稿**：候选 `collect` 后运行 `node scripts/dev-loop.mjs pr --gen N` 生成 `docs/dev-loop-pr/genN.md`（标题/正文/改动文件/敏感路径/合并前检查清单），并把 worktree 改动提交到本地 `dev/genN` 分支；有 `gh` CLI 时打印 `gh pr create` 命令，无 gh 时按补丁或推送分支后手动开 PR，合并仍由人工完成。确需修改时由人工改基线后提交，再开下一轮。
- **入档字段**：`genid/parent/agent/task/files/patch{path,sha256,bytes}/eval{dev_eval,score,results}/guard{ok,sensitive}/diff/valid_parent/review_required/notes`；`valid_parent=true` 才可成为后续父代；`dev-improve` 心跳也写 guard/diff 摘要并刷新待办队列。合入后 `node scripts/dev-loop.mjs cleanup --gen N` 清理 worktree 与分支。
- **元层经验回写（dev-meta）**：二开或排障结束后，把通用经验写回 `skills/pdstz-dev/SKILL.md`、`docs/`（经验/方案文档）或 `db/team_bots_dev_seed.go`（3 个二开 Bot 的提示词模板）：
  `node scripts/dev-meta.mjs prepare --task "<经验回写说明>"` → 在 `meta<N>` worktree 内只改白名单文件 → `node scripts/dev-meta.mjs collect --gen N`（跑 `dev-guard --mode meta` 白名单守门 + `dev-lock verify` + `go test ./db/ -run TestTeamDevBotSeedsShape`，写入 `docs/dev-loop-patches/metaN.patch`，档案 `kind:"meta"`、`valid_parent=false`、`review_required=true`）→ 人工复核合并 → `cleanup --gen N`。
  白名单由 `dev-policy.json` 的 `meta.allow` / `meta.deny` 机器强制：其余路径（业务代码、评测器、运行态、凭据）以及任何新增/删除文件都会被 `meta-guard` 拒绝（`kind:"meta-scope"`）。
- **能力边界**：可自动化为「候选提案 + 锁定门禁 + 入档」，以及「经验资产的白名单回写（须人工合并）」；合并仍由人工复核（sensitive 路径必看）。渗透 Bot 预设、鉴权/RBAC、C2 配置、发布与运行态数据不在自改进范围内。

## 常见坑（踩过的，务必注意）

- **Kali 不依赖历史便携链**：不存在历史便携执行链（PE/批处理/Electron asar）；DSH 由 `node scripts/dsh-linux/dsh-host.mjs` 承载；后端 `pdstz` 默认 `:18810`，流量代理 `:18811`，代理池 `:18812`，DSH `:18813`，vshell 为 `c2-vshell/vshell`（`:8095`），免登录代理 `:8096`，PG `:5433`。
- **`sh` 是 dash**：脚本用 `set -eu`，不要用 `[[ ]]`、数组、花括号展开等 bash 扩展；改完必须 `sh -n`。
- **DSH 生命周期**：`data/dsh-linux.json` 是 Linux 状态权威文件，缺失会被判定未运行；`dsh-host.mjs` 原子写 0600、退出/信号同步清理、保留退出码、防重入 shutdown；用户 Stop 后 `dsh_guard` 不自动重拉；不要用 `node -e "import('./scripts/dsh-linux/dsh-host.mjs')"` 试跑（会缺环境变量并留脏状态）；停 DSH 用后端 `/api/dsh/stop` 或按进程组清理，别只杀父进程。
- **C2 vshell**：`server/c2.go` 已修复 Start 自死锁与 Stop 锁内阻塞；`c2-vshell/conf/setting.conf` 含账号/口令/license，权限必须 600 且不能外发；Linux 口令读取顺序为 env > config > `setting.conf`。
- **pip / PEP668**：Kali 系统 Python 受 PEP668 管理，需 venv 或 `--break-system-packages`/`--user`；依赖见 `scripts/requirements-linux.txt`；不要在 Python 模块 import 期执行 pip 安装。
- **PostgreSQL 测试**：多包共用库/并行跑会互相污染，用 `sh scripts/test-linux.sh`（每包独立临时库）；连接串 `postgres://pdstz:pdstz@127.0.0.1:5433/pdstz?sslmode=disable`，需要时用 `PG_ADMIN_DSN` / `PdsTz_PG_DSN` 覆盖。
- **Node / 前端**：用 `node`/`npx`，不要假设 Electron；`fix-pnpm-link.mjs` 修复 pnpm 的 `require.resolve`；前端静态导出用 `NEXT_EXPORT=1 npx next build`，复制 `web/out` 到 `server/webui/dist` 后必须重编 Go 二进制。
- **鉴权 / 凭据**：0.3.0 DSH 用 `dsh-desktop-session` cookie；JWT 校验 `pwd_ver`；`data/dsh-port.json` 与 `.drt_config.json` 为 0600；不要在日志/提交中打印 token、口令或 `setting.conf` 内容。
- **egress-jail**：`scripts/egress-jail.sh` 会改 iptables 规则，非必要不要执行 apply/verify，避免断开现有网络；改动先做 `sh -n` 与规则审查。
- **运行中服务**：端口可能已被 `18810/18811/18812/18813/8095/8096/5433` 占用；不要直接覆盖运行中的 `pdstz`（先构建到临时路径，备份后替换并重启）；测试用临时 prefix/端口，`precheck-linux.sh` 会对占用端口给 WARN。
- **跨平台 Go 代码**：平台差异放构建标签/条件文件（如 `server/deshell_other.go` / `server/deshell_windows.go`），避免在公共文件写平台专属 syscall。
- **交付包剥离**：打包剔除 `.drt_config.json`、`.credentials.yaml`、`__pycache__`、`*.pyc`、日志、`mcp-servers` 下旧平台可执行文件、DSH 历史运行时缓存；不要绕过打包脚本手工塞回。

## 回滚

- 若目录是 git 仓库：`git diff` / `git log` 查看，`git checkout -- <file>` 回退；当前 Kali 工作区若非 git 仓库，改前用 `cp -a <file> <file>.bak-$(date +%m%d%H%M)` 备份，保留 `.bak-*`。
- 危险操作前先备份 `dsh-home/**`、`c2-vshell/conf/`、`config.json`、`data/` 状态文件；`patch-profile-linux.py` 会保留 `cordis.patch.yml.bak-linux`。
- 运行态数据（`dsh-home/**`、`data/**`）改动前先 `cp -a` 到临时目录；停止 DSH 后再清理 `data/dsh-linux.json` / `data/dsh-port.json`，避免状态不一致。

## 输出要求

改完给结论时说明：改了哪些文件、跑了哪些校验及结果、有没有踩到坑/需要人工确认的点。
