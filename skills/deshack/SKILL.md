---
name: deshack
description: "Des_Hack 渗透作战体系总纲:A线/B线管线、执行铁律、攻击方法论速查。渗透会话开局、或需要回查作战总纲与管线约定时加载。"
version: 1.0.0
author: Hermes Agent
license: MIT
platforms: [windows]
metadata:
  hermes:
    tags: [pentest, offensive-security, pipeline, api-extraction, workflow, b-line]
    category: security
---

# DesHack Skill

Des_Hack 是用户实战打磨的渗透作战体系: A线自动打点 + B线JS/API挖掘 + 浏览器手工三线并行。本技能固化自 CC 全部记忆(126 个记忆文件 + CLAUDE.md 铁律), 是 Hermes 在此环境执行渗透任务的作战手册。方法论见 `references/methodologies.md`, 实战案例手法见 `references/case-methodologies.md`, 全量记忆归档见 `C:\Users\test\AppData\Local\hermes\memories\deshack-cc-memory.md`(旧机器路径, 本机不存在, 方法论以本 skill + references 为准)。

## When to Use

- 拿到新目标(IP/域名/URL)需要走完整渗透管线
- API 提取、前端认证绕过、SQLi、Nday 利用、内网横向
- 渗透复盘或输出报告

## Prerequisites

- MCP 服务器(必须可用, 用 `hermes mcp list` 确认):
  - `workflow-pipeline` — B线/管线 (workflow_launch_b / workflow_check / workflow_harvest_bline / workflow_poll / workflow_status / workflow_plan / workflow_candidates)
  - `chrome` — 浏览器 (Edge 9222; 本机拉起见 edge-debug-browser skill: `msedge.exe --remote-debugging-port=9222 --user-data-dir=C:\Users\Administrator\.hermes-edge-debug`, 勿碰 `.claude\edge-profile`)
  - `pentrack` — 渗透知识库/项目数据记录
- 工具工作目录: `C:\baidunetdiskdownload\0628\toolkit\toolkit\`(旧机器路径, 本机不存在; 本机工具入口见 DRT便携迁移包 01-平台\tools\ 各 yaml + 06-MCP\desworkflow)
- CLI 统一入口: `des attack|scan|bline|status|check|poll|summary|plan|fuzz|brute|extract`
- FOFA key 在 `~/AppData/Local/hermes/.env` 的 `FOFA_API_KEY`; fofa.py 位于 skills/fofa-api/

## How to Run

新目标开局(标准流程, 不可跳序):

1. A线扫描: `ALine_Launcher.exe "目标"` 或 `workflow_scan_a`
2. B线异步启动(0阻塞): `workflow_launch_b urls=["<IP>:<PORT>", ...]`
3. 立即浏览器打(不等B线): chrome `navigate_page` → 判断应用类型 → 绑定对应 skill
4. 每次操作后查B线增量: `workflow_check mode=new`

## Quick Reference

### 核心铁律

1. **只看 200**: 接口先按状态码分组只测 200; 302 必须看 redirect_url(/Home/Login=需登录, /Error?aspxerrorpath=接口存在)
2. **参数先建基准**: 空请求 → 逐参数加 → 对比变化, 禁止猜参数名
3. **参数全量覆盖**: JSON 响应 18 个 key 就发 18 个, 嵌套数组逐个拆开发
4. **200 接口全量打勾**: 列清单逐条测, 不靠记忆
5. **批量 fuzz 发 Yakit**: create_web_fuzzer_tab 发到 Yakit UI
6. **完整日志**: 所有操作带时间戳/URL/参数/状态码/body, 输出到指定目录
7. **证据驱动**: 先找证据(JS/抓包/响应), 不凭经验猜
- **10秒超时**: 一切等待 ≤10s, 超时改异步 + 轮询
- **2分钟卡点**: 单点卡死即挂起换方向, 后台继续重试
- **5分钟爆破**: 验证码/密码最多 5 分钟(3组常用 → api_request.py 10组 → 不行标记进队列)
- **3个一组**: 浏览器/B线目标每次 3 个, 打完一组查增量再开下一组
- **CRUD只读**: 未授权接口禁 DELETE/UPDATE, 仅可 SELECT/遍历; INSERT 需必要且无危害
- **编码铁律**: 禁裸 open()(必须 encoding="utf-8", errors="replace"), 禁裸 python -c, tempdir 用 tempfile.gettempdir()
- **工具启动**: os.system('start "标题" 工具.exe 参数'), 禁 PowerShell Start-Process
- **JSON请求**: 用 `python api_request.py POST <url> --json '{...}'`, 禁 PowerShell curl -d
- **curl空体→浏览器fetch**: Go 后端反代对 curl 返回空体, 爆破必须在浏览器环境执行
- **保持忙碌**: 发起后台任务立即做别的事; 预计 >2min 的操作交子线程/子Agent
- **Agent只采不判**: 子Agent 返回原始数据, 不做敏感度分类, 每批 ≤180s

### MCP 工具映射

| 场景 | 工具 |
|------|------|
| A线扫描 | `workflow_scan_a` / ALine_Launcher.exe |
| B线启动 | `workflow_launch_b` (异步) |
| 查增量 | `workflow_check mode=new` |
| 收割产出 | `workflow_harvest_bline` |
| 轮询 | `workflow_poll` |
| 状态 | `workflow_status` |
| 攻击决策 | `workflow_plan` / `workflow_candidates` |
| 浏览器 | mcp__chrome__* (navigate_page/evaluate_script/take_snapshot) |
| 记录 | pentrack (asset_add / fact_add / vuln_add / report_generate) |

### 三线并行

- **A线(打点)**: fscan/ts 端口扫描 → URL提取 → spray目录爆破 → ehole指纹 → 筛200 → 分级candidates
- **B线(挖掘)**: fetch-js + route-scan + jjjjjjs (MCP异步) → feeder 收割路由/JS/API
- **手工(验证)**: Chrome MCP 交互 + Yakit MITM 被动扫描

## Procedure

1. **目标判断**: SPA(`#__nuxt` / `#app`+`__vue_app__`) vs MPA(内联 script>3, /Controller/Action) vs 纯后端(Flask 无前端 JS)
2. **SPA第一件事查 SourceMap**: 从 HTML script defer src 找 app.js 文件名, 检测 `.js.map` 可访问性
3. **A线**: 走完整轮子不手动分步(ip.txt → top1000 轮子自动串 ts→spray→ehole)
4. **B线**: workflow_launch_b 异步启动 → 立即开浏览器; 浏览器 3 个一组
5. **API提取**: JS 逐个文件下载(bash curl 可) → desapi 引擎提取(禁 grep, 五模式 apiPathFind_v2); MPA 提取 HTML 内联 script / form action / a href / data-*
6. **浏览器验证**: 每个攻击性操作绑定 skill(chrome-hack / vue-frontend-bypass / authbypass-authentication-flaws / web-brute-force / *injection), 禁止裸调
7. **卡住检查点**: 3组密码失败 / 全401/403 / 5min无新发现 → 先 `workflow_check` 再决定下一步
8. **深度利用组合拳(6检查点)**:
   - 泄露数据 → 挖管理凭据(passwordLevels/operationPermissions 类表)
   - openapi 全方法测试: GET通≠全通, 逐个试 POST/PUT/DELETE(写操作往往同样无认证)
   - 白区接口最值钱: douyin/* subscription/* ai/* 越权高发(第三方 token 代理)
   - 资源型接口双方向: 创建通了必须试销毁(双无认证=DoS双刃剑)
   - 附件/静态资源单独测鉴权: /api/uploads/* 高频漏鉴权
   - 前端活着后端挂也挖: 后端502别放弃, 前端 JS 挖完整 API 面 + 硬编码凭据
9. **升级追问链**: 泄露→凭据? 读→写? 写→接管? 接管→横向/RCE? 追到追不动为止
10. **报告**: 先确认模板(secreport.md), 截图必须 `![]()` 嵌入正文, 三格式输出 CSV/JSON/MD

## Pitfalls

- GBK 编码崩溃: 所有文件 IO 显式 utf-8; Windows 终端设 PYTHONIOENCODING=utf-8
- 合并多 JS 再分析 = 框架误判(3MB vendor 冲淡信号) → 必须逐个文件分析再汇总
- desapi 跑完必须读详细输出(API_PATH 列表/统计摘要/危险API), 不能只看总数
- vue_routes/react_routes 是前端路由不是后端 API, 直接请求全 404, 跳过不测
- 无认证 API 探测按 JS 中提取的 method 测(不只 GET); 需认证的带 Authorization header 测
- /tmp 在 Windows 不存在 → tempfile.gettempdir()
- PowerShell 5.1 不支持 `&&` → cmd.exe /c 包裹
- sqlmap: 本机未装(旧路径 `C:\Users\test\Downloads\sqlmap-master\...` 失效); 需要时先部署
- FOFA: 每查 ≤50 条(size 可调), 官方端点 fofa.info/api/v1/search/all

## Verification

- `workflow_status` 返回管线状态 JSON(证明 MCP 链路通)
- `hermes skills list` 中 deshack 可见且 enabled
- 本地记忆文件: 旧机器 `C:\Users\test\...deshack-cc-memory.md` 本机不存在; 铁律速查以本 skill 为准
