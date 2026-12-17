---
name: browser-cli-feedback-loop
description: 浏览器-CLI 反馈循环铁律：AI自己调CLI拿结果 → 驱动浏览器操作，每3步查一次增量
metadata: 
  node_type: memory
  type: reference
  originSessionId: <SESSION_ID>
  modified: 2026-07-20T09:15:28.499Z
---

# 浏览器-CLI 反馈循环铁律

## 核心原理

AI（我）同时是 CLI 调用者和浏览器操作者。**不需要"推送"机制**——我跑完 CLI 拿到结果后，同一轮响应里直接操作浏览器。问题不是我收不到数据，而是我沉浸到浏览器操作时**忘了查**。

## 节奏铁律（写死）

### 铁律1：candidates 开浏览器必须分组

A线出结果后，不走 `des attack` 带端口，而是：

```
Step 1: des candidates                     ← 读 filtered_targets.txt 按优先级排序
Step 2: MCP navigate_page 第1组(3个)       ← 一组一组开
Step 3: des check --json                   ← 查B线增量
Step 4: MCP new_page 第2组(3个)
Step 5: des check --json                   ← 查B线增量
Step 6: MCP new_page 第3组(3个)
   ...以此类推，直到全部目标打开
```

**每开完一组必须查一次 `des check --json`，禁止连续开完所有目标才查。**

### 铁律2：每3个浏览器操作 = 1次强制检查

```
✅ 正确节奏:
  navigate_page(url1)
  click("登录")
  fill("username","admin")
  ── des check --json ──     ← ★ 必须
  navigate_page(url2)
  fill_form([...])
  click("搜索")
  ── des check --json ──     ← ★ 必须
  ...

❌ 错误节奏:
  navigate_page → click → fill → click → navigate_page → click
  → fill → click → ...(50步后才想起查)
```

### 铁律3：CLI 走 --json 模式，AI 直接消费

```
des check --json        ← 纯JSON，AI直接 json.loads() 解析
des status --json       ← 结构化，不读文字
des poll --json         ← 轮询结果，need_continue 决定下一步
```

不允许读文字输出做判断，必须用 `--json` 拿结构化数据。

### 铁律4：B线异步轮询不自查，靠 ScheduleWakeup

```
B线启动 → 写轮询标记 → ScheduleWakeup
  ↓
ScheduleWakeup 回调 → des poll --json
  ├─ need_continue=true  → 继续 ScheduleWakeup
  └─ need_continue=false → 停止轮询，AI 收结果
```

AI 不主动轮询 B线，只在上层 ScheduleWakeup 通知时拉一把。**浏览器沉浸期不中断，等 ScheduleWakeup 弹回来再切上下文。**

### 铁律5：裸IP管线节奏

```
des attack <IP>     ← A线启动（B线跳过）
  ↓ 等 A线 完成
des candidates                  ← 读 filtered_targets.txt
  → 开浏览器第1组(CRITICAL/HIGH/MEDIUM)
  → des check --json
  → 继续第2组
  → 等 A线 spray 出全部端口后:
des bline http://IP:PORT1 http://IP:PORT2 ...    ← 手动启动B线打批量端口
  → ScheduleWakeup 自动轮询
```

## 为什么不需要"推送"

```
┌─ AI 上下文 ────────────────────────┐
│                                    │
│  同一轮响应内:                      │
│  des check --json  ← 我调           │
│  → {"apis": ["/api/login", ...]}   │
│  → 直接 navigate_page(/api/login)  │
│  ← 我拿着结果操作浏览器              │
│                                    │
│  下一轮响应内:                      │
│  des check --json  ← 我又调         │
│  → 增量已消费，返回空                │
│  → 继续打                           │
│                                    │
└────────────────────────────────────┘
```

**CLI 是 AI 的"口袋工具"，不是外部系统。我伸手掏就行，不需要它通知我。**

## 新旧流程对比

| 步骤 | 旧流程（会忘） | 新流程（铁律保障） |
|:-----|:-------------|:-----------------|
| 开浏览器 | 一次开完所有目标 | 3个一组，组间查增量 |
| 浏览器操作 | 沉浸式连续操作 | 每3步强制查 CLI |
| B线检查 | 想起来才查 | ScheduleWakeup 自动弹回 |
| 结果消费 | 读文字判断 | `--json` 结构化消费 |

## 铁律6：浏览器MCP优先于curl

```
看页面内容 → navigate_page + take_snapshot（浏览器MCP）
curl只用于：
  ├─ 批量爆破/并发请求
  ├─ 大文件下载（避开MCP redact）
  └─ 快速HTTP状态码探测
超时处理：curl 3s无返回 → 换浏览器MCP，不强等
```

## 铁律7：数据即时存盘

```
JS fetch到结构化数据 → 本轮响应内 Write 到桌面JSON/MD
例: Quake 100条拉下来 → 立刻存 科远智慧_quake100.json
禁止：数据留在内存里等最后一次性导出
```

## 相关记忆
- [[attack-workflow]] — 攻击管线工作流
- [[agent-t1-fast-path-strategy]] — 三档优先级
- [[des-cli-reference]] — des CLI 命令速查
- [[pentest-optimization-lessons]] — 渗透复盘（2026-07-20新增）
