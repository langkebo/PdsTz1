---
name: drt-portable-ops
description: "DRT 便携包日常运维时用:pentrack MCP 重启与补同步、dsh 转发 Hermes 网关(8642)、凭据与 key 管理。"
---

# DRT 便携包运维 (MCP 重启 / 补同步 / 组件转发)

## 触发条件
- pentrack MCP 双写不生效 / 改过 mcp_server.py / 需要重启 pentrack MCP 服务
- 需要把 pentrack 本地项目历史数据全量补同步到平台(如 HH 项目 260 facts/257 edges)
- 涉及 dsh-flash(02-dsh, 3081)转发 Hermes gateway(8642)的行为分析/排障(3080 已废弃)
- 一键启动/端口排障 → **冷启动直接用便携包根目录 start_all.py v3**(7 件套含 Hermes
  gateway 8642 + dashboard 9119); 后台跑姿势 + 正确 HTTP 探针(/api/auth/login 404 是噪音,
  以 / 200 + /api/projects 401 为准)见 windows-service-launcher skill; 深度平台开发细节才看
  desredteam-dev 第 36 节(用户自有 skill)

> 注: 本 skill 与用户自有 skill desredteam-dev(启动/编译/平台开发)、pentrack-drt-dualwrite(双写钩子) 有交集; 本 skill 侧重 2026-08-16 起的运维实操: MCP 重启流程、补同步脚本行为、dsh 转发实测。

## pentrack MCP 重启(多实例清理)流程
1. 查实例: PowerShell `Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match 'pentrack' -and $_.Name -match 'python' }`
   - 实测曾累积 **7 个**实例(解释器各异: hermes-venv / uv python / PATH python), 不杀光可能命中旧代码 → 双写钩子不生效
2. 杀: taskkill /F /T /PID 逐个(按 CommandLine 匹配的 PID)
3. 等 ~8s, gateway 自动重拉新实例(实测 7 个被杀 → 拉起 2 个); 用 CreationDate 确认是新进程
4. 新实例自动加载: 最新 mcp_server.py + .drt_config.json 凭据 + .drt_project_map.json, **无需重启 gateway**
5. 验证双写: 调一次 pentrack 落库工具, 平台 DB 里能看到即新代码生效

## 补同步脚本行为(实测差异, 易误判)
- `scripts/sync_facts_to_desredteam.py --project X`: **有过滤** — 只处理指定项目, facts+edges 全量; 输出 `pentrack 项目数: 1` + `[ok] X: facts=N edges=M -> 平台项目 <UUID>`; 跳过/失败 0 即完美
- `scripts/sync_to_desredteam.py --project X`: **无过滤** — 遍历全库所有项目, 无关项目刷 `HTTP Error 500: Internal Server Error` 属正常噪音, 目标项目照常 `[ok]` — 别被 500 刷屏吓到
- 落库验证(最稳): 平台 DB 直查
  `SELECT COUNT(*) FROM project_facts / project_fact_edges / assets WHERE project_id='<平台UUID>'`
  与预期比对(实测 HH: facts=260 edges=257 assets=13 全中)
- 性能: 260 facts+257 edges ~5s; 用后台包装脚本串行跑 + 轮询日志, 勿前台阻塞(30s 铁律)

## dsh → Hermes gateway(8642) 转发要点
> 2026-08-16 变更: **3080 dsh 已废弃**(对话由 Hermes UI 9119 承担, start_all.py 已移除该步骤);
> 保留 3081 dsh-flash(默认模型 deepseek-official/deepseek-v4-flash 直连, 但 settings.yaml 仍含 hermes provider 定义)。
- dsh 配置: `03-dsh配置\.dsh-flash\settings.yaml` → llm-pi-ai.providers.hermes:
  baseURL=http://127.0.0.1:8642/v1, api=openai-completions, model=hermes-agent, compat.thinkingFormat=deepseek
  (旧 3080: `03-dsh配置\.dsh\settings.yaml`, 已废弃)
- 凭据 `.credentials.yaml` 的 HERMES_API_KEY 必须与平台 hermes-engine key 一致(实测一致才 200)
- 行为: 每请求=全新无状态 Hermes agent; 推理区直播 🔧 工具动作; 问话背后真执行工具;
  历史全量回传 → token 线性膨胀; 首 token 慢(整轮 ~6.5s)
- 详参 references/dsh-hermes-gateway.md

## dsh 凭据/key 管理 (2026-08-16 实测)
- 凭据文件: `03-dsh配置\.dsh-flash\.credentials.yaml`, 仅两键:
  `DEEPSEEK_API_KEY`(35位 sk- 开头, deepseek 官方直连) + `HERMES_API_KEY`(43位
  desredteam- 开头, 8642 gateway 转发)。
- 凭据解析层级(源码 packages/credentials/credentials-local 确认): **进程环境变量 >
  $DSH_HOME/.credentials.yaml > cwd/.env > $DSH_HOME/.env**。文件有 chokidar watch,
  **外部编辑热加载, 无需重启 dsh**; 但进程环境变量若已设同名 key 会压过文件(改文件
  不生效先查环境)。
- key 拓扑铁律: Hermes `~/AppData/Local/hermes/.env` 的 API_SERVER_KEY == 平台
  `01-平台\config.yaml` hermes-engine 频道 api_key == dsh HERMES_API_KEY。三者任一
  不一致 → 平台 AI 对话 401 `Invalid gateway API key (API_SERVER_KEY)`。
- 改 key 标准流程(用户直接给值时照做): ① 先 `GET https://api.deepseek.com/models`
  Bearer 新key 验证 200 才用; ② 备份 .credentials.yaml.bak_<ts>; ③ 正则替换
  `DEEPSEEK_API_KEY:\s*\S+` 保留格式与换行; ④ 回读校验前缀+长度与新key一致。
- ⚠️ 平台 config.yaml 的 deepseek-v4-flash 频道 api_key 与 dsh 的 DEEPSEEK_API_KEY
  **各自独立**; 平台侧改 key 需**重启平台(8080)** 才生效, dsh 侧热加载即生效。
  平台频道曾用失效旧 key(sk-78f1449...)致"连接不上模型", 换有效 key 后解决。

## 验证清单
- 平台→Hermes 链路: GET http://127.0.0.1:8642/v1/models Bearer desredteam-<key> → 200 models=[hermes-agent]
- 平台登录接口连续失败会 429 限流(几分钟自愈), 勿高频重试
- MCP 重启后: 新实例 CreationDate 确认 + 一次落库实测 + 平台 DB 计数

---

## 参考文档

本技能 `references/` 下的补充文档:

- [sync-cleanup.md](references/sync-cleanup.md) — 补同步误入数据的清理 (2026-08-16 实测)
