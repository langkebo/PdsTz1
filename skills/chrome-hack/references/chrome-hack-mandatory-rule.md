---
name: chrome-hack-mandatory-rule
description: 渗透测试必用 chrome-hack skill 铁律 — 浏览器侧业务API发现/参数fuzz/SQLi注入是每个有Web面的目标的必经环节
metadata: 
  node_type: memory
  type: feedback
  originSessionId: <SESSION_ID>
  modified: 2026-08-02T06:18:53.356Z
---

# 渗透测试必用 chrome-hack skill（铁律）

**来源：** 2026-08-02 用户明确指示：参数提取fuzz + 真实API SQLi注入加入 chrome-hack，且**渗透测试必用此 skill**

## 铁律

> **任何目标只要发现有 Web 界面（尤其 SPA/Vue），第一轮就必须调用 chrome-hack skill，用浏览器发现业务侧 API。不得跳过直接进入其他测试。**

## 为什么

- 静态提取（正则扫JS / jjjjjjs / desapi）大量漏掉真实 API：动态路由、懒加载chunk、baseURL拼接、跨域、登录后才请求的后台接口
- 浏览器执行 JS 是**唯一能发现运行时 API** 的手段——组件 mounted 自动发请求，即使 401 也暴露接口清单
- 参数 fuzz + SQLi 必须作用在**真实存在的 API** 上（运行时才知道参数名），静态提取连 API 都拿不全，更别提注入

## 怎么执行（chrome-hack 6 步闭环）

```
1. 框架判断 + 运行时路由提取   (chrome-hack.js ① / Get_Vue_0.js)
2. 注入 API 捕获 Hook          (chrome-hack.js ② = hook_fetch + hook_xhr)
3. 路由守卫绕过 (需要时)        (chrome-hack.js ④ = Clear_vue_Navigation_Guards)
4. 遍历路由 → 抓 API            (chrome-hack.js ⑤ + list_network_requests)
5. API 未授权探测              (parallel_probe.py)
6. 参数 fuzz + SQLi 深入        (param-fuzz.py → 有效参数 → biz-sqli-manual 手工注入)
```

配套工具（[[pentest-aggressive-before-access]] 已记录）：
- `vue_route_extract.py`（静态路由提取 + --fuzz 兜底）
- `parallel_probe.py`（并行 API 探测）
- `param-fuzz.py`（参数批量 fuzz + SQLi 概率分级）
- `biz-sqli-manual` skill（真实 API 手工 SQLi）
- `AntiDebug_Breaker-3.0.8`（完整 hook 库：fetch/xhr/crypto/cookie/守卫绕过）

## 手工 grep JS 路由的铁律

> **凡需手工从 JS 文件 grep 路由/参数 → 强制用 desurl.html 的 URI 方案，不得现场自编正则。**

- **方案源**: `D:\desurl.html`（10 策略路由提取 + 6 策略参数提取 + JS 属性链反误报）
- **CLI 落地**: `AIENV\toolkit\desurl_extract.py`（desurl.html 方案的命令行版）
  ```bash
  python AIENV\toolkit\desurl_extract.py uris <js文件或目录>     # 提取路由(带策略来源)
  python AIENV\toolkit\desurl_extract.py params <js文件或目录>   # 提取路由+参数
  python AIENV\toolkit\desurl_extract.py domains|ips|baseurl <文件>
  ```
- **为什么**: desurl 方案已覆盖 path/redirect/url/href/data-active/location/axios/jQuery/纯URL/字符串字面量 10 策略 + 参数上下文分析，且内置 STATIC 黑名单和 JS 属性链过滤（camelCase/PascalCase/单字符段/纯数字段），反误报远强于现场编的正则
- **已验证**: 对<客户公司> JS 提取出 /api/v1/desktop/engine、/v1/pam/vault、/api/v1/files/upload/chunk 等真实 API

## How to apply

1. 拿到目标（IP/URL/端口）→ 有 Web 面 → **先调 chrome-hack skill**
2. 跑完 6 步，把 路由+API+参数+注入状态 记入 findings
3. 发现 API 后必须过 param-fuzz（提取参数）→ 有参数就测 SQLi
4. 无 Web 面（纯API/非浏览器应用）才跳过本 skill

## API 发现优先级（2026-08-02 FOFA实战铁律）

> 8 个 FOFA Vue 目标突破，**API 提取全靠 P0/P1，jjjjs/desjs 一个都没用上**。这就是为什么必须"嗅探优先"。

```
P0 官方API文档: /openapi.json /docs /swagger  → 一次拿全量(龙王泉44API/大风堂314路由)
P1 浏览器嗅探:  打开站点等3秒 list_network_requests  → 真实请求(公众号/api/cs/*)
P2 HTML读前缀:  const API='/live-api/' → 直播后台
P3 弱口令登录:  登录后后台功能触发更多API → 匠宅35用户
P4 静态兜底:    jjjjs/desjs/desurl_extract 只用在前3条无果时
```

**原理**: 静态脚本"猜前端可能调什么"(正则匹配拼不出的动态URL)，浏览器嗅探"看前端实际调了什么"(JS运行时拼好的最终URL)。后者永远更真实。

## 静态工具定位（desurl_extract 等）

- desurl_extract.py / vue_route_extract.py / jjjjs / desjs 都是 **P4 兜底**
- 有 openapi 或浏览器嗅探结果时，**不跑静态工具**
- 静态工具只在: 无官方文档 + 页面不自动请求API + 需要找隐藏路由时用

## 突破后必须追利用闭环（2026-08-02 新增铁律）

> 本轮 2 次断链：云售JWT没横向、民航48密码没复用、工程合同备份没深挖。
> **拿到凭据/数据后，必须追 3 类利用，不得停在"确认漏洞"。**

```
1. 横向:   拿到用户A的token/凭据 → 尝试访问用户B的数据/管理接口
           例: 云售JWT permissions:["all"] → 应测其他租户/用户数据
2. 复用:   拿到明文密码 → 尝试登录同系统其他入口/关联系统
           例: 民航CKG+工号密码 → 应试考勤/排班系统登录
3. 深挖:   拿到备份/文件 → 解包看内部数据
           例: 工程合同3.35MB备份 → 应解压看表结构/用户/财务
```

**判断**: 每个高价值发现后问"这个能横向/复用/深挖到什么程度"，追到追不动为止。

## 场景化路径推导（进不了后台找 API）— 2026-08-02 落地

> 进不了后台 ≠ 找不到 API。前端 JS 本身就是 API 线索库。

### 工具: `AIENV\toolkit\api_path_expand.py`
融合 DesJsFinder-ext 的 dict-generator + api-filter + framework-detect 设计:
```
用法:
  python api_path_expand.py extract app.js --base http://target  # 从JS提种子
  python api_path_expand.py expand "/api/order/list" --base http://target --framework react --probe
能力:
  1. 框架模板: vue/react/yudao/spring/thinkphp 内置路径模板
  2. 种子变形: /create→/update /get→/detail /page→/list /admin-api→/api
  3. 业务语义: /order/list → /order/detail /order/create /order/export /order/count
               /login → /captcha /refresh /logout /reset-password
  4. 参数补全: pageNo/id/channel/status
  5. 方法推断: login/create→POST update→PUT delete→DELETE
  6. 风险分类: CRITICAL/HIGH/MEDIUM 排序 (先测高危)
  7. 活的判定: is_real_hit 过滤业务码404("code":404/Cannot GET)/泛解析HTML/空body
```
实测: 问道仓储(进不了后台) 100+候选 → 精确命中 login 接口, 零假阳性

### DesJsFinder-ext 值得学的设计 (`C:\Users\<用户>\Desktop\最新版本部署教程\DesJsFinder-ext`)
- `src/core/dict-generator.js` — 框架模板 + 路径变形 + 参数组合 (最核心)
- `filters/api-filter.js` — 路径提取 + 风险分类(Actuator/交易/敏感=CRITICAL) + 方法推断
- `filters/framework-detect.js` — 框架识别 + VITE_GLOB_API_URL 前缀提取
- `filters/response-fingerprint.js` — 响应指纹 (未读, 下次看)

### 核心原则: 脚本是死的, 我要活
- 工具只做机械推导, 我要注入业务语义/场景判断
- 例: 识别到若依 → 套 yudao 模板; 识别到 /live-api/ → 推导同前缀业务
- 遇后端响应 "Cannot GET" → 业务404, 不是命中

### React/Webpack 框架细节（2026-08-02 三框架练习落地）
```
React 内联 Babel: index.html 内联 script 含全部业务+API → 优先抓内联
  (宠物医院 273KB 内联 → 未授权 NAS 凭据 admin/pMt20250817)
React + Webpack: 路由在 main.js 可提, 但 API 在懒加载 chunk
  (水滴家园: 路由/role/business 提出, API 需登录加载chunk)
  处理: 路由提取后 API 不全 → 先登录进后台再提
Webpack + Vue(若依): webpackJsonp + chunk-libs/app.js
  (机动车检验: baseURL=/association 自定义前缀)
  必须从 JS 找 baseURL, 不能只试 /api
```

### 自定义 baseURL 定位（2026-08-02 练习）
- 前端 JS: baseURL:"/xxx"、VUE_APP_BASE_API、VITE_GLOB_API_URL
- 常见自定义: /association /gui /live-api /admin-api /prod-api /dev-api
- 定位后所有 API 拼前缀再测

### Next.js/SSR（2026-08-02 实战, 2 目标验证）
- App Router: __NEXT_DATA__无, 业务在Server Actions+独立/api/路由 → 测独立路由
- Pages Router: __NEXT_DATA__有buildId → /_next/data/{buildId}/{path}.json 数据接口
- 登录字段名常非标准{account,password}{name,role,password} → 从报错反推
- **业务角色可能无密码**: 隐患系统 {name,role,password:""} 业务角色直接登录 = 认证缺陷

### 响应回显→反推可注入参数（2026-08-02 资料学习, chrome-hack Step7）
> 最强API漏洞挖掘: 响应体内部字段名 → 识别语义 → 反推为可注入参数
```
三步: ①响应泄露参数名(服务端回填的内部开关, 非客户端传的)
     ②语义反推(*Flag/*Mark/*Allow/sign*/cross* 等)
     ③主动注入验证(带=绕过成功)
判断漏洞: 参数名来源=响应回显(信息泄露) + 后端缺归属/状态校验
影响量化: 资源耗尽/计费损耗/账户锁死, 不算"能绕过"要算影响
测试纪律: 可逆(测完恢复不留污染) + 证据链(原始响应片段) + 落库
```

### 双通道 API 提取（2026-08-02 落地, 提取最完整）
> 单独用哪个都不完整, 必须合并。实测本地生活AI: 手动30个(漏模板字符串), desurl更多(漏${}拼接), 合并≈95%。

```
通道A desurl_extract: 提取字面量API(覆盖 string_literal/raw_url/axios_fetch/router)
  python AIENV\toolkit\desurl_extract.py uris local.html
通道B 浏览器evaluate: 补模板字符串(desurl正则匹配不到带${}的)
  匹配 /api/data/overview?shop_id=${id} 和 /api/goods/${row.id}
合并去重 = 完整业务API面
```

**铁律**: 提取 API 必须双通道都跑, 先 desurl 再浏览器补模板字符串, 不单独用任何一个。

## P0 工具（2026-08-02 落地）

- **`AIENV\toolkit\api_docs_probe.py`** — P0 官方API文档批量检测
  - `python api_docs_probe.py --targets "http://a:8000 http://b:443"`
  - 自动测 14 个 docs 路径 (openapi.json/v3-api-docs/swagger-ui/docs/redoc...)
  - 严格判定(需含 paths 字段, 排除 "No static resource" 兜底假阳性)
  - 实测: 6目标命中2 (本地生活AI 158API + 品牌运营8API)
- 每到一个站**先跑此工具**, 命中 openapi = 全量 API 白给

相关记忆：[[pentest-aggressive-before-access]]（权限获取期大胆）、[[multi-agent-pentest-architecture]]（Agent并行）、[[vue-frontend-bypass]]
