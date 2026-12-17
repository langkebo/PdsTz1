---
name: work-memory
description: "会话开局、落库前、或对环境有疑问时加载:铁律速查 + 落库速查 + 平台端口 + MCP 工具总索引,防跨会话遗忘。"
---

# 工作记忆库 (Work Memory)

> 跨会话防遗忘总速查。本 skill 是「索引 + 铁律」层, 细节一律指向关联 skill。
> 2026-08-16 建立(应"更新 skills 和落库 skills、铁律、记忆等"要求)。


## 何时使用

- **会话开局**:先加载本技能,对齐环境现状与铁律
- **落库前**:核对落库速查与平台 API 字段坑
- **任何"这台机器上 X 在哪 / 端口是多少 / MCP 工具叫什么"的疑问**

**不适用**: 具体打法与流程看对应专项技能;本技能只做「索引 + 铁律」层。

## 0. 环境速查 (本机, 2026-08-16 复测确认)

| 项 | 事实 |
|---|---|
| Git Bash | **未安装**: terminal/search_files/read_file 报 "Git Bash not found"; 一切文件/CLI 走 execute_code 纯 Python(subprocess 直调 exe, GBK 输出 bytes 解码) |
| 可用通道 | execute_code / skill_view / skill_manage / memory / MCP 工具 / delegate_task / cronjob |
| 浏览器 | 无 Chrome; 唯一 Edge: `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`; Chrome MCP 须先起调试实例 `--remote-debugging-port=9222 --user-data-dir=C:\Users\Administrator\.hermes-edge-debug`(起停见 edge-debug-browser; 勿碰 .claude\edge-profile, 杀进程只杀该 profile 树) |
| FOFA key | `~/AppData/Local/hermes/.env` 的 `FOFA_API_KEY` |
| 平台密码 | DRT admin 密码统一 `admin123`(新部署/新环境同), 旧 Admin@123 废弃 |

### 0.1 关键路径现状(2026-09-14 实测核验)

> 本节路径均经 `Test-Path` 复核。旧的 `C:\app\encode\DRT便携迁移包\`(含 `01-平台`~`08-文档`
> 编号子目录)与 `C:\app\desredteam\` **已全部不存在**,文档中若再出现属历史记录。

| 项 | 实测路径 |
|---|---|
| DRT 平台根 | `C:\app\drt\platform\`(重组后布局: `agents` / `data` / `desshell` / `gsl5` / `mcp` / `web` / `config.yaml`) |
| 平台可执行文件 | `C:\app\drt\platform\desredteam-enc-v3.exe`(**已改名**,旧称 `desredteam.exe`) |
| 平台 DB | `C:\app\drt\platform\data\conversations.db` |
| pentrack 数据 | `C:\Users\Administrator\pentrack\pentrack.db` + `.current`(当前项目指针) |
| Hermes 技能库 | `C:\Users\Administrator\AppData\Local\hermes\skills\`(77 个技能;入口索引 `INDEX.md`) |
| Hermes MCP 配置 | `C:\Users\Administrator\AppData\Local\hermes\config.yaml` → `mcp_servers` 段 |
| Hermes 解释器 | `C:\app\hermes-venv\Scripts\python.exe`(3.11;已含 mcp / yaml / requests / openpyxl / websocket-client) |
| dsh 实例配置 | ⚠️ `03-dsh配置\.dsh*` 已不存在,启用 dsh 前需先确认落点 |

## 1. 铁律速查 (用户拍板, 违反即纠正)

| 铁律 | 内容 |
|---|---|
| 30 秒 | 单次 execute_code/命令 ≤30s; 长任务=后台进程+轮询或子 agent, 禁止阻塞 |
| 便携包为准 | `C:\app\drt\platform` 是唯一权威; "现在能跑的就不要动", 改前备份 .bak_\<ts\> |
| admin123 | 平台/新部署密码统一 admin123 |
| 会话=项目 | 一个会话=一个 pentrack 项目: 开头 project_create, 后续落库不传 project_id 自动归当前项目(services.resolve_project 兜底) |
| 异步纪律 | >30s 一律后台(background / delegate_task), 主线程不干等, 统一收口; 会话收尾转 cronjob 续跑 |
| 爆破止损 | 验证码/口令爆破 ≤5 分钟; 网络探测超时 ≤10s, 目标不可达快失败不挂起 |
| 子 agent 任务书 | 必含: 假设清单(验证方法+失败处置) / 硬超时止损 / 绝对路径交付物 / 禁 self-report; **并行落库必须显式传 project_id**(当前项目指针全局共享, 省略=写进别人项目) |
| 浏览器纪律 | B线/浏览器目标 3 个一组, 打完查增量再开; 活跃 tab ≤8, 用完即关(close_page) |
| 证据驱动 | 先找证据(JS/抓包/响应), 不凭经验猜; 无证据不算完成 |

## 2. 落库速查 (pentrack MCP → 自动双写 DRT 平台)

- 通道: `mcp__pentrack__*`(project_create/current/select、fact_add/fact_edge/fact_search、asset_add/asset_batch_add、vuln_add、chain_node/chain_edge、report_generate、export/import)
- 双写自动: mcp_server.py 底部 `_drt_sync_*` 钩子(env DESREDTEAM_SYNC=1, 凭据 .drt_config.json, token 401 自动重登 admin123, 失败静默不阻断本地)
- 平台 API 字段坑(必看):
  - 资产 `POST /api/assets/import` body=`{"assets":[...]}`(**不能裸数组**), **port 必须 int**(空=0), host 不能带 scheme
  - 事实 `POST /api/projects/:id/facts`: confidence 必须 string("high"/"medium"/"tentative"), fact_key 字母数字开头仅 `. _ / -`
  - 边 `POST /api/projects/:id/fact-edges`: 字段=source_fact_key/target_fact_key/edge_type, **禁自指边**
  - pentrack edge_type 白名单: related/parent/child/uses/contains; 平台侧才是 leads_to/exploits/enables(chain_edge 有 _DRT_EDGE_TYPE_MAP 自动映射)
- 信息收集落库四件套: `company/<cid>` 节点(工商JSON+website/domains/emails 必写 body!) + `contains` 持股边 + `target/<资产>` 攻击路径元素 + `asset_add` 资产
- 验证: sqlite 查平台 DB(`data\conversations.db`) project_facts/project_fact_edges/assets, 或 GET /api/projects/:id/facts + /api/assets?project_id=

## 3. 平台端口 / 关键路径 (2026-09-14 实测核验)

| 服务 | 位置 |
|---|---|
| 平台 `desredteam-enc-v3.exe --http` | `C:\app\drt\platform\`, 0.0.0.0:8080, DB=`data\conversations.db` |
| dsh-flash(deepseek 直连) | 3081; 3080 dsh(hermes 转发)已废弃 2026-08-16——对话由 Hermes UI 9119 承担 |
| DesShell / GSL5 | 8095 / 9123 |
| pentrack MCP | `C:\app\drt\platform\mcp\pentrack\`(mcp_server.py + core/ + scripts/) |
| desworkflow MCP | `C:\Users\Administrator\Desktop\Des_workflow\mcp_server.py`(不在平台目录内) |
| platform-vuln MCP | `C:\app\drt\platform\mcp\platform-vuln-mcp.py`(env `PLATFORM_DB`=平台 DB) |
| gsl5 MCP 桥 | `C:\app\drt\platform\mcp\gsl5-mcp-bridge.py`(上游 127.0.0.1:9123,**当前未监听**) |
| vshell MCP | `C:\app\drt\platform\mcp\vshell-mcp-server.py`(默认 URL 8080 与平台冲突,用前改 `VSHELL_URL`) |
| 工具清单 / 侦察脚本 | ⚠️ 旧 `01-平台\tools\*.yaml`、`01-平台\recon\` 已不存在;侦察脚本现随各 skill 的 `scripts/` 分发 |
| Hermes API | 8642 只绑 127.0.0.1, key 与平台 config.yaml hermes-engine 频道一致 |
| AI key 拓扑(2026-08-16 实测) | Hermes .env API_SERVER_KEY=desredteam-d645...(43) == 平台config hermes-engine api_key == dsh .credentials.yaml HERMES_API_KEY, 三者一致才 200; 平台 deepseek-v4-flash 频道曾用失效旧 key(sk-78f1449...)致"连接不上模型", 已换 .dsh-flash 有效 DEEPSEEK_API_KEY(sk-a488d...); 改 config 需重启平台生效 |
| Hermes dashboard Web UI | 9119(`hermes dashboard --skip-build --no-open`, 已并入 start_all.py 8 件套) |
| 平台侧完整规范 | ⚠️ `skills\xiaolanben-equity\SKILL.md` 当前不在本机(平台目录下无 `skills\`);以本库 `equity-supply-pentrack` 为准 |

## 4. MCP 工具速查

- pentrack(25): project_create/current/select/list/export/import/delete; asset_add/batch_add/list/delete; fact_add/list/search/edge/graph; vuln_add/list/delete; chain_node/edge/list; artifact_link/list; report_generate
- workflow-pipeline(29): workflow_scan_a / launch_b / check / harvest_bline / poll / status / plan / candidates / summary / browse_init / browse_next / browse_status / mark_browsed / brute / fuzz / extract / engage / desjs / log ...
- chrome(29): navigate_page / list_pages / select_page / take_snapshot / evaluate_script / list_network_requests / fill / click / close_page / wait_for ...
- platform-vuln(3): list_vulnerabilities / get_vulnerability / record_vulnerability
- 用前先 `tool_describe` 看 schema(参数名/必填/枚举), 报 missing required argument 就读 schema 不要猜

## 5. 关联技能索引

- **落库**: equity-supply-pentrack(股权/供应链→pentrack) / pentrack-drt-dualwrite(双写机制/API 字段坑/补同步) / xiaolanben(小蓝本采集+err002 铁律)
- **纪律**: blackboard-discipline(边做边记/证据自检/防中断) / pentest-discipline(流程/子 agent 任务书/异步规范) / deshack(A线/B线作战手册)
- **浏览器**: chrome-hack(方法论) / edge-debug-browser(调试实例起停) / spa-admin-verification
- **平台**: desredteam-dev / desredteam-platform-tasks / desredteam-frontend-ui / desredteam-external-mcp-troubleshoot / platform-backup-export
- **测绘/收集**: fofa-api / quake / hunter-qianxin / infogather
- **环境**: windows-no-bash(execute_code 替代方案) / desforhermes(pentrack 开发/测试 SOP)
- **漏洞侧**: api-attack-playbooks / pentest-batch-techniques / privilege-escalation / gsl5-mcp-webshell / docker-escape-jar-secrets

## 6. 更新纪律

- 本 skill 与 memory 双轨: 铁律/环境事实写 memory(每轮注入), 速查/流程写本 skill(按需加载)
- 发现过时条目(路径/端口/密码/工具名) → 立即 patch 本 skill + memory 同步, 不留旧值
