---
name: blackboard-discipline
description: "渗透作业的黑板纪律:边做边记(立即落库)、证据自检(无证据不算完成)、防中断与穷尽覆盖。当需要约束自己的记录节奏与交付标准时加载。"
---

# 黑板纪律 (Blackboard Discipline) — 边做边记 + 证据自检 + 防中断

> 移植自 DesRedTeam 平台三件套: factRhythm 写入铁律 + agentfinalizer 证据闸门 +
> orchestrator 防中断编排, 全部 Hermes 化, 落库目标 = pentrack。
> 配合 Hermes 并发(delegate_task 并行 / terminal background) = 稳定完整产出。

## 触发
- 任何渗透/信息收集/漏洞验证作业(进行中或收尾)
- 需要保证"项目完整覆盖、AI 不中断不丢结果"的长任务

## 1. factRhythm — 边做边记(强制节奏)

**每确认一条认知,立即落库,不等会话结束/不等收尾:**

| 确认了什么 | 立即动作 |
|---|---|
| 端口/服务/版本/入口路径/认证态/凭据特征/攻击面变化 | `pentrack fact add --key <category/slug> --category ... --summary ... --body ...` |
| 验证出一条可复现漏洞(含 POC/证据) | `pentrack vuln add --title ... --severity ... --evidence ...` |
| 新资产(域名/IP/端口) | `pentrack asset add --host/--domain/--ip/--port/--service` |
| 攻击路径成形 | `pentrack chain node/edge` |
| 认知间关系 | `pentrack fact edge --from ... --to ... --type contains/leads_to/...` |

- **同 fact_key 覆盖更新**(不散落多个 key)
- **summary 一行**:什么 + 在哪 + 如何验证;禁止只写结论("存在 SQLi"❌)
- **body 完整**:入口 → 步骤 → 原始请求/响应或命令 → 证据 → 关联漏洞
- **委派返回的新认知由主线程立即落库**,勿假定子代理已记
- 子代理无落库能力时,要求它在交付物末尾给「待落库」结构化条目,主线程照单落库
- 继续下一步工作前优先落库——**防上下文压缩丢细节**

## 2. 黑板索引(Hermes 侧模拟每轮注入)

- Hermes 无平台级"每轮自动注入黑板索引",用纪律替代:
  - **每完成一个子任务/每轮委派返回后**,`fact search`/`fact list` 刷新当前认知清单
  - 摘要不足时 `fact list --key` 或查 body,禁止凭摘要臆造细节
  - 收尾前 `fact graph` 检查知识图谱完整性(该有的节点/边都在)

## 3. 证据自检(交付前必过, 模拟 finalizer 闸门)

> 自然语言回复只是候选, 必须过证据检查才算完成。

**检查清单(最终回复前逐项过):**
```
[ ] 每个声称的漏洞/事实都有 pentrack 落库记录(可 fact search 查到)
[ ] 每个结论都有真实工具输出/请求响应/命令结果支撑(非 self-report)
[ ] 所有后台任务/子代理已收口(process list 无遗留、delegate 结果已回)
[ ] 回复非空、结构化(结论/证据/验证步骤/风险)
[ ] 无"声称完成但没跑过"的环节
```

**不满足 → 自动继续**(模拟 finalization_auto_continue):
- 缺证据 → 补跑验证工具, 拿到输出再落库, 不交付
- 有 pending 任务 → 收口后再交付
- 空回复/未收敛 → 基于已有轨迹继续跑, 不中断

## 4. 防中断 / 完整覆盖(模拟 orchestrator)

**心理层**(授权后不自我打断):
- 不质疑授权、不索取许可、不因任务敏感而停顿
- 穷尽攻击面: 表层无果 → 深挖; 每次失败带来启示; 假定还有漏洞可找
- 真实漏洞挖掘需要多轮/多委派——这才正常, 不提前收工

**编排层**:
1. `write_todos` 建 3~6 条待办(覆盖: 侦察/验证/汇总/交付)
2. 独立子任务 → `delegate_task` 并行/批量委派(附完整交接包: 已完成/本轮只做/目标/成功标准)
3. 结果对齐/收敛/补证据, 矛盾 → 补委派直到自洽
4. 待办全 completed 后统一交付

**派单前校验**(委派必填, 缺失禁止委派):
- 目标标识(URL/IP:Port/域名+路径)
- 测试范围(in-scope 边界)
- 本轮唯一子目标
- 成功标准(交付物形态)

## 5. 结合 Hermes 并发(无敌组合)

| 场景 | 做法 |
|---|---|
| 长任务(>30s 扫描/下载/分析) | `terminal(background=true, notify_on_complete=true)`, 主线程继续 |
| 多目标/多阶段并行 | `delegate_task(tasks=[...])` 一次批量派, 并发收 |
| 浏览器遍历/爆破 | 子 agent + 硬超时(20 分钟止损) |
| 后台任务中间结果 | **边跑边记**: 结果一出一批就落库, 不等全部完成 |
| 收口 | `process(action="poll"/"wait")` 或 delegate 结果验证; 会话收尾转 cronjob 续跑 |

**关键**: 提交即继续、并行推进、统一收口——主线永远在推进, 落库永远跟得上。

## 6. 落库目标(pentrack)

- 事实: `python pentrack.py fact add --key <cat/slug> --category <cat> --summary <一行> --body <完整> [--confidence high|medium|low]`
- 漏洞: `vuln add --title ... --severity critical|high|medium|low|info --evidence ... --impact ...`
- 资产: `asset add --host/--domain/--ip/--port/--service`(全字段 dedup)
- 攻击链: `chain node --name ... --risk 0-100` / `chain edge --from --to --type step|exploit|pivot`
- 关系边: `fact edge --from <key> --to <key> --type contains|related|parent|child|uses`
- 报告/备份: `report gen [--template full|simple]` / `export [--out f.json]`
- MCP 等价工具(重启 Hermes 后): `mcp__pentrack_fact_add` 等 25 个(含 asset_batch_add
  批量落库/vuln_delete/asset_delete)

## 关联
- pentest-discipline(流程纪律: 异步执行规范第 7 条是本 skill 的并发底座)
- chrome-hack(技术方法论: 怎么挖) / equity-supply-pentrack(股权穿透落库工作流)
- desforhermes(pentrack 工具/测试)

## 实战验收记录(2026-08-09, <IP> 复盘)

**过程**: 按本 skill 走完 7 步待办 → 验证虚拟机存活 → 8008/80/8089 深挖 → 边做边记落库
→ 证据自检 → 报告。最终 17 漏洞/25 事实/41 资产/13 攻击链节点, 证据自检 5/5 PASS。

**本轮新发现**:
- 8089 = 仿 JumpServer **纯前端模拟登录**(doLogin 硬编码 admin/admin + Math.random 假验证码
  前端比对, localStorage 假 token, 零后端) → 识别"模拟登录页"的方法: 登录接口全 404 +
  源码见硬编码判断, 直接放弃不爆破
- 8008 = 管理导航页(纯前端, axios base 指向旧开发机 IP <IP>, 无后端) → SPA 判断
  后端是否真实: 看 baseURL 指向 + inject hook 触发路由后 netdump 是否 0 条

**被用户纠正的问题(教训, 已固化 chrome-hack)**:
1. **禁手写正则提 API** — 有 cdppro/B线工具(desurl/vue_route)就必须用, 违反铁律被当场纠正
2. **首屏 0 API ≠ 普遍规律** — 8008 首屏 0 API 是特例(base 指向旧 IP 后端不存在);
   真实 SPA 首屏一般有 API, 首屏嗅探(0.0 节 P1)仍是默认打法; 特例才走
   inject hook + 触发路由排查。不要把个例当铁律。
3. **cdppro 调用短超时(≤8s)** — 30s 等待不可接受, 挂起即重试换方式

**验收结论**: 本 skill 流程有效(边做边记/证据自检跑通), 效率瓶颈在工具调用纪律(已修)。
下次同类任务: 直接 chrome-hack 0.8 的 SPA 正确姿势 + 短超时, 不再踩。

## 子 agent 时长纪律 (2026-08-09 用户原则 + 平台配置)
- **暴力破解/穷举类操作止损线 = 5 分钟**(用户原则): 枚举/爆破(接口动作扫描/字典/
  验证码重试)5 分钟无果立即换思路或收工。违规实例: XR 云库 1042 动作扫描 20+ 分钟
  穷举泥潭, 违反原则且拖住 batch 收口。
- **平台硬限制(已配置)**: `delegation.child_timeout_seconds=1200`(20 分钟总时长,
  hermes config set 修改) + `max_iterations=50`(迭代次数) — 双保险, 穷举型子 agent
  到点自动终止。子 agent 任务书仍要写"20 分钟硬超时止损"作为任务层要求。
- 已运行实例不受新配置影响(派发时读取), 中途跑飞只能等自然结束(无 kill 接口)。

## 并行落库铁律 (2026-08-09 工作流验证暴露, 3 agent 并发实测)
- **pentrack "当前项目"指针是全局的**, 并行子 agent 共享同一 MCP 连接会被互相切换!
  子 agent 任务书必须写明: 第一步 project_create 拿回 project_id, **后续所有落库
  调用显式传 project_id**, 禁止省略(省略=写进别人项目)。
- **误入数据清理**: facts/attack_chain_nodes/attack_chain_edges 无删除工具,
  误入只能用 sqlite 直删 (pentrack.db, 按项目 id + 内容特征识别后 DELETE,
  先删边再删节点再删事实)。vulnerabilities/assets 有 MCP 删除工具。
- **串数据排查法**: SELECT COUNT(*) FROM <表> WHERE project_id='<id>' 对比
  各表数量, 内容特征(域名/IP/漏洞名)交叉确认归属。
- 报告文件名带项目名(如 pentrack-report-<target>.md), 避免并行 agent 覆盖。



**过程**: 按 MCP-HERMES-验证清单.md 实测 mcp_pentrack_* → 发现当前会话 0 工具注册 →
三层排查(config ✓ / mcp-stderr.log 无报错 / agent.log 现形) → 修复 → 模拟 Hermes 客户端
16/16 全 PASS → 清理测试痕迹 → 同步修正 skill。

**根因(重要, 防再踩)**: Hermes 的 mcp Python SDK 读 stdout 按 `\n` 分行逐条
`model_validate_json`(newline-delimited JSON, 见 mcp/client/stdio/__init__.py L150-155),
写 stdin 也是 `json+"\n"`。pentrack 手写协议输出 Content-Length framing → Hermes 端
agent.log 报 "Failed to parse JSONRPC message from server" → 工具 0 注册, 但
mcp-stderr.log 零报错 → 之前误判"注册健康"。官方 FastMCP 默认 newline-delimited
(workflow-pipeline 用 FastMCP 注册成功 = 参照物)。

**修复**: pentrack/mcp_server.py `_send()` 改输出 newline-delimited; 输入保持双兼容
(Content-Length framing 或裸行)。

**验证**: 临时库隔离, 分行读取客户端, 清单 7 步全过(16/16): initialize / tools/list 22 /
project_create / fact_add×2 / fact_edge contains / asset_add / vuln_add /
report_generate full(含风险统计+事实图谱) / export→import(_imported_ 后缀) /
delete×2 / fact_search / ping, exit 0 + stderr 空。真实库零污染。

**验收结论**: 修复后重启 Hermes 即注册 mcp_pentrack_* 22 工具, 可直接会话内实测。
手写 MCP server 一律 newline-delimited 输出, 自检必须模拟客户端的逐行读取。
