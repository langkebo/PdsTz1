---
name: desredteam-dev
description: "改 DesRedTeam 平台本体时用:Windows 编译、启动/停止/重启、日志体系、DesShell C2 集成、品牌与前端改造,以及历次踩坑速查。当要动 Go 源码或打包发布时加载。"
---

# SKILL: DesRedTeam 开发与部署 (Windows)

## 触发条件
用户要求部署/编译/开发/排障 DesRedTeam（原 CyberStrikeAI，AI 原生安全平台, Go + Gin + Eino + MCP），或集成 DesShell C2。

## 关键环境事实 (本机)
- 项目: `D:\app\desredteam\desredteam`（2026-08-07 目录已从 CyberStrikeAI-1.7.11 改名;品牌 DesRedTeam v1.0）
  ⚠️ 外层 `D:\app\desredteam\` 下还有原版 rar/zip 安装包（未改名,保留原样）
- Go 1.26.5 @ `D:\Program Files\Go` (旧 1.24.4 备份 `Go.1.24.4.bak`)
- gcc: w64devkit 16.1.0 @ `D:\app\w64devkit\w64devkit\bin` (已入用户 PATH)
- Python 3.12.8; venv 在项目 `venv\`
- 网络: GitHub 直连不通 → Clash 代理 `127.0.0.1:7897`; Go 模块 `GOPROXY=https://goproxy.cn,direct`
- **平台用 `--http` 启动**（HTTP 模式，非 --https！原因见 DesShell 集成节）
- DesShell C2: `E:\burp\Desshell\DesShell`，`desshell-server-standalone-new.exe -p 8095 -ap 8084 -t des-redteam-2026`（http 模式）

## 编译 (改 Go 代码后)
```
cd /d D:\app\desredteam\desredteam
set CGO_ENABLED=1
set GOPROXY=https://goproxy.cn,direct
go build -o cyberstrike-ai.exe cmd/server/main.go   # CGO 必需 (sqlite3), 无 gcc 会失败
```
- 编译用后台 bat + Start-Process，等 build*.log 出现 `EXITCODE` 行
- **模板/静态资源改动**：web/templates 由 `router.LoadHTMLGlob` **启动时加载**（改模板必须重启服务）；web/static 是磁盘实时读取（改 JS/CSS 刷新即生效）
- **Start-Process 带 RedirectStandardOutput 到已存在文件会挂起** → 启动服务用无重定向的 Start-Process（输出丢弃）

## 启动 / 重启 / 停止
```
taskkill /F /IM cyberstrike-ai.exe          # 停
Start-Process <exe> --http -WorkingDirectory <base> -WindowStyle Hidden   # 启动 (HTTP)
curl -s -o NUL -w "%{http_code}" http://127.0.0.1:8080/   # 验证 200
```
- admin 密码在 `D:\app\cyberstrike.log`（或浏览器 localStorage cyberstrike-auth）
- **密码兜底**: `cyberstrike-ai.exe --reset-admin-password` 交互式重置 admin 密码（main.go, 读隐藏输入, 交互终端跑）
- 服务重启后浏览器到 8080 连接池卡死（fetch 全 Failed）→ 重启 Edge 9222 实例

## 日志体系 (2026-08-06 优化落地)
- 两路日志: ①zap 结构化 JSON — config.yaml `log.output` (stdout/stderr/文件路径, 支持直接写文件,
  O_APPEND 无轮转) ②GIN 请求日志 + 启动 banner/admin初始密码 — gin.Default 直写 **os.Stdout**,
  与 zap 无关, 必须 shell 重定向才落盘
- **优化后配置**: `log.output: D:/app/cyberstrike.log` (zap 直写文件, 任何启动方式都有日志) +
  start-cyberstrike.bat 重定向 stdout/stderr → `D:\app\cyberstrike.access.log` (banner+GIN 分离,
  避免与 zap 混写一文件)
- **轮转**: 平台无内置轮转 → 静默看门狗 `~/AppData/Local/hermes/scripts/rotate_cyberstrike_logs.py`
  (50MB 阈值, 复制 .1 + truncate; zap O_APPEND 截断后继续从 0 追加保持小体积) + Hermes cron
  (job: cyberstrike日志轮转看门狗, every 6h, no_agent 静默)
- **噪音源**: 前端轮询(/api/agent-loop/tasks /api/notifications 每几秒)刷 GIN 行 → 已分流到 access.log
- 注意: 改 log.output 需重启生效; 重启会掉登录(内存 token) + 杀正在跑的 agent 任务
- 诊断时临时开 `log.level: debug` (zap verbose)

## DesShell C2 集成 (2026-08-06 落地)
- 入口: 平台 C2 子菜单 "DesShell 控制台" → iframe `http://127.0.0.1:8095/?token=des-redteam-2026`
- **免登录原理**: DesShell SPA 支持 URL token 初始化（`?token=` → 自动登录）；**仅 http 环境生效**（https 下 SPA 走 crypto.subtle 加密路径失败跳登录页）→ 所以平台 + DesShell 都跑 http
- **DesShell 双重认证都要改**（坑）: `server.go` 里 authMiddleware（无 /api 前缀路由）+ routeAPIRequest（/api/* 路由）各有一份 token 校验，**都加了"header 不匹配时回退 query token"**（前端加密存 token 带 header，代理/URL 注入明文 token 在 query——header 优先导致 401）
- DesShell 静态文件磁盘读取（www/ 可改 app.config.js 的 API URL）；改 DesShell 源码后重编译 `go build -o desshell-server-standalone-new.exe ./cmd/server`（纯 Go 快，**需先复制 clients/ → server/clients_embed/ 满足 go:embed**）
- DesShell 已加 `-cert/-key` 参数支持 HTTPS（备选，当前 http 模式未用）
- 平台保留 `/deshell/*` 反向代理（deshell_proxy.go，备选方案；SPA 在代理下 origin 敏感不调 API，弃用）

## 证书持久化 (2026-08-06)
- 原 InMemorySelfSigned 每次启动生成新证书 → 浏览器信任失效 + fetch 全挂
- 已改: 首次生成存 `data/selfsigned_cert.pem` + `selfsigned_key.pem`，重启复用（浏览器信任一次永久）
- 平台 --http 模式下证书不再使用，保留机制备用

## 品牌改造 (2026-08-06)
- 标题/登录/logo 文案: index.html + i18n en-US/zh-CN.json + chat.js(SVG水印) + settings.js(UA) + terminal.js + api-docs.html fallback + openapi.go title + main_server_tls.go CN
- logo: web/static/logo.png + favicon.ico ← DesShell\www\logo.png + favicon.ico
- 版本: config.yaml `version: "v1.0"`（页面 badge {{.Version}} 数据源）
- **保留** `window.CyberStrikeChatScroll` JS 标识符（跨文件引用，改会坏）

## 信息收集模块改造 (2026-08-06 落地, 模块=驾驶舱, 对话=引擎)

**架构**: 信息收集从资产子菜单独立为顶级菜单（assets 和 vulnerabilities 之间, 放大镜图标,
`data-require-permission-any="fofa:execute asset:read"`）。页面 page-info-collect 双 tab:
- **在线测绘**: 原 FOFA/ZoomEye/Quake/Shodan 四引擎查询（页面 + handler/fofa.go 后端代理 key）
- **被动收集**: infogather 工具说明 + JSON 粘贴→预览→导入资产库（复用 /api/assets/import,
  source 打标 icp/dns/fofa/infogather，资产库可按来源筛）

**AI 一键收集**（startInfoCollectTask, info-collect.js）: 用户从模块切入, 对话做执行引擎——
`setCurrentRole('信息收集')` 锁角色 → POST /api/conversations 建会话 → switchPage('chat')
+ loadConversation → 任务书注入 #chat-input 并触发发送（sendMessage 优先, 回退键盘 Enter）。
任务书按模式生成（full/owner/icp/supply/online 5 种），含授权范围声明 + 落库要求
（create_asset + upsert_project_fact）。

**三道锁保证"信息收集"语义**（防 AI 跑成渗透）:
1. roles/信息收集.yaml user_prompt 强化铁律（只收集不利用/被动优先/工具优先/边收边落库/结构化汇总）
2. setCurrentRole 代码锁 + **发送前二次锁定**（loadConversation 会重置角色选择!）
3. 任务书文本约束（AI 一开始就明确只收集）

**新工具 yaml**（enabled, 脚本复制到平台 recon/ 目录避开桌面中文路径）:
icp-scan（domain-icp-scan.ps1）、dns-enum（infogather_dns.ps1）、supply-chain-collect
（supply_chain_collect.py, 需 FOFA key）、xiaolanben-search（xiaolanben_search_helper.py）、
sg-code-search（sg_code_search.py）、quake-tool（infogather_quake.py）。
路径反斜杠在 yaml **双引里必须 `\\` 转义, 否则 \W 非法** → 直接用**单引号**包路径最稳。
工具列表接口是分页的: `/api/config/tools?page=1&page_size=100&include_external=false`。

## 浏览器启动方式固化 (2026-08-06 用户指定, 必须用具体 profile)

**为什么**: 默认用户态目录/临时 profile 会导致 ①扩展装不上(每次全新) ②登录态不持久
③小蓝本/FOFA 等站点每次都要重新登录。**必须用固定 profile 路径**:

- profile: `C:\Users\Administrator\chrome-mcp-test`（具体路径, 不用 Edge 默认用户态目录）
- chrome-devtools MCP args 标准(平台 config.yaml external_mcp.servers.chrome-devtools):
  ```
  [-y, chrome-devtools-mcp@latest,
   '--browser-url=http://localhost:9222',
   '--browser-path=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
   '--user-data-dir=C:\Users\Administrator\chrome-mcp-test',
   --category-extensions]
  ```
  `--category-extensions` 必须有(启用 install_extension/list_extensions);**不能带 --disable-extensions**。
- 手动启动浏览器(等价):
  ```
  Start-Process 'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe' -ArgumentList '--remote-debugging-port=9222','--user-data-dir=C:\Users\Administrator\chrome-mcp-test'
  ```
- 换 profile/重启浏览器时: 先按 CommandLine 过滤杀旧 Edge(`Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | ? {$_.CommandLine -match '9222'} | % {Stop-Process -Id $_.ProcessId -Force}`),
  否则新参数不生效(9222 被旧实例占着)
- 装插件: 打开 edge://extensions/ 开发者模式 → 加载已解压 → 确认插件 Enabled
- ⚠️ **新 profile 首启无平台登录态** (localStorage 空): 打开平台页后需登录一次
  (admin 密码), 否则 apiFetch 401 后前端卡住(表现为"查询很慢/超时", 平台本身正常)

## 开发快速索引
- 路由: `internal/app/app.go` registerRoutes (gin); Handler `internal/handler/`
- 前端: `web/templates/index.html` + `web/static/js/`（模板重启生效, static 即时）
- 工具 YAML: `tools/`; 角色 `roles/`; Skills `skills/`
- 完整 Windows 实战文档: 项目 `docs/zh-CN/windows-dev-guide.md`

## 开源版发布包(2026-08-08)
- 打包脚本: 源码根 build_opensrc.py(可重复打包)
- 发布包: D:\app\desredteam\DesRedTeam-OpenSource.zip(491MB, 解压即用)
- 结构: desredteam(源码4760文件+编译exe 88MB)/ desshell(仅exe)/ gsl5(jar+license+profile+jre8)/ toolchain(Go+GCC+Node)/ DEPLOY.md+start_all.bat
- A线精简: tools/opensrc/a_scan.py(纯标准库: fscan默认端口~140 + Web指纹 + 54路由探测), 实测通过
- 铁律skill: skills/opensrc-recon(SKILL.md) — curl默认60s超时, >60s异步, 浏览器首选渗透验证
- 验证: zip全新解压→三服务全绿(9123/8095+8084/8080)→MCP 2/2→C2桥接→skills 127项, 报告见 VERIFY.md
- 打包坑: vendor/data别剪(go:generate); license/profile在源码上一级; config密钥行级清理(勿正则全量); jre8 classes.jsa杀软锁(排除); 先停发布服务再打包; 编译顺序=工具链→编译→zip
- 开源版移除: des-chrome skill(备份 staging/backup_des-chrome_skill)/ workflow-pipeline MCP / 强制技能注入(forced_skills.go清空)
- DesShell策略: 只发exe免费, 不包更新; 平台des_shell段config驱动(enabled+url+token), 无激活机制
- ⚠️ 端口冲突坑(2026-08-08 C2不上线真因): DesShell standalone **默认面板端口=8080**! 不带 -p 启动会抢平台端口→平台起不来→看着像C2无法上线。必须显式 `-a 0.0.0.0 -p 8095 -ap 8084 -t <token>`; 排查=netstat+tasklist /FI "PID eq" 核对端口归属

## 踩坑速查
0. **vendor 快照残缺编译报 "pattern data/children: no matching files found" (2026-08-12)**: 快照/备份源码的
   vendor/ 若被剪过, golang.org/x/net/publicsuffix 的 go:embed 数据(data/text,nodes,children)会缺失,
   go build 直接失败(错误只有这一行, 无其他线索)。**修复 = 从 goproxy.cn 拉对应版本 zip 精准补回**:
   `https://goproxy.cn/golang.org/x/net/@v/v0.35.0.zip`(版本以 vendor/modules.txt 为准) → 解压
   `golang.org/x/net@v0.35.0/publicsuffix/data/` 三个文件到 `vendor/golang.org/x/net/publicsuffix/data/`,
   无需重拉全量依赖。验证用 `go version desredteam.exe` 输出 go1.26.5 即编译成功。
1. GitHub 下载 404/超时 → Clash 代理 `-x http://127.0.0.1:7897`
2. winget/WinLibs 失败 → w64devkit zip (bin 在 ...\w64devkit\w64devkit\bin)
3. USTC/TUNA 镜像 403 → 官方源或带 UA
4. setx PATH 超 1024 截断 → reg query 先查长度
5. PowerShell Start-Process 重定向挂起 → 无重定向启动; tasklist/netstat 验证
6. 服务重启后 Edge 连接池卡死 → 重启浏览器 9222 实例
7. C2 payload 下载 :id 只收纯文件名 (beacon_ 开头, 禁 / \ ..) → 用 download_name 拼 URL (c2_tools.go 已修)
8. **exec/execute Windows 修复链** (4 轮迭代, 最终=临时 bat 方案):
   - 症状: /bin/sh not found → echo hello 都失败 → 嵌套引号 SyntaxError → 并发 exec 偶发失败
   - 修复: a) shell_execute_stream.go 64/124 /bin/sh → 平台判断 b) executor.go resolveShell(Windows→cmd)+6处 -c→resolveShellArg c) shell_noninteractive.go PrependNonInteractiveStdinRedirect/Exports 加 Windows 短路(注入 exec </dev/null/export 必崩) d) shell_background_io.go RedirectBackgroundJobStdio Windows 短路 e) buildShellCmd: 写临时 bat 执行(@echo off+命令+exit /b 0, %TEMP%\cs_exec_bats\, 只清 1 分钟前旧文件防并发互删)
   - 教训: cmd /c 嵌套引号必炸(Go 转义+cmd 剥引号)→走 bat; stdin 喂 cmd 带 banner 污染; bat 里 del %~f0 报"找不到批处理文件"; 全量清空 bat 目录并发互删
9. **原生 Linux 工具已批量禁用**: tools/*.yaml 除 exec 外全 enabled:false (75 个); http-framework-test 也禁用(python -c 60KB 超 8191 命令行); 重放用浏览器 fetch; config.yaml 白名单已移除 http-framework-test
10. **workflow-pipeline MCP 修复**: mcp_server.py `_sanitize()` 对裸 IP(无 scheme) urlparse hostname=None → None.replace 崩; 已加回退。改 mcp_server.py 需重启 CSAI (stdio 重连加载)
11. **平台 skill 命名规则**: 只允许小写字母/数字/连字符 (validate.go), 下划线名被静默跳过 (des_chrome→des-chrome); SKILL.md 磁盘实时读取即时生效
12. **外部 MCP 接入**: PUT /api/external-mcp/:name + POST /start 自动持久化; chrome-devtools-mcp: command=D:/app/nodejs/npx.cmd args=[-y, chrome-devtools-mcp@latest, --browser-url=http://localhost:9222, --browser-path=<Edge>, --category-extensions], 34 工具; **工具名 `<注册名>__<工具>` 双下划线**
12b. **chrome-devtools-mcp 参数互斥 (源码实锤)**: `--user-data-dir` 与 `--browser-url` yargs 互斥
    (同时传 MCP 起不来)。**`--browser-path` 是无效参数!** chrome-devtools-mcp 的正确 flag 是
    `--executable-path`(-e) — 传 --browser-path 会被 yargs 静默忽略 → puppeteer 走默认 channel
    拉起 **Google Chrome** 而非 Edge (2026-08-06 实测: 平台 AI 浏览器一度是 Chrome, UA 指纹确认)。
    平台侧正确姿势 = 自启模式 + **独立** profile + **--executable-path**:
    `--executable-path=C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe
    --user-data-dir=C:\Users\Administrator\chrome-mcp-platform` (不带 browser-url)。
    别跟手动 9222 Edge 共用 profile, 否则 "The browser is already running" → MCP connected 但
    浏览器操作全挂 (stats 看不出异常)。自启浏览器走 pipe 连接(不用调试端口, 与内置浏览器 9222
    不冲突), **懒加载**且任务结束后窗口保持打开(仅 MCP 重启时 closeBrowser 关闭)。
    新 profile 首次要在弹出的窗口里登录小蓝本/FOFA 一次。
12c. **外部 MCP 改配置的坑 (external_manager.go 源码实锤)**: PUT /api/external-mcp/<name> 
    (AddOrUpdateConfig) 在 external_mcp_enable=true 时**会自动异步 connectClient 并拉起进程链**;
    再 POST /start 会因竞态(前一条还在 connecting)再拉一条 → 出现两条重复链(一条孤儿杀不掉)。
    **正确姿势: 只 PUT, 不 POST /start**; 改完等几秒验证 stats connected + 平台侧只有一条 cmd 链。
    DELETE 会把配置和客户端一起删(config 没了), 且有时杀不干净子链 → 手动 taskkill /F /T /PID 补杀。
13. **AI 行为引导 (Windows)**: AI 训练知识默认 bash/nmap → exec.yaml description + attack-surface-recon/des-chrome SKILL.md 顶部加"本机 Windows"硬规则 (cmd 语法/& 分隔/无 python3/head/扫描一律 workflow_scan_a); des-chrome 1.9 映射表有完整替换清单
14. **curl -w "%{http_code}" 在 cmd 里 % 要转义 %%**（for 循环里 %p 同理）
15. **静态资源版本号缓存坑**: index.html 里 js/css 引用带 `?v=xxx`；改 js/css 必须同步更新版本号,
    否则浏览器永远用旧资源（location.reload 都绕不过, 只有 URL 变化才强制重拉）。
    改完模板/版本号后, 浏览器用 `/?nc=<时间戳>#page` 导航强制拿新文档
    ⚠️ `?nc=` 是开发期绕缓存 hack, 给用户汇报一律干净 hash URL (用户明确不喜欢)
16. **index.html 是模板启动时加载**（LoadHTMLGlob）: 改完必须重启服务, 不重启=白改!
    用户看到"改坏了"常常其实是旧模板还在跑
17. **div 嵌套坑**: 改 page 结构时一个多余的 `</div>` 会把 content-area 提前关闭,
    后续所有 page 漏到 main-layout 层（症状: 中间空一大块 / C2 等后面页面错位）。
    验证: 浏览器 `document.querySelectorAll('.page')` 的 parentElement 必须全是 content-area
18. **setCurrentRole 时序坑**: loadConversation/切页会重置角色选择 → 锁角色要在发送消息前二次执行
19. **改前端流程验证**: 改完用浏览器 DOM 断言（菜单项/页面容器父级/函数存在性）+ apiFetch
    （页面上下文带 token, 裸 fetch/curl 会 401 或被本机 Burp 代理劫持 127.0.0.1:8080）
20. **供应链页面 (supply-chain) 开发要点 (2026-08-07 落地, 信息收集模块配套)**:
    - 数据模型: 公司=fact(category=company, fact_key=`company/<cid>`, body=工商信息JSON),
      持股=fact-edge(edge_type=`contains` 母→子), 融资/邮箱/ICP 各自 category 的 fact
    - **fact_key 不允许冒号**(仅字母数字 . _ / - 且字母数字开头, `company:xxx` 必 400)
    - **fact-graph API 节点不含 body 字段**(只有 id/fact_key/category/label/summary/confidence/
      type/pinned) → 前端需另拉 `/api/projects/:id/facts` 按 fact_key 合并详情
    - 页面注册三处: ①index.html 菜单 nav-item ②page div ③router.js **两处白名单**
      (initRouter ~84 行 + hashchange ~582 行, 漏了 hash 被 fallback 跳走/不渲染)
    - 静态资源缓存坑: JS 无版本号会被浏览器缓存(即使服务器已改) → 改 JS 必须 bump 模板里
      `?v=` 版本号; 验证时导航用 `/?nc=<时间戳>#page` 强制新文档(裸 #hash 会用缓存 HTML)
    ⚠️ 同上: `?nc=` 仅开发期用, 用户侧一律干净 hash URL
    - 页面用动态注入 CSS(injectStyle)避免改 style.css; apiFetch 是全局带 token 的封装
    - assets Update API 绑定整个 Asset 结构, 只传 tags 会 400 "资产目标不能为空"(需带 domain/host/ip)
21. **供应链完整数据流 (收集→落库→展示, 2026-08-07 打通)**: AI 按平台 skill `xiaolanben-equity`
    (已含落库规范节) 收集 → 公司=facts(company/<cid>) + 持股=edges(contains) + 融资/邮箱/ICP=facts
    + 域名=assets → 供应链页面(web/static/js/supply-chain.js) 从 fact-graph 渲染。
    完整开发文档: 项目 `docs/zh-CN/supply-chain-module.md`; 日志优化见「日志体系」节;
    浏览器链修复见 #12b/#12c。AI 收集前**必须先绑项目**否则落库 403("当前对话未绑定项目")。
22. **供应链收集 ≠ 股权穿透 (用户明确, 2026-08-07)**: 餐饮集团语境下"供应链"指**供应链类子孙公司**
    (如<客户集团>旗下<子公司>×8) 及其供应商/关联方资产, 不是股权递归! 两条收集路线:
    a) **供应链收集**(supply-chain-collect 工具): FOFA 证书反查 cert="<target>" → 供应链域名/IP →
       子域名/端口 → xlsx; 需 FOFA key(config.yaml fofa.api_key / FOFA_API_KEY); B 路=WebSearch
       搜"<公司名> 供应商/服务商" 补供应链公司官网/资产
    b) **股权穿透**(xiaolanben-equity skill): 小蓝本递归对外投资 ≥51% 控股 → 子孙公司
    - <客户集团>实测: <子公司>8家均无独立官网(仅公众号「<客户集团>供应链优学堂」), 供应链数字化资产=
      <客户域名> 域 10+ 子域(供应商协同门户 vysccp/ESP平台 esp/DCPS/cps-api 等, IP 14.103.3.x)
    - 落库时 AI 易建坏边(引用不存在的 fact_key 如 target/primary_domain) → graph 生成 category=
      "missing" 占位节点污染页面 → 落库规范里禁止引用未创建的 fact_key
23. **双页面拆分 (2026-08-07)**: 「股权穿透」= 原 supply-chain 页(子孙公司树+融资/邮箱/ICP+
    finding/infra 区块, 仅改菜单/标题文字); 「供应链」= 新 supply-network.js 页(供应链公司网格
    =company facts 名称含 供应链/供应/物流 自动识别 + 资产按主域名集群分组可视化 + 供应链事实)。
    router.js 注册 supply-network 三处; supply-network.js 版本 20260807-3。
    - **公司卡片域名展示**: body.website / domains / websites 字段 → 域名 chip（根公司已显示
      <客户域名>; 子公司落库时 body 存 domains 数组即自动显示）
    - **[object Object] 渲染坑**: AI 落库 body 里 list/resolved 等是**对象数组**（如
      contacts list=[{email,remark}], infra/dns-ips resolved=[{domain,ips}]）→ 渲染前必须按
      typeof 分支: 对象取 email/domain/url/name 字段, 数组递归; 纯字符串才直接 esc。
      教训: 事实 body 结构不可控(AI 自由发挥), 前端渲染必须防御式
    - 邮箱备注显示: contacts 对象元素带 remark → chip 显示 "邮箱 (备注)"
24. **parseBody 兼容坑**: AI 用 upsert_project_fact 落库时平台自动在 body 尾部追加
    "\n## 关联\n- 结构化关系边(自动同步)..." → JSON.parse 失败详情全空 → parseBody 需
    `raw.match(/\{[\s\S]*\}/)` 提取 JSON 部分再 parse (supply-chain.js + supply-network.js 都已兼容)
25. **admin 密码登录 + 自动注入 (2026-08-07 起平台重启不再麻烦用户)**: 
    POST /api/auth/login {username:admin, password:"vr-hP3or2kfTscAtMsjrxVxq"} → 响应 {token,
    expires_at, permissions, roles, scope, user}; 组装 auth.js 的 AUTH_STORAGE_KEY('cyberstrike-auth')
    JSON {token,expiresAt,user,roles,permissions,scope} 用 chrome evaluate_script 写入 localStorage
    (evaluate_script 的 args 只能传元素 UID, 任意字符串要内嵌进 function 字面量; 必须是箭头函数
    不能 IIFE) → 刷新即自动登录
26. **C2 载荷与监听不一致根因 (2026-08-07 修复)**: `detectExternalIP()`(payload_builder.go)原实现
    返回第一个非 loopback IPv4 → 本机网卡顺序 VMware VMnet8(<IP>)/VMnet1(<IP>)
    排在 WLAN(<IP>)前 → 0.0.0.0 绑定的监听器生成 oneliner 指向虚拟网卡 IP, 载荷必连不上。
    已修: 跳过 vmnet/vmware/virtualbox/vethernet/wsl/tun/tap/ppp/vpn 虚拟网卡, 优先 wlan/wifi/ethernet;
    无真实网卡才 fallback。**监听器绑 0.0.0.0 时生成载荷前先测 oneliner 的 host 字段**。
27. **C2 监听器"端口被占用"但端口实际空闲**: error 状态是历史启动失败的遗留(端口当时被占),
    不会自动恢复(只有 status=running 会被 RestoreRunningListeners 拉起)。修复: c2.js error 状态
    显示「↻ 重启」按钮(调 startListener)而非「停止」, 卡片展示 lastError 原因行(.c2-listener-error
    样式在 c2.css)。手动重启验证: 端口空闲时 start 接口直接成功。
28. **router.js 白名单漏页面 = hash 直达被 fallback 回 dashboard** (deshell-console 也漏过):
    两处白名单数组(initRouter ~2686 行 + hashchange ~20353 行)必须同步补, 否则点菜单 switchPage
    正常但 URL 直达 #page 被跳走。c2.js 裸引用无版本号 → 改完必须给 index.html 的
    `<script src="/static/js/c2.js">` 加 ?v= 否则浏览器用缓存旧 JS。
29. **平台 C2 已整体切换为 DesShell 桥接 (2026-08-07, 用户明确"不需要原来的 C2")**:
    - 平台内置 C2 菜单(监听器/会话/任务/Payload/事件/流量伪装)已从 index.html 移除,
      C2 侧栏项现在直接 switchPage('deshell-console') 进 iframe(http://127.0.0.1:8095/?token=...)
    - dashboard 的 C2 卡片统计不再调 /api/c2/listeners|sessions|tasks, 改为 GET /api/c2/deshell-stats
      (internal/app/deshell_proxy.go 的 registerDeshellStats + fetchDeshellStats, 2s 超时转发
      DesShell /api/listener/list + /api/client/list, 返回 listeners_running/clients_online/listener_desc)
    - **坑**: protected 路由受 RBACMiddlewareWithDenyHook 的 permissionForRequest 映射约束,
      新路由必须落在已有前缀(如 /c2 → crudPermission c2:read), 用 /deshell/stats 这种新前缀
      会 403 "未配置访问权限" 即使加了 security.RequirePermission(c2:read) 也无效(中间件先拦)。
      正确做法: 路由挂 /c2/deshell-stats 前缀。
    - dashboard.js 无版本号裸引用 → 改完需加 ?v= 并重启服务(模板), 否则浏览器缓存旧 JS
      (实测会话数一直显示 0 就是缓存了旧 dashboard.js)
    - 改动文件: index.html(菜单+dashboard卡片onclick→deshell-console+i18n文案)、dashboard.js
      (Promise.all 解构 c2ListenersRes,c2SessionsRes,c2TasksRes→单 deshellStatsRes, 注意 fetch 数组
      与解构变量数必须同步否则后面 projectSummaryRes 全错位!)、deshell_proxy.go、app.go
    - **最终方案确认 (用户拍板"就这样吧")**: 保持一刀切——C2 菜单直接进 DesShell 控制台 iframe,
      平台侧不再有 C2 分类页(监听器/会话/任务/Payload/事件/流量伪装)。c2.js 仍被加载但无入口。
30. **改 index.html 模板必须浏览器验证 DOM, 不能只 curl 看 200 (2026-08-07 血泪教训)**:    菜单替换用字符串 find 截断时, 少截一个 </div> 会导致残留多余闭合标签 → div 配平破坏
    (<div> 1687 vs </div> 1689), 侧边栏后续菜单全部错位, 用户看到"前端全没了"。
    - 验证三步: ①curl 200 只是最低门槛 ②Python count('<div')==count('</div>') 配平
      ③chrome MCP evaluate_script 断言: .nav-item 数量、所有 page-* 容器存在、
      .content-area 存在、点击 C2 菜单后 activePage==page-deshell-console
    - 每次改完 index.html 后必须重启平台(模板启动时加载)再浏览器验证, 缺一不可。
31. **全项目改名 "人机协同"→"AI围栏" + 目录 CyberStrikeAI→desredteam (2026-08-07 落地)**:
    - 文案: 全项目(排除 tmp/备份)替换"人机协同"→"AI围栏" (i18n zh-CN 17处/en-US "Human-in-the-loop"→"AI Guardrail"、
      index.html 11处、Go 日志/审计提示词等); 顺手清品牌残留 CyberStrikeAI→DesRedTeam
      (config.yaml 注释+审计 Agent 提示词+internal Go 源码 UA/系统提示词等 79 文件)
    - **保留不动**: `window.CyberStrikeChatScroll` JS 标识符、plugins/ + mcp-servers/ 独立子项目、
      外层 rar/zip 原版安装包。
    - **GitHub 链接已删 (2026-08-07 用户要求)**: index.html 头部 GitHub 按钮 + i18n header.github
      + README/README_CN 的 git clone 行全清; 页面验证 githubLinksCount=0
    - 目录: `D:\app\CyberStrikeAI-1.7.11\CyberStrikeAI-1.7.11` → `D:\app\desredteam\desredteam` (两层都改)
    - **改名被拒坑**: 遗留 icp-scan powershell 进程锁目录 (WinError 5) → `Get-CimInstance Win32_Process`
      查 CommandLine 含旧路径进程 → taskkill /F /T /PID; 仍有锁时用 PowerShell `Move-Item -Force` 兜底
    - 外部引用同步: D:\app\build*.bat×14 + start-cyberstrike.bat (cd 路径) + Hermes skills
      (desredteam-dev / pentest-batch-techniques references / windows-dev-toolchain) 全部替换
    - 改 Go 源码文案后**必须重编译** exe (build.bat, EXITCODE 0) 再重启, 页面才显示新文案

## 31b. 环境配置脚本 (2026-08-07 交付, 用户痛点"配 key 折磨"终结)
- `D:\app\desredteam\desredteam\setup-env.ps1` (UTF-8 BOM, PS5.1 兼容, 中文正常)
- **Python 等价版**: `D:\app\desredteam\desredteam\setup_env.py` (纯标准库, 零依赖,
  中文注释详尽, 给 Python 背景学员看; 功能完全等价: --show / --check / --key [--value|--clear] / 无参=向导)
- 功能: 交互向导录入 key → 写**用户级环境变量** (DEEPSEEK_API_KEY 必填 / FOFA/ZOOMEYE/
  QUAKE/SHODAN 可选, 平台读取优先级 env > config.yaml, 走 env 不落盘) + gsl5 Bearer
  token 写 config.yaml (**写入前自动备份 config.yaml.setup-env.bak-<时间戳>**)
- 用法: 无参=向导; `-Show` 脱敏状态面板; `-CheckOnly` 环境自检(文件/工具链/端口/
  browser profile); `-Key <名> -Value <v>` 单 key 设置; `-Key <名> -Clear` 清除;
  GSL5_TOKEN 也走 -Key 模式
- 自检要点: 端口 8080(平台)/8095(DesShell)/9123(gsl5), profile=C:\Users\Administrator\chrome-mcp-platform
- 密钥现状(2026-08-07 实测): 完整 AI key 在用户环境变量 DEEPSEEK_API_KEY(config.yaml
  及所有 .bak 里都是截断样 sk-78f...daf7, 平台靠 env 跑); FOFA/Quake/Shodan/ZoomEye
  均未配; gsl5 token 完整明文在 config.yaml(迁移会带走, 属泄露面)

## 31c. 品牌标识符清理 + 便携版打包 (2026-08-07 落地)
- **agent 名去前缀**: cyberstrike-eino-single→eino-single (eino_single_runner.go 常量,
  einoAgent=OrchestratorName 标识); cyberstrike-deep→deep / cyberstrike-supervisor→supervisor /
  cyberstrike-plan-execute→plan-execute (agents/*.md id + runner.go fallback + markdown.go
  sanitizeEinoAgentID); cyberstrike-summarization→summarization (eino_summarize.go 临时目录);
  cyberstrike-chat-agent-mode→chat-agent-mode (chat.js/webshell.js localStorage)
- **module 路径**: go.mod `module cyberstrike-ai`→`module desredteam`, 全部 .go import
  `"cyberstrike-ai/`→`"desredteam/"` (20000+ 处, 批量替换后重编译)
- **exe 名**: 编译输出 **desredteam.exe** (88MB, 用户指定; 旧 cyberstrike-ai.exe 停用不删);
  main.go 提示文本/run.sh/upgrade.sh BINARY_NAME/README/docs/setup 脚本全部同步
- **保留不动** (破坏性标识符): window.CyberStrikeChatScroll 系列、cyberstrike-auth/theme/
  chat-draft/chat-ai-channel/reasoning-* 等 localStorage 键、cyberstrike_workflow_* 内部 key、
  CYBERSTRIKE_HTTPS 环境变量、cyberstrikeai-burp/browser-extension 子项目产物名、
  mcp-servers/plugins 内 README 引用、日志名 cyberstrike.log (config.yaml log.output)
- **便携包**: `D:\app\desredteam\DesRedTeam-Portable-20260807.zip` (43MB/420文件) =
  exe + config(.example) + web/tools/roles/skills/agents/recon/knowledge_base/docs/images +
  plugins/mcp-servers + setup-env* + init.* + MIGRATE.md, data/ 为空(首次启动自动建库 788KB 实测)
- **init.py / init.ps1** (便携根): 无参=一键(建目录→自检→启动→验证8080); --check/--start/
  --stop/--restart/--fix-config(修 log.output 等旧机绝对路径, 改前备份)/--with-data(数据迁移说明)
- **MIGRATE.md**: 三步启动 + 安全必做(改admin密码/gsl5 token/AI key走env) + 带数据迁移四件套
  (conversations.db+-wal+-shm+conversation_artifacts) + FAQ + 第七章 MCP/Skills 安装
- **Skills/MCP 机制澄清 (2026-08-07)**: 平台 Skills/tools/roles/agents = 目录即注册
  (skills_dir 启动扫描, SKILL.md 磁盘实时读取, 解压即用零安装); 外部 MCP ≠ 打包文件,
  是外部进程/服务 (config.yaml external_mcp.servers → ExternalMCPManager.LoadConfigs 启动连接)。
  便携包三 MCP 依赖: workflow-pipeline(旧机绝对路径 python 脚本) / chrome-devtools(node+npx+Edge) /
  gsl5(本地 9123 服务)。mcp-servers/ 是 Claude Code 子项目(pent_claude_agent/reverse_shell,
  非平台 MCP), plugins/ 是浏览器/Burp 插件源码
- **build_portable.py 打包脚本 (2026-08-07)**: `python build_portable.py` 一键重打便携包 +
  自动验证。**路径便携化** (目标机路径全不同, 打包时必须重写): tools/*.yaml 的
  venv\Scripts\python.exe→python(PATH)、powershell.exe 全路径→powershell、recon\ 脚本→包内
  相对 (正则 `D:[\\/]{1,2}app[\\/]{1,2}desredteam[\\/]{1,2}...` 匹配单/双反斜杠变体,
  YAML 转义坑: args 里是 `\\` 双反斜杠, 字符串 replace 匹配不上, 必须正则);
  config.yaml: log.output→logs/desredteam.log、MCP args 旧路径→mcp_server.py(包根)、
  npx.cmd→npx、profile→C:\Users\<用户名>\chrome-mcp-platform、三个 MCP 全置 enable=false;
  skills/xiaolanben-equity 路径→包内相对。验证: 解压扫描旧机路径残留 0 + init --check/
  --setup-mcp。豁免清单(不算残留): docs/MIGRATE.md/README、init.py 检测正则、
  skills/des-chrome/(依赖 Hermes 侧文件, 外部依赖)
- **init.py --setup-mcp [--disable-broken]**: 解析 config.yaml external_mcp.servers 内联映射
  (平衡大括号扫描, 注意跳过 seg 内 headers:{...} 防误识别), 逐个检测: stdio=command 在 PATH +
  args 绝对脚本存在; http=urlopen(HTTPError 4xx 也算可达, MCP streamable http 对 GET 回 401/405 属正常);
  不可用且 enable=true 时 --disable-broken 置 false(备份 config.yaml.mcp.bak-<ts>)
- 编译命令: `go build -o desredteam.exe cmd/server/main.go` (CGO_ENABLED=1, w64devkit gcc,
  GOPROXY=goproxy.cn; 后台 bat + 轮询 build_portable.log EXITCODE)

## 31d. 强制技能注入 (2026-08-07, 解决"AI 不按 skills 做")
- **根因**: 平台 skills/ 走 Eino ADK 渐进式披露 (multi_agent.eino_skills) —— 模型必须主动调
  `skill` 工具才把 SKILL.md 加载进上下文, AI 不调就看不到 → 自定义技能(des-chrome 等)形同虚设
- **方案**: 新增 `internal/agent/forced_skills.go` — `BuildForcedSkillDirectives(baseDir)`
  从 baseDir/skills/<name>/SKILL.md 提取核心指令段拼进系统提示词 (每轮强制可见)。
  注入点 = `Agent.EinoSingleAgentSystemInstruction()` (agent.go return 前, 单代理唯一出口,
  eino_single_runner.go:177 调用; system_prompt_path 文件覆盖后也会追加, 双保险)
- **提取规则** (extractSkillCore switch): des-chrome = 头部(# SKILL: 到第一个 \n## 前,
  含 AI LOAD INSTRUCTION) + 1.9 工具替换映射表(## 1.9 到 ## 2. 前, workflow A线/B线强制
  映射 + Windows exec 语法)。实测注入块 3583 字符 (42KB 全量不可接受, 只取关键段)
- **扩展**: forcedSkills 列表加目录名 + extractSkillCore 加 case; 改完重编译
- **多代理**: agents/orchestrator.md 尾部追加「平台强制技能」段(Deep 主代理; 文本改动,
  重启生效); orchestrator-plan-execute/supervisor 如需同样追加
- 验证: go run 临时 main 调 BuildForcedSkillDirectives 打印注入块 (internal 包同 module 可导入);
  exe 二进制只含 head/tail 常量与 skill 名 (SKILL.md 内容运行时读, 不在二进制)

## 31e. 异步并发修复 (2026-08-07, 用户反馈"exec 卡 5 分钟/无并发")
- **症状**: supervisor 主代理调 exec 后 21:40:49→21:45:49 无任何动作, 才返回"后台执行中"
  (wait_timeout: 5m0s); 21:45:51 起 wait_tool_execution 轮询+2-7s/轮正常 —— 机制健全, 首轮等待过长
- **根因**: config `agent.tool_wait_timeout_seconds: 300` (工具本轮同步等待上限) → 单工具阻塞主代理
  5 分钟, ReAct 期间无法并发
- **修复**: ①config 300→**60** (超时快速转后台返回 execution_id) ②agents/orchestrator*.md×3 追加
  「异步并发铁律」: 提交即继续/并行推进/统一 wait_tool_execution(60s)轮询/单轮单工具但轮间不等/
  禁止干等; ③重启生效
- **平台并发机制**: 工具超时返回 execution_id → 模型下一轮可继续其他工具 (异步并发),
  wait_tool_execution/get_tool_execution/cancel_tool_execution (execution_control_tools.go) 管理;
  tool_search 对 supervisor/deep 主代理已激活 (eino_middleware.go:199 条件 ToolSearchEnable &&
  len(tools)>=minTools; runner.go:347 挂载)
- **日志定位法**: D:/app/cyberstrike.log grep `eino model input estimated` (phase/input_tokens/
  messages/tools) + `tool_search_middleware` 字段看是否激活; 两次 input estimated 间隔 = 工具阻塞时长

## 31f. DesShell 桥接 iframe 内网 IP 注入 (2026-08-07, 用户反馈"桥接下 payload 无法上线内网主机")
- **根因链**: 平台 C2 菜单 iframe 写死 `src="http://127.0.0.1:8095/?token=..."` → DesShell
  生成页 www/nps_shellcode.html 的 autoFillServer() (286-301 行) **只在 location.hostname 非
  loopback 时自动填 server 字段** (`if (host !== '127.0.0.1' && ...) serverEl.value = host`)
  → 桥接下 server 空/127.0.0.1 → 内网主机 beacon 回连自己 loopback, 永远上不了线;
  直接访问 `http://<内网IP>:8095/` 时 hostname=内网IP → 自动填 → 正常 (与用户现象一致)
- **修复**: ①payload_builder.go 加导出包装 `DetectExternalIP()` (复用已修过虚拟网卡的
  detectExternalIP) ②app.go `/` 渲染 index.html 时注入 `DesShellURL`:
  `http://<DetectExternalIP()>:8095/?token=des-redteam-2026` (空 IP fallback 127.0.0.1)
  ③index.html:2974 iframe `src="{{.DesShellURL}}"` ④重编译
- **验证**: 页面 HTML 里 iframe src=http://<IP>:8095/?token=des-redteam-2026 ✓
- **踩坑**: DesShell 静态文件 www/ 磁盘读取不用重编译; 但平台 index.html 是模板启动时加载,
  改完必须重编译+重启才生效

## 31f-2. DesShell 桥接上线排查 (2026-08-07 完整闭环, 三坑叠加)
- **最终配置(已验证)**: DesShell = build_standalone.bat 重建的 standalone.exe (28MB,
  4 占位符 ×22 全架构), 启动固定参数:
  `desshell-server-standalone.exe -a 0.0.0.0 -p 8095 -ap 8084 -t des-redteam-2026`
  平台 iframe = `http://<DetectExternalIP()>:8095/?token=des-redteam-2026` (app.go 注入)
- **坑1 token(核心)**: cmd/server/main.go `-t 默认自动生成` → 用户裸跑 `-p 8081` 无 -t
  时 token 每次随机 → 平台 iframe 固定 token 永远 401 → 桥接界面能开但 API 全挂 =
  "无法上线"; 直接访问界面走 admin/admin123 登录不受影响 = "直接启动正常"
- **坑2 占位符(修复6/9)**: 客户端必须 `-ldflags "-X main.DefaultServer=C2SRV_EMBED_PAD__
  -X main.DefaultPortStr=C2PRT_EMBED_PAD__ -X main.DefaultVkey=... -X main.DefaultSalt=..."`
  编译后由服务端 patchEmbeddedClient 等长替换; 手动 `go build` 不带 -X → 二进制无占位符
  → 替换静默跳过 → 客户端连编译期默认 127.0.0.1:8084 = "只能上线本机"。
  必须 build_standalone.bat 构建 (全架构 7 客户端带占位符 → server/clients_embed/ go:embed)
- **坑3 端口对齐**: 面板端口必须 = 平台 iframe 端口
- **fix 文档** (E:\burp\Desshell\DesShell): FIX_20260730_LISTENER_SHELLCODE_AUTH.md =
  修复1-16 (监听管理/占位符/PE-shellcode需loader_nps/donut/慢链路/分块上传/同端口双协议);
  FIX_20260719_AV_SELFDELETE_LISTENER.md (hideConsole/自删除/多端口互斥);
  修复8: shellcode 生成器产物是 PE (服务端无 donut.exe 时), 需 clients/loader_nps.exe
  双模式加载 (MZ→CreateProcess, 非MZ→内存注入); 根目录 donut.exe 需存在
- **排查法**: 日志 grep `⚠️ WARNING` (占位符缺失)/`agent online`/`new connection`;
  二进制 grep C2SRV_EMBED_PAD__ 计数 (21+=带占位符, 1=源码常量仅此)
- 用户手动跑 DesShell 裸 `-p 8081` 属坑; 统一固定 8095+token, bak 在 standalone.bak_0807.exe

## 31g. 开源版实测方法论 (2026-08-08, 直接测编译版 exe + MCP 全链路)

**发布包目录**: `D:\app\desredteam\DesRedTeam-OpenSource` (zip 解压版, 结构与 VERIFY.md 一致)
- **免编译直接测**: 启动平台 = start_all.bat 同款 `cmd /c start "desredteam" /min cmd /c "cd /d <包根>\desredteam && desredteam.exe --http > ..\desredteam-run.log 2>&1"` (日志含 banner + 初始 admin 密码, 只显示一次)
- **初始密码获取**: 首次启动日志 `ADMIN SETUP REQUIRED / Username admin / Password xxx`; 之后登录 POST /api/auth/login 拿 token 存文件复用
- **三服务启动顺序**: gsl5(java -jar gsl5.jar mcp 9123) → DesShell(-a 0.0.0.0 -p 8095 -ap 8084 -t des-redteam-2026) → 平台。平台先起 gsl5 后起也没事(自动重连), 但 des_shell 桥接 stats 要等 DesShell 起
- **MCP 验证 API**: GET /api/external-mcp (每 server: status/tool_count) + /api/external-mcp/stats (connected/enabled/total); gsl5 直连验证: POST http://127.0.0.1:9123/message JSON-RPC (initialize + tools/list, 头带 Authorization Bearer gsl5-<token>)
- **DesShell 桥接验证**: GET /api/c2/deshell-stats → {reachable, activated, listeners_running, listener_desc}
- **发布包开箱即用铁律 (用户明确)**: 公众号承诺功能必须开箱全绿 = 资产/股权穿透/供应链收集 + GSL5 MCP 前端(webshell 管理) + DesShell C2 免费深度集成。**config.yaml des_shell.enabled 必须默认 true** (打包时曾被误设 false, 用户反馈"说的要给的"——已改回)
- **⚠️ shell_add cryption 必须用准确名** (2026-08-08 实测弹窗 NPE 根因): gsl5 工具分两类——shell_add/shell_edit 的 cryption 只认 `payload_list` 输出的准确名 (Java 用 `JAVA_AES_BASE64`), 模糊名 aesbase64/java_c2 仅 shell_create 支持 (自动识别)。填错 → getCryption 返回 null → gsl5 内部弹窗 `NullPointerException at core.ApplicationContext.getCryption` + 平台侧 shell_test 报 "Shell 初始化失败"
- **payload/cryption 速查**: payload_list 工具输出 (JavaDynamicPayload→JAVA_AES_BASE64/JAVA_C2/JAVA_GZIP/JAVA_XOR_IMAGE/JAVA_AES_RAW; PhpDynamicPayload→PHP_XOR_BASE64/PHP_AES_XOR_BASE64/PHP_C2; CSharpDynamicPayload→CSHARP_AES_BASE64/CSHARP_C2; AspDynamicPayload→ASP_BASE64/ASP_EVAL_BASE64; NetCoreDynamicPayload→NETCORE_AES_BASE64)
- **shell 参数**: shell_add 必填 url/password/secretKey/payload/cryption (secretKey 默认 key, encoding 默认 UTF-8, GBK 由 shell_test/shell_detect_encoding 自动修正)
- **shell 删不掉 (弹窗"删除失败")**: 被连接测试初始化过的 shell 在 gsl5 内存锁定 → 重启 gsl5 进程清状态后再 shell_delete 即成功
- **弹窗乱码锟斤拷**: gsl5 返回 GBK 中文提示, 平台前端按 UTF-8 渲染 → 乱码, 属显示层问题非功能故障
- **curl/脚本挂起坑 (Windows 实测)**: wf.curl/wf.run 的 cmd start 组合可能阻塞到 300s 超时被杀 → 改用 Python urllib 直连 (短超时) + subprocess.Popen 启动服务 (DEVNULL 重定向), socket 探活代替 sleep

## 31h. infogatherv0805 引入 + 开源版组件定案 (2026-08-08 用户拍板)
**引入源**: `C:\Users\Administrator\Desktop\0805\最新skills和工具\infogatherv0805` (5 模块全家桶)
- **引入**: skills/infogather (90KB, 13-Mode 被动收集总纲, **补 frontmatter 否则 validate.go 跳过注册**) + skills/quake (22KB, 360Quake 测绘) + recon/quake_export.py (原缺失)
- **跳过**: fofa-api/ (平台已有 FOFA 在线测绘四引擎 + recon/fofa.py) + hunter-qianxin/ (用户明确"人家已经有了")
- **xiaolanben**: 平台 xiaolanben-equity (5KB 含落库规范) 是源 3KB 的升级版, 保留平台版不覆盖
- **路径迁移铁律**: 引入的 SKILL.md 必须把旧路径批量替换为项目内相对路径:
  `.claude/skills/infogather/xxx` → `recon/xxx`; `fofa_api.py`→`recon/fofa.py`;
  `AIENV/tmp_js/`→`recon/`; `C:\Users\...\Desktop\` 输出/工作目录 → `./` 项目内
  (subdomain_work/ ehole_work/ desapi_work/); 验证: grep 无 .claude/USERPROFILE/Desktop/AIENV 残留
  且 SKILL.md 引用的每个 recon/ 脚本必须真实存在
- **开源版最终定案 (用户 2026-08-08)**: ①des-chrome skill 移除 (非核心资产但用户要求删) +
  forced_skills.go 清空重编译; ②workflow-pipeline MCP **只留 A 线 8 工具**
  (scan_a/candidates/extract/fuzz/brute/install/status/summary), B 线 14 个 (bline_entry/launch_b/
  attack/check/poll/plan/desjs/browse*/harvest_bline/assign_agent/mark_browsed) **只注释 @mcp.tool()
  装饰器不删函数体** (防内部引用断裂, 语法 py_compile 验证); ③tools/*.yaml 84 个 Linux 工具保持
  全禁用不动 (8 个 Win 可用: exec/dns-enum/icp-scan/quake-tool/sg-code-search/supply-chain-collect/
  xiaolanben-search/query-execution-result); 平台 API 显示的 39 enabled = 8 yaml + 31 内置 Go 工具
  (资产/事实/漏洞/执行控制/批量任务, 非命令行走 Linux 二进制, 一直启用属正常)
- **MCP enable 持久化坑**: NewExternalMCPManagerWithStorage → 平台把 external_mcp 启用状态存
  data/conversations.db, 重启后以 DB 为准 → 改 config.yaml enable 不一定生效, 要看 DB 状态
- **gsl5 启动时序**: java JVM 慢, 平台先起会 "actively refused" → 自动重连 30s 退避可自愈,
  最稳 = gsl5/DesShell 先起平台后起
- **发布包 supply-chain-collect.yaml 隐患**: command 指向开发机 venv 绝对路径, 发布包无 venv →
  用户机该工具启动失败; 打包时需便携化 (build_portable.py 正则处理)

## 31i. 快照部署三坑 (2026-08-12 实测, 新源码快照起平台必读)

### 坑1: hermes-engine AI 通道依赖 Hermes gateway 的 API Server (8642) — "gateway 转发有问题"
- 平台 config.yaml `ai.default_channel: hermes-engine` = openai_compatible +
  `base_url: http://localhost:8642/v1` + `model: hermes-agent` + `api_key: desredteam-...`
  → 平台把本机 **Hermes gateway 的 API Server**(OpenAI 兼容端点)当 LLM 引擎
- API Server 后端: `gateway/platforms/api_server.py`, 每 profile 绑定 8642;
  **启用条件 = Hermes `.env` 加两行**(否则 8642 不监听, 静默无日志):
  ```
  API_SERVER_ENABLED=true
  API_SERVER_KEY=<REDACTED-PLATFORM-KEY>   # 必须与平台 hermes-engine.api_key 一致
  ```
- 症状: 平台对话全挂 + `/api/skills` 返回 `502 {"error":"Hermes skills 不可用: Get http://localhost:8642/v1/skills: dial tcp [::1]:8642: ..."}`
  (平台把 skills 列表也走 API Server 代理, 同一根因)
- 修法: `.env` 追加 → `hermes gateway restart`(Scheduled Task `Hermes_Gateway` 管理, drain 后重启)
  → 验证 `netstat -ano | findstr ":8642"` LISTENING + `curl http://127.0.0.1:8642/v1/models -H "Authorization: Bearer <key>"` 200
- Hermes 本机源码: `D:\app\hermes-agent-2026.8.3\hermes-agent-2026.8.3\`; API Server 文档: `website/docs/user-guide/features/api-server.md`

### 坑1k: 平台技能管理页"查看/编辑/保存"全 502 Hermes(404) (2026-08-12 修复)
**症状**: 技能管理页列表正常(127 项, source=hermes, path=/hermes-skills/xxx), 但点开任意 skill
编辑 → 弹窗空白/报"加载失败"; GET /api/skills/:name?depth=full 返回
`502 {"error":"Hermes(404): 404: Not Found"}`。创建/保存/删除同样 502。
**根因(两层)**:
1. **平台侧**: 快照版 skills.go 有 Hermes 代理——`HermesSkillsProxyURL 非空时 GetSkills/GetSkill/CRUD
   全部转发到 Hermes API Server`(app.go:443 只要默认 AI 通道配了 base_url 就设, 去 /v1 后缀)。
   技能页展示的其实是 Hermes 技能库, 平台本地 skills/ 目录不再显示(设计如此)
2. **Hermes 侧**: API Server(8642)原本**只有 GET /v1/skills 列表**, 详情/文件/写端点全 404
   → 平台 hermesProxy 收 404 转 502 → 编辑功能整体废
**修复**(Hermes 源码 `D:\app\hermes-agent-2026.8.3\...\gateway\platforms\api_server.py`, 备份在
项目内 backup_skills_crud/): `_http_route_table()` 加 7 条路由 + `_handle_skills` 后加对应 handler:
- GET /v1/skills/{name} → {"data":{name,description,version,path,mod_time,content,scripts}}
- GET /v1/skills/{name}/files → {"data":[{path,is_dir,size},...]}
- GET /v1/skills/{name}/file?path= → {"data":{path,content}} (非 UTF-8 文本 400)
- PUT /v1/skills/{name}/file {path,content} / PUT /v1/skills/{name} {description?,content}
- POST /v1/skills {name,description,content} (201) / DELETE /v1/skills/{name}
**关键实现细节**:
- `_resolve_skill_dir`: frontmatter name 匹配优先 + 目录名兜底; name 只允许 [a-z0-9-] (防穿越)
- `_skill_safe_rel`: 相对路径 resolve 后必须仍在 skill_dir 内 (禁 ../、绝对路径)
- **content 语义(所见即所得)**: 详情返回 SKILL.md **全文(含 frontmatter)** → 前端 textarea 直接回传
  → PUT 时 content 以 `---` 开头则全文直写; 不以 `---` 开头则按 body 模式(保留原 frontmatter 只更
  description, 用 yaml.safe_dump(allow_unicode, sort_keys=False) 重建)
- **写前自动备份**(用户铁律): 备份到 HERMES_HOME/skills_backup/<skill>/<ts>/<rel>, 保留最近 50 份;
  DELETE 先 copytree 到 skills_backup/<name>-<ts>/ 再 rmtree; 写后清 `tools.skills_tool._SKILLS_CACHE`
- 错误信封必须 `{"error":{"message":...}}`(平台 hermesProxy 只认这个)
**验证链路**: 直连 8642 CRUD 全绿(创建→详情→全文更新→写子文件→穿越防护 400→删除+备份) →
平台 8080 /api/skills 代理全通(create/update/delete 200) → 浏览器 UI 编辑弹窗加载 chrome-hack
全文 37701 字符 + 文件树 26 行 ✓
**坑**: ①改 api_server.py 后必须 `hermes gateway restart`(Scheduled Task Hermes_Gateway; **CLI 会话不受
影响**, 实测重启后本会话存活); ②gateway 重启瞬间(几秒窗口)平台技能页会短暂 502, 刷新即好;
③chrome MCP 截图/evaluate 超时 180s + 连续 3 失败 = **MCP 进程僵死不是页面问题**(CDP 直连
http://127.0.0.1:9222/json/list 正常即证) → `taskkill /F /T /PID <node主进程>` 杀链, gateway 自动拉起
新链; 平台侧还有一条 chrome-devtools-mcp(带 --browser-path 参数)是独立链, 别混杀
**运行时真相 (2026-08-12)**: 8080 跑的是 `D:\app\Des\desredteam-src-20260812-0410\desredteam`
(08-12 04:10 快照, 含 Hermes skills 代理 + AI 通道 hermes-engine), **不是**主开发目录
`D:\app\desredteam\desredteam`(08-08 exe 是本地磁盘 skills)。排查先 `wmic process where
"ProcessId=<pid>" get ExecutablePath` 确认实际运行目录, 否则改错源码白忙

### 坑1b: hermes-engine 通道对话无推理过程 (2026-08-12 修复, 三层根因)
**症状**: 平台对话框只有助手结果, 无"推理过程"块。深层链路: 官方 deepseek(reasoning_content) → Hermes agent → API Server SSE → 平台 Eino → 前端 timeline。
**三个断点(全部要修, 缺一不可)**:
1. **Hermes agent 流式解析丢 reasoning**: `agent/chat_completion_helpers.py` 的 `_call_chat_completions` 里
   `getattr(delta, "reasoning_content", None)` — openai SDK ≥1.x 把未知字段 reasoning_content 放
   `delta.model_extra`, getattr 返回 None → 推理在流式入口就丢。修复: 加 model_extra fallback
   (`delta.model_extra.get("reasoning_content") or .get("reasoning")`); Gemini 的 `thinking` 字段同样处理
2. **API Server 从不接 reasoning_callback**: `gateway/platforms/api_server.py` 的 AIAgent 构造没传
   reasoning_callback(上游推理增量回调)→ 静默丢弃。修复: ①`_on_reasoning(text)` → `_stream_q.put(("reasoning", text))`
   ②`_run_agent`/`_create_agent` 签名+agent_kwargs 加 reasoning_callback 透传(**注意 _run_agent 内部调
   _create_agent 的调用处也要传!** 只加签名不加调用处 = callback 仍是 None) ③`_emit()` 加分支:
   `("reasoning", text)` → SSE `choices[0].delta.reasoning_content`
3. **非流式路径**: 响应构造前反向遍历 `result["messages"]`, 取最后一条 assistant 的
   reasoning_content/reasoning 塞进 message.reasoning_content
**验证**: `curl POST /v1/chat/completions stream=true` 数 SSE 里 reasoning_content delta(修复后 ~60 chunk);
平台对话页发消息 → timeline 出现"推理过程"块(reasoning_chain_stream_delta 事件驱动, monitor.js)
**改 Hermes 源码前先备份**(本目录无 .git): 备份到 `backup_fix_reasoning/<file>.<ts>.bak`
**上游模型选择**: deepseek-v4-flash 无参也返回 reasoning_content(默认思考); 官方 api.deepseek.com +
有效 key 流式/非流式都带 reasoning_content

### 坑1c: v129.site 中转移除, 回落官方 key (2026-08-12)
- Hermes .env 曾有 `DEEPSEEK_API_KEY=dsk_live_...` + `DEEPSEEK_BASE_URL=https://deepseek.v129.site/v1` 覆盖官方
- 移除后 Hermes 回落 config.yaml `custom_providers.des`(官方 api.deepseek.com + 完整 sk- key)
- ⚠️ 系统用户环境变量 DEEPSEEK_API_KEY=sk-78f...daf7 **已失效**(官方/v129 都 401); 有效官方 key 在
  Hermes config.yaml custom_providers.des.api_key(sk-9801...e68c, 直读文件是完整的, 不是截断!)
- 平台 config 的 key 显示 sk-78f...daf7 截断样 = 旧失效 key; 平台走 env DEEPSEEK_API_KEY(用户级)也会 401
  → 平台 deepseek-v4-flash 通道若要用需把有效 key 写入用户环境变量
- .env 改完必须 `hermes gateway restart`; 改前备份 .env(已有 .env.bak-v129)

### 坑1d: 平台"处理中..."= 正常 (eino_single 整轮回写)
- 平台 Eino 单代理是**整轮跑完才回写结果**, 中间过程平台不展示,"处理中..."是正常状态不是卡死
- 实时进度看 Hermes 侧: `C:\Users\Administrator\AppData\Local\hermes\logs\agent.log`

### 坑1e: 转发(API Server 8642) vs 直连 CLI 实测对比 (2026-08-12)
agent.log 实测(248 次 api- 调用 vs 1520 次 CLI 调用):
- 转发: 首轮 in avg 23,969(Hermes 提示词+记忆+平台消息); 16 轮膨胀 +356%(24K→110K, 平台历史全量重发, **无压缩**); 上游缓存命中 avg 57K/请求(前缀=Hermes 提示词~20K 稳定+同对话历史); avg 5.4s/call
- CLI: 增量消息+前缀稳定 → 缓存命中 avg 187K/请求(3 倍于转发); 有 compaction 压缩; 长会话 in 可达 26 万+ 但受控
- 结论: 转发=无状态代理(Hermes 压缩/增量不生效, token 成本随对话线性涨), 适合短对话/单轮任务+平台集成; CLI=有状态(压缩+高缓存), 适合长会话/token 敏感。长任务建议转 Hermes 子 agent 跑, 平台收结果
- 提速杠杆(按性价比): ①平台历史裁剪(只发最近 N 轮+摘要, 直降 in tokens) ②Hermes API Server 工具集裁剪(系统提示词小几 K) ③前端流式反馈 tool.progress(平台 timeline 显示 Hermes 实时工具动作, 消除"卡"感) ④平台 system prompt 稳定化(动态部分尾部化提缓存命中)
  (session=`api-<hex>` 前缀即 8642 请求; API call #N 每轮模型调用, tool_executor 每步工具)

### 坑1f: 转发模式(平台纯转发, 工具全交 Hermes, 2026-08-12 落地)
**用户诉求**: "工具都是用 Hermes 调的, 平台不需要管理这些" — 平台只转发消息, Hermes 全权(工具/推理/记忆)。
- **改动**: `internal/multiagent/eino_single_runner.go` 一处 —
  `mainDefs := ag.ToolsForRole(roleTools)` 后加 `if len(roleTools) == 0 { mainDefs = nil }`
- **原理**: getAvailableTools(agent.go) 中 roleTools 空 = 注入**全部平台工具**(31 内置 + 8 yaml + 外部 MCP 79);
  默认角色("默认"/空)roleTools 就是空 → 全量注入。置 nil 后平台 Eino 零工具 = 纯转发
- **保留**: 信息收集/WebShell 等角色 roleTools=role.Tools 非空 → 平台工具照常按角色注入(落库/扫描不丢)
- **效果实测**: 平台消息 → Hermes agent(agent.log [api-xxx] session)自己调 execute_code/terminal 等,
  平台只显示结果; 工具名区分: Hermes 工具 = execute_code/tool_search/mcp__pentrack__*;
  平台工具 = exec/asset_list/upsert_project_fact/terminal_exec(转发模式下根本不会出现)
- 多代理(deep/plan_execute/supervisor)工具注入在别的文件, 未动

### 坑1g: 交互提速两项落地 (2026-08-12, 实测验证)
**①平台历史裁剪** `internal/handler/multi_agent_prepare.go`(loadHistoryFromAgentTrace/GetMessages 后):
```go
const maxHistoryMessages = 24  // 约 12 轮
if len(agentHistoryMessages) > maxHistoryMessages {
    agentHistoryMessages = agentHistoryMessages[len(agentHistoryMessages)-maxHistoryMessages:]
}
```
- 原因: 全量历史重发, 16 轮 in 24K→110K(+356%, 无压缩); 裁剪后长对话 in 直降
- 长期记忆由平台黑板(fact)承担, 裁剪损失可控; 重编译生效

**②工具动作实时反馈** Hermes `gateway/platforms/api_server.py`(备份 backup_fix_reasoning/api_server.py.toolfeed.*.bak):
- 平台 Eino 不认 Hermes 自定义 `hermes.tool.progress` 事件(Eino 客户端丢弃未知事件)
- **根因坑**: chat/completions 主路径注册的 `_on_tool_start` 是 **179678 那个**(只发 hermes.tool.progress),
  不是 235843 的(我第一轮改错了回调, 直连 8642 抓 SSE 无 🔧 才发现)
- **修法**: 主路径 `_on_tool_start`(179678)和 `_on_tool_complete`(181037)里, 在原有 put 后追加:
  `_stream_q.put(("reasoning", "🔧 正在执行 " + function_name + "\n"))` / `("✅ X 完成")`
  → 复用推理透传通道(坑1b 的 `("reasoning", text)` → SSE delta.reasoning_content), 平台零改动
- **验证**: 直连 8642 stream=true 抓 SSE 应看到 `🔧 正在执行 execute_code`/`✅ execute_code 完成`;
  平台 UI 推理栏实时滚动显示工具动作(消除"处理中"卡感)
- **回调定位法**: 多路径多回调时, 先确认路由 handler 用的回调是哪个(往回找最近 def 定义,
  而不是改第一个匹配); 改完直连端点抓 SSE 实测, 别只信平台 UI

**③长工具心跳防冻结 (2026-08-12, 备份 backup_tool_heartbeat/)**:
- **症状**: 平台推理栏在 60s+ 工具(如 chrome evaluate_script 65s)执行期间"冻结"静止, 用户以为卡死
  (实际 agent.log 持续增长=在执行, 工具执行中模型不产 reasoning token, 前端无增量可显示)
- **修法**: 主路径 `_started_tool_call_ids` 定义后加 `_tool_heartbeats` dict +
  `_start_tool_heartbeat(tool_call_id, name)`(daemon 线程每 10s 推
  `("reasoning", "⏳ <工具> 执行中 Ns...\n")`) / `_stop_tool_heartbeat`(complete 时置 stop 标志);
  `_on_tool_start` 末尾调 `_start_tool_heartbeat(...)`, `_on_tool_complete` 的
  `_started_tool_call_ids.discard` 后调 `_stop_tool_heartbeat(tool_call_id)`
- **只改主路径**: 文件里有两处 `_on_tool_start`(约 193600 主路径含 _started_tool_call_ids /
  250206 另一路径), 用 `_started_tool_call_ids.add(tool_call_id)` 唯一锚点定位,
  250206 作用域无心跳函数不能碰(会 NameError)
- **验证**: 直连 8642 stream=true 让 Hermes 跑 `time.sleep(16)` → ~10s 处出现
  `⏳ execute_code 执行中 10s...`, 工具完成后 ✅ 正常; 实测 1 条心跳 + 37 reasoning 块
- **判定纪律**: 冻结≠卡死, agent.log mtime 持续增长=活着; 只有日志停更+无新 API call 才是真卡死

### 坑1h: UI 左右分栏折腾(已回退, 2026-08-12 教训)
用户要求"推理|助手输出左右分栏显得行数多" → 三版迭代(骨架消息→grid 布局→正文流式进 bubble)后用户放弃回退。
- **推理流先于 assistant 消息到达**: 推理事件(reasoning_chain_stream_start)到来时 assistant 消息还没创建
  (正文到 response 完成才建) → 需先 addMessage('assistant','') 建骨架 + setAssistantId, 完成后自动复用
- **flex-wrap 把 bubble 挤到下一行**: 正文内容长时 flex-wrap 换行, 必须 grid 双列
  (grid-template-columns: minmax(0,42%) minmax(0,1fr)) 才稳定并排
- **正文流式位置**: 默认 response_delta 写 progress timeline 的"助手输出" item, assistant bubble 完成才填;
  要并排需 response_start 建骨架 + response_delta 直写 bubble(单代理), 多代理仍走 timeline
- **回退**: 备份 backup_ui_sidebar_layout/ 4 文件(shutil 恢复)+ 版本号 bump 成 `20260812-revert`
  (内容=原版, 版本号新 → 强制浏览器拉新, 防缓存)
- 教训: 改 UI 前先备份(用户铁律); 浏览器缓存只认 URL 变化(版本号), 强刷都要 ?nc= 时间戳

### 坑1i: 资产入库问题 = pentrack 双写钩子未落盘 (2026-08-12 修复, 用户"参考源码改")
**症状**: Hermes 用 pentrack MCP(asset_batch_add)落库成功(pentrack.db 有数据), 但平台资产库(/api/assets)空 — 资产页看不到。
**根因**: fix.md #8 记录"asset_add 双写钩子在 finally 之后/return 在 try 内部 = 死代码, 已修" — **但 pentrack 代码里根本无双写钩子**(又一个"已修"没落盘, 和坑1b 的 api_server.py 情况一样)。
**修复** `C:\app\drt\platform\mcp\pentrack\mcp_server.py`(备份 backup/mcp_server.py.*.bak):
1. 加双写模块(纯标准库 urllib): `_drt_login`(POST /api/auth/login 换 token, 缓存 6h)/ `_drt_request` /
   `_drt_project_id`(pentrack 项目名按 name 匹配平台 project_id, 失败留空=全局) / `_drt_sync_assets`
   (POST /api/assets/import {assets:[{host,domain,ip,port,service,source}]}, 仅新增项同步)
2. `tool_asset_add` / `tool_asset_batch_add`: **result 捕获后、return 前**调用 `_drt_sync_assets`
   (勿放 finally 后=死代码); 同步失败静默不阻断 pentrack 落库
3. **凭据配置坑(关键)**: 用户级环境变量(SetEnvironmentVariable "User")和 Hermes .env 都对
   gateway spawn 的 MCP 子进程**不生效**(gateway 环境链路不可控, 实测 e2e 两次全 0)。
   **最稳 = pentrack 同目录 `.drt_config.json`**(mcp_server.py 启动时读, 便携不依赖进程环境):
   `{"url":"http://127.0.0.1:8080","username":"admin","password":"<平台密码>"}` 或 {"url","token"}
**验证链路**: 8642 chat/completions 让 Hermes 调 asset_batch_add → pentrack added=1 →
平台 GET /api/assets?q=<host> total=1(source=pentrack-*) ✅ 端到端闭环
**pentrack 返回格式坑**: tool_asset_list 返回**裸 list**(不是 {assets:[...]}), 直接 r["content"][0]["text"]
解析会 TypeError; 清理测试资产用 `from core import services as svc; svc.asset_list(pid)` 遍历删除
**平台 /api/assets/import 两个 400 坑(实测)**:
1. **port 必须是 int**: pentrack 的 port 是字符串("80"/"443"), Go json 解析字符串→int 直接 400。
   同步前 `_drt_int(port)` 转换(平台 Asset.Port int)
2. **host 不能带 scheme URL**: host="http://<IP>" → 平台 normalizeAsset 把 hostname 填进
   Domain → IP 型 hostname 过不了 idna/validAssetDomain 校验 → 400 "域名格式无效"。
   同步前 `_drt_clean_asset()`: 剥 scheme、拆 :port、IP 一律进 ip 字段
**全量补同步脚本**: `C:\app\drt\platform\mcp\pentrack\scripts\sync_to_desredteam.py`(可重复跑, 平台端
dedup 去重; --dry-run 预览; 自动建平台项目 + 映射缓存 .drt_project_map.json)
**参考架构(用户提供 C:\Users\Administrator\Desktop\main\0812\)**: 漏洞正式库 = platform-vuln MCP
(`~/hermes-scripts/平台漏洞MCP/platform_vuln_mcp.py`) **直接 SQLite 写平台 data/conversations.db 的
vulnerabilities 表**(不走 HTTP API, 平台漏洞管理页可见); pentrack = 辅助知识库。资产双写当前走
HTTP API(规范化后全通), 漏洞可参考 platform-vuln MCP 直写 DB 方案

### 坑1j: 漏洞入库修复(platform-vuln MCP, 2026-08-12, 参考 0812 目录落地)
**部署**: 参考 `C:\Users\Administrator\Desktop\main\0812\代码备份\platform_vuln_mcp.py` →
本机 `C:\Users\Administrator\hermes-scripts\平台漏洞MCP\platform_vuln_mcp.py`, 改:
- PLATFORM_DB = 环境变量覆盖, 默认本机 `D:\app\Des\desredteam-src-20260812-0410\desredteam\data\conversations.db`
- 注册 Hermes config.yaml `mcp_servers.platform-vuln`(command=python, args=[...platform_vuln_mcp.py])
- 工具: record_vulnerability(project_id 必传, 自动按名称匹配平台项目)/ list_vulnerabilities / get_vulnerability
- 平台 vulnerabilities 表 20 列(与参考 INSERT 完全一致), 直写 DB 不走 API
**中文编码坑(实测)**: Hermes 调 MCP 传中文参数 → Windows 管道下子进程 stdin/stdout 按 locale(GBK)
解码 → 乱码写入 DB(如 "SQL娉ㄥ叆...")或 utf-8 encode 崩溃(surrogates not allowed, \udcad 孤立代理项)。
**修法(所有 stdio MCP 都要加)**: 文件头强制:
```python
import io
if hasattr(sys.stdin, "buffer"):
    sys.stdin = io.TextIOWrapper(sys.stdin.buffer, encoding="utf-8", errors="replace")
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
```
+ 工具参数递归 `_strip_surrogates()`(U+D800-DFFF 替换, 防 json/utf-8 崩溃)。
pentrack mcp_server.py 同样加了(中文 source/标题一致性)。
**验证链路**: 8642 让 Hermes 调 record_vulnerability(中文标题) → ok=true → DB 直查中文正常 →
平台 /api/vulnerabilities 可见。**后台+轮询执行, 单次 ≤60s**(用户铁律, 勿同步阻塞 180s)

### 坑1k: 资产/漏洞入库规则定案 (2026-08-12 用户拍板, 别再反复)
- **资产必须按项目入库**: 平台无同名项目 → **自动创建**(mcp_server.py _drt_project_id 恢复自动创建,
  映射缓存 .drt_project_map.json 防重复); 不要"全局不绑项目"
- **批量落库铁律**: Hermes 落库用 `asset_batch_add` 一次批量, **不要逐条 asset_add**(几十次工具调用
  = 任务太多, 用户明确"不要搞那么多任务"); 工具 description 已强化批量提示
- **清理教训**: 补同步批量建 44 个平台项目被用户骂"瞎几把加的项目"——删除用
  `DELETE /api/projects/:id`(description 标记 'pentrack 双写自动创建' 识别);
  删资产要精确匹配(误删 test-openbank.bankyellowriver.com 教训: 过滤条件别用宽 source 匹配)
- **多实例坑**: gateway 多次重启会累积多个 pentrack/platform_vuln MCP 子进程(旧代码实例还在跑,
  Hermes 可能命中旧实例=双写不生效)。改 mcp_server.py 后**杀光旧 MCP 进程再重启 gateway**,
  或验证时手动调 `_drt_sync_assets` 确认当前进程是新代码
**platform-vuln MCP 调用坑 (2026-08-12 实测)**:
- record_vulnerability 的 project_id **必须传平台项目 UUID**(查 `data/conversations.db` projects 表);
  传 pentrack 12 位 ID 匹配不到(服务端只 `name LIKE %参数%`, pentrack ID 不是名字子串)→ "项目未匹配到平台项目"
- **中文 project_id 直接炸**: 传中文项目名触发 `'utf-8' codec can't encode character '\udcad' ... surrogates not allowed`
  (stdin JSON 传输层编码问题; 中文 title 不受影响, 只有 project_id 会炸)→ 一律先查库拿 UUID 再传
- 平台 UUID 查询: `SELECT id, name FROM projects WHERE name LIKE '%KFC%'`(库路径同 PLATFORM_DB)

### 坑2: 快照 DB admin 密码重置 (--reset-admin-password 非 TTY 不可用)
- 快照 data/conversations.db 的 admin 密码是 bcrypt($2b$12$, rbac_users 表), 旧密码全失效
- `desredteam.exe --reset-admin-password` 交互命令走 term.ReadPassword 要真实 console:
  echo 管道喂 stdin → `Failed to reset admin password: The handle is invalid`
- **fallback (平台已停时)**: python bcrypt 直改 DB:
  ```python
  import bcrypt, sqlite3
  h = bcrypt.hashpw(b"<新密码>", bcrypt.gensalt(rounds=12)).decode()
  con = sqlite3.connect("data/conversations.db")
  con.execute("UPDATE rbac_users SET password_hash=? WHERE username='admin'", (h,)); con.commit()
  ```
  bcrypt 5.0.0 本机已装; 改前备份 conversations.db

### 坑3: external_mcp 快照路径占位 C:/Users/test/ → MCP disconnected
- 快照 config.yaml external_mcp.servers 的 args 是打包占位路径(如 C:/Users/test/pentrack/mcp_server.py),
  本机不存在 → 平台 MCP 管理页 disconnected, 工具 0
- **修法 = PUT /api/external-mcp/<name>, body 必须 `{config:{...}}` 包裹**
  (裸传 config 对象 → 400 "需要指定 command(stdio模式)或 url + type"); PUT 自动持久化到 DB +
  自动重连, **不要再 POST /start**(防双进程链)
- 本机实际路径: pentrack=`C:/app/drt/platform/mcp/pentrack/mcp_server.py`;
  workflow-pipeline=`C:/Users/Administrator/Desktop/最新版本部署教程/patc0725/desworkflow/mcp_server.py`
- 修完验证: GET /api/external-mcp → status connected + tool_count(pentrack 25 / workflow-pipeline 25 / chrome 29)

### 坑4: 旧目录 DesShell 裸进程抢 8080 (快照启动前必查)
- 旧部署 D:\app\desredteam\desredteam\desshell 的 desshell-server-standalone.exe 若**不带 -p 裸跑**,
  默认面板端口 8080 → 8080 返回 DesShell SPA 而非平台 → 新平台起不来/被顶
- 启动快照前先 `netstat -ano | findstr ":8080"` 核对归属 + `taskkill /F /PID <pid>` 清场
- 起服务用 .bat + `start "name" /min cmd /c "..."`(Popen 直接 cmd /c 嵌套引号会全灭,
  日志文件都不生成); 平台 exe 日志重定向到 `..\desredteam-run.log`

## 31j. 平台重启挂起坑 + DeepSeek 风格 UI (2026-08-12)

### 坑: `cmd /c` 嵌套引号 + `start /min` 起平台 = 启动命令挂起 123s
- **症状**: execute_code 里 `subprocess.run(["cmd","/c", 'cd /d "<base>" && start "desredteam" /min cmd /c "desredteam.exe --http > ..\\log 2>&1"'])`
  → 整个调用卡死 120s+ 被中断; 平台被杀了但**没启动成功**(嵌套引号被 cmd 剥层, start 目标解析失败)
- **正确姿势 (bat 文件 + PowerShell Start-Process 分离)**:
  ```python
  bat = os.path.join(base, "start_ds.bat")
  open(bat, "w", encoding="gbk").write(f'@echo off\r\ncd /d "{base}"\r\nstart "desredteam" /min cmd /c "desredteam.exe --http > ..\\desredteam-run.log 2>&1"\r\n')
  subprocess.run(["powershell","-NoProfile","-Command", f'Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "{bat}" -WindowStyle Hidden'], timeout=15)
  # 然后轮询 http://127.0.0.1:8080/ 等 200 (不用 sleep 盲等)
  ```
- 验证: 8080 HTTP 200 即起; 起不来查 `..\\desredteam-run.log`
- 启动前先杀 8080 占用: `Get-NetTCPConnection -LocalPort 8080 | Stop-Process`

### DeepSeek 风格对话 UI (2026-08-12 落地)
- 目标: 对话页视觉对齐 chat.deepseek.com(左侧会话列表 + 居中消息流 max-width 840px + 底部圆角输入框)
- **DeepSeek 参考参数**: 侧栏 261px; 消息区 max-width 840px(窄屏 712px); 浅灰底 #fafafa;
  助手气泡白底 1px #e5e5e6 圆角 12px(top-left 4px); 用户气泡蓝 #3c6ef0 白字圆角 12px(top-right 4px);
  输入框白底圆角 14px focus 蓝色 3px ring; 发送按钮蓝色胶囊; 字体 14px/1.7
- **改动文件**: web/static/css/style.css 末尾追加覆盖区块(不动原规则);
  web/static/js/chat.js 加 `hermes_concurrent` 模式分支(selectAgentMode/label/icon/normalizeStored);
  web/templates/index.html 代理模式面板加「🚀 并发 Hermes」选项(data-value=hermes_concurrent, 功能占位)
- **代理模式现状**: eino_single(Hermes 单代理, 默认) / hermes_concurrent(新, 占位) / deep / plan_execute / supervisor
- **验证套路**: 改完 bump 版本号(`?v=20260812-ds`)+ 重启平台 → CDP evaluate_script 断言:
  style.css href 含新版本号 / `.agent-mode-option[data-value="hermes_concurrent"]` 存在 /
  面板点击展开 5 选项 / getComputedStyle(.chat-messages).background == rgb(250,250,250)
- ⚠️ 后端接线未做: 选 hermes_concurrent 发送仍走默认逻辑, 后续实现(平台已有 /api/batch-tasks 批量接口可复用)
- ⚠️ Chrome MCP 截图路径必须在 workspace roots 内, 否则 Access denied 连发 3 次触发熔断(55s 冷却)

## 32. 记忆架构 (2026-08-07 源码梳理, 操刀记忆功能必读)

**四层记忆, 从会话级到全局**:

### L1 会话内记忆 (对话历史 + 执行轨迹)
- 表: `conversations` / `messages`(原始对话) + **`agent_trace`**(每轮 AI 执行完整轨迹 JSON: 输入消息数组 + assistant 输出) + `process_details`(每步推理/工具调用事件流, 审计用)
- 恢复逻辑: `loadHistoryFromAgentTrace`(internal/handler/agent.go) **优先从 agent_trace 恢复上下文**, 空才回退 messages 表 — 重启/新轮次能完整恢复工具调用链
- trace JSON 格式转换: `internal/agent/agent_trace.go` (ParseTraceMessages / MessagesToTraceJSON)

### L2 项目黑板 (跨会话记忆, 核心!)
- 表: `project_facts`(fact_key + category + summary + body JSON + confidence) + `project_fact_edges`(contains/discovered_on/supports)
- 注入: `BuildProjectBlackboardBlock`(internal/project/scope_block.go) = **项目范围块(BuildScopeBlock) + 黑板索引(BuildFactIndexBlock)** → 每轮自动拼进 AI 提示词
- 索引块格式: `## 项目黑板索引(project: xxx)` + 每行 `- [fact_key] category — summary (confidence)` + 入站边提示; HTML 注释 `<!-- fact-index-start/end -->` 包边, `ReplaceFactIndexSection`(blackboard_refresh.go)每轮替换; 超预算(配置 FactIndexMaxRunes)行省略并提示用 list_project_facts/search_project_facts
- **写入节奏铁律**: `factRhythmCore`(internal/projectprompt/blackboard.go) — "每确认一条认知立即 upsert_project_fact(同 fact_key 覆盖), 每验证一条漏洞立即 record_vulnerability, 继续下一步前优先落库, 避免上下文压缩后细节丢失"; 协调者/子代理各有后缀(factRhythmCoordinatorSuffix/SubAgentSuffix)
- 落库工具: upsert_project_fact / list_project_facts / search_project_facts / get_project_fact / deprecate_project_fact 等(builtin 常量 internal/mcp/builtin/constants.go)
- ⚠️ 落库前**必须先绑项目**(PUT /api/conversations/:id/project {projectId}), 否则 403 "当前对话未绑定项目"; AI 吃一次拒后不再重试

### L3 资产/漏洞/攻击链库 (项目级成果)
- 表: `assets`(域名/IP/端口, create_asset 写入) + `vulnerabilities`(漏洞含 POC, record_vulnerability) + `attack_chain_nodes/edges`(攻击链可视化)

### L4 知识库 (全局向量记忆)
- 表: `knowledge_base_items` + `knowledge_embeddings`(向量) + `knowledge_retrieval_logs`
- 组件: internal/handler/knowledge.go (Manager/Retriever/Indexer); AI 用 search_knowledge_base 全局检索

## 33. 铁律体系 (提示词注入, 无独立引擎)

铁律不是配置开关, 是**三层提示词注入**, 靠 AI 遵守:

| 层 | 载体 | 内容 |
|---|---|---|
| 系统最高规则 | `skills/pentest-verification/SKILL.md` | "验证铁律: 搜索≠漏洞, confirmed 须证据, tentative 表线索, 禁止空泛推测, 负结果也落库, 违反即幻觉" |
| 角色级铁律 | `roles/*.yaml` 的 `user_prompt` | 如 信息收集.yaml: "铁律(必须遵守): 1.只做信息收集不利用 2.被动优先 3.工具优先 4.边收集边落库 5.结果结构化" — multi_agent_prepare.go:155 拼 `role.UserPrompt + "\n\n" + req.Message` |
| 流程级铁律 | `agents/*.md` 编排提示词 + 各 skill | orchestrator.md(授权状态/委派优先/交接包强制/派单前目标完整性校验); pentest-blackboard(卡住换路/负结果落库); xiaolanben-equity(err002 签名预热/数据持久化) |

**给 AI 加"铁律"的标准做法** (用户要什么规则就加哪层):
1. 全局行为 → 平台 skill SKILL.md 顶部(磁盘实时读取, 即时生效)
2. 角色行为 → roles/<角色>.yaml 的 user_prompt(请求时注入, 修改即时生效)
3. 编排行为 → agents/orchestrator.md 或对应子代理 md
4. 记忆落库 → 黑板提示词 projectprompt/blackboard.go 的 factRhythm 系列(要重编译 exe)

**关联**: 记忆/铁律的消费端在 internal/handler/multi_agent_prepare.go(角色+黑板组装) +
internal/project/scope_block.go(黑板生成); 改这些 Go 文件要重编译。

## 34. 2026-08-12 夜班修复集: 项目 facts/攻击链缺失 + pentrack 双写钩子

### 34.1 项目 facts/攻击链缺失的根因与修复 (0812夜班实测)
- **现象**: 平台项目只有漏洞(platform-vuln MCP 直写 DB 正常), project_facts/assets/攻击链全空; 数据其实全在 pentrack(事实34/资产41/链20节点)
- **根因1(主)**: 运行中的 pentrack MCP 进程是**旧代码**(20:48/22:30 启动), 事实双写钩子 07:15 才落盘但从未被加载 → 多实例坑(见 31k)
- **根因2**: pentrack 项目名("172.20.10.3容器靶场")≠ 平台项目名("0812夜班"), 补同步脚本按 name 匹配会**自动创建垃圾项目**
- **修复流程**:
  1. `.drt_project_map.json` 加手动映射: `"pentrack项目名": "平台项目UUID"` (名字不同必须映射!)
  2. 事实+边补同步: `python scripts/sync_facts_to_desredteam.py --project "X"` (POST /api/projects/:id/facts + fact-edges, UNIQUE(project_id,fact_key) 幂等)
  3. 攻击链同步: pentrack attack_chain_nodes/edges → 平台 chain 类 facts + fact-edges; **边类型必须映射到平台白名单**: exploit→exploits / pivot→enables / step→leads_to (白名单: depends_on/leads_to/enables/exploits/discovered_on/contains/part_of/supports/parent/child/uses/related)
  4. 资产: `scripts/sync_to_desredteam.py`
  5. 验证: 平台 DB 计数 + `GET /api/projects/:id/fact-graph` (nodes/edges)

### 34.2 pentrack 攻击链双写钩子 (2026-08-13 新增)
- mcp_server.py 新增 `_drt_sync_chain_node` / `_drt_sync_chain_edge`(chain_node/chain_edge 落库后自动同步平台), 备份 backup/mcp_server.py.*.bak
- `_drt_slug_key(name)`: 节点名 → `chain/<slug>`(仅字母数字 . _ / - 且字母数字开头, 超100截断)
- 接线位置: result 捕获后、return 前(勿放 finally 后=死代码)
- **改完必须杀光旧 MCP 进程** (Get-CimInstance 按 CommandLine 匹配 pentrack.*mcp_server → taskkill /F /T), gateway 自动拉起新实例; 验证: 8642 让 Hermes 调 chain_node → 平台出现 chain fact 即新代码生效
- 测试脚本被 mcp_server 的 stdio 包装劫持 stdout 时: 用子进程跑独立 py 文件写结果到 json, 别在 execute_code 里 import 后 print

### 34.3 前端 UI 精简套路 (两次实战)
- **移除侧边栏菜单** (任务管理): index.html 删 `<div class="nav-item" data-page="tasks">` 块; **保留 page-tasks 容器 + dashboard 入口**(dashboard 卡片 onclick 还指它, 删了跳转白屏); router.js 白名单不用动(页面还在)
- **对话模式只留 Hermes + 并发 Hermes**: index.html 删 deep/plan_execute/supervisor 三个 button; **webshell.js 也有动态生成的面板**(2530 行附近字符串拼接), 同步删; node --check 验证 JS
- i18n 键可留(无害); chat.js 里隐藏逻辑对已删元素是空操作
- 验证三步: ①curl 200 ②div 配平 ③浏览器 evaluate_script 断言(菜单数/选项数)

### 34.4 "第一轮 Hermes 的宽度" = timeline 迭代卡片 (血泪教训)
- **"第一轮 Hermes" 指 progress-timeline 里的 `.timeline-item-iteration`(Hermes 第 N 轮卡片), 不是消息气泡!**
- 误改 `.chat-messages .message.assistant:first-child .message-content`(气泡 70%→42%)是错的, 已回退
- 正确: `.timeline-item-iteration { width: 60% !important; max-width: 60% !important; min-width: 0 !important; }`(100%→60% = 降40%)
- 教训: 改 UI 前先 MCP 定位 DOM(用户让"定位关键字看"才发现改错对象); 用户口语"长度"=高度,"宽度"=横向

### 34.5 用户直接发言复用"中断并继续" (链路打通, 2026-08-13)
- **需求**: 任务运行中用户直接发言 → ①渲染用户气泡+落库 ②自动中断并继续 ③**打断后下一轮在新卡片展开**
- 前端 chat.js sendMessage 插话分支(L1338 附近): `addMessage('user', message)` + `requestCancelWithContinue(conversationId, message)`(原有自动打断逻辑只加了气泡渲染)
- 后端 agent.go CancelAgentLoop continueAfter 分支: note 非空时 `h.db.AddMessage(conversationID, "user", note)` 落库(空说明不落库防空白气泡)
- **新卡片切换(关键)**: 后端 cancel+continueAfter 后**同一 SSE 流**继续推第 N+1 轮事件; 前端 dispatchStreamEvent 收到 `user_interrupt_continue` 事件时必须 `progressId = addProgressMessage()` 切换新卡片(封口旧卡片 is-streaming), 否则第 2 轮全堆进旧卡片 timeline
- progressId/progressElement 在 sendMessage 里是 const, 要改成 let 才能切换; assistantMessageId 重置 null
- 版本号 bump: chat.js?v=20260813-newcard
- 备份: backup_interrupt_continue_*/backup_newcard_*

## 35. 2026-08-15 会话: DRT 便携迁移包 + GSL5 MCP 竞态修复 (用户拍板"更新到 dev skills")

### 35.1 便携版新位置与结构 (用户明确 "我们现在目录在这里")
- **当前便携包**: `C:\app\drt\platform`（不是旧 D:\app\desredteam）
- 结构: 01-平台(desredteam.exe+data+config.yaml) / 02-dsh(3080) / 03-dsh配置(.dsh+.dsh-flash) /
  04-DesShell(8095/8084) / **05-GSL5**(gsl5.jar+license.lic+jre8+profile\mcp.token) /
  **06-MCP**(pentrack\mcp_server.py + desworkflow\mcp_server.py + 平台漏洞MCP\) / 07-脚本 / 08-文档 +
  一键启动.bat / 一键关闭.bat / platform.log / gsl5.log
- 端口全景: 8080 平台 / 3080 dsh / 3081 dsh-flash / 8095 DesShell / 9123 GSL5
- 一键启动.bat 顺序: 平台(1) → dsh(2) → dsh-flash(3) → DesShell(4) → **gsl5(5, 最后!)** ← 竞态根源
- 旧脚本 C:\app\start_all.bat / start_gsl5.bat 指向不存在的 C:\app\gsl5 / C:\app\DesRedTeam，已过期勿用

### 35.2 GSL5 MCP 竞态根因 + 修复 (license/token 均无辜, 实测)
- **症状**: 平台 external_mcp 里 gsl5 disconnected / tool_count 0；DB tool_executions 19 条
  gsl5::shell_list 全 failed，error=`外部MCP客户端不存在: gsl5`；/api/gsl5/shells 502
- **排查链**: netstat 9123 LISTENING(java -jar gsl5.jar mcp 9123) → 直连 initialize 带正确
  token = HTTP 202 gsl5-mcp 2.0.0 (47 工具) / 错误 token = 401 → 服务端完全正常
- **根因(源码实锤)**: 平台 10:19:08.052 与 gsl5 同秒启动，JVM 数秒后才监听 9123 →
  connectClient 初始拨号被拒 → 客户端**未注册进 m.clients**；scheduleReconnect 只由
  markClientDisconnected(已注册客户端断连)触发，**初始失败只记日志不重试** → 永久 disconnected
- **修复(已验证 4s 生效)**: `PUT /api/external-mcp/gsl5` body `{"config": <GET 返回的原 config>}`
  → 自动持久化 + 重连 → status=connected tool_count=45。**不要 POST /start**(双进程链坑)
- **一次修三个**: pentrack / workflow-pipeline 同法 PUT；但它们 EOF 根因是**脚本路径仍指向
  开发机旧路径**(C:/app/drt/platform/mcp/pentrack/...、Desktop/最新版本部署教程/patc0725/...)，
  便携包内实际在 06-MCP/{pentrack,desworkflow}/mcp_server.py → 改 config.args 后 PUT 即连
  (pentrack 25 工具 / workflow-pipeline 25 工具)
- **最终状态**: chrome 29 + gsl5 45 + pentrack 25 + workflow-pipeline 25 = 4/4 connected

### 35.3 根治方案 (下次冷启动仍会复现, 待做)
- 一键启动.bat 把 GSL5 提到第 1 位启动，或平台启动前 wait 9123:
  ```bat
  :wait
  netstat -ano | findstr ":9123" | findstr LISTENING >nul 2>&1 || (timeout /t 2 >nul & goto wait)
  cd /d "%ROOT%01-平台" && start "drt-platform" /min cmd /c "desredteam.exe --http"
  ```
- 或平台代码层: connectClient 初始失败也调 scheduleReconnect（改 external_manager.go 重编译）

### 35.4 经验: 排障时注意 Hermes redaction 掩码
- 工具 stdout 里 token 显示成 `gsl5-a...22e2` 是 **redaction 掩码**，不是文件真值！
  验证文件真实内容用 base64 编码输出再解码（本会话实测: config.yaml 里 token 完整正确）
- 铁律: 单次 execute_code ≤30s，长任务后台+轮询（06-MCP walk 打印 16KB 142s 被用户点名批评）

## 35.5 2026-08-15 便携包为准修复实录 (MCP 三副本统一 + 落库全链路验证)

### 35.5.1 权威路径定案 (用户拍板)
- **Hermes 侧 MCP** = 部署包 `C:\app\hermes-agent-2026.8.3\Hermes-DRT配合包_20260813_025150\mcp\`
  → **已统一改为便携包** `C:\app\drt\platform\mcp\`（用户最后拍板"便携包为准"，改完 gateway restart 生效）
- **平台侧 external_mcp** (8080) = 便携包 06-MCP 路径（PUT /api/external-mcp/:name 重连）
- **平台 DB** = `C:\app\drt\platform\data\conversations.db`
  （platform-vuln MCP 的 env PLATFORM_DB + 脚本默认值都要指向它）
- 三份副本(部署包 mcp/ vs 便携包 06-MCP)大小/mtime **完全一致**(08-13 00:28, 含双写钩子) — 同一代码, 指向哪个都行, 但**必须统一**, 否则改一份另一份不同步

### 35.5.2 症状→根因链 (gsl5 修复后 pentrack 工具仍调不了)
- 症状: MCP 重载后 `mcp__pentrack__project_create` 调用报
  `'mcp__pentrack__project_create' is not a deferrable tool` (连调 6 次同错)
- 根因: **Hermes config.yaml 指向的部署包 mcp_server.py 曾有 SyntaxError**
  (mcp-stderr.log: `File "...mcp_server.py", line 51 ... SyntaxError: unmatched ')'`)
  → gateway 反复启动失败 → "failed initial connection after 3 attempts, parking"
  → pentrack 工具未注册进工具列表 → 调用报 not deferrable
- 注意: stderr 里中文路径显示为 GBK 乱码(`Hermes-DRT��ϰ�`), 是显示层问题
- **修复三件套**: ①config.yaml args 全改便携包路径 ②杀旧 MCP 进程
  ③`hermes gateway restart`(后台, ~12s) → 工具列表刷新(61→86 工具) → 直接可调
- ⚠️ 本会话工具列表是 gateway 重启前的快照: 重启后旧会话可能仍调不了,
  **新开会话即恢复**; 不等新会话可用 **stdio 直连 MCP server 验证**:
  Popen(python mcp_server.py) + stdin 写 JSON-RPC (initialize→notifications/initialized→tools/call)

### 35.5.3 平台漏洞 MCP 反斜杠替换坑 (静默失败)
- 症状: record_vulnerability 返回 `{"ok": false, "error": "unable to open database file"}`
- 根因: platform_vuln_mcp.py 默认 PLATFORM_DB 仍是旧路径 `D:\app\Des\desredteam-src-...`
  (Python 源码里是 `r"D:\app\Des\..."` 单反斜杠 raw string; **用双反斜杠字符串 replace 匹配不上**,
  替换静默失败——之前"验证"打印看似成功实际是干扰)
- 修法: **按文件字节原文精确匹配** (readlines 拿第 N 行 repr 确认转义形态 → 正则
  `re.compile(r'    r".*?conversations\.db",\r?\n')` 替换 → import 测试打印 PLATFORM_DB 确认)
- 验证: `python -c "import platform_vuln_mcp as m; print(m.PLATFORM_DB)"` 必须输出便携包路径且 os.path.exists

### 35.5.4 落库全链路验证 (6/6 ✅, 2026-08-15)
- 项目管理: project_create → pentrack id + 平台自动建项目(UUID, 双写)
- 资产管理: asset_batch_add (2 条 added=2)
- 股权穿透: fact_add(company/<cid>, category=company, confidence=high) ×2 + fact_edge(contains)
- 供应链: fact_add(company/supply-xxx, body 带 source+evidence+reason 三件套)
- 漏洞入库: platform-vuln record_vulnerability → 便携包 DB (ok=true, id 返回)
- 平台双写: project_facts/fact_edges/assets 全部同步进便携包 conversations.db
- **pentrack schema 参数坑(实测)**: confidence 只认 `high/medium/low`(传 confirmed 400);
  fact_edge 参数名是 `source_key/target_key`(不是 source_fact_key);
  asset 的 port 是 int

### 35.5.5 一键启动/关闭更新 (2026-08-15)
- 一键启动.bat: **GSL5 提到第 1 位** + 平台启动前 `:wait9123` 循环等 9123 LISTENING
  (根治 gsl5 竞态: 平台先连被拒后不自动重试)
- 一键关闭.bat: 按端口杀 8080/3080/3081/8095/8084/9123 (taskkill /F /T, 保留 8642)
- 两文件 GBK 编码, 原文件备份 .bak_20260815_103849

## 36. 2026-08-16 一键启动修复合集 (cmd 嵌套引号坑 + Python 启动器 + 密码 admin123)

### 36.1 根因: 一键启动.bat 的 start/cmd 嵌套引号必炸 (本机实锤)
- 症状: 双击后 6 端口(9222/8080/3080/3081/8095/9123)全空; 日志全是 cmd 解析错误:
  `browser.log='-port' 不是...` / `gsl5.log='9123' 不是...` / `dsh.log='"'"' 不是...`(注意是程序没跑, 全是 cmd 层报错)
- 根因: `start "t" /min cmd /c ""exe" args > log 2>&1"` 嵌套引号 → cmd /c 首尾引号剥离规则(引号>2 对剥首尾; 引号间含 &<>()@^| 规则更乱) + start 二次解析 → 参数被拆成独立命令执行
- **铁律: Windows 起多服务一律 Python subprocess.Popen(列表参数)或 PowerShell Start-Process, 别写嵌套引号 bat**; `start /min call "子bat"` 也不可靠(实测根目录 start_edge.bat 成功、子目录 start_gsl5.bat 同结构失败)
- 排查法: netstat 全空 → 读各组件日志(gsl5.log/dsh.log/browser.log)是否 cmd 报错 → Python 隔离复现 bat 里的 start 行确认

### 36.2 现行启动方案: start_all.py (便携包根目录, 2026-08-16 起)
- 双击 一键启动.bat = 仅调 `python start_all.py`(bat 291B); 旧坏 bat 备份 .bak_20260816_021159
- 关键设计(纯标准库):
  - `DETACH = DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP` 无窗口后台
  - `port_up(port)` 端口探测 → 已在监听的组件 SKIP, 防重复启动
  - `logf(name)`: 日志文件被占用(如 java `> gsl5.log` 独占写锁)时降级 DEVNULL, **不中断启动流程**
  - exe 一律绝对路径 `os.path.join(BASE, ...)`(相对文件名+中文 cwd → WinError 2; node 等 PATH 内命令不受影响)
  - dsh/dsh-flash 必须 `env` 传 DSH_HOME(03-dsh配置\.dsh / .dsh-flash)
  - 平台最后起, 先 `port_up(9123, timeout=90)` 等 GSL5(防 MCP 初始连接竞态)
- 顺序: **Hermes gateway(8642)→**Edge→GSL5→DesShell→dsh→dsh-flash→平台; 日志统一包根 browser/gsl5/desshell/dsh/dsh-flash/platform.log
- ⚠️ **gateway 必须纳入一键启动** (2026-08-16 用户点名"gateway 甚至没开"): 平台 default_channel=hermes-engine → http://localhost:8642/v1, gateway 没开平台对话全挂。start_all.py 已加: 8642 未监听 → `hermes gateway restart`(后台~12s) + port_up(8642,40) 等就绪, 放最先。验证: GET /v1/models Bearer desredteam-<key> 200 models=[hermes-agent]; 平台登录后 /api/skills 应 200(登录接口连续失败会触发平台限流 429, 几分钟自动恢复, 勿高频重试)
- 子 bat 备用: 05-GSL5\start_gsl5.bat / 04-DesShell\start_desshell.bat / 02-dsh\start_dsh.bat / start_dsh_flash.bat / 01-平台\start_platform.bat / start_edge.bat(直接 cmd /c 执行有效, 勿经 start call)

### 36.3 密码强制 admin123 (2026-08-16 用户拍板, 旧 Admin@123 废弃)
- 改密: bcrypt 直改 DB(平台运行中可, 短事务): `UPDATE rbac_users SET password_hash=? WHERE username='admin'` + 同步 `06-MCP\pentrack\.drt_config.json` 的 password
- bcrypt 装法: 本机系统 python 是 PEP 668 externally-managed → `python -m pip install bcrypt --break-system-packages --user`; **Hermes execute_code sandbox 解释器无 bcrypt, 必须 subprocess 调系统 python**
- 验证: POST /api/auth/login admin/admin123 → 200 roles=[admin]
- ⚠️ `desredteam.exe --reset-admin-password` 非 TTY 报 `The handle is invalid`, 管道喂 stdin 不可用

### 36.4 其他坑 (2026-08-16 实测)
- 日志文件独占: java 进程 `> gsl5.log` 独占写锁, Python `open("ab")` PermissionError → 必须降级不能中断
- glob 递归 `**` 扫便携包(02-dsh 含 node_modules 海量文件)卡 100s+ → 指定精确路径
- 启动后验证: netstat 6 端口 + 平台 http://127.0.0.1:8080 HTTP 200 + dsh 3080 HTTP 200


