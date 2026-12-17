# Hermes × DesRedTeam 配合环境 — 部署与排障速查

Deployed 2026-08-13 on a fresh Windows box (no Git Bash); **migrated 2026-08-15
to the portable package (便携迁移包) — user's rule: "便携包为准" / "现在能跑的就不要动".
Use with the `mcp-server-deployment` skill; this file holds environment-specific facts.

## Topology(2026-08-15 便携包;2026-09-14 路径复核更新)

- 平台根目录 = **`C:\app\drt\platform\`**(重组后布局;旧的 `01-平台`~`08-文档` 编号目录已不存在)
- 平台可执行文件 = **`C:\app\drt\platform\desredteam-enc-v3.exe --http`**(旧称 `desredteam.exe`,已改名),
  监听 `0.0.0.0:8080`;SQLite DB = **`C:\app\drt\platform\data\conversations.db`**。
  更早的 `C:\app\desredteam\`、`C:\app\encode\DRT便携迁移包\` 均已不存在。
- 现布局: `agents` / `data` / `desshell` / `gsl5` / `mcp` / `web` / `config.yaml` /
  `start_pkg.py` / `启动.bat` / `一键关闭.bat`。
  MCP 脚本在 `mcp\` 下:`pentrack\mcp_server.py`、`platform-vuln-mcp.py`、
  `gsl5-mcp-bridge.py`、`vshell-mcp-server.py`。
- **历史布局(2026-08-15 便携包,仅供对照)**: `01-平台`(8080) / `02-dsh`(3080) /
  `03-dsh配置`(.dsh+.dsh-flash) / `04-DesShell`(8095/8084) /
  `05-GSL5`(9123, gsl5.jar+jre8+license.lic+profile\mcp.token) /
  `06-MCP`(pentrack\mcp_server.py + desworkflow\mcp_server.py + 平台漏洞MCP\platform_vuln_mcp.py) /
  `07-脚本` / `08-文档` + 一键启动.bat / 一键关闭.bat。
- 一键启动.bat 顺序历史修正(2026-08-15): **GSL5 第 1 位 → DesShell → dsh → dsh-flash →
  平台启动前 :wait9123 循环等 9123 LISTENING** — 根治 MCP 启动竞态(见 SKILL.md 35.x 同源)。
- Hermes API server: `127.0.0.1:8642` (loopback only), Bearer key in
  `.env` `API_SERVER_KEY` MUST equal platform `config.yaml` →
  `ai.channels.hermes-engine.api_key` (currently `desredteam-d6457...2a94f`).
  Platform channel: `base_url: http://localhost:8642/v1`, `model: hermes-agent`.
- 部署包 (PKG, 发布模板, 不再被运行进程引用): `C:\app\hermes-agent-2026.8.3\Hermes-DRT配合包_20260813_025150`
  with `skills/`, `mcp/{pentrack,desworkflow,platform-vuln}/` — **Hermes config.yaml 的
  mcp_servers 已全部改指便携包 06-MCP**(用户拍板), 部署包 mcp/ 与 06-MCP 内容逐字节一致
  (2026-08-15 对比: pentrack 35316B/mtime 08-13 00:28 双写钩子有; workflow 88692B; platform-vuln 9308B)。
- 4 MCP servers (all via hermes venv python `C:\app\hermes-venv\Scripts\python.exe`
  except chrome = npx): pentrack (25 tools), workflow-pipeline (25, FastMCP),
  platform-vuln (3, raw sqlite writer), chrome (29, npx chrome-devtools-mcp).

## 落库架构

- pentrack 落库(项目/事实/资产)→ 内建双写钩子 `_drt_sync_*` → 平台 HTTP API
  (login → POST /api/projects 自动建项目 / POST /api/projects/:id/facts /
  POST /api/assets/import)。双写失败静默(try/except pass) — 必须用平台 API/DB 回查,别信工具输出。
- 漏洞:platform-vuln 直写平台 SQLite `vulnerabilities` 表 (env `PLATFORM_DB`,
  必须同机; **便携包版 06-MCP\平台漏洞MCP\platform_vuln_mcp.py 默认值已改为
  `C:\app\drt\platform\data\conversations.db`** — 改前默认是源机
  `D:\app\Des\...`, 注意 r-string 里是**单反斜杠**, str.replace 匹配串写 `\\` 会静默失败,
  用按行号重建或正则替换)。
- **pentrack 侧 MCP 参数 schema (2026-08-15 便携包实测, 与平台 API 不同!)**:
  - `fact_add` confidence 只认 **high/medium/low**(传 confirmed 报错);
  - `fact_edge` 参数是 **source_key/target_key**(不是平台 API 的 source_fact_key/target_fact_key,
    传错报 "source_key / target_key 不能为空");
  - `asset_batch_add` → {total, added, duplicated}; `project_delete` 级联清理。
- 双写凭据: `06-MCP\pentrack\.drt_config.json`
  `{"url":"http://127.0.0.1:8080","username":"admin","password":"<平台密码>"}`;
  可被 env `PENTRACK_DRT_URL/TOKEN/USER/PASSWORD` 覆盖。
- pentrack 自身 DB: `~/pentrack/pentrack.db` (env `PENTRACK_DB` 可覆盖);
  新机器自动建空库,包内的 pentrack.db 是源机遗留,不复制。

## 部署前预检 (4 项,缺一失败率高)

1. `.env`: `API_SERVER_ENABLED=true` + `API_SERVER_KEY` == 平台 hermes-engine 频道 key
   + `API_SERVER_PORT=8642`; 验证 `GET /v1/models` 带 Bearer → 200。
2. platform-vuln: `mcp_servers.platform-vuln.env.PLATFORM_DB` = 本机
   `C:\app\drt\platform\data\conversations.db` (不同机则弃用此 MCP,漏洞走 pentrack vuln_add)。
3. `.drt_config.json` url/密码与平台一致; 验证 `POST /api/auth/login` → 200。
4. `.drt_project_map.json` 置空 `{}` (备份旧映射): 旧 UUID 是源机平台的项目 ID,
   异地全新库不存在 → 双写打到空。置空后双写按项目名自动匹配/创建。

## 平台侧注意

- 平台自己的 `external_mcp.servers` 会带源机路径(如 `C:/app/drt/platform/mcp/pentrack/...`
  / `Desktop/最新版本部署教程/...`),异地部署必须改成 PKG 内实际路径,command 用
  hermes venv python / npx 全路径。
- 平台对话验证走真实链路: `POST /api/auth/login` 拿 token →
  `POST /api/eino-agent {"message":"..."}` → `response` 字段应为 Hermes 回复
  (平台默认频道 hermes-engine)。
- 平台 UI 页面数据即平台 API 路由(GET /api/projects、/api/projects/:id/facts、
  /api/assets?project_id=、/api/vulnerabilities),API 可见即可视同页面可见。

## 验证 + 清理

- 每类落库后必须平台侧回查;清理顺序:删漏洞(DELETE /api/vulnerabilities/:id)→
  删平台项目(DELETE /api/projects/:uuid)→ pentrack project_delete(级联)→ 映射文件重置。
- 验证用平台 API 返回结构坑:部分 GET 直接返回数组(非 {"items":...}),解析要兼容两者。

## 已知遗留

- desworkflow `mcp_server.py` 内 `DESJS_DIR` 硬编码源机 `D:\Backup\Downloads\desjs_auto`,
  workflow_desjs 类工具需用户提供本机实际目录后修正。
- 包内 `.drt_config.json` 曾随包携带源机明文密码 — 部署后提示用户轮换源机侧密码。
- 平台自带旧数据(HH 项目 + facts/assets/vulns 数百条),部署不动它。

## 安全收尾

- `.drt_config.json` 含明文: `icacls <file> /inheritance:r /grant:r Administrators:F SYSTEM:F`
  (zh-CN 输出 GBK,bytes+decode("gbk"))。
- API_SERVER_HOST 平台同机时绑 127.0.0.1,勿 0.0.0.0 暴露无沙箱终端。
- 用户密码/API key 一律打码,不回传明文。
