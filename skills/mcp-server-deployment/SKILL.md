---
name: mcp-server-deployment
description: "部署与验证 Hermes MCP server 时用:注册方式、stdio 独立验证、网关重启与会话工具列表不同步的坑。"
version: 1.0.0
author: Hermes Agent (curator)
license: MIT
platforms: [windows, linux, macos]
metadata:
  hermes:
    tags: [hermes, mcp, gateway, deployment, windows, api-server, verification]
---

# MCP Server Deployment (Hermes native client + gateway)


## When to Use

- Registering a new MCP server with Hermes
- Verifying a stdio MCP server without spinning up an agent session
- A server is registered but its tools never show up

**Not for**: a server that connects but misbehaves at call time — see `devops/hermes-mcp-diagnostics`.

Class-level guide for registering MCP servers into Hermes (`hermes mcp add` /
`config.yaml mcp_servers`), verifying they actually work, and standing up the
Hermes API server (port 8642) that external platforms forward chat to.
Born from deploying the Hermes × DesRedTeam 配合环境 on a fresh Windows box.

## Trigger

- Registering or re-registering MCP servers (chrome / pentrack / workflow / any stdio or npx server)
- Verifying MCP tools are discoverable and callable (not just configured)
- Setting up platform→Hermes forwarding (API server on 8642, Bearer key)
- Any Hermes deployment on Windows, especially without Git Bash

## 执行纪律 (user 铁律 — non-negotiable in this environment)

- **Every tool call / script ≤ 30 seconds** (user tightened from 60s on
  2026-08-15; a single call that runs 90s+ will be interrupted mid-run).
  Longer work: spawn a background process and poll every 30s, or delegate to
  a subagent. Do NOT run a single long blocking script.
- **Verify each step before advancing.** On failure, read logs first
  (gateway log: `~/AppData/Local/hermes/logs/gateway.log`; MCP stderr:
  `~/AppData/Local/hermes/logs/mcp-stderr.log` — it has
  `===== starting MCP server '<name>' =====` blocks per server; a
  SyntaxError/traceback inside a block means the server process dies on
  spawn → fix the file then `hermes gateway restart`), then fix — never guess.
- Secrets from the user are never echoed back in plaintext (mask in outputs),
  and files containing plaintext passwords get ACL-tightened (icacls) at the end.

## Registering MCP servers

1. Use `hermes mcp add <name> --command <exe> --args ... --connect-timeout N`
   — the sanctioned path; never hand-edit Hermes `config.yaml` (stray indent
   breaks the live gateway).
2. **PITFALL (non-interactive):** `hermes mcp add` ends with an interactive
   `Enable all N tools? [Y/n/select]:` prompt. With non-TTY stdin (EOF) it
   prints `Cancelled.` and **saves nothing** — `hermes mcp list` stays empty
   and you think registration failed. Fix: feed `"Y\n"` into the subprocess
   stdin (`subprocess.run(..., input="Y\n")`). The tool list you see in the
   output is NOT the save confirmation; the `✓ Saved 'name' ... (N/N tools
   enabled)` line is.
3. Use absolute command paths (`C:\...\python.exe`, `C:\Program Files\nodejs\npx.CMD`)
   — MCP subprocesses get a FILTERED env (PATH/HOME/USER/LANG/TERM/TMPDIR +
   XDG only). Pass secrets via `--env K=V` or `hermes config set mcp_servers.<name>.env.K V`.
4. Verify: `hermes mcp list` (Status column = ✓ enabled) and `hermes mcp test <name>`.
5. **MCP tools appear only in NEW agent sessions/processes** — the session that
   ran before registration won't have them. Prove injection with a fresh
   one-shot: `hermes chat -q "call your mcp__<server>__<tool> and output the raw result"`.
   Tool naming: `mcp__<server>__<tool>` (hyphens/dots → underscores).
6. Servers that read same-dir config (e.g. `.drt_config.json`) resolve via
   `__file__` — safe. Servers with hardcoded source-machine paths (e.g.
   `DESJS_DIR = r"D:\Backup\..."` in desworkflow) must be patched per machine;
   flag them as open items instead of guessing.

## Verifying stdio MCP servers without an agent session

Raw JSON-RPC over stdin/stdout — deterministic, no model cost:

- Spawn the server, write ONE newline-delimited JSON line:
  `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"<tool>","arguments":{...}}}`
  then read one line back. NOT Content-Length framed (server may reject framing).
- **Windows PITFALL:** `select.select` on pipes raises `WinError 10038`
  (operation on a non-socket). Use a reader `threading.Thread` + `queue.Queue`
  with timeout instead.
- A stdio server that exits rc=0 instantly when stdin is at EOF is NORMAL
  (clean EOF exit), not a crash. To test liveness, hold stdin open
  (`stdin=PIPE`, don't close it) and check it stays running.
- Reusable helper: `scripts/spawn_mcp_call.py` (spawn + one tools/call + print result).
- **Batch calls (proven 2026-08-15):** for a full tool-chain test, feed a
  sequence of newline-delimited JSON lines — `initialize` →
  `notifications/initialized` → N× `tools/call` — then read stdout lines,
  `json.loads` each, collect by `id`. Timeout ~25s then `p.kill()`. This
  verified project_create/asset_batch_add/fact_add/fact_edge/record_vuln
  end-to-end when the session's tool list was stale (see pitfall below).

## Gateway restart vs session tool list (2026-08-15 pitfall)

- **After `hermes gateway restart` / MCP reload, the CURRENT session keeps its
  OLD tool snapshot.** Calling `mcp__<server>__<tool>` fails with
  `'...' is not a deferrable tool ... call it directly`, and `tool_search`
  doesn't list it either — even though the server is healthy and registered.
  This is a session-snapshot staleness, NOT a server failure. Options:
  1. Start a new session (clean snapshot) — or
  2. Verify the server directly via stdio JSON-RPC (above) — or
  3. Check `mcp-stderr.log` for `starting MCP server '<name>'` blocks:
     a SyntaxError/traceback block = server process dies on spawn (fix file +
     restart gateway); `failed initial connection after 3 attempts, parking`
     = tools permanently missing until the config/file is fixed.
- **Hermes config vs actual MCP process paths can diverge after edits:**
  check the RUNNING process command line (`wmic process where
  "commandline like '%mcp_server%'" get processid,commandline /value`) — it
  may be using a different (e.g. portable-package) path than `config.yaml`
  still shows. The config edit only takes effect on the next restart.

## Hermes API server (platform → Hermes forwarding)

- `.env` vars: `API_SERVER_ENABLED=true`, `API_SERVER_KEY=<key>`,
  `API_SERVER_PORT` (default 8642), `API_SERVER_HOST` (default 127.0.0.1).
- **Startup guard:** the API server only activates with a *usable* key
  (≥16 chars, `has_usable_secret`). `API_SERVER_ENABLED=true` alone is NOT
  enough — no key = port never opens.
- Auth: `Authorization: Bearer <API_SERVER_KEY>` on every route
  (`GET /v1/models`, `POST /v1/chat/completions`, `POST /v1/responses`).
  No key → 401. Advertised model is a virtual `hermes-agent`.
- **Security:** if the consumer (platform) is on the same host, bind
  `API_SERVER_HOST=127.0.0.1`. Binding 0.0.0.0 with the terminal backend
  unsandboxed (`local`) makes the gateway warn that agent work is
  network-triggerable — tighten unless remote consumers require it.
- Apply changes: `hermes gateway restart`. On Windows, when no gateway is
  running, restart creates a Scheduled Task `Hermes_Gateway`
  (auto-start on login) and daemonizes. Verify with `hermes gateway status`
  + `netstat -ano | findstr :8642` (expect 127.0.0.1:8642 LISTENING).
- End-to-end check: `POST /v1/chat/completions` with `{"model":"hermes-agent",
  "messages":[{"role":"user","content":"..."}]}` + Bearer → 200 with
  `choices[0].message.content`. Then exercise the real consumer path
  (platform's chat API) once — e.g. `POST /api/eino-agent {"message":"..."}`
  with the platform token — and confirm the reply is the Hermes-sourced one.

## Windows operation without Git Bash

When Hermes tools (`terminal`, `search_files`, `read_file`, `write_file`,
`patch`) fail with "Git Bash not found" and Git is not installed (user may
decline to install it):

- Do EVERYTHING via `execute_code` pure Python: `subprocess` for CLIs,
  `os`/`shutil` for file ops, `urllib` for HTTP, `json` for state.
- **zh-CN locale PITFALL:** system tools (`netstat`, `icacls`, `wmic`, `curl`)
  emit GBK, not UTF-8. Use `subprocess.run(cmd, capture_output=True)` (bytes)
  and decode `stdout.decode("gbk", errors="replace")`. A plain
  `text=True, encoding="utf-8"` run crashes with UnicodeDecodeError and
  returns `None` stdout.
- `.cmd`/`.bat` launchers: subprocess list-form may fail; fallback
  `["cmd", "/c", " ".join(cmd)]`. Real `.exe` (hermes.EXE, python.exe) run
  fine in list form.
- Long file listings from `os.walk` can flood stdout (e.g. `.gocache/`,
  `node_modules/`): prune dirs early and cap output.

## DesRedTeam environment specifics

The Hermes × DesRedTeam 配合环境 (portable package layout, 4 MCP servers,
dual-write mechanism, platform-side config, deployment preflight checklist)
is captured in `references/drt-hermes-environment.md`; load it before
re-deploying or troubleshooting that environment. **Current home (2026-08-15):
`C:\app\drt\platform`** — 平台 01-平台、MCP 06-MCP、GSL5 05-GSL5;
config.yaml mcp_servers 全部指向 06-MCP 路径。

## "一个会话=一个项目" 落库机制 (2026-08-15, 用户拍板)

pentrack 原生支持"当前项目"机制，正式落库按此工作流：

- 会话开头/首次落库前: `project_create(name="<会话主题>")` → 自动设为当前项目
  (写 `~/pentrack/.current` 持久化, PENTRACK_CURRENT 可覆盖)
- 会话中所有落库(资产/事实/漏洞/攻击链): **不传 project_id** →
  services.resolve_project(None) 自动回退当前项目 (services.py L70)
- 平台双写: `_drt_project_id(None)` 兜底当前项目 → 平台同名项目复用/自动创建
- 多目标同一会话 = 同一项目（不按目标拆，符合"一个会话关联一个项目"）

**mcp_server.py 补丁点**（让双写兜底生效，2026-08-15 实测）:
1. `_drt_project_id(pentrack_project)` 空值分支加:
   `from core import services as _svc; cur = _svc.project_current()` 取 id
2. **4 处 sync 钩子** (`_drt_sync_fact`/`_drt_sync_assets`/`_drt_sync_fact_edge`/
   `_drt_sync_chain_node`): `pid = _drt_project_id(project_id) if project_id else ""`
   → `pid = _drt_project_id(project_id)`（去掉短路——这是双写不落平台的真正断点）

⚠️ **patch 锚点坑 (血泪)**: `pid = _drt_project_id(project_id) if project_id else ""`
在 mcp_server.py 出现 **4 次**，裸串 replace 会匹配到错误位置且报"成功"但没改对
（排查 3 轮才发现磁盘代码没变）。**必须带上下文唯一锚点**（如 `try:\n  pid = ...\n
if not pid:\n    return\n  fk = ...`）+ 替换后 grep 逐处验证（search 'if project_id
else' 应为 0）。

**验证**: 完整 stdio 批量流程落库（不传 project_id）→ 本地 facts 归当前项目 +
平台 project_facts 归对应平台项目（等 3s 再查，双写有延迟）。

**数据分裂提醒**: MCP 进程默认用 `~/pentrack/pentrack.db`（PENTRACK_DB 可覆盖）；
便携包 `06-MCP/pentrack/pentrack.db` 是历史数据（60+ 项目）— 两库并存，改库路径前先确认权威源。

## Pitfalls quick list

- `hermes mcp add` silent cancel without TTY → feed `Y\n` (step 2 above).
- MCP tools missing in the current session → they're only in NEW sessions.
- API server won't start → key missing/short, not config typo.
- `select.select` on Windows pipes → WinError 10038 → thread+queue.
- GBK output from netstat/icacls on zh-CN Windows → bytes + decode("gbk").
- Fresh hermes process tool names: `mcp__<server>__<tool>`, load with
  `tool_describe` before calling.
