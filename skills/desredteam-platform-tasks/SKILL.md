---
name: desredteam-platform-tasks
description: "在 DesRedTeam 平台侧发起、监控、取消渗透任务,以及并发与轮次纪律。当作业要跑在平台而非当前本地会话时加载。"
---

# DesRedTeam 平台任务编排 (Platform Task Orchestration)

DesRedTeam 平台(127.0.0.1:8080)是渗透任务的唯一执行入口(用户铁律: 打目标必须走
平台发起, CLI 只做编排/登记/核对)。本 skill 固化平台任务 API 用法、任务生命周期
判断、cancel 语义与并发纪律。落库规范见 `desforhermes` skill 的 SOP; 本 skill 只管
"任务怎么发、怎么知道它真在跑、怎么停"。

## When to Use

- 要向平台发起渗透任务(单个或 2-3 个站)
- 要判断平台任务是否真在跑 / 是否已结束 / 是否失败
- 要 cancel 多余任务或收尾清理
- 用户反馈"任务起太多了"需要立即收敛时

## Prerequisites

- 平台服务: `desredteam.exe --http` 在 127.0.0.1:8080(本地开发账号 admin 登录)
- 发起脚本: `scripts/platform_pentest.py`(本 skill 自带, 含 A线条件规则)
- 会话工作区: `C:\av\DesRedTeam-Source-All\desredteam\tmp\workspace\conversations\<convId>\`

## How to Run

```bash
python scripts/platform_pentest.py "目标1" "目标2"     # 最多 2-3 个, 见并发纪律
```

脚本流程: 登录 → POST /api/conversations 建会话 → POST /api/eino-agent/stream
推任务书(SSE, 每任务最多读 100s) → 打印 conv=xxx events=N ok=True。
**SSE 断开 ≠ 任务结束**: 任务在平台后台继续执行, 脚本退出后要按「监控」节查活跃。

## Quick Reference

### 平台 API

| 端点 | 用途 |
|------|------|
| POST /api/auth/login {username,password} | 拿 token(Authorization: Bearer) |
| POST /api/conversations {title} | 建会话, 返回 id/conversation_id |
| POST /api/eino-agent/stream {message, conversationId} | 推任务书(SSE 流) |
| GET /api/agent-loop/tasks | 任务列表(**残留不可信**, 见下) |
| GET /api/agent-loop/tasks/completed | 完成/失败列表(含 status: failed/running) |
| POST /api/agent-loop/cancel {"conversationId":"<完整UUID>"} | 取消任务 |

### 任务生命周期判断 (2026-08-12 实测, 纠正早期错误结论)

1. **GET /api/agent-loop/tasks 返回的列表是残留, 不代表活跃**: SSE 断开后任务
   不回收, 列表会一直显示 running, 即使任务早结束了。
2. **唯一可信的活跃判据 = 会话目录 mtime**:
   ```bash
   find tmp/workspace/conversations/ -maxdepth 1 -type d -newermt "5 minutes ago"
   ```
   有输出 = 任务真在跑; 无输出 = 已结束(无论 tasks 列表显示什么)。
3. **cancel 报"未找到正在执行的任务" ≠ 任务已结束**。最可能原因: conversationId
   传了截断前缀(如 24785da1-fb8)。**必须传完整 UUID**(tasks/completed 接口返回的
   完整值)。实测: 用截断前缀 cancel 10 个全报"未找到", 但 8/10 会话目录仍在写
   文件——任务根本没停。
4. **cancel 成功的标志**: 响应含 `"continueAfter":false` + conversationId。
5. **completed 接口 status=failed + 会话目录为空** = 任务启动即失败(疑似并发占满
   10/10 时新任务被拒), 要清槽后重发。

## Procedure

1. **查占用**: GET /api/agent-loop/tasks 数一下, 但**必须配合目录 mtime 判断真实
   活跃数**。占满 10 时不要发新任务, 先 cancel。
2. **发起**: `python scripts/platform_pentest.py <目标>` — 一次 ≤2-3 个目标。
3. **监控**: 等脚本退出后, 用目录 mtime 确认任务在跑; 每 2-3 分钟查一次
   pentrack 落库(资产/事实/漏洞计数增长 = 在推进)。
4. **收尾/纠偏**: 先全量 cancel(完整 UUID)→ 确认活跃目录归零或 ≤目标数 →
   再谈新任务。**绝不在占用未清时重发**。
5. **核对落库**: 平台 AI 自报 ≠ 事实, 按 project_id 抽查 pentrack 漏洞表,
   看 evidence 是否带真实响应与"[来源: finding 自动转换]"标注。

## Pitfalls

- ⚠️ **并发纪律(2026-08-12 用户两次纠正, 最高优先级)**: 实验/验证场景同时最多
  **2-3 个站**, 禁止一次发满 10 并发。用户纠正并发后**立即停发并 cancel 多余
  任务, 绝不在纠正后继续追加**(实测教训: 首批 10 并发 + 纠正后又发 3 个, 用户
  第二次不满才停)。收尾必须 cancel 多余任务, 不是口头承诺"不发了"。
- **A线条件规则(用户定)**: URL 资产(带端口/路径, 如 IP:port、domain:port、
  http://)→ 任务书跳过 A线, 直接 B线 chrome 验证; 只有裸 IP/多目标 IP/子域名
  才做 A线资产发现。脚本 `is_url_asset()` 已内置。
- **提示词模板 % 格式化坑**: 返回语句混用 `% target` 与 `+` 拼接会 TypeError
  (`%` 优先级高于 `+`, 只格式化最后一行)→ 已改为 `"目标: " + target + 拼接`。
  改脚本后必须先用 `python -c "import platform_pentest; print(len(platform_pentest.build_pentest_prompt('x')))"` 验证再发起。
- 平台并发上限 10: 批量发任务 429 "Too many concurrent runs"。
- 脚本硬编码本地开发账号密码(DesRedTeam@2026), 仅本地平台可用。

## Verification

- 发起后打印 `conv=<完整UUID> events>0 ok=True`(events=0 + TypeError = 脚本 bug)
- completed 接口显示任务 status + startedAt/completedAt
- cancel 后响应含 continueAfter=false
- pentrack 出现新项目(project_create 是任务第一步, 秒级可见)
