---
name: desjs-harvest-guide-20260801
description: desjs收割优化+Chrome MCP手工主战场纪律（路径统一/渗透引导清单/mark动作校验/read_desjs修复）
metadata: 
  node_type: memory
  type: project
  originSessionId: <SESSION_ID>
  modified: 2026-08-03T09:23:36.926Z
---

# desjs 收割优化 + Chrome MCP 手工主战场（2026-08-01）

## 核心架构定位

**Chrome MCP 手工渗透是主战场**，jjjjjs/fetch-js/desjs 全是辅助（自动化下载JS/提取路由参数API）。
辅助产出的价值 = 能否直接喂给 AI 手工浏览器验证。

## desjs 报告路径（已统一）

**新路径: `D:\Backup\Downloads\desjs_auto`**（原 `~/Downloads/desjs_auto`）

统一到以下 7 个文件（影响结果的核心）：
- `mcp_server.py` — `DESJS_DIR` + `_check_desjs` 候选目录
- `_bline_waiter.py` — `DOWNLOADS`（B线自动收割desjs）
- `read_desjs.py` — `DESJS_DIR`
- `desjs_analyze.py` — `DESJS_DIR`
- `_attack_plan.py` — `DESJS_DIR`
- `des.py` — `DESJS_DIR`
- `attack_summary.py` — `DOWNLOADS`

## desjs 报告文件格式（关键修正）

desjs 扩展下载 3 类文件：
- `{target}_{ts}_r{n}.txt` — **汇总报告**（含响应体摘要，非 .md！）
- `{target}_{ts}_r{n}_hits.txt` — 裸 URL（status\tmethod\turl）
- `{target}_{ts}_r{n}/` — **目录，内含每个命中的完整响应体** `200_{ip}_{port}_{path用_替代}.txt`

⚠️ 原代码找 `.md` 后缀导致全 miss，实际是 `.txt`。

## 渗透引导清单（read_desjs.py 新增）

`read_desjs.py --target IP` 收割时自动生成 `results/{target}/_desjs_guide.md`：
- 解析 `.txt` 报告 + 目录内完整响应体
- 每条命中带 [方法/URL/响应体/类型/大小/指纹]
- 按 CRITICAL/HIGH/MEDIUM/LOW 分级（敏感关键词+响应体打分）
- 每条带"建议动作"（未授权/弱口令/API文档/actuator/IDOR遍历）
- 按 URL 去重（保留最长响应体，r1/r2/r3 轮次重复剔除）
- 写操作标 `[写操作-仅提示]`
- **AI 手工渗透直接读这张清单即可动手**

## workflow_mark_browsed 动作校验（Chrome MCP 手工纪律）

`mark_browsed(url, action="...")` — action 必填，三级校验：
1. 无 action → `rejected`（附示例）
2. 被动描述（打开/浏览/查看/刷新）→ `rejected`
3. 真实交互（提交/填写/点击/改参数/执行表达式/解析提取）→ `done`（记录动作存档）

主动词库：提交/填写/点击/输入/重放/改/测试/注入/遍历/登录/上传/读取/提取/解析/凭据/密钥/secret/credential/extract/parse/request/exploit

## read_desjs 修复点

- `.md` → `.txt`（报告实际后缀）
- 利用目录内 `200_*.txt` 完整响应体（剥头部元信息）
- `--target` 时处理**所有匹配报告**（原只取最新单文件）
- target 转下划线匹配文件名（`<IP>` → `192_168_1_5`）

## 浏览器异步固化方案（已设计，可后续落地）

现状依赖 AI 手动判断"该开浏览器了"。固化方案 A+C：
- **C**: `_bline_waiter.py` 在首个 route 产出时自动拉起 Edge 9222 + 生成 browse 队列
- **A**: `workflow_attack` 加一步：B线启动后自动 `workflow_browse_init` 全部目标

## 手工验证实战价值（2026-08-01）

- **8010 `/api/users/{id}`** IDOR：/1→admin/admin123，/2→zhangw密码（列表验证遗漏的详情接口）
- **8003 `/api/customers/{id}`** 身份证 IDOR 可遍历
- **8010 `/druid`** 纠正情报：api-docs 称无登录，实际有权限拦截（"Sorry, you are not permitted"）
- **5000 Werkzeug console** 交互框执行 Python（`platform.platform()` 返回 Debian8.11）确认 RCE
- **15672 RabbitMQ** guest/guest 表单登录成功

## 相关记忆
- [[desjs-analysis-methodology]] — 产出分析→攻击决策方法论
- [[bline-check-workflow]] — B线辅助作战流程
- [[carpet-sweep-3group-rule]] — 地毯扫荡3组规则
