---
name: pdstz-dev
description: "二开/维护 PdsTz 项目自身时用：改 Go 后端、Next 前端、DSH 插件/asar 补丁、便携运行时；含改动前必读清单、允许/禁止目录、必跑校验命令、常见坑与回滚方式。"
version: 1.0.0
author: pdstz
license: MIT
platforms: [windows]
prerequisites:
  commands: [go, node, npm]
metadata:
  pdstz:
    tags: [PdsTz, 二开, 维护, dev]
---

# pdstz-dev — PdsTz 项目二开/维护技能

> 本技能是**开发态专用**：只用于「改 PdsTz 项目本身」，**不面向渗透作业**。
> 目标：让任意 agent 在协助二开时知道**必须读什么、能改哪里、改完必须跑什么、踩过的坑**。

## When to Use

- 要修改 `D:/PdsTz` 下的 Go 后端（`server/`、`db/`、`config/`、`cmd/`、`agent/`、`guard/`）；
- 要修改 Next 前端（`web/`）；
- 要动 DSH 侧：`dsh-home/profiles/desktop`、`scripts/patch-*.mjs`、`resources/app.asar` 相关补丁；
- 要改便携启动链（`start-all.bat` / `start-dsh.bat` / `config.json`）或运行态数据（`dsh-home/**`）。

**不要用**：渗透作业（那是 7 Bot 团队 / `pentest` 预设的活）。

## 改动前必读（按顺序）

1. `docs/优化方案-2026-12-18.md` —— 问题清单 + 优化方案 + **「三·补、二开经验与教训」**（18 条踩坑 + 12 条好做法，必读）。
2. `docs/开发方案.md` §十「关键风险与注意事项」。
3. `docs/基线环境与测试结果-2026-12-17.md` —— 已知 Windows 测试失败包（6 个，平台差异，不是 bug）。
4. 本次要动的那块对应文档：DSH 相关看 `docs/DSH内核接入方案.md`，界面看 `docs/界面修复完善计划.md`。

## 允许 / 禁止目录（红线）

- **允许**：`server/`、`db/`、`config/`、`cmd/`、`agent/`、`guard/`、`web/`、`scripts/`、`docs/`、`skills/`、`tools/`、`reference/`。
- **谨慎**（改了必须说明原因并跑校验）：`start-all.bat`、`start.bat`、`config.json`、`dsh-home/profiles/desktop/cordis.patch.yml`、`resources/app.asar`（须用 `scripts/patch-app-asar.mjs`，勿手改）。
- **禁止**：改 `dsh-home-seed/`（出厂 7 Bot 渗透预设，交付给客户要保持不变）；改渗透 Bot 的 instructions / 红线；把 `dsh-home/**`、`pgdata/**`、`data/**`、`dsh-home/userData/**` 等运行态数据提交进 git 或外发。
- **禁止**：全局放宽鉴权（`PDSTZ_NOAUTH_*` 只能放行 loopback，且保留标记可审计）。

## 改动后必跑校验（缺一不可）

```bash
go vet ./config/ ./server/ ./cmd/pdstz
go build -tags embedui -o pdstz.exe ./cmd/pdstz        # 注意：内嵌前端需先构建 web
go test ./server/ -run "TestEnsureDSHSeed|TestStaticCheck|TestEnvWithoutElectronRunAsNode" -count=1

node scripts/patch-app-asar.mjs --check
node scripts/patch-dsbot-dsh030.mjs --check
node scripts/patch-dsh-pentest-dsh030.mjs --check
node scripts/sanitize-seed.mjs --check
```

> 前端改动还要：`cd web && NEXT_EXPORT=1 npx next build` → 把 `web/out` 复制到 `server/webui/dist` → 再 `go build -tags embedui`（否则页面 404）。
> 启动后自检要 `overall=ok`：`GET /api/dsh/selfcheck`（7 项 checks 全 OK）。

## 常见坑（踩过的，务必注意）

- **`ELECTRON_RUN_AS_NODE`**：启动 `PdsTzTeam.exe` / `server_winsvc.exe` 前必须清空，否则 Electron 当普通 Node 跑或秒退。
- **改 asar 前先杀进程**：`PdsTzTeam.exe` 占用 `app.asar` 时写不进去，要先停进程；改完重算 integrity（用 `patch-app-asar.mjs`，别手改）。
- **0.3.0 用 cookie 鉴权**（`dsh-desktop-session`），不再 `?token=`；后端自检靠 `dsh-auth.json` 里的 cookie。
- **`patch-app-asar.mjs` 的锚点是 CRLF**（文件里用 `\r\n`，匹配时注意）。
- **`vendor/` 别和 Go vendor 冲突**：大资产目录已改名 `assets-vendor/`，不要再建 `vendor/`。
- **Windows 6 个测试包失败是平台差异**（`syscall.Kill`、`/tmp`、权限位、缺 PG），不要硬修。

## 回滚

- 改动走 git：`git log` / `git diff` 可回退；`git checkout -- <file>`。
- 危险操作前先备份：`app.asar.bak-*`、`package.json.bak-030`、`pnpm-lock.yaml.bak-030` 已有。
- 运行态数据（`dsh-home/**`）改动前最好先 `cp -r` 备份到临时目录。

## 输出要求

改完给结论时说明：改了哪些文件、跑了哪些校验及结果、有没有踩到坑/需要人工确认的点。
