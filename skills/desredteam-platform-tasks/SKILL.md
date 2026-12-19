---
name: desredteam-platform-tasks
description: "在 PdsTz/DesRedTeam 平台侧发起、监控、取消渗透任务,以及并发与轮次纪律(Kali/Linux)。当作业要跑在平台而非当前本地会话时加载。"
---

# PdsTz/DesRedTeam 平台任务编排 (Platform Task Orchestration, Kali/Linux)

平台（`http://127.0.0.1:8787`，兼容 `:8080`）是渗透任务唯一执行入口（用户铁律：打目标必须走平台发起，CLI 只做编排/登记/核对）。落库规范见 `desforhermes` skill 的 SOP；本 skill 只管「任务怎么发、怎么知道它真在跑、怎么停」。

## When to Use
- 向平台发起渗透任务（单个或 2-3 个站）
- 判断平台任务是否真在跑 / 是否已结束 / 是否失败
- cancel 多余任务或收尾清理
- 用户反馈「任务起太多了」需要立即收敛

## Prerequisites
- 平台服务：`/root/Desktop/PdsTz/pdstz`（`bash scripts/start-linux.sh --daemon` 或 systemd），监听 `:8787`（兼容 `:8080`），健康检查 `curl -fsS http://127.0.0.1:8787/api/health`
- 数据库：PostgreSQL `127.0.0.1:5433`，库 `pdstz`（连接串 `PdsTz_PG_DSN`）
- 发起脚本：`scripts/platform_pentest.py`（若当前版本未保留，改用平台 API/前端发起）
- 任务工作区：`/root/Desktop/PdsTz/data/tasks/<taskId>`；会话记录在 PostgreSQL `conversations`/`messages` 表
- 登录账号来自本机配置/环境变量，不在 skill 中硬编码或展示明文密码

## How to Run
```bash
# 首选：平台 API / 前端发起，指定目标与策略
python3 scripts/platform_pentest.py "目标1" "目标2"   # 若脚本存在；最多 2-3 个, 见并发纪律
```
平台任务一般通过 `POST /api/tasks` 创建，任务详情 `GET /api/tasks/{id}`；会话接口为 `GET/POST /api/conversations`，消息发送/停止见 `/api/conversations/{id}/messages`、`/api/conversations/{id}/stop`。以当前后端实际路由为准（`server/server.go`）。

**SSE/流断开 ≠ 任务结束**：任务可能仍在后台执行；脚本退出后要按「监控」节确认活跃数与数据库/工作区进展。

## Quick Reference

### 平台 API（以 `server/server.go` 为准）
| 端点 | 用途 |
|------|------|
| `GET /api/health` | 服务健康检查 |
| `POST /api/tasks` / `GET /api/tasks` | 创建/列出任务 |
| `GET /api/tasks/{id}` | 查看单个任务状态 |
| `POST /api/tasks/control/batch` | 批量暂停/恢复/停止任务 |
| `GET /api/conversations` / `POST /api/conversations` | 列举/创建会话 |
| `GET /api/conversations/{id}/messages` | 读取会话消息/进度 |
| `POST /api/conversations/{id}/stop` | 停止会话对应任务 |

### 任务生命周期判断
1. **数据库状态为准**：通过 `GET /api/tasks/{id}` 或 `psql` 查询任务状态，不只看前端/SSE 是否断开。
2. **工作区进展**：`data/tasks/<taskId>` 的文件/产物更新、pentrack 资产/事实/漏洞计数增长 = 任务在推进。
3. 若接口显示 running 但长时间无工作区/落库进展，先查 `data/logs/` 与进程日志，再决定是否停止并重发。
4. **停止任务要确认结果**：调用 `/api/conversations/{id}/stop` 或 `/api/tasks/control/batch` 后复查任务状态和工作区是否停止写入。
5. 任务启动即失败时检查并发槽位、模型/工具依赖与数据库连接，不要盲目重复提交。

## Procedure
1. **查活跃占用**：`GET /api/tasks` 配合工作区/日志判断真实活跃任务数；已占满并发上限时不要发新任务，先停多余任务。
2. **发起**：一次 ≤2-3 个目标。
3. **监控**：每 2-3 分钟检查任务状态与 pentrack 落库计数；不要频繁重启平台。
4. **收尾/纠偏**：先停止多余任务并确认状态 → 再发新任务；绝不在占用未清时重发。
5. **核对落库**：平台 AI 自报 ≠ 事实，按 `project_id` 抽查 pentrack 漏洞/事实表，确认 evidence 带真实响应与来源标注。

## Pitfalls
- **并发纪律（最高优先级）**：实验/验证场景同时最多 **2-3 个站**，禁止一次发满 10 并发；用户纠正并发后立即停发并停止多余任务，绝不在纠正后继续追加。
- **A线条件规则**：URL 资产（带端口/路径，如 `IP:port`、`domain:port`、`http://`）跳过 A线，直接 B线/浏览器验证；裸 IP/多目标 IP/子域名才做 A线资产发现。
- **脚本格式化坑**：修改发起脚本后先用 `python3 -m py_compile` 与本地构建提示词验证，再发起任务。
- 并发上限 10 时批量提交会被拒（429 Too many concurrent runs）；先收敛占用。
- 认证信息从本地配置/环境变量读取，不写入脚本、日志或文档。

## Verification
- 发起后任务出现在 `GET /api/tasks`，状态正确推进
- 任务详情/消息接口有进度输出且工作区产生产物
- 停止接口调用后任务状态变为停止/结束，工作区不再增长
- pentrack 出现新项目或新增资产/事实/漏洞记录
