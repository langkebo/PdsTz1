# DesHack 方法论参考 (CC 记忆精炼)

## 1. API 攻击面提取

### 铁律: JS 提取必须用 desapi 引擎, 禁 grep/strings
- 下载 JS 用 bash curl (IO 操作), 分析必须用引擎
- 引擎: `apiPathFind_v2.py` 五模式 (框架感知 + method 推断 + 置信度分级 + 锚点 + baseURL 拼接)
- **逐个文件分析再汇总** — 合并多文件会框架误判 (3MB vendor 冲淡信号 → 全局判 react → 0 API)
- 引擎返回 0 时排查: 框架标记对吗? 文件数>1 时逐个跑? 补查无前缀 `/` 的 API 路径?

### 场景对照
| 场景 | 下载 | 提取 |
|------|------|------|
| SPA (Vue/React/Angular) | curl 所有 JS bundle | desapi 引擎, 五模式 |
| MPA (ASP.NET MVC/jQuery) | 下载 HTML 页面 | 提取内联 script / form action / a href / data-* (MPA 80% API 在 HTML 不在 JS) |
| SourceMap | SPA 第一件事查 `.js.map` | map 可访问 = 全量源码/路由 |

### 响应分类矩阵
- 200 + JSON → 完全开放 API, 最高优先级
- 200 + HTML + app.js/main.js → SPA 前端路由 (nginx fallback), 假阳性跳过
- 200 + 验证码 base64 → 登录验证码, 需处理
- 302 → 必须看 redirect_url: `/Home/Login`=需登录(记录), `/Error?aspxerrorpath=`=接口存在但运行时异常(**必须记录, 换方法/补参数**)
- 前端路由 (vue_routes/react_routes) 不是后端 API, 跳过

### 方法论
- SPA: 导航首页 → 下载所有 JS bundle → axios.get/fetch 提取
- MPA: 六步法 (下载 HTML → form/a/data-* 路由 → 内联 script 五类正则 → Controller/Action 组合爆破 → 302 分类 → 递归)
- 多源无闸门并行: DesJsFinder / fetch-js / route-scan / CDP monkey-patch / 手动发现, 各格式是补集不是备胎, set() 去重合并
- desapi 跑完必须读详细输出: API_PATH 列表 (api_path/method/certainty/anchor) + 统计摘要 (框架标记/锚点分布) + 危险API (DELETE/PUT/POST)
- desapi 200 → 立即 `-x http://127.0.0.1:8080` 转发 Yakit/Burp 被动扫描 (SQLi/XSS/敏感信息全靠它)

## 2. 前端认证绕过

- **前端绕过 ≠ 后端绕过**: 只能渲染 UI 空壳, 真正边界在后端 API。用途: 暴露内部路由/Store 配置/隐藏子系统
- **Vue 2 (Nuxt)**: 清路由守卫直接跳转 (页面有 `#__nuxt` 容器, firstElementChild.__vue__ 可访问)
- **Vue 3 (Vite)**: XHR 拦截 + initScript (页面有 `#app` + `__vue_app__`)
- 铁律: Vue 守卫绕过最多 5 分钟, 不突破就换
- 绕过后可做: SPA 路由提取 (router 配置 → 功能模块分布), 隐藏子系统发现

## 3. SQL 注入

- 核心 = **闭合 + 注释**: 数字型无需引号 AND 直接拼接; 字符型 `'` 闭合 + `#` 注释 (MySQL 最可靠行尾注释)
- 五步检测: 连锁检测 (`'`/`''`/`'''` 响应波动) → 报错注入 (extractvalue/updatexml, 最快) → 布尔对比 (AND 1=1/1=2) → 时间盲注 (SLEEP/WAITFOR/pg_sleep, 最后手段) → 提数 (ORDER BY → UNION → information_schema)
- **ln(0)/ln(1) 盲注**: MySQL + Oracle 双兼容, 避开引号过滤
- **Oracle instrb() + chr()**: 绕过关键字过滤
- **JSON 脏数据 WAF 绕过**: 利用 JSON 解析差异
- 不超过 3 轮 payload 无差异立刻跳过
- MySQL WAF Bypass 30+ 手法已在 Pikachu 实测 (见 sql-injection-methodology.md)
- Pikachu 靶场: http://<IP>:8765/ (sqli_id 数字型 post / sqli_str 字符型 get)
- sqlmap: `python C:\Users\test\Downloads\sqlmap-master\sqlmap-master\sqlmap.py -u "..." --batch`

## 4. 内网横向

- **不要在跳板机上 curl**: 本地 shell → 隧道 → 跳板 → SOCKS5 → 内网资产
- 三种隧道: SSH -D (`ssh -D 1080 root@jump -N -f`) / NPS 管理后台 API (type=socks5, 只需 port+client_id) / chisel (多路复用)
- **TCP 可达 ≠ ping 通** (防火墙拦 TCP 放 ICMP): 建隧道后先测 TCP, 不看 ping
- fscan 只需要 `-h 目标 -np` (-np 同时含端口扫描+服务识别+弱口令爆破+Web指纹), 不要乱加参数
- 同一台机器不重复传文件; MCP 失效用直连 API; 长耗时异步跑; 不要从 C2 直接扫内网
- C2 API: `/api/terminal/shell` 必须同时传 clientId + command (`{"id":"1","clientId":1,"command":"whoami"}`)
- 标准链路: 弱口令/默认口令 → 管理后台 → Nacos/配置中心 (search=blur 列全部配置再逐个读) → 内网凭据 → 堡垒机接管

## 5. Nday 利用 (指纹→POC)

- ehole 指纹识别应用名 → wpoc 目录 (2.4K POC 按应用分类) 精确目录匹配 → 关键词模糊搜 (PowerShell Select-String 比 grep 快 3 倍) → Nuclei 副库 (13.5W 模板按 cve/apache/thinkphp 分类, 必须按分类目录查, 禁递归全文搜)
- 常见组件攻击链路: 认证类 (弱口令→默认密码→认证绕过→Token伪造), 配置类 (Swagger泄露→API文档→直调数据接口)
- 案例: NPS auth_key 绕过 → 后台接管; 禅道认证绕过 → 创建管理员 → 前台 RCE → webshell
- GitHub 源码收割: 开源项目先拉源码搜默认凭据 (application.yml/config.js/初始化SQL/WebSecurityConfig permitAll/JwtUtils header 名)
- 微信密钥验证链; JWT 默认密钥测试 (如 dev-jwt-secret-change-me-please)

## 6. AI 资产未授权 (端口即指纹)

- FOFA 按端口一把梭: Ollama `:11434` (/api/tags), Qdrant `:6333` (/collections), Milvus `:19530` (gRPC), ComfyUI title=ComfyUI (/system_stats)
- 未授权探测: 返回 200 JSON 即未授权

## 7. 深度利用组合拳 (6 检查点)

1. 泄露数据 → 挖管理凭据 (passwordLevels/operationPermissions 类表)
2. openapi 全方法测试: GET 通 ≠ 全通, 逐个试 POST/PUT/DELETE
3. 白区接口最值钱: douyin/* subscription/* ai/* 越权高发 (第三方 token 代理读商家订单)
4. 资源型接口双方向: 创建+销毁双无认证 = DoS 双刃剑
5. 附件/静态资源单独测鉴权: /api/uploads/* 与主接口分开测
6. 前端活着后端挂也挖: 后端 502 别放弃, 前端 JS 挖完整 API 面 + 硬编码凭据 (NAS 凭据等)
- 升级追问链: 泄露→凭据? 读→写? 写→接管? 接管→横向/RCE? 追到追不动为止

## 8. 常用攻击模式 (2026-08-03 chrome-hack 验证, 跨目标可复用)

- 全库导出接口: 先测 /api/db /api/export /api/dump /api/backup, 可能一接口打穿全库
- 第三方 token 代理越权: 系统集成抖音/微信/阿里时, 测 `<vendor>` 前缀接口未授权 + 是否泄露缓存 token
- 未授权改密面: change-password 返回业务错误而非 401 = 改密面未授权
- 认证缺陷: 业务角色空密码
- 完整 CRUD 未授权
- JS 泄露真实端口; 微信 openid 泄露

## 9. 报告与输出

- 先确认模板 (secreport.md 风格), 不自行设计
- 截图必须 `![]()` 嵌入报告正文, 存文件=没完成
- 三格式输出: CSV (可导入) + JSON (程序处理) + MD (可读)
- 每条接口记录: 请求包 → 响应示例 → curl 命令 (POC 可一键复现)
- WPS/HTML 漏洞汇总表 13 列标准格式; xlsx 优先 python-calamine 引擎 (openpyxl 遇损坏样式报 Fill() 错误)
- 中间文件放 `桌面/tmp`, 不污染桌面

## 10. 跨平台/编码

- 禁裸 open(): 必须 `encoding="utf-8", errors="replace"` (Windows 默认 GBK → UnicodeDecodeError)
- 禁裸 `python -c` 在 Bash 下调用 (编码崩溃); PowerShell 内联 ≥5 行/条件/循环 → 写 .ps1 文件
- tempdir: Python 用 tempfile.gettempdir(), Bash 用 $TEMP (Windows 无 /tmp)
- 工具启动固定: `os.system('start "标题" 工具.exe 参数')`, 禁 PowerShell Start-Process
- JSON 请求固定: `python api_request.py POST <url> --json '{...}'` (PowerShell curl 引号地狱)
- PS 5.1 不支持 && → cmd.exe /c 包裹
- python3 在 Git Bash 可能指向 MS Store 转发器 (exit 49) → 用 python 或修正 PATH
