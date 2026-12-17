# 实战案例: <IP> (Raven) 全端口覆盖 — 2026-08-04

靶场环境: 3 flag + 1 RCE + 6 系统批量泄露。本文件是 api-attack-playbooks 各打法的
实测出处, 供复现与对照。

## 环境概况

- 主机: Debian, Apache/2.4.10, hostname Raven
- 20+ Docker 容器端口 (docker-proxy 监听), 910x=Vue 前端 / 920x=FastAPI 后端 成对
- fscan 只扫出 10 个常用端口, 9101-9106/9201-9206 全靠用户主机 netstat 发现

## Flag 清单

| flag | 端口 | 打法 |
|:---|:---|:---|
| flag{range1_dam_swagger_jwt_bypass} | 8001 DAM | 打法3 JWT 伪造 |
| flag{range2_safechat_sms_leak_chain} | 8003 SafeChat | 打法4 验证码泄露链 |
| flag{range3_ecommerce_idor_admin} | 8005 ECMall | 打法5 隐藏接口 |

## 8001 DAM (打法3 完整链)

1. spray 标 `/swagger-ui.html` MEDIUM (S:5 L:270 "json data")
2. 浏览器打开 → 直接返回 swagger 2.0 JSON, 泄露 `jwt_secret: <REDACTED>`
3. `GET /api/debug/config` 未授权 200 → 确认 secret + preview_token
4. HS256 伪造 `{"sub":"admin","role":"admin"}` → Bearer → `/api/admin/dashboard` 200 + flag
5. 数据面: `/api/admin/users` 4 用户、`/api/dam/list` 大坝数据

## 8003 SafeChat (打法4 + 教训)

- api.js 硬编码 `X-API-Key: <REDACTED>`
- **教训**: 主 agent 假设验证码 4 位, 子 agent 白跑 112,200 次 (11 轮 0000-9999,
  374 个验证码窗口) 0 命中 → 判定位数假设错误 → 实际 6 位
- 真链: 弱口令 `admin/admin888` → `/api/internal/message` 明文泄露 50 条验证码
  (`messages[].code`), `/api/v1/sms/fallback` 同泄露
- 用泄露码 845067 → sms-login 200 → dashboard flag
- 无 cookie 关联、无锁定、无消耗限制 (可无限尝试)

## 8005 ECMall (打法5)

- api.js 注释泄露 `/* hidden admin: /admin/v2/dashboard?debug=1 */`
- 硬编码 `X-API-Key: <REDACTED>`
- `GET /admin/v2/dashboard?debug=1` 未授权 200 → admin_token + jwt_secret + flag
  (无 `?debug=1` 则 403 — debug 参数开关)
- `/api/user/info?id=1..3` IDOR 遍历, `/api/product/list` 未授权

## 8080 XXL-JOB (打法2)

- admin / <REDACTED> → cookie → jobinfo → GLUE IDE
- 踩坑: `/jobinfo/update` 不更新 GLUE 源码; 正确走 `/jobcode/save`
- logDetailCat 的 triggerTime 要 epoch 毫秒 (ISO 串报错)
- RCE 输出: root, 容器 a7b33d6e6f99
- 内网: <IP> 执行器 / <IP> MySQL:3306 / <IP> 调度中心:8080
- 9999 = 执行器端口 (beat/idleBeat/kill/log 全通)
- 任务残留: glueRemark=pwnd!, /tmp/M.java + mysqlp*.pl (前攻击者 MySQL 爆破脚本)
- 执行器容器: 无 python3/javac/xxd, 有 perl+openssl (mysqlp.pl 缺 Digest::SHA 用不了,
  mysqlp2-5.pl 用 openssl 方案)

## 9201-9206 FastAPI 群 (打法1, 6/6 openapi 全开)

| 端口 | 系统 | 关键发现 |
|:---|:---|:---|
| 9201 | 云水配送 | 全业务未授权 (客户/库存/销售/员工), PII: 身份证+银行卡 |
| 9202 | 萌宠诊所 | /api/system/config 泄露 NAS 凭据 admin / <REDACTED> → /nas/files?username=&password= 认证 (query 参数, Basic 失败) → 配置备份 → DB 凭据 pet_admin/PetDb@2026 @<IP>:3306 + admin 密码 <REDACTED> |
| 9203 | 客户关系 | 未授权 clients/leads/users |
| 9204 | 楼宇资产 | /api/users 明文密码 manager/Luyu@2026 |
| 9205 | 智能运营 | /api/config 泄露 LLM key; 注册即 token; AI 免费调用 |
| 9206 | 合同管理 | 注册接受 role=admin 提权; /api/backups/download/{任意名} 返回固定 gzip (数据库导出) |

- NAS 下载含路径文件名: 用 basename (去掉 2026-08/ 目录) 才 200
- 9206 备份返回的 gzip 解压 = 完整数据库导出 (users 哈希 + contracts + payments)

## 8007 大坝监控 (SPA 壳剔除)

- 所有路径 (含 /api/* /health /webapi/v*/api/*) 被 nginx 泛解析返回 index.html
- 前端 app.js 里 HttpClient 调 /webapi/v2/api/user/list, 但响应是 HTML → response.json() 必失败
- ehole 指纹 lc000-system, vue框架 → 判定无真实后端, 不投入

## 输出文件

- 报告: C:\Users\Administrator\Desktop\渗透测试报告_192.168.1.5_20260804.md
- 证据: desworkflow\results\20260804_194157\{01_fscan,02_urls,03_spray}\*findings*.md
