---
name: pentrack-drt-dualwrite
description: "平台上看不到落库数据、或怀疑双写没生效时用:pentrack → DesRedTeam 双写钩子机制、平台 API 字段坑、历史补同步脚本。"
mcps: pentrack
---

# pentrack → DesRedTeam 平台双写落库 (纯转发模式核心参考)

> 触发: 平台对话(默认角色纯转发)后 AI 用 pentrack 落库, 但平台项目管理页
> (资产/漏洞/事实/事实边)看不到数据; 或需要补同步历史数据; 或要排查落库链路。
> 2026-08-12 用户定: **项目管理功能里的数据全部要走双写进平台**, 本 skill 是核心落库参考。


## 何时使用

- 平台上看不到刚写进去的资产/事实/漏洞(怀疑双写没生效)
- 需要补同步历史数据
- 要改双写钩子,或排查平台 API 的字段报错

**不适用**: 正常落库时直接用 `mcp__pentrack__*` 即可,钩子会自动双写,无需加载本技能。

## 0. 背景: 为什么需要双写

平台默认角色是**纯转发模式** (`eino_single_runner.go`: `if len(roleTools)==0 { mainDefs=nil }`)
——平台 Eino 不注入平台工具(upsert_project_fact/create_asset/record_vulnerability),
AI 只能调 Hermes 侧工具。pentrack MCP 落库只写 pentrack.db, **平台看不到**,
所以必须在 pentrack MCP 里挂双写钩子把数据同步到平台。信息收集/WebShell 等角色
roleTools 非空仍走平台工具, 不受影响。

## 1. 数据通道全景 (2026-08-12 全打通)

| 数据 | 平台侧表/API | pentrack 触发点 | 钩子 |
|---|---|---|---|
| 资产 | assets / POST /api/assets/import | asset_add / asset_batch_add | `_drt_sync_assets` |
| 漏洞 | vulnerabilities(直写 DB) | platform-vuln MCP record_vulnerability | 坑1j 独立 MCP |
| 事实 | project_facts / POST /api/projects/:id/facts | fact_add | `_drt_sync_fact` |
| 事实边 | project_fact_edges / POST /api/projects/:id/fact-edges | fact_edge | `_drt_sync_fact_edge` |
| 攻击链节点 | project_facts(category=chain) / facts API | chain_node | `_drt_sync_chain_node`(2026-08-13 新增) |
| 攻击链边 | project_fact_edges / fact-edges API | chain_edge | `_drt_sync_chain_edge`(2026-08-13 新增) |
| 产物 | chat_upload_artifacts(对话上传) | 无直接写 API | 平台自带 |

代码位置: `C:\app\drt\platform\mcp\pentrack\mcp_server.py` 底部 `_drt_*` 系列
(凭据读同目录 `.drt_config.json` {url, username, password}, token 缓存 6h)。

### 1b. 攻击链双写 (2026-08-13 新增, 0812夜班实测)

- `_drt_sync_chain_node(project_id, node, result)`: chain_node 落库后把节点同步为
  平台 chain 类 fact。fact_key = `_drt_slug_key(node_name)` → `chain/<slug>`(小写,
  非字母数字转 `-`, 字母数字开头, 超 100 截断)。
- `_drt_sync_chain_edge(project_id, edge, result)`: chain_edge 落库后同步为
  fact-edge。**边类型必须映射到平台白名单**(直接传 exploit/pivot/step 会 400):
  ```python
  _DRT_EDGE_TYPE_MAP = {
      "exploit": "exploits", "exploits": "exploits",
      "pivot": "enables",
      "step": "leads_to", "leads_to": "leads_to", "enables": "enables",
      # 其余原样: depends_on/contains/part_of/supports/related/uses/parent/child/discovered_on
  }
  ```
  未知类型兜底 `leads_to`; 自指边跳过。
- 接线: tool_chain_node/tool_chain_edge 的 result 捕获后、return 前调用
  (同一铁律, 勿放 finally 后)。
- 攻击链历史数据补同步: pentrack attack_chain_nodes/edges 直接遍历 → 逐个
  POST facts + fact-edges(节点名 slug 成 fact_key 的规则要与 `_drt_slug_key`
  完全一致, 否则边挂不上节点)。

## 2. 双写钩子挂载模式 (铁律)

```
def tool_fact_add(args):
    result = svc.fact_add(...)          # ① 先落 pentrack 拿 result
    try:
        _drt_sync_fact(args.get("project_id"), args, result)   # ② 再双写
    except Exception:
        pass                            # ③ 同步失败静默, 不阻断本地落库
    return result                       # ④ return 必须在钩子之后!
```

- **钩子必须 result 捕获后、return 前调用** — 放 finally 后/return 在 try 内部 = 死代码
  (asset_add 曾因此永不双写, 2026-08-11 教训)
- 同步失败静默 `except: pass`, 本地库不受影响
- `_drt_project_id(project_id)` 按名匹配平台项目, 匹配不到**自动创建**
  (description="pentrack 双写自动创建"), 映射缓存 `.drt_project_map.json` 防重复创建
- ⚠️ **ID 命名的垃圾项目 (2026-08-12 修复)**: 旧版 `_drt_project_id` 收到 pentrack
  12 位 ID 时直接拿 ID 当平台项目名去匹配/创建 → 生成 `2bf4c660a093` 这种不可读项目。
  已修: 传 12 位 ID 先查 pentrack.db projects 表解析成项目名, 再用名字匹配/创建
  (`re.match(r"^[0-9a-f]{12}$")` 判定)。清理套路: 迁移资产(DB UPDATE assets SET
  project_id) → DELETE /api/projects/:id → 清 .drt_project_map.json 里的 ID 型 key
  和指向已删项目的失效 key。

### 2b. 一个会话 = 一个项目 (2026-08-15 用户拍板, 正式落库规则)

**规则**: 会话开始/首次落库前 `project_create(name="<会话主题>")` 自动设为当前项目
(写 ~/pentrack/.current 持久化); 会话中所有落库(资产/事实/漏洞/攻击链) **不传
project_id** → services.resolve_project(None) 自动回退当前项目; 双写钩子同理会到
平台同一项目。多个目标放同一会话 = 同一项目, **不按目标拆项目**。

**代码补丁 (mcp_server.py, 2026-08-15, 全部备份)**:
1. `_drt_project_id`: 空值时 `from core import services; cur = services.project_current()`
   → 拿当前项目 id 再走映射(与 services.resolve_project(None) 行为对齐)
2. 四个 sync 钩子(`_drt_sync_fact/_drt_sync_assets/_drt_sync_fact_edge/
   _drt_sync_chain_node`)里的 `pid = _drt_project_id(project_id) if project_id else ""`
   → **去掉 `if project_id else ""` 短路**, 统一 `pid = _drt_project_id(project_id)`
   (原短路导致空值直接 return, 双写落全局/不落)

**⚠️ patch 锚点坑 (2026-08-15 血泪)**: `pid = _drt_project_id(project_id) if
project_id else ""` 在文件里出现 **4 次**(fact/assets/edge/chain 各一), 第一次
patch 无上下文匹配替换到错误位置 → "报成功但没改对", 排查半天。**必须带上下文
唯一锚点**(如 try:/if not pid:/fk = 行) + 替换后 grep 确认 4 处全改。

**验证**: 不传 project_id 落 fact/asset → pentrack 本地归当前项目
(~/.current) → 平台归同名项目(b012e7d5 实测) ✅

**⚠️ 生效条件**: 改 mcp_server.py 后**必须重启 gateway**(运行中 MCP 进程是旧代码);
stdio 直连新进程立即生效但 gateway 侧要等重启。

## 3. 平台 API 字段坑 (2026-08-12 实测, 必看)

- **POST /api/projects/:id/facts**:
  - `confidence` 必须 string!("high"/"medium"/"tentative"), 传 number 直接 400
    `cannot unmarshal number into Go struct field upsertFactRequest.confidence of type string`
  - body 字段: fact_key / category / summary / body / confidence
  - fact_key 平台约束: **字母数字开头**, 仅 `. _ / -`(冒号 400)
  - 幂等: UNIQUE(project_id, fact_key), 重复传走 upsert
- **POST /api/projects/:id/fact-edges**:
  - 字段名是 **source_fact_key / target_fact_key / edge_type**(不是 source_key/target_key!)
  - **禁止自指边** (source==target → 400 "边不能指向自身")
  - edge_type 用 contains(持股)/related 等平台已定义类型
- **POST /api/assets/import** (资产):
  - `port` 必须 int(pentrack 是字符串 "443", 要 _drt_int 转换)
  - host 不能带 scheme URL(http://xxx → 400 "域名格式无效"); IP 一律进 ip 字段
  - 平台按 dedup_key(domain|port|protocol) 合并 — pentrack host 粒度 86 条推过去
    剩 35 条(域名粒度)是**正常设计**, 明细靠 fact body 承载
- **漏洞**: platform-vuln MCP 直写平台 DB(conversations.db), record_vulnerability
  的 project_id 必须传**平台 UUID**(查 projects 表), 传 pentrack 12 位 ID 匹配不到

## 4. 历史补同步脚本

```bash
# 事实+边全量补同步 (幂等, 平台去重)
# ⚠️ 2026-09-14 复核: sync_facts_to_desredteam.py 在本机已不存在。
#    pentrack/scripts 现存: equity_import.py / sync_to_desredteam.py / verify_equity.py
python <pentrack>\scripts\sync_facts_to_desredteam.py [--dry-run] [--project "项目名"]
# 资产补同步
python <pentrack>\scripts\sync_to_desredteam.py [--dry-run]
```

⚠️ **项目名映射坑 (2026-08-13 实测)**: pentrack 项目名 ≠ 平台项目名时
(如 pentrack "172.20.10.3容器靶场" vs 平台 "0812夜班"), 直接跑 sync 会按名字
**自动创建错误项目**。必须先手动加映射:
`.drt_project_map.json` 加 `"pentrack项目名": "平台项目UUID"`, 再跑 sync。
判断是否已映射: sync 输出 `-> 平台项目 d7e769d7...` 是 UUID 即正确,
`-> 平台项目 (空)` 或新建项目名即映射缺失。

⚠️ **dry-run 防创建坑 (2026-08-12 血泪)**: `_drt_project_id` 无 dry 判断,
dry-run 也会自动创建平台项目 — 首次 dry-run 误建 43 个空项目(全部 description=
"pentrack 双写自动创建", created_at 集中在同一秒)。修复后 sync 脚本 dry-run 走
只读 GET /api/projects 匹配。**写新 sync 脚本前先确认 dry-run 零副作用**。
误建项目清理: 按 description 含 "pentrack 双写自动创建" + created_at 同秒识别,
DELETE /api/projects/:id 批量删(删前先查 assets/facts 确认空)。

## 5. 改代码后的生效条件 (必做)

1. `py_compile.compile(mcp_server.py)` 语法检查
2. **杀光旧 pentrack MCP 进程**(命令行含 pentrack.*mcp_server 的 python)→ 重启 gateway
   (`hermes gateway restart`)— 坑1k: 不杀旧进程 Hermes 命中旧实例 = 双写不生效
3. 验证: MCP 调 fact_add/fact_edge/asset_batch_add → 平台 DB 直查
   `data/conversations.db` 的 project_facts / project_fact_edges / assets 核对

## 6. 快速验证套路

```
1. mcp__pentrack__fact_add {project_id, fact_key: "test/xxx", category, summary} → 返回 id
2. sqlite3 查平台 DB: SELECT * FROM project_facts WHERE fact_key LIKE 'test/%'
   → 有记录 = 双写通
3. 验证后清理: pentrack facts DELETE + 平台 project_facts DELETE
   (两边都要删, 平台测试数据残留会污染页面)
4. 股权穿透验证: company/ 事实 + contains 边 + 域名资产三类各抽查
```

## 7. 关联

- `desforhermes` skill: pentrack 开发/测试/落库 SOP(本 skill 是双写专项参考)
- `equity-supply-pentrack`: 股权穿透/供应链落库工作流(company fact + contains 边)
- `desredteam-dev` 坑1f(纯转发)/坑1i(资产双写)/坑1j(漏洞 MCP)/坑1k(批量落库规则)
- 平台源码/运行目录: `C:\app\drt\platform\`(desredteam.exe --http, 监听 0.0.0.0:8080, DB=data\conversations.db; 无独立源码目录)
- pentrack: `C:\app\drt\platform\mcp\pentrack\`(mcp_server.py + core/services.py)
