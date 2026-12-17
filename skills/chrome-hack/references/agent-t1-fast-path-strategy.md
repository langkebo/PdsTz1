---
name: agent-t1-fast-path-strategy
description: Agent执行策略v3 — 三档优先级T1/T2/T3，最快路径优先，命中Flag立即返回，保留T3发散兜底
metadata: 
  node_type: memory
  type: feedback
  originSessionId: <SESSION_ID>
---

# Agent 执行策略 v3：三档优先级

## 问题

Agent 做全面体检（枚举所有API、全量数据导出、逐个端点验证），Leader 只打高概率门。
Agent 耗时 3-5 分钟做全面验证，Leader 30 秒拿 Flag。
Agent 的"丰富产出"中 90% 是噪声，核心有效信息只有 3 行。

## 解决方案

### 三档优先级

```
T1 — 最快路径（★ 命中Flag立即返回）
  每个目标只试 3-5 个最高收益操作
  命中 Flag → 输出 [SUMMARY] → 直接结束
  不走 T2/T3，不枚举所有端点

T2 — 快速验证（T1无果时展开）
  验证管线产出的 API/端点
  记录关键发现但不做全量导出

T3 — 发散探索（保留创造力）
  T1已拿Flag → 彻底跳过T3
  只有T1/T2都没出货才进入
  参数Fuzz / 403绕过 / 文件上传
```

### 各 Agent 的 T1 路径

**Agent2-API 的 T1 ❓：**
- 有 `/api/config` → 先读（配置泄露最快出货）
- 有 `/api/sessions` → 参数Fuzz（Token泄露最快）
- 有 `/api/user/list` → 看用户数据（用户枚举）
- 有 `/api/internal/*` → 直接访问

**Agent3-Apply 的 T1 ❓：**
- curl首页 → HTML注释（信息泄露最快出货）
- 试 testuser/123456 + admin/123456（弱口令最快）
- 有 `/api/internal/*` → 直接访问
- 有 session/Token接口 → 先拿Token

### 防止重复劳动

- Agent3 拿 Flag → 写 `_flag_found.txt`
- Agent2 读到 → 跳过该目标的 T2/T3
- Agent2 发现新端点 → 写 `_new_endpoints.txt`
- Agent3 读到 → 对新端点做应用层攻击

**Why:** 前两轮Agent执行速度比Leader慢5-10倍，原因是"全面枚举"而非"精准打击"。保留发散思维（T3）但不让它成为默认行为。

**How to apply:** 每次派发Agent时，prompt中先列T1路径，再列T2/T3。强调"T1命中就停"。
