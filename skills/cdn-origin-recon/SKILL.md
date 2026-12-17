---
name: cdn-origin-recon
description: Cloudflare/CDN 全站目标 — FOFA 反查直连源站 + 指纹探测。spray 被 WAF 全挡时用。
---

# CDN 目标源站反查与直连探测 (Origin Recon)

## 触发条件
目标主站被 Cloudflare/AWS CloudFront/其他 CDN 全站保护 (fscan InfoScan 报 CloudFlare、spray 全 0/400 被 WAF 挡、ehole 识别出 CDN)。此时 A线自动产出价值低, 真暴露面在**直连源站**。

## 铁律
- **spray 0 命中 ≠ 失败**: CF WAF 全挡是预期结果, 别在目录爆破上耗时间
- 主站虽在 CDN 后, **REST/API 面仍可能开放** (wp-json 等) — 不要因 CDN 放弃主站 HTTP 探测
- 所有探测走 execute_code + win_fallback (本机无 Git Bash), FOFA 间隔 ≥15s (fofa-api skill)

## 标准流程

### 1. A线照跑, 不等 spray
fscan 拿端口 + ehole 拿指纹即可, spray 命中与否不影响后续。

### 2. FOFA 子域反查 → 按 IP 聚类找源站
```
# fofa.py 属 fofa-api 技能, 不在本技能目录内
python <skills>\fofa-api\scripts\fofa.py domain <根域> --size 200 --key <KEY>
```
**筛源站关键**: 把结果按 IP 聚类, 排除 CF 段 (104.18.x / 172.64.x / 109.70.x 等 known CF ranges) 后剩余的 IP 就是直连源站。表格里 server 列非 cloudflare 的行优先。

### 3. 源站逐个指纹探测 (资产落库)
对每个直连源站 GET /, 记录: 状态码 + Server 头 + 标题 + body 长度 + Content-Type → pentrack asset_batch_add (带 ip/note 标"直连非CF")。

### 4. 按服务类型打深度面
- **WordPress**: /readme.html (版本/存在), /wp-login.php, /wp-json/, /wp-json/wp/v2/users, /xmlrpc.php, /wp-content/, /wp-content/plugins|themes
- **Redash**: /api/config (未授权泄露配置), /ping (返回 PONG 确认指纹), /api/dashboards 等全 404 需登录, 登录仅 Google OAuth
- **Express/Node**: staging 子域常带 401 Basic realm=Protected + connect.sid cookie; OPTIONS 探 allow 方法
- **其他**: 自签名证书用 urllib + ssl.CERT_NONE; 空 nginx 404 直接放弃省时间

### 5. 主站 wp-json 挖掘 (CDN 后仍开放的富矿)
GET /wp-json/ 200 → 完整路由索引 (数百条), 重点:
- **自定义命名空间** (非 wp/v2, 如 scribbr/v1): 全站业务 API, 逐个 GET 探测未授权
- 未授权 200 的接口 (header-footer/page-translations) → 拿数据 + 枚举 ID 参数
- `authentication` 字段泄露 wp-admin 真实域名 (跨域线索!)
- 401/403 的是有权限控制的, 记下留给后续

## 落库纪律
- 每个源站建"资产指纹" fact: 直连 IP + server + 标题 + 状态
- 未授权接口建"信息泄露" fact: 路径 + 状态码 + 泄露内容摘要
- 新发现的关联域名 (多语言站等) 全部 asset_add

## 案例
2026-08-16 scribbr.com 全流程复盘: `references/scribbr-case.md`
