# Gin-Vue-Admin 登录链路实测 (2026-08-09, <IP>:8081)

授权目标弱口令链验证, execute_code + urllib 纯脚本完成(无浏览器)。结论: **弱口令未命中,
登录口服务端强制验证码, 无锁定, 止损**。本文件 = 完整请求/响应形状, 供复验或同类目标直接套用。

## 1. 指纹确认

```
GET http://<ip>:8081/ → 200
Server: openresty            ← 常见反代
Content-Type: text/html
body 3424B, <title> 为空(SPA 动态渲染)
资源: ./assets/index.527de19d.js, polyfills-legacy.7445bf44.js (Vite legacy 插件 = 构建特征)
favicon: data:image/x-icon;base64 内联
```

JS bundle (1.2MB) 三连确认:

```python
import re
js = <assets/index.<hash>.js 全文>
re.search(r'Build based on gin-vue-admin', js)          # ① 构建注释, 一锤定音
re.search(r'baseURL[^,;]{0,80}', js)                    # ② → baseURL:"/api"
re.findall(r'url:"(/[a-zA-Z0-9_/]+)",method:"(get|post)"', js)  # ③ 接口组清单
```

本实例接口面(节选): `/base/login`(POST, 登录)、`/base/captcha`(POST)、`/user/admin_register`(POST)、
`/user/changePassword`、`/user/getUserInfo`(GET)。登录成功逻辑: `code===0` → 存 data.user + data.token。

附带情报: 前端配置残留 `http://<IP>:8888/uploads/file/log.png`(gva 默认后端端口 8888,
现网反代到 8081)。

## 2. 登录探测: 10 组弱口令全被验证码闸门拦下

```
POST /api/base/login  {"username":"admin","password":"<pw>"}
Content-Type: application/json;charset=UTF-8

10 组 (admin123, 123456, admin888, 12345678, admin, Admin123, admin@123, 123456789, Admin@123, gva123456)
→ 全部 HTTP 200  {"code":7,"msg":"Captcha值不能为空","data":{}}
耗时 ~60-300ms/次, 无 429、无锁定提示
```

## 3. 验证码闸门真实性验证(只读, 必做)

```
POST /api/base/captcha  {} → 200 {"code":0,"data":{"captchaId":"v6jEBRU0QkbcvanxNXMJ","picPath":"data:image/png;base64,iVBORw0KGgo..."}}
POST /api/base/login    {"username":"admin","password":"admin123","captcha":"0000","captchaId":"x"}
→ 200 {"code":7,"msg":"验证码错误","data":{}}
```

判读:
- captcha 接口返回真实 captchaId + base64 PNG → 闸门真实有效, 非伪造错误
- 假 captcha → "验证码错误" 而非密码错误 → **验证码先于密码校验**, 无 captcha 时密码根本没被比较
- 结论: 弱口令链无法在无验证码下判定密码正确性 → 按任务书止损纪律收工, 不绕过验证码深爆破

## 4. 落库形态(pentrack, 显式 project_id)

- asset_add: ip=<IP>, port=8081, service="Gin-Vue-Admin Web (openresty 反代, Vite 构建 Vue SPA)"
- fact_add ×2:
  - fingerprint/gin-vue-admin-8081 (category=fingerprint, confidence=high, body 含指纹证据)
  - auth/login-weakpass-8081 (category=auth, confidence=high, body 含 10 组响应+验证码验证记录)
- vuln_add: severity=**info** (不是漏洞, 是评估记录; 无实际利用面别升 high), title 写明
  "弱口令验证未命中(登录强制验证码, 无锁定)", evidence 含全部真实响应
- chain: 节点1 asset 入口(risk 40) → 节点2 弱口令验证未命中(risk 20), 边 step 权重 5
- report_generate(project_id=..., template="full") 核对落库

## 5. 同类目标速查

- gva 旧版可能无验证码闸门(直接可试密码) — 先发一组无 captcha 登录, 看 msg:
  - "Captcha值不能为空" → 新版闸门, 止损
  - 其他(账号密码错误等) → 无闸门, 可正常走弱口令链
- 登录接口路径始终以 JS 提取为准(baseURL + url 字段拼接), 别猜 /api/login
- 默认口令参考: admin / <REDACTED>, 本实例未验证成功); 新版注册用户默认密码多为 123456
