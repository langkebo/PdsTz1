---
name: desforhermes
description: "开发 pentrack(渗透作业知识库 MCP+CLI)时用:项目定位、数据模型、设计实现测试与反思记录。任何 pentrack 落库任务先读 references/pentrack-luoku-sop.md 按 5 步执行。"
---

# desforhermes — 渗透作业知识库工具


## 何时使用

- 开发或调试 pentrack 本体(MCP server、core/services、CLI)
- 需要 pentrack 的落库 SOP、数据模型或历史 bug 记录

**不适用**: 只是要往 pentrack 写数据(渗透作业落库)时,读 `references/pentrack-luoku-sop.md` 即可,
不必通读本技能;本机环境事实看 `pentest-discipline/work-memory`。

## ⚠️ 落库规范 SOP (2026-08-12 用户定, 最高优先级)

> **任何 pentrack 落库任务(渗透子 agent/协作者/Hermes 代理)先读
> `references/pentrack-luoku-sop.md`, 按 5 步执行。** 核心铁律:
> ① 第一步必建项目拿 project_id; ② **当前项目指针是全局的, 并行子 agent
> 会互切——每个调用显式传 project_id, 绝不依赖缺省**; ③ vuln evidence 必须
> 真实响应(状态码+响应体片段), 无证据不算完成; ④ 先落库再深挖(工具上限
> 50 次会先耗在探测上); ⑤ 落库后主线程按 project_id 抽查核对(子 agent
> 自报 ≠ 事实)。
> MCP 工具 project_id 参数已实测全部支持(asset_batch_add 的 assets 数组、
> fact_edge 的 source_key/target_key/edge_type 齐全, 2026-08-12 确认)。

### 纯转发模式下项目管理数据全通道 (2026-08-12 用户要求"项目管理数据都要实现")

平台默认角色纯转发(mainDefs=nil)后, AI 无平台工具(upsert_project_fact/
create_asset/record_vulnerability), 落平台全走 Hermes 侧 MCP 双写。全景:

| 数据 | 写入通道 | 状态 |
|---|---|---|
| 资产 | pentrack asset_batch_add → `_drt_sync_assets` → POST /api/assets/import | ✅ 2026-08-12 修 |
| 漏洞 | platform-vuln MCP record_vulnerability → 直写平台 conversations.db | ✅ 坑1j |
| 事实 | pentrack fact_add → `_drt_sync_fact` → POST /api/projects/:id/facts | ✅ 2026-08-12 加 |
| 事实边 | pentrack fact_edge → `_drt_sync_fact_edge` → POST /api/projects/:id/fact-edges | ✅ 2026-08-12 加 |
| 攻击链 | 平台 promote-attack-chain(对话内提升, 无直接写 API) | 平台自带 |
| 产物 | chat_upload_artifacts(对话上传) | 平台自带 |

**平台 API 字段坑 (2026-08-12 实测)**:
- POST /api/projects/:id/facts: `confidence` 必须 string(传 number 400
  "cannot unmarshal number into Go struct field upsertFactRequest.confidence of type string")
- POST /api/projects/:id/fact-edges: 字段名 **source_fact_key/target_fact_key/**
  edge_type(不是 source_key/target_key!); **禁止自指边**(400 "边不能指向自身")
- fact_key 平台约束: 字母数字开头, 仅 . _ / - (冒号 400)

**历史补同步脚本**:
- `pentrack/scripts/sync_facts_to_desredteam.py` [--dry-run] [--project 名]:
  pentrack 全部事实+边 → 平台(幂等, 平台 UNIQUE(project_id,fact_key) 去重)
- ⚠️ **dry-run 防创建坑 (2026-08-12 血泪)**: `_drt_project_id` 无 dry 判断,
  dry-run 也会自动创建平台项目——首次 dry-run 误建 43 个空项目("pentrack 双写
  自动创建" description), 已批量 DELETE /api/projects/:id 清理。修复后 dry-run
  走只读 GET /api/projects 匹配, 严禁触发创建。**新写 sync 脚本必须先确认 dry-run
  零副作用**。删除误建项目识别: description 含 "pentrack 双写自动创建" 且
  created_at 集中在同一秒。
- 定向同步示例: `python scripts/sync_facts_to_desredteam.py --project "KFC<客户集团>-信息收集"`
  (实测 KFC 128事实+60边 / 麦当劳 47事实+35边 全通)

### finding→vuln 自动转换钩子 (2026-08-12, 平台渗透落库闭环)

平台 AI 渗透时**只落 finding/ 前缀 fact 不调 vuln_add**(实测: 验证码绕过/
未授权接口都落成 finding fact)→ 治本: `core/services.py` 的 fact_add 加钩子,
**fact_key 以 finding/ 开头或 category=finding → 自动 vuln_add**(幂等: 同项目
同 title 跳过)。推断: `_infer_vuln_type_sev` 关键词映射(SQL注入/RCE/弱口令/
未授权访问/认证缺陷/SSRF/XXE/文件上传/信息泄露 × critical/high/medium)。
evidence 自动标注 "[来源: finding 自动转换, 待人工确认]"。
- 实测: finding/test-sqli → V[critical/SQL注入]; captcha-bypass → high;
  public_stats_api → medium/未授权访问; 非 finding 不转; 重复不重复建
- 平台 AI 落库链路(2026-08-12 验证): 平台发任务(eino-agent/stream, 任务书
  带 A线B线方法论 + 落库 SOP) → 平台 AI 执行(chrome/terminal/pentrack MCP) →
  自动落库 pentrack(项目/资产/事实/漏洞) → 双写回平台。任务书模板:
  `C:\Users\test\AppData\Local\Temp\platform_pentest.py`(build_pentest_prompt)
- ⚠️ A线条件规则(2026-08-12 用户定): 任务书按目标类型分流——**URL 资产
  (带端口/路径, 如 IP:port、domain:port、http://)跳过 A线**, 直接 B线 chrome
  验证; **只有裸 IP/多目标 IP/子域名才做 A线** 资产发现(fscan/端口/指纹)。
  脚本内 is_url_asset() 判断, 发起前先验证 build_pentest_prompt 不报错
  (踩坑: % 格式化优先级, 返回语句混用 % target 与 + 拼接会 TypeError,
  已改为 "目标: " + target + 拼接)
- ⚠️ 平台引擎并发上限 10: 批量发任务会 429 "Too many concurrent runs",
  且 SSE 断开后任务状态不回收(僵尸占并发槽)→ 发任务前先
  GET /api/agent-loop/tasks 查占用, 批量 cancel 释放
  (cancel: POST /api/agent-loop/cancel {"conversationId":"..."},
  报"未找到正在执行的任务"= 任务实际已结束, 只是 tasks 列表残留)
- ⚠️ 实验性批量验证时并发收敛: 用户要求 2-3 个站即可, 不要一次开满 10
  并发(2026-08-12 纠正)。

## 项目定位
轻量渗透作业知识库:AI 通过 MCP 自动落库(事实/资产/漏洞/攻击链/产物),人通过 CLI 查询/导出/报告。无 Web。纯 Python 标准库零依赖。

## 架构
- 项目根: `C:\app\drt\platform\mcp\pentrack\`
- `pentrack.py` — CLI 入口(argparse,业务全调 core.services)
- `mcp_server.py` — MCP stdio 入口(25 个工具,业务全调 core.services)
- `core/db.py` — SQLite 单文件(pentrack.db),schema + PRAGMA user_version 迁移
- `core/services.py` — **统一数据服务层**(CLI/MCP 唯一业务逻辑来源, 2026-08-09 重构)
- `core/report.py` — markdown 报告生成(full/simple 双模板 + 风险统计)
- 实际文件清单: core/ 下 = db.py + services.py + report.py(其余 CRUD 全部在 services)

## 数据模型(SQLite)
projects / facts(+fact_edges 图谱) / assets(dedup_key) / vulnerabilities(evidence 结构) / attack_chain(node+edge) / artifacts(manifest)

## 实战案例索引
- **<IP> 容器靶场完整渗透(3 轮迭代, 16 漏洞)**: `references/target-<IP>-case.md`
  (漏洞全景/流程要点/遗留项; 坑与修复见下方「2026-08-09 实战暴露的 bug」节)
- **股权穿透/供应链落库工作流**: skill `equity-supply-pentrack` +
  脚本 `pentrack/scripts/equity_import.py`(小蓝本/FOFA 采集 JSON → 公司 fact + contains 边 +
  域名资产, 幂等可增量)。FACT_EDGE_TYPES 已含 contains(2026-08-09 补, 对齐平台规范)。

## 2026-08-09 新增功能(CLI + MCP 同步)
- **vuln_delete / asset_delete (2026-08-09 补)**: 按 id 删漏洞/资产(项目内, 不存在抛
  ValueError)。实战动因: ECMall 两条漏洞(早期不完整版+完整版)重复无法清理。
- **asset_batch_add (2026-08-09 补, 批量落库 API)**: assets=[{host,domain,ip,port,
  service,source},...] 一次 N 条, 复用 asset_add 去重逻辑, 返回 {total,added,
  duplicated,items}; 单条异常不中断。实战动因: 25 个端口 25 次调用太费轮次。
  MCP 参数 assets 是 JSON array(schema 手动写, _props 只产出 string)。
- **scripts/fastapi_six.py (2026-08-09 固化)**: FastAPI 六连批量探测脚本(纯标准库),
  替代每轮手写 urllib req()。用法 `python scripts/fastapi_six.py <host> 9201-9206
  [--save out.json]`。自动: openapi 解析(title/version/paths/schemas) + 高价值路径
  提取(user/admin/config/backup/download/export/nas/...) + 未授权 GET 直探 +
  role 提权字段识别(RegisterReq.role) + flag 高亮。实测 <IP> 9201-9206
  一轮跑完, 9202/9204/9205 未授权接口全命中。
- **fact search**: `fact search <关键词> [--limit N]` / MCP `fact_search`
  (keyword 必填,limit 默认50最大200)——fact_key/category/summary/body/source 五字段
  LIKE 模糊,倒序返回;无命中返回空列表;空 keyword 抛错。CLI 表格输出 + 命中计数。
- **export**: `export [--out 文件]` / MCP `project_export`——项目全量 JSON
  (project + facts + fact_edges + assets + vulnerabilities + attack_chain{nodes,edges}
  + artifacts),落盘 exports/<项目名>_<时间戳>.json,MCP 返回 {path, exported_at, counts}。
  备份/迁移/交接用;项目名过滤 Windows 非法字符。
- **report 双模板 + 风险统计**: `report gen [--template full|simple]` / MCP
  report_generate 的 template 参数——full(默认)含资产/漏洞/事实图谱/攻击链/产物;
  simple 省略事实图谱与攻击链(保留资产/漏洞/产物)。两种模板都含「风险统计」表:
  资产/漏洞/事实/边/产物计数 + 高危及以上合计 + 严重级别分布(critical→info)。
- **报告文件名防覆盖**: `<项目名>_<YYYYMMDD_HHMMSS>_<4位随机>.md`——纯秒级仍会
  同秒冲突(测试踩坑),必须加随机后缀。
- 测试: tests/test_all.py 现 16 项断言(原7 + 风险统计/双模板/文件名不冲突/事实图谱章节),
  ALL TESTS PASSED。

## 2026-08-09 实战暴露的 asset dedup bug(已修复,CLI/MCP 统一)
- **旧 bug**: CLI 的 dedup_key 取 host/domain/ip 首个非空字段 → 同一 IP 多端口/服务
  的资产互相覆盖(23 条落库只剩 12 条);且 CLI 查重 SQL 不带 project_id(全局查重,
  跨项目同名资产误跳)。
- **修复(两边统一)**: dedup_key = host|domain|ip|port|service 全字段小写 `f=v` 拼接
  (MCP 原格式),查重 `WHERE project_id=? AND dedup_key=?`。同 IP 不同端口 = 不同资产;
  完全相同条目才跳过。
- **MCP 跨项目兜底**: assets.dedup_key 是全局 UNIQUE,其他项目已有同 key 时 INSERT 抛
  IntegrityError → try/except rollback 后按 duplicated=true 处理(不报错)。
- **回归测试**: test_all.py 加 CLI 层断言(直接用 subprocess 调 pentrack.py,env 带
  PENTRACK_DB): 同 IP 两端口 = 2 条(旧 bug 会合并为 1)+ 完全重复跳过,共 18 项断言。
- 实战验证: <IP> 容器靶场项目 23 资产/7 事实/2 漏洞(2375 未授权+redis 未授权)
  /5 攻击链节点,report full+simple + export JSON 全链路通。

## 2026-08-09 实战暴露的 bug(已修复)
1. **asset dedup 不一致**: CLI 首个非空字段 vs MCP 全字段 → 同 IP 多端口覆盖;
   已统一到 services._asset_dedup_key(全字段 f=v + 项目内查重)。
2. **.current 测试污染**: test_all.py CLI 段写真实 .current → 改用 PENTRACK_CURRENT 隔离
   (测试完全不碰真实 .current)。
3. **assets.dedup_key 全局 UNIQUE**: import 重建项目时撞原项目 dedup_key →
   schema v2: 复合唯一 (project_id, dedup_key) + PRAGMA user_version 迁移(重建 assets 表)。
4. **import 输出两行**: "已导入项目...\n导入内容:..." 用 split("id=") 解析会带出第二行 → 正则提取。
5. **测试脚本 id 解析**: 同上, test_all.py 用 `re.search(r"id=([0-9a-f]{12})")`。

## 2026-08-09 架构重构(P0: services 统一数据层)
- 新增 `core/services.py`(24KB): 全部 CRUD + 导出导入 + 报告, CLI/MCP 唯一业务来源。
- `mcp_server.py` 重写: 22 工具(原 17 + chain_node/chain_edge/chain_list + project_delete
  + project_import), 工具实现全部薄封装调 services, 删掉 _report_inline(services 有兜底)。
- `pentrack.py` 重写: cmd_* 全部调 services, 新增 proj delete / import 命令。
- `core/db.py`: SCHEMA_VERSION=2 + migrate()(PRAGMA user_version 渐进迁移)。
- 测试隔离: PENTRACK_DB + PENTRACK_CURRENT 双环境变量指向临时文件, test_all.py 21 断言
  (原18 + export/import 闭环 + proj delete 级联) ALL TESTS PASSED。
- 真实库迁移验证: user_version 0→2, 41 资产/22 事实/16 漏洞全保留。

## 开发记录
- 2026-08-08: pentrack.py CLI 全命令实现(argparse 子命令,约810行)。proj add/list/select/current、fact add/list/graph/edge、asset add(host|domain|ip 首个非空做 dedup_key 去重)/list、vuln add/list、chain node/edge/list、artifact link(自动 sha256+size)/list、report gen(优先 from core import report → report.generate(proj_id) 返回 (md,path);ImportError 时内联生成)、help。当前项目记忆 ~/pentrack/.current,显式 --proj 优先;无项目时非 proj 命令报"请先 proj add 创建项目或 proj select 选择项目"。表格用 east_asian_width 按中文2字符宽对齐。

## 测试记录
- 2026-08-08: PENTRACK_DB=test.db + 临时 USERPROFILE 隔离 .current,34/34 全命令实测通过(含 asset 去重跳过、--proj 项目隔离、无当前项目报错、risk clamp 100、非法 confidence 拒绝、文件不存在报错)。report gen 走通了真实 core/report.py 分支与内联 fallback 分支。坑: argparse 的 --from/--to 需 dest 改名避免 `args.from` 语法错误;表格分隔线最初比数据行宽1字符导致错位,改为统一 "| " + join(" | ") 结构修复。

### 2026-08-08 mcp_server.py v0.1
- 实现 `mcp_server.py`:MCP stdio server(JSON-RPC 2.0,每行一消息,无 Content-Length),
  纯标准库(json/sqlite3/os/hashlib),15 个工具全实现,`from core import db` 做数据层。
- 当前项目机制:project_select 写 `~/pentrack/.current`(纯 id),各 *_add/list 缺省 project_id 时读取。
- 协议子集:initialize(protocolVersion 2024-11-05)/notifications/initialized 忽略/tools/list/
  tools/call/ping/未知方法 -32601/坏 JSON -32700/EOF 退出;单条消息出错不退出(-32603 兜底)。
- 工具返回 content[0].text 为 JSON 字符串;出错 isError=true + {"error": msg}。
- asset_add dedup:host|domain|ip|port|service 小写拼 dedup_key,重复返回 duplicated=true + 原 id。
- artifact_link:分块算 sha256 + size,文件不存在报 isError。
- report_generate:优先 core.report.generate(存在则用之),否则内联简单生成。
- 测试:PENTRACK_DB 指向临时测试库,subprocess 管道(stdin 传 JSON 行)实测通过。

### 2026-08-08 报告生成 + 端到端测试
- 新增 `core/report.py`: `generate(proj_id) -> (md, save_path)`,从库读项目/facts/assets/vulnerabilities/attack_chain/artifacts 生成中文 markdown(五大章节),保存到 `reports/<项目名>_<YYYYMMDD_HHMM>.md`,纯标准库。
- 新增 `tests/test_all.py`: 设 `PENTRACK_DB=~/pentrack/test_all.db` 先删旧库,走完整流程(proj->facts+edge->assets含重复->vuln->chain node+edge->artifact->report),断言 facts=2/assets=2(重复跳过)/vulns=1/报告含"渗透测试报告",全过打印 ALL TESTS PASSED。
- 坑: 环境变量 PENTRACK_DB 必须在 `import core.db` **之前**设置(core.db.DB_PATH 导入时读取)。
- 坑: 资产 dedup 靠 assets.dedup_key UNIQUE,插入重复需捕获 sqlite3.IntegrityError 并 rollback,测试里"2个不同+1个重复"才是正确验证姿势。
- 坑: 报告文件名用项目名需过滤 Windows 非法字符 `\/:*?"<>|`。
- 测试结果: ALL TESTS PASSED(9 项断言全 PASS),报告 5 章节齐全。

## 测试记录
### 2026-08-08 tests/test_all.py 端到端(直接操作 core.db,不依赖 CLI/MCP)
[1/8] 项目已创建 id=71dc20760ed8 name=测试项目
[2/8] 事实已添加 login_page + default_creds
[3/8] 事实边 login_page -[implies]-> default_creds
[4/8] 资产 A inserted=True, B inserted=True, 重复A inserted=False skipped=True (保留2条)
[5/8] 漏洞已添加 默认口令登录后台(critical)
[6/8] 攻击链 节点x2 + 边x1
[7/8] 产物已关联 sha256=c18c3570bd1f size=480B
[8/8] 报告已生成 reports/测试项目_20260808_0151.md
[assert] 事实数=2 PASS / 资产数=2(重复被跳过) PASS / 漏洞数=1 PASS /
        事实边数=1 PASS / 攻击链节点数=2 PASS / 产物数=1 PASS /
        报告文件存在 PASS / 报告含'渗透测试报告' PASS / 报告含'五、产物索引' PASS
ALL TESTS PASSED

### 2026-08-08 MCP stdio 管道实测(临时库 test_pentrack*.db,已清理)
```
# initialize 握手(等价 echo ... | python mcp_server.py)
{"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": "2024-11-05",
 "capabilities": {"tools": {}}, "serverInfo": {"name": "pentrack", "version": "0.1.0"}}}

# tools/call project_create -> content[0].text = {"id": "5f60b83d6393", "name": "测试项目"}, isError=false
# tools/list -> 15 个工具全返回(project_*/fact_*/asset_*/vuln_*/artifact_*/report_generate)
```
- 15 工具全链路单会话实测通过:select 后缺省 project_id 落库、fact_edge 建边、
  asset_add 重复(大小写不同 WEB01/Tomcat)dedup 返回 duplicated=true、
  vuln_list severity 过滤、artifact_link sha256=8cde5eb0...(50B)、report_generate 落盘。
- 错误路径:未知方法 -32601、未知工具 -32602、坏 JSON -32700、
  项目不存在/无当前项目/文件不存在 -> isError=true + {"error": 中文提示}。
- stderr 全程无输出,EOF 正常退出(exit 0)。

### 2026-08-08 独立验收 + 体验修复(父会话)
- 独立验收(不信子任务自报):test_all.py 全绿 9 断言;CLI proj add/list 实测;MCP initialize 握手实测——全过。
- 发现体验问题:project_create 后不自动设当前项目,AI 后续 fact_add/report 都要显式 project_id。
- 修复:project_create(CLI 的 proj add 同步)创建后自动 write_current_project_id(写 ~/pentrack/.current)。
- 复测:create → fact_add(免 select) → report_generate 全链路直接可用。CLI proj add 提示"已设为当前项目"。

### 2026-08-08 接入 Hermes + 协议 framing 改造
- Hermes 配置:config.yaml `mcp_servers.pentrack` = {command: python, args: [C:/app/drt/platform/mcp/pentrack/mcp_server.py], timeout: 120, connect_timeout: 60}。
- 坑1:hermes config set 无法表达 YAML 列表(args 存成字符串),需备份后脚本精确修正(仅改 pentrack 段,备份 .bak_pentrack)。
- 坑2(关键,2026-08-09 修正): **Hermes 的 mcp Python SDK 用 newline-delimited JSON**!
  读: `mcp/client/stdio/__init__.py` stdout_reader 按 `split("\n")` 逐行
  `model_validate_json(line)`;写: `(json+"\n").encode()`。**不能发 Content-Length
  framing**(发 CL framing → Hermes 端 agent.log 报 'Failed to parse JSONRPC message
  from server' input_value='Content-Length: 159\r' → 工具 0 注册, 看似无 stderr 实际
  全挂)。mcp_server.py 输出改 newline-delimited(每行一条 JSON + \n), 输入保持双兼容。
  官方 FastMCP 默认即 newline-delimited(参照物: workflow-pipeline 用 FastMCP 注册成功)。
- 实测(2026-08-09 修复后): 模拟 Hermes SDK 分行读取, 22 工具管道全通(initialize/
  tools-list/project_create/fact_add/edge/asset/vuln/report/export/import/delete/
  fact_search/ping), exit 0 + stderr 空。
- 生效条件:重启 Hermes 后工具注册为 mcp_pentrack_*(不能热加载)。
- **enabled 缺省即启用**(2026-08-09 验证):chrome 段也没写 enabled 却正常加载,
  缺字段不阻塞注册。MCP 子进程启动记录看 `~/AppData/Local/hermes/logs/mcp-stderr.log`
  (每次 "starting MCP server 'pentrack'" 后无 stderr = 健康);会话内工具目录是
  启动时快照,会话开始后才拉起的 MCP 不会出现在当前会话,需重启/新会话。
- **手动握手自检**(不依赖 Hermes,须模拟 Hermes 的分行读取):subprocess 起
  mcp_server.py,往 stdin 写 `(json+"\n")`(newline-delimited),stdout **逐行**
  readline 后 json.loads 解析(不要用 Content-Length 读),跑 initialize→
  tools/list→tools/call project_create→ping,exit 0 + stderr 空即健康。注意
  自检建的项目要删(projects 主键列是 `id` 不是 project_id,其余表才用
  project_id 级联删),且 project_create 会写 .current,自检后清空。

## 反思
(架构取舍、踩坑教训、下一步优化)

### 2026-08-08 MCP 踩坑
- **core.report.generate 返回 (md_str, save_path) 元组**,第一版只取一个值导致
  report 字段变 list;须解包 `text, path = generate(pid)`(兼容只返回 str 的情况)。
- **测试脚本陷阱**:`json.dumps("this is not json")` 会产出带引号的合法 JSON 字符串,
  测 parse error 必须传原文行,否则服务器按合法 JSON 字符串走 -32603。
- 本机 Git Bash 缺失,terminal/read_file/write_file/patch 全挂,用 windows-no-bash
  skill 的 win_fallback.py + execute_code 读写/测试(管道实测用 subprocess 模拟)。
- stdout 必须 reconfigure(encoding="utf-8"),Windows 管道下避免中文乱码。
- 测试污染防护:project_select 会写真实 ~/pentrack/.current,测试前后要备份/恢复;
  PENTRACK_DB 指向临时库隔离数据。
  ⚠️ **2026-08-09 实测坑**: test_all.py 的 CLI 层测试(proj add)会污染真实 .current,
  导致实战会话"项目不存在"——CLI 段已内置备份/恢复(测试后还原), 改 test_all.py 时勿删。
  (2026-08-09 重构后已改为 PENTRACK_CURRENT 隔离, 见「架构重构」节)
