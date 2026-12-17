# 实战案例方法论 (来自 desArtical training 5 篇攻防案例)

> 来源: 中信证券 SRC 实战案例总结 (2026-07 归档), 已提炼为可复用攻击模式。

## 1. SQL 注入实战 (8 案例)

### 三步探针法 (布尔盲注通用)
对任何字符串参数: 原始请求(基准) → 真条件 → 假条件, 靠**响应长度差异**判定注入:
```http
Probe 1: positionName=客户经理
Probe 2: positionName=客户经理' and user like 'I_RECRUIT%   // 真→正常长度
Probe 3: positionName=客户经理' and user like 'NULL%         // 假→空/500
```
先手动确认参数可控/拼SQL/有无WAF, 不要上来就 sqlmap。

### 排序参数报错注入 (ORDER BY 子句)
`sortType` 类参数拼在 ORDER BY 时, 用 case when + exp 溢出做布尔判断:
```http
sortType=(case when length(current_user)>6 then id else exp(720) end)
sortType=(case when database()='managesystem' then id else exp(720) end)
# 假条件 → MySQL 报错 "DOUBLE value is out of range"
```

### Oracle instrb() 除零盲注
```http
action=40845&cardid=1'-1/(instrb(user,'HSRUN10')-1)-'
# 匹配→instrb>0 → (n-1)可能为0→除0报错; 不匹配→(0-1)=-1→不报错
```
配合 `chr()` 拼接绕过关键字过滤: `chr(80)||chr(72)||chr(79)` = `PHO`, 绕过黑名单字母过滤。

### JSON 脏数据绕过 WAF
大量无效字段分散 WAF 注意力, 真正 payload 放另一个嵌套层次字段中 (WAF 只检第一层):
```json
{"user": {...正常字段...}, "x": "大量脏数据", "request": {"sort_field": "rand(length(user())=19)", ...}}
```

### 加密参数注入
`encrypt=` 整段加密的参数 → **先在 JS 里找解密函数**, 解密后再注入:
```
encrypt=pageNo=1&pageSize=20&cpdmhmc=&gsdm='||case when user='IFM60' then 1 else 1/0 end||'
```

### 参数快查表 (SRC 高频注入点)
| 参数特征 | 注入类型 |
|---------|---------|
| 查询关键词 (positionName, crtarCode) | 布尔盲注 |
| 排序字段 (sortType, orderBy) | 报错注入 (case when + exp) |
| 业务编号 (discount, cardid) | Oracle instrb 除零 |
| 加密参数 (encrypt 内 gsdm, wjlx) | 布尔 + 报错 |

## 2. 微信密钥泄露 (corpsecret 接管企业微信)

- **JS 搜索关键词**: `corpsecret`(最高危) / `corpid` / `appid` / `secret` / `access_key` / `apiKey`
- **利用链**: corpsecret + corpid → `GET https://api.weixin.qq.com/cgi-bin/token?grant_type=client_credential&corpid=X&corpsecret=Y` → access_token (2h) → 可:
  - media/upload 传文件到素材库; message/custom/send 给任意 openid 发钓鱼消息
  - datacube 用户画像; media/get 下载私密文件
- **小程序反编译**: 解包 .wxapkg → 搜 `wx+16位hex` appid → 找对应 secret → 同 API 验证
- 同一个 appid 多个业务共用 = 一钥影响多系统
- 根因: 前端取 token 必然暴露, 正确做法后端代理

## 3. 越权 + 信息泄露 (全链路)

- **IDOR 三种姿势**: 改 MobileNo/ID 参数水平越权; **参数置空返回全量** (`wbkhbh=&czbz=0` 后端有参才隔离); **删 Cookie 仍可操作** (完全信任前端参数)
- **heapdump**: `/actuator/heapdump` 下载 JVM 堆转储 → MAT 提取 数据库密码/Redis密码/AK/SK/JWT签名密钥/内网地址。一个 heapdump = 一个系统全部家底 (持久凭证, 不亚于 RCE)
- **响应体 PII 扫描**: 200 响应不能只看"能访问", 要看 body 字段 — `certiNo`(身份证)+`bankAcco`(银行卡)+`nameInBank`(姓名) 同现 = CRITICAL
- **报错调用栈**: 500 页面泄露包名/类名/方法名/行号 → 推断框架版本与路由结构
- **组合拳**: 未授权上传 → 拿 fileId → 遍历 fileId 下载全部敏感报告
- 修复同一件事: **后端不信任前端传来的任何身份标识** (从 Session/Token 取身份)

## 4. 验证码安全 (短信轰炸/爆破/返回前端三连)

- **短信轰炸**: 并发绕过单线程频率限制 (Turbo Intruder / concurrent.futures 30-80 并发); 换号轮流 + 换 X-Forwarded-For/UA 组合
- **4 位爆破条件**: 无错误次数限制 + 有效期>5min = 严重 (10000 组合); 有效期<5min 约 10% 成功率(中危)
- **验证码返回前端**: `data.smsCode` 直接回给客户端 = 直接绕过; 纯客户端校验可改 JS 跳过
- **风险评估**: 风险 = 位数复杂度 × (1/错误限制) × (1/时间窗口)
- 修复优先级: P0 不返回前端 > P1 绑定手机号 > P2 错误次数限制 > P3 ≥6位 > P4 图形验证码 > P5 并发频率限制

## 5. 逻辑漏洞 (打破设计假设)

- **Token 复用**: 忘记密码流程生成的 token 未做 scope 隔离, 可调其他 API (queryResume 查简历)。token 生成不校验邮箱所有权, 甚至图形验证码就能拿 token
- **固定密码遍历**: 密码固定 (147258/123456 base64), 遍历 account/fundAccount, **靠响应长度差异**判断正确 (452 错误 vs 607 正确); 2 分钟可破一个
- **流程脱钩**: OTC 登录短信校验与客户号密码登录脱钩 → 自己手机号过校验, 爆破别人账号
- **并发反馈覆盖**: 并发提交恶意内容覆盖正常用户反馈
- **通用检测框架**:
  - 流程断链: 忘记密码 token 能调别的 API? 短信校验后能绕过密码? A 的验证码能登录 B? 能跳步?
  - 参数篡改: 删 Cookie 还能操作? 固定一个参数遍历另一个? 参数空/0/1 返回全量?
  - 并发: 并发提交竞态? 并发绕过频率限制?
- **高产区**: 忘记密码 + 登录流程 (开发者安全精力都在技术漏洞上, 忽略流程设计)

## 核心认知

- 渗透本质是信息收集; 先看前端 JS 和后端报错, 再扫端口
- 花 30% 时间分析业务逻辑 > 花 100% 时间跑扫描器
- 响应 body 是下一轮攻击的参数来源
