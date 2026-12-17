# 漏洞项目落库规范(pentrack)— 子 agent 任务书 / 协作者 SOP

> 来源: 用户 2026-08-12 定稿。触发条件: 任何 pentrack 落库任务(渗透子 agent、
> 协作者、Hermes 代理)必须按此执行。MCP 工具参数已实测确认(2026-08-12)。

## 1. 建项目(第一步必做)

```
mcp__pentrack__project_create {name: "batch1_8.156.75.191", target: "<IP>"}
→ 返回 project_id, 后续所有落库显式传 project_id=你的id
```

⚠️ **当前项目指针是全局的, 并行子 agent 会被互相切换——绝不依赖"当前项目"缺省,
每个调用都显式带 project_id。**(MCP 各工具 project_id 参数: "项目ID, 缺省用当前项目" —
缺省就是坑, 并行时落错项目。)

## 2. 资产落库(asset_batch_add)

```
mcp__pentrack__asset_batch_add {project_id, assets: [{host, ip, port, service, source}]}
```

- 一个目标的主服务 + 发现的后端/子域/NAS 等关联资产都落, source 标注来源
  (如 batch1 / kavip-20260812)
- 自动去重, 重复返回 duplicated=true 不用管
- 一次 N 条批量, 别逐条调(省轮次)

## 3. 漏洞落库(vuln_add, 核心)

```
mcp__pentrack__vuln_add {project_id, title, target, severity, vulnerability_type, evidence}
```

- **title**: 漏洞名 + 关键量(如 "GET /api/db 未授权全库读取(50账号明文密码)")
- **severity**: critical / high / medium / low / info — 有数据泄露/可接管=critical,
  信息泄露类按敏感度 medium/low
- **vulnerability_type**: 信息泄露 / 未授权访问 / 弱口令 / 认证缺陷 / SQL注入 / SSRF 等
- **evidence**: 必须写真实响应证据(状态码 + 响应体片段, 如
  `GET /api/db → 200, 8.08MB JSON {"database":{...}}`), **无证据不算完成**
- **对照组写明**(如"无 token 401 对照, 证明鉴权遗漏")
- **写接口注明"验证止于 400, 无副作用"**(不实际创建数据)

## 4. 事实落库(fact_add, 支撑性情报)

```
mcp__pentrack__fact_add {project_id, fact_key: "kavip-architecture", category: "recon", body: "..."}
```

- 存架构/API 面/凭据清单/排除项
- fact_key 用 `目标-内容` 命名, 便于检索(如 recon/3000-fastapi)
- 负面结论(防护正常)也要落 fact 支撑, 避免"抽查几个接口就写隔离良好"

## 5. 纪律

1. **先落库再深挖**: 发现关键漏洞第一动作是落库, 别等迭代耗尽
   (工具上限 50 次会先耗在探测上)
2. **边测边记**: 不攒到最后; 负面结论(防护正常)也要落 fact 支撑
3. **残留如实**: 测试账号/测试短信/探测痕迹在落库注明, 不假装无影响
4. **落库后核对**: 子 agent 自报 ≠ 事实, 主线程按 project_id 抽查验证
   (vuln_list / fact_list / asset_list 带 project_id 复核)

## 本机 MCP 工具参数实测确认 (2026-08-12)

| 工具 | project_id | 关键参数 |
|---|---|---|
| project_create | 返回 id | name(必填), target |
| asset_add | ✓ 缺省当前 | host/domain/ip/port/service/source |
| asset_batch_add | ✓ 缺省当前 | **assets**(数组, 必填): [{host,domain,ip,port,service,source}] |
| vuln_add | ✓ 缺省当前 | title(必填)/target/severity/vulnerability_type/preconditions/reproduction_steps/evidence/impact |
| fact_add | ✓ 缺省当前 | fact_key(必填)/category/summary/body/confidence/source |
| fact_edge | ✓ 缺省当前 | source_key(必填)/target_key(必填)/edge_type |
| vuln_list / fact_list / asset_list | ✓ 缺省当前 | 抽查核对用 |

⚠️ 所有工具 project_id 描述都是"缺省用当前项目"——**并行场景必须显式传**。
CLI 等价: `pentrack.py proj add <名> [--target]` 后每个 add 命令带 `--proj <id>`。
