---
name: equity-supply-pentrack
description: >-
  股权穿透/供应链收集→pentrack 落库时用(子孙股权树+供应链域名资产, 对齐 DesRedTeam 规范)。
---

# 股权穿透 / 供应链 → pentrack 落库工作流

> 目标: 把"小蓝本子孙股权穿透 + 供应链资产收集"做成稳定产出,
> 结果落库 pentrack(公司节点/持股边/域名资产), 可查可导出可报告。
> 数据模型对齐 DesRedTeam 平台「供应链/股权穿透」页面渲染规范(2026-08-07 平台版)。

## 触发条件
- 用户要求"股权穿透 / 子孙公司 / 供应链收集 / 对外投资"并要落库
- 需要把 DesRedTeam 平台的信息收集能力在 Hermes 侧复刻

## 工作流(4 步)

```
① 采集(浏览器, chrome-hack 操作)
   ↓
② 中间 JSON(小蓝本提取 / FOFA 结果, 统一格式见下)
   ↓
③ 落库: python pentrack\scripts\equity_import.py <data.json> [--project 名] [--target 目标]
   (幂等: 重复跑自动跳过, 可增量)
   ↓
④ 验证 + 产出: fact graph 查树 / report gen 出报告 / export 备份
```

## 攻击路径自动落库 (2026-08-13, 让信息收集成果出现在项目攻击路径视图)

> 项目「攻击路径」视图(view=path)只渲染 target/finding/chain/exploit/poc/vuln 类事实。
> 纯信息收集(股权/供应链)落 company/contains 后攻击路径为空是**正常数据模型行为**, 不是 bug。
> 要让攻击路径有内容, 信息收集落库时同步落三类元素:

| 元素 | pentrack 落库 | 说明 |
|---|---|---|
| 目标资产 | `fact_add(fact_key=target/<域名或ip-xxx>, category=target, body={source,evidence,...})` | 每个确认的域名/IP 都落, 与 asset_add 同步 |
| 攻击面汇总 | `fact_add(fact_key=finding/supply-chain-attack-surface, category=finding, body={source,evidence,reason})` | 供应链/联系方式的潜在攻击入口汇总 |
| 关联边 | `fact_edge(finding/... → target/<资产>, edge_type=related)` | 构成攻击路径连线 |

- ⚠️ pentrack fact_edge edge_type 白名单: **related / parent / child / uses / contains**
  (不要用 leads_to/exploits/enables——那是平台侧类型; pentrack 直接传会 400)
- confidence 用 pentrack 的 high/medium/low(平台 confirmed/tentative 由双写转换)
- 双写钩子(_drt_sync_fact/_drt_sync_fact_edge)会自动同步 target/finding/related 到平台,
  攻击路径视图自动出现节点和连线
- 直接 import mcp_server 调 tool_fact_add 时**没有 DESREDTEAM_SYNC env → 双写静默跳过**,
  需手动 POST /api/projects/:id/facts + fact-edges 补(见 desforhermes)
- 平台凭据变更(如改密码)后 .drt_config.json 同步更新, 否则 401

## ⚠️ 铁律: 节点与边必须一起落库 (2026-08-13 <客户集团>血泪)

股权穿透页(#supply-chain, view=tree)按 **contains 边** 建树: 只落 company fact 节点不建
fact_edge(contains) = 节点全进"孤立区", 树形排版烂(<客户集团>曾 60 节点仅 10 边, 覆盖率 17%)。

- **每确认一条持股关系立即 fact_edge(父→子, contains)** — 与 fact_add 同批, 别等最后统一补
- 落库后必验: 平台 DB 查 `SELECT COUNT(*) FROM project_fact_edges WHERE project_id=?`
  覆盖率 = contains目标数/company节点数, <60% 即视为边缺失
- 双写钩子 `_drt_sync_fact_edge` 失败被 `except:pass` 静默 — 06:04-06:07 曾整窗丢失
  15 fact + 16 edge 无感知。落库后必须查平台库验证, 不能只看 pentrack 返回
- 平台项目 UUID ≠ pentrack 12位ID: 对比数据前先对项目名(pentrack 0b30395af373 =
  平台 1935ce06... = "<客户集团><客户品牌>-信息收集"; <客户品牌> 平台 4840e3b0 是空项目勿混淆)
- 补同步: 直接 POST /api/projects/:id/facts + fact-edges(幂等 upsert), 别依赖钩子重放
- 不要造占位 fact_key(q_shimao_cosmetics 之类), 等 eid 确认再落, 否则要删双份

## ⚠️ 铁律2: company body 必须 HH 同款结构化 JSON + 单根结构 (2026-08-13 <客户集团>第二次血泪)

股权穿透页(#supply-chain)的**红色"持股 xx%"标签 + 完整详情卡片**不是从边表读的,
是从 **fact body 的结构化 JSON 字段**读的。body 是纯文本模板 → 前端 parseBody 解析
不出字段 → 页面裸奔(无标签无卡片)。HH 项目(a04f7126)是黄金标准, 照抄其格式:

```json
{"name": "公司全称", "ratio": 100, "legal": "法人", "city": "市",
 "creditCode": "统一社会信用代码", "regcap": "注册资本", "esdate": "成立日期",
 "status": "在营", "website": "www.<客户域名>", "domains": ["<客户域名>","<客户域名>"],
 "tel": "电话", "email": "邮箱", "shareholder": "直接股东名"}
```

- ratio 是**自己持有的比例**(父→子 contains 边指向它时显示), 不是它持别人的比例
- website 是裸域名(www. 前缀也行), 别带 http(s)://; domains 是数组
- 红色标签读 body.ratio, meta 行读 legal/city/creditCode/regcap, 卡片读全部字段
- 无 ratio 的公司(平台/参股节点)正常不显示标签, 别硬凑

**🔴 单根结构铁律 (2026-08-13 <客户集团> + 2026-08-19 <客户集团>强化, 用户定)**: 子孙公司树 = **恰好 1 个根**(业务主体) → 子 → 孙。
- 上层境外股东/控股平台(Malverest HK、益盛普利等)**不建 contains 父边、不当根**,
  归 shareholder 字段记录即可; 否则 11 个根树全乱
- 无持股比例的集团成员(青岛第一<客户集团>等)用 related 边挂到根, 不是 contains
- 前端 findRoots 把"无 incoming contains 边"的 company 全当根 → 多根=上层边错了
- **落库后必验根数 = 1**: SQL `SELECT count(*) FROM project_facts f LEFT JOIN project_fact_edges e
  ON f.fact_key=e.target_fact_key AND e.edge_type='contains' WHERE f.category='company' AND e.id IS NULL`
  结果 >1 立即排查(孤立节点/变体重名/误建父边); 树"很乱"第一嫌疑 = 多根
- 数据转换(文本→company)产生多根时: 先断交叉持股环、合并简称/全称变体、删孤立残渣节点,
  再补 contains 边, 最后验证单根(2026-08-19 <客户集团>河北: 初始 3 根 → 修到 1 根)

**排查流程(下次遇到"排版丑/无标签/无卡片"先查数据, 别碰前端)**:
1. SQL 直查平台库 conversations.db: 该项目 company 节点数 / contains 边数 / 根数
2. 边覆盖率 = contains边/company节点, <80% 即缺边; 根 >1 即上层边错
3. body 抽查 3 条: 是 JSON 还是文本模板(模板=立即重写, 参考上面格式)
4. 修数据后浏览器实测(#supply-chain), 别只看 DB 返回
5. 项目名对照: pentrack 0b30395af373 = 平台 1935ce06 = "<客户集团><客户品牌>-信息收集";
   <客户品牌> 平台 4840e3b0 是空壳勿混淆; HH 黄金标准 a04f7126

**完整修复案例/详细排查文档(2026-08-13 <客户集团>, 含 SQL/转换脚本/浏览器验证全过程)**:
`D:\app\Des\desredteam-src-20260812-0410\desredteam\tmp\workspace\projects\4840e3b0-ea57-4366-9cca-73383d7d16db\进度_<客户集团>穿透入库.md`

## 供应链 vs 股权穿透 区分铁律 (2026-08-13 用户拍板)

**「供应链」页公司卡片 = 有供应链来源证据的灰度资产, 不是股权穿透子孙公司!**

| 类型 | company fact body 字段 | 供应链页 | 股权穿透页 |
|---|---|---|---|
| 股权穿透子孙公司 | 工商字段, **无 source** | ❌ 不显示 | ✅ 显示 |
| 供应链公司 | **source + evidence + reason 三件套** | ✅ 显示+证据链 | - |

**供应链公司落库 (company 类, 带证据三件套)**:
```json
{"fact_key": "company/<稳定id>", "category": "company", "summary": "<公司名>",
 "body": {"name": "XX物流", "source": "招投标", "evidence": "https://ggzy.<客户域名>/notice/123",
          "reason": "中标该集团物流运输服务, 公告明确其为供应商",
          "legal": "...", "city": "..."},
 "confidence": "confirmed"}
```
- body.source 取值: `招投标` / `搜索` / `系统` / `媒介` / `证书` / `供应商`
- body.evidence = 出处 URL 或原文片段(前端渲染为可点链接, 前缀 https?:// 自动变链接)
- body.reason = 认定它是供应链公司的理由(为什么: 招投标中标/供应商名录/证书签发/系统归属...)
- 来源渠道: FOFA 证书反查(supply-chain-collect) / WebSearch "<公司> 供应商 服务商" /
  招投标公告(ggzy/采招网) / 媒介新闻 / 供应链协同系统域名
- 前端渲染规则(supply-network.js 20260813-evidence): 无 source/evidence 的 company 一律不显示
- 供应链非公司资产(域名/IP/系统): 照旧 asset_add + supplychain/ 或 supply/ 前缀 fact

## ① 采集

**股权穿透(小蓝本)**:
- 站点 sou.xiaolanben.com(Vue SPA, 需已登录浏览器)
- 完整浏览器操作方法见 DesRedTeam 平台 skill: `D:\app\desredteam\desredteam\skills\xiaolanben-equity\SKILL.md`
  (签名预热 err002 铁律 / Phase 1-5 递归 ≥51% 控股 / 每查完一家立即存 JSON)
- Hermes 侧浏览器操作走 chrome-hack skill(0.0 chrome 优先 + 标签页治理)

**供应链资产(FOFA 证书反查)**:
- 平台工具 supply-chain-collect: FOFA `cert="<公司>"` 反查 → 供应链域名/IP → 子域名/端口
- 结果域名并入下方 JSON 的 companies[].domains 或单独落 asset

**公司名 → 官网/独立域名 搜索渠道 (2026-08-21 <客户集团> 3894 公司实测, 按可用性排序)**:
1. **百度浏览器 fetch + `mu="真实URL"` 属性提取** (最准, 能拿官网域名如 <客户域名>/yuandahuanbao.com):
   - Chrome 打开 baidu.com → evaluate_script 里 `fetch('/s?wd='+公司名+' 官网')` → 正则 `/mu="(https?:\/\/[^"]+)"/g` 提取结果真实地址 → 去平台域(baidu/bdstatic/bcebos/10jqka/eastmoney/51job/zbytb/gov.cn/edu.cn)
   - ⚠️ 连续 fetch 触发 IP 级图形验证码(wappass), **每批 ≤10 家 + 300ms 间隔**, 超量换隔离 context 或隔时再跑
2. **内置 web_search 工具** (无风控可批量): 但源多为聚合站(投资界/启信宝/天眼查/招聘站), 官网域名少, 定位补盲 + 找子站路径线索(如从收录 URL 发现 /plugin/xxx.php 真实系统)
3. ❌ 坑: 百度 requests 50 家后 wappass 安全验证; bing 中文公司名拆词(出字典/诗词站); 搜狗结果能搜但 /link 跳转跟随后域名空
4. **同一主体扩展**: 拿到 ICP 备案号(页面底部 `[省市]ICP备xxxx号-x`) → web_search/FOFA `icp "备案号"` 反查该主体名下全部域名; 备案号 = 主体域名的钥匙

**既有 Web 数据盘活 (信息收集最大增量, 无锋.xlsx Web sheet 15503→2930→566 实测)**:
- Web 数据(URL/Title/产品) → host:port 去重 → 归属判定(根域名清单/企业实体/<集团> 关键词) → **剔除泛解析垃圾注册域** → 分块验证存活
- **泛解析垃圾识别铁律**: 某注册域下 host 数 >30 且子域为随机字符/博彩词(如 <客户域名> 6002/<客户域名> 1343/<客户域名> 614) = 泛解析, 合并为 1 条域名资产, 别逐条落库
- 存活验证: 分块(500-1000/块) + 并发 30 + 4s 超时, 每块原子写盘(tmp+rename)可断点续跑

## ② 中间 JSON 格式(equity_import.py 输入)

```json
{
  "root": "<客户集团>",
  "source": "xiaolanben",
  "companies": [
    {"cid": "q0f1a2b3...", "name": "公司名", "ratio": 100,
     "legal": "法人", "city": "城市", "creditCode": "信用代码",
     "website": "<客户域名>",
     "domains": ["<客户域名>", "<客户域名>"],
     "financing": [{"date": "2024-01", "round": "A轮", "amount": "1亿", "investors": ["X"]}],
     "emails": ["<邮箱>"],
     "icp": {"icp": "沪ICP备XXX号", "subject": "主办单位"},
     "children": [{"cid": "q0f2..."}]}
  ]
}
```
- children 里的 cid 必须存在于 companies(否则跳过并告警)
- 无官网的公司 domains 留空数组(供应链公司常态)

## ③ 落库规范(pentrack 版, 对齐平台)

| 实体 | pentrack 落库 | 说明 |
|---|---|---|
| 公司节点 | `fact_add(fact_key=company/<cid>, category=company, summary=公司名, body=工商JSON含website/domains)` | fact_key 支持字母数字 . _ / - |
| 持股边 | `fact_edge(company/<母>, company/<子>, edge_type=contains)` | contains 语义=持股/包含(母→子) |
| 融资 | `fact_add(financing/<cid>, category=financing, body={"list":[...]})` | |
| 邮箱 | `fact_add(contacts/<cid>, category=contacts, body={"list":["<邮箱>"]})` | |
| ICP | `fact_add(icp/<域名>, category=icp, body={"icp":..., "subject":...})` | |
| 域名资产 | `asset_add(domain=..., service=xiaolanben\|dns\|fofa)` | 自动 dedup |

⚠️ 与平台差异: pentrack 无"必须先绑项目"限制(项目即事实归属), fact_key 无冒号限制(但保持 company/<cid> 约定)。

## 域名落库铁律（2026-08-13 <客户公司>踩坑，必须先做）

**坑: 股权穿透页看不到域名 + 平台资产库看不到域名** — 两个独立问题:

1. **company fact body 必须写 website/domains 字段**（股权穿透页从 fact body 渲染域名，不是从资产表!）
   - 采集到域名后**立即**写入对应 company fact 的 body: `website`(主官网) + `domains`(数组, 含 ICP 历史域名/IP)
   - 无独立官网的公司(电站项目公司常态)保持 `website:""` `domains:[]` — 页面自动不显示
   - 更新已落库 fact: 直接 UPDATE facts SET body=? WHERE fact_key=? (表无 updated_at 列)
   - 平台侧用 POST /api/projects/:id/facts 幂等更新(同 fact_key 覆盖)

2. **资产必须补推平台** — pentrack 双写钩子只对新插入资产触发, 历史资产/手动 SQL 更新的不会自动同步:
   - 补推: `POST /api/assets/import` body=`{"assets":[...]}` (**不能是裸数组!**)
   - 每条资产字段: host/domain/ip/port/**port 必须 int(空=0)**/service/source/project_id
   - 平台 dedup_key: domain|port 合并(host 粒度→域名粒度合并是正常设计, 明细靠 fact body)
   - 现成脚本: `python scripts/sync_to_desredteam.py` (全项目补推, --dry-run 预览)
   - 验证: GET /api/assets?project_id=xxx 核对条数

**采集→落库闭环 checklist:**
```
① 域名进 fact body(company/<cid> 的 website/domains) → 股权穿透页可见 ✓
② 域名/IP 进资产库 asset_add → 供应链页域名区可见 ✓
③ 资产补推平台(import API) → 平台资产库可见 ✓
④ 联系方式(tel/email/creditCode) 进 fact body → 详情可见 ✓
⑤ 同步后 GET /api/projects/:id/facts + /api/assets 双验证
```

## ⚠️ 铁律3: 平台 fact_key 必须字母数字, 中文 key 本地可落平台 400 (2026-08-16 <客户公司>)

- pentrack 本地 fact_key 支持中文(supply/zb-202601-国家工信安全中心…), 但补推平台
  POST /api/projects/:id/facts 直接 400 → 平台端 fact_key 仅字母数字 . _ / -
- 落库时直接用英文 slug(fact_key=supply/zb-202601-gxaq-fengxian), 中文只放 summary/body
- 已落中文 key 的补救: UPDATE facts SET fact_key=? 本地 + 平台用英文 key 重推
- 补推平台边字段名: source_fact_key / target_fact_key / edge_type / confidence
  (不是 source_key/target_key — MCP 工具名是 source_key, 平台 API 是 source_fact_key, 搞混 400)
- 补推平台 facts 字段: fact_key/category/summary/body/confidence/source(body 是 JSON 字符串, 不是对象)

## 供应链证据: 招投标中标落 supply/ 前缀 (2026-08-16 <客户公司>实战)

- 招标网/政采公告(ccgp.gov.cn)搜 "<公司> 中标/成交" → 中标方=目标公司 = 业务链证据
- 落库: fact_add(supply/<稳定slug>, category=supply, body={source:"招投标",
  evidence:"公告URL", reason:"中标XX项目金额XX万 客户为XX", amount, client, project, date})
- 招投标 URL 即 evidence 链接, 前端自动渲染为可点链接
- <客户公司>样例: 国家工业信息安全发展研究中心保前风险分析系统 202万(2026-01)、
  国家网安中心江苏分中心资产探测 44.55万(2024-12)

## ④ 验证与产出

```bash
python scripts/verify_equity.py --project <项目id/名> --platform   # 🔴 落库后必跑自检(单根/覆盖率/JSON/域名/平台同步), PASS 才算完成
python pentrack.py fact graph              # 股权树: company/A -contains-> company/B
python pentrack.py report gen [--template full]   # 报告(风险统计+事实图谱)
python pentrack.py export [--out x.json]   # 全量备份(JSON)
python pentrack.py fact search "<公司名>"   # 检索
python pentrack.py export-xlsx [--proj 项目id/名] [--view equity|supply|all] [--out x.xlsx]
```

## xlsx 导出(2026-08-12 新增, scripts/export_xlsx.py)

- 命令: `python pentrack.py export-xlsx [--proj 项目] [--view equity|supply|all]`
  (默认 all;--proj 支持 id 或名称,精确名优先,模糊多选报错列出候选)
- 输出: exports/<项目名>_<view>_<时间戳>.xlsx,表头深灰底白字+冻结首行+自适应列宽
- **equity 视角(股权穿透)**: 公司节点(company/* JSON body 解析 name/ratio/legal/city/
  creditCode/regcap/esdate/status/website/domains/emails/note) + 持股关系(contains 边
  company→company,BFS 层级,比例取子节点 body.ratio) + 融资记录(financing/* facts
  body.list + company body.financing + 文本 body 融资史兜底)
- **supply 视角(供应链)**: 供应链公司(company/supply/supplychain/ 类全收) + 域名资产
  (asset 表全字段) + 系统清单(asset/systems_*、supply/*_systems 等 fact body 逐行解析
  `host(:port) (ip:port) 业务名`,纯裸域名无端口无IP无业务名跳过,title= 噪音清洗) +
  招投标(含 bidding/招标/中标/供应商 关键词的 fact 行级导出)
- ⚠️ 坑: services.resolve_project 对非空字符串**直接透传不校验**(只认 id/当前项目),
  名称解析必须在脚本内做(id 集合校验→精确名→包含匹配);旧文本格式 company body
  (非 JSON)自动回退为文本,公司名取 summary
- **DesRedTeam 页面导出按钮(2026-08-12)**: 股权穿透/供应链页 header 各加了
  "导出Excel"灰色商务按钮(默认灰渐变 hover/点击变红 #e60012), 纯前端
  `desredteam/web/static/js/supply-export.js` 复用平台内置 SheetJS, 数据走
  /fact-graph + /facts + /assets 分页, 与 CLI 版导出内容对齐。两处系统清单
  业务名清洗规则(**title= 后缀 + `= ` 前缀**)必须同步改。
- 实测(宁夏黄河): 25 公司节点 / 24 持股边(层级+比例全对) / 86 域名资产 / 50 系统
  (ebill <IP>:443 电子票据 等解析正确) / 54 招投标行

## 幂等与增量
- equity_import.py 重复跑: 已存在 fact_key/边/资产全部跳过 → 可安全增量(新公司加进 JSON 重跑)
- 资产 dedup 走全字段 host|domain|ip|port|service(同 IP 多端口=不同资产)

## 已实测(2026-08-09)
- <客户集团>示例: 4 公司节点 / 3 contains 边(根→2子, 子→孙) / 3 域名资产 / 融资+邮箱各1
- 二次运行全跳过(幂等 ✓); fact graph 树形完整 ✓
- pentrack FACT_EDGE_TYPES 已含 contains(2026-08-09 补)

## 已实测(2026-08-13 <客户公司>, 234 节点全量)
- **规模**: 234 公司节点 / 233 contains 边 / 12 域名资产(3域名+9IP) / 137 家在营≥51%子公司联系方式(tel/email/creditCode)
- **递归规则**: 仅 ≥51% 且在营子公司递归; 注销/参股(<51%)只记录不穿透; 电站项目公司大多无对外投资(自然终止)
- **域名归属**: 核心系 <客户域名>(青ICP05001236), <子公司> 123.117.136.x(陕ICP2021013792), 西藏能源 <IP> 等(藏ICP2021000272) — 平台公司官网多为公网 IP 直连(供应链攻击面!)
- **踩坑复盘**: ① 域名最初没写 fact body → 股权穿透页看不到 → 补 UPDATE 4 条 + 平台 POST 幂等覆盖; ② 资产没补推平台(import 格式坑: 裸数组→400, {"assets":[...]} + port int→200) → 补推 12 条
- **经验**: 全量递归完成后**先统一补域名再落库**, 或每层采集时同步写 website/domains, 避免二次返工

## 已实测(2026-08-25 <客户公司>, 项目 0825)
- **规模**: 5 公司节点 / 4 contains 边(1根+4子, 无孙层) / 19 域名资产 / 5 邮箱 / 1 融资(8轮史) / 根股东 18 家
- **股权树**: 北京<客户公司>科技(根,赵武) → 100% <客户公司>信息(gobysec.net/foradar.net)、90% 白帽汇科技
  (baimaohui 系6域)、100% 湖南<客户公司>(fofa.vip)、100% 白帽汇信息(无独立域)
- **域名**: 根系 8 个(huashunxinan.net/com/cn + <客户域名> + fofa.info + vulfocus + www 前缀) — FOFA/Goby/Vulfocus 品牌域全在根公司 ICP 历史
- **踩坑**: ① 子公司"对外投资·null"= 确实无孙公司(store investments 空), 别当采集失败重试; ② 根股东 store 只缓存 8/18 家, 必须点"查看更多"展开后从 DOM 文本抓全; ③ 三件套(website/emails/phones)从「公司联系方式」区抓, 不在网站 tab
- **落库**: pentrack `aefef53db251` / 平台 `059171cd...`, verify --platform ALL PASS(单根=1, 覆盖率 80%, 平台双写完整)

## DesRedTeam 双写同步 (2026-08-11 补全)

信息收集走 Hermes 时, pentrack 落库自动双写到 DesRedTeam(漏洞入库逻辑):
- `core/desredteam_sync.py`: sync_fact → POST /api/projects/:id/facts; sync_vuln →
  POST /api/vulnerabilities; sync_asset → POST /api/assets/import
- **2026-08-11 新增 sync_fact_edge**: fact_edge(contains 持股边) → POST
  /api/projects/:id/fact-edges(源/目标/类型, 幂等去重) — 之前股权穿透树只有节点无持股边
- **2026-08-11 修复 asset_add 死代码 bug**: 原实现 sync 钩子在 `finally` 之后、
  `return` 在 try 内部 → **钩子永不执行, 资产从未双写**。改为 result 捕获后
  return 前调用, 仅新插入时同步
- 触发: services.py 的 fact_add/fact_edge/asset_add/vuln_add 各自调 sync_*
  (env DESREDTEAM_SYNC=1 + TOKEN; 幂等: 重复落库不重复同步)
- 信息收集任务书(info-collect.js buildInfoCollectTaskPrompt)落库要求已扩:
  资产→asset_add / 公司节点→fact_add(company/<cid>, category=company, body=工商JSON)
  / 持股→fact_edge(contains) / 供应链→fact_add(supplychain/...) — 让 Hermes 代理
  按规范落库, 双写后股权穿透/供应链/资产库页面直接可见
- **改 pentrack 代码后必须重启 pentrack MCP 进程**(Hermes 网关 respawn), 否则跑旧代码
- 验证套路: 登录拿 token → python 直接调 svc.fact_add/fact_edge/asset_add →
  GET /api/projects/:id/facts|fact-edges、/api/assets?project_id= 核对 → 删测试项目

## 坑 (2026-08-11 踩过)

- **采集后忘了结构化入库 → 补录**: 早期只把采集结论写成文本事实, 没落 company 节点/持股边。
  补录脚本模板: `pentrack/scripts/<客户品牌>_equity_backfill.py` (28节点+26边+2域名, 幂等可重跑)。
  无小蓝本 cid 的公司用稳定伪 cid: `"pks" + md5(公司名)[:24]`。独立项目「<客户集团>集团-信息收集」
  落库, 不污染靶场项目。
- **DesRedTeam token 过期导致双写静默失败(2026-08-11)**: 注册表 HKCU\Environment 的
  DESREDTEAM_TOKEN 会过期(401), 双写钩子 `except: pass` 静默吞错 → 本地库有数据但
  DesRedTeam 项目没建/没数据。**验证套路: 登录拿新 token → winreg 写回 HKCU\Environment
  (setx 在 git-bash 里会进交互式 cmd 坑) → 重跑脚本或手动调 ds.sync_fact/sync_asset 补推。**
  补推资产注意: sync_asset 只对新插入资产触发, 历史补录要手动调 ds.sync_asset 循环。
  **服务每次重启 token 即失效**(session 型 token): 现象是 pentrack 双写 401 被 `_api`
  吞成 `{"error":...}` 空 dict, 直接 GET /api/projects 返回 `{"projects":[]}` 假象 —
  先 curl 裸测 HTTP code 区分"真没数据"vs"token 失效"。恢复: curl POST /api/auth/login
  (admin/**admin123** — 2026-08-25 实测当前有效, 已同步进 pentrack\.drt_config.json;
  老 skill 记的 Admin@123 / DesRedTeam@2026 均已失效) → setx DESREDTEAM_TOKEN 新 token → 浏览器页面 localStorage
  cyberstrike-auth 必须存 **JSON {token, expiresAt, user, roles, permissions, scope}**
  (裸字符串会解析失败触发登录遮罩, auth.js 要 JSON.parse)。
- **⚠️ 2026-08-25 起密码/token/DB 路径已自动化, 无需手动 setx**: ① `core/drt_sync.py::_drt_request`
  遇 401 自动重登(.drt_config.json 的 username+password 换新 token 重试一次);
  ② 平台 DB 路径走 `core/drt_platform.py` 运行进程探测(desredteam*.exe 目录 data\conversations.db,
  平台迁移自动跟随, 用户钦定"进程目录即 DB 位置")。两者均已实测。改代码后**必须重启 pentrack MCP 进程**才生效。
- **pentrack 同步钩子位置**: services.py 里钩子必须在函数 `return` 之前调用 —
  asset_add 原实现把钩子放 `finally` 之后、`return` 在 try 内部 → 钩子永不执行
  (死代码, 资产从未双写)。pattern: 用 `result` 变量捕获, finally 后 return 前调钩子。
- **查资产用 `GET /api/assets?project_id=xxx`**, 不存在 `/api/projects/:id/assets`
  路由(资产是全局表, project_id 只是绑定字段)。先 grep internal/app/app.go 路由再查。
- **DesRedTeam 重启后浏览器 token 失效(401)**: 需重新登录; 验证脚本每次自己登录
  (POST /api/auth/login) 拿 token, 不要复用。
- **股权穿透页不过滤会显示漏洞数据**: supply-chain.js renderFactBlocks 只显示
  financing/contacts/icp/supplychain/infra/business, 过滤 target/finding/exploit。
- **auto_expand_equity.py 兜底脚本 (2026-08-11 修复)**: 用途=引擎偷懒只写 equity 文本
  事实时, 自动拆 company 节点+contains 边。修复前: 母节点简称匹配失败
  ("黄河农商" in 全称不成立, 只做精确包含) → 整条事实跳过。修复后匹配链:
  精确包含 → 归一化包含(去括号/比例尾/标记) → **顺序字符覆盖**(简称全部字符按序
  出现在全称中, "黄河农商"→"<客户公司>股份有限公司" 得分1.0, 阈值0.8)。
  子条目: 解析出的简称先 `match_company` 归并已有节点(全等→归一化包含→覆盖≥0.7),
  匹配不到才新建 pseudo_cid; 【分组标题】/控股>50%/斜杠缩写无比例段/描述短语
  (对外投资/总额/整合/体系) 全部过滤。幂等: 已落库项目重跑 = 0 新增 0 新边(宁夏黄河
  25 节点 24 contains 边实测跳过 24)。测试: dry-run 必跑, 空项目场景(无 company 节点)
  不崩、母节点缺失安全跳过。
- **子公司联系方式区采集铁律 (2026-08-11 实测发现)**: 小蓝本详情页「公司联系方式」
  区(官网/邮箱/电话/地址/新媒体) 是邮箱真正来源, **不在网站 tab**! 县市级农商行等
  子公司无独立官网(官网字段=`--`, 或官网直接指向母行域名如 www.bankyellowriver.com),
  但**几乎都有邮箱+公众号**。三处已同步改: 平台 skills/xiaolanben-equity/SKILL.md
  Phase 3 步骤①强制抓联系方式区; Hermes skills/xiaolanben/SKILL.md 同步; info-collect.js
  任务书落库要求加"body 必填三件套 website/emails/media"。**每家子公司必产三件套,
  缺字段=采集不完整**。补录模板: 逐家查详情页→emails 落 contacts/<cid> fact。
- **供应链页显示类别白名单 (2026-08-11)**: supply-chain.js renderFactBlocks 的 ALLOW
  与 supply-network.js 事实过滤器原先只认 `supplychain/` 前缀 + supplychain/infra 类,
  但 pentrack 落库用 `supply/` 前缀 + supply/asset 类 → **系统清单/招投标事实渲染不出来**
  (页面 blocksLen=0)。已改为两者都认: supplychain/ + supply/ 前缀 + supplychain/infra/
  supply/asset/business 类。**落库类别约定: 系统清单 asset/<name>, 供应链 supply/<name>,
  招投标 supply/bidding_projects** — 与页面过滤器对齐, 别用 supplychain/ 前缀。
- **改 index.html 的 ?v= 版本号后必须重启 desredteam.exe**(LoadHTMLGlob 启动时读一次,
  不热刷新; JS/CSS 是 router.Static 磁盘直出不用重启)。重启后浏览器 session 失效,
  需重新登录注入 localStorage cyberstrike-auth(JSON 格式)。重启命令:
  powershell Stop-Process desredteam → ./desredteam.exe --http (background)。
- **资产补推套路 (2026-08-11)**: DesRedTeam /api/assets/import 按 dedup_key
  (domain|port|protocol, domain 优先) 合并 — pentrack 86 条资产(host 粒度) 推过去
  只剩 35 条(域名粒度) 是**正常设计**, 不是丢数据; 系统级明细(host/URL/IP) 靠
  fact body(asset/systems_yellowriver 等) 承载, 供应链页从 facts 渲染。补推事实用
  POST /api/projects/:id/facts (幂等: fact_key 已存在则跳过/更新)。
- **供应链页系统/IP 全量展示 (2026-08-11)**: 资产库按 domain|port 去重后系统只剩
  12 条(58 系统的完整清单在 fact body 里) → 前端看不到。修复: supply-network.js
  新增 `systemsFromFacts()` — 从 asset/systems_* / supply/nongxinyin_systems /
  supply/linongmall 等 fact body 逐行正则提取 `host(:port) (ip:port)` 形态,
  与资产库系统合并去重(sysMap by label), 系统/IP 区 12→77 条全部带真实 IP。
  ⚠️ 正则坑: `(ip:port)` 可选组必须整体可选, 且 ip 组只匹配 IPv4 —
  否则 host 会被误匹配进 ip 组显示成 `host (host)`。clusterAssets 系统分支
  ip 字段必须存真实 IP(原来存 host 顶替)。验证: node --check + 浏览器实测
  badIp=0。JS 磁盘直出无需重启, 但浏览器要强刷(reload)。
- **系统条目平台名称提取 (2026-08-11)**: systemsFromFacts 追加行尾业务名提取 —
  fact body 每行 `- host (ip:port/port 指纹) 业务名` 形态, 行尾中文(括号之后)
  即平台名称(开放银行/信贷审批系统/手机银行/各省农信网上银行/各省农信商城接入等),
  渲染在系统 chip 尾部。⚠️ 三条规则: ① 纯裸域名(无端口无IP无业务名)不进系统区
  (归域名区); ② title 噪音过滤 /主体|条）|指向|可能接入|独立商城|数百端口|title=|等$/;
  ③ 资产库项与 fact 项同 host 合并时, fact 的 title/ip 补全资产库缺失字段。
  实测 77 系统 60 个带平台名, 6 个关键平台全命中, 零噪音。
- **信息收集→自动入库→自动显示 全链路自愈 (2026-08-11 闭环)**:
  - **token 401 自愈(2026-08-25 已迁移到 core/drt_sync.py)**: 旧 desredteam_sync._api
    的 _auto_relogin 已废弃, 现 `core/drt_sync.py::_drt_request` 遇 401 → 清 token →
    `_drt_login()`(用 pentrack\.drt_config.json 的 username+password, 当前 admin/admin123)
    换新 token → 重试一次。平台重启/token 过期自动恢复, 无需手动 setx。
    平台 DB 路径(verify 对账/sync_vuln 直写)走 core/drt_platform.py 运行进程探测。
    改代码后**必须重启 pentrack MCP 进程**(杀 pentrack.*mcp_server → gateway respawn)。
  - **equity 文本自动拆解**: services.fact_add 钩子 — category==equity 且含 对外投资/参股
    时自动调 auto_expand_equity.expand(create_parent=True)。**空项目首条 equity 也能拆**:
    find_parent 兜底用项目名建母节点(company/<pseudo_cid>), 再拆子公司+contains 边。
  - **对账脚本**: scripts/reconcile_desredteam.py — 事实/资产/边三向比对补推 +
    触发 auto_expand。用法: --project 名 / --all / --dry-run。落库后跑一遍 = 双写缺口清零。
  - **auto_expand 解析加固**(防误配): ① match_company 收紧 — 归一化包含仅"长名以短名
    结尾且短名≥3字", 覆盖阈值 0.7→0.9(防"测试子公司乙"误配"控股测试子公司甲");
    ② parse_children 切分符加 中文逗号，/等(中文逗号不切=整段被NAME_SKIP吞);
    ③ 斜杠缩写段(永宁/固原/中宁 或 灵武79.33%/隆德74.72%)一律跳过(summary简写,正文有);
    ④ 防自环: 子条目解析出母节点名(如"黄河农商")→跳过, 不建母→母边。
  - 验证套路: e2e 空项目建 equity → 断言 4节点3边 → 重跑幂等0新增 → 清理;
    宁夏黄河 dry-run 0新建0新边(26家全归并); reconcile --dry-run 三向输出。
  - **下次自动触发丝滑路径**: 引擎调 fact_add(equity) → 钩子自动拆解+双写 → DesRedTeam
    页面 facts 自动出现; 若引擎只写文本, reconcile 兜底; token 失效 _api 自动重登。

## 关联
- chrome-hack(浏览器采集操作) / desforhermes(pentrack 工具与测试)
- 平台侧完整规范: D:\app\desredteam\desredteam\skills\xiaolanben-equity\SKILL.md
- 脚本: C:\Users\<用户>\pentrack\scripts\equity_import.py
