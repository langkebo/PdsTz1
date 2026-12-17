# 案例: scribbr.com (2026-08-16) — Cloudflare 全站目标源站反查

## 目标画像
- 学术写作服务 (论文校对/引用生成器), WordPress 主站 + Cloudflare 全站保护
- fscan: 21/80/443/8080/8443 开放, InfoScan CloudFlare
- spray: 191 条 0 命中 (CF WAF 全挡)
- ehole: WordPress + All-in-one-SEO-Pack + Cloudflare

## 流程还原
1. workflow_scan_a 异步启动 (目标传域名即可)
2. FOFA `domain scribbr.com --size 200` → 15 子域, 按 IP 聚类筛出 4 个直连源站:
   - redash.scribbr.com → <IP> (AWS, nginx/1.9.10)
   - support-kb.scribbr.com → <IP> (Apache/2)
   - app.cgs.scribbr.com + staging → <IP> (GCP, Express)
   - web-wp-01.scribbr.com → <IP> (空 nginx 404, 自签名证书)
   - academic-assistant.scribbr.com → <IP> (Apache, Office 插件壳页)
   - CF 段: <IP> / <IP> / <IP> / jobs/editor/dev-editor/cdn2/quillbot
3. 主站 wp-json 挖掘 (CDN 后仍开放!):
   - /wp-json/ 200 → 319 路由, 17 命名空间 (wpml/akismet/contact-form-7/relevanssi/yoast/wp-rocket/yarpp/scribbr-v1/mcp/wp-abilities/otgs)
   - **未授权 200**: /wp-json/scribbr/v1/header-footer (33KB 菜单/页脚全站结构), /wp-json/scribbr/v1/page-translations/{id} (可枚举 ID, 泄露多语言域名 scribbr.nl/.se/.fr/.co.uk/.ch/.at + 页面ID映射), /wp-json/otgs/installer/v1/push/fetch-subscription {"message":"OK"}
   - **401**: /wp-json/mcp/mcp-oauth-server (WP MCP OAuth 服务器, mcp_unauthorized), /wp-json/wp-abilities/v1/abilities, /wp-rocket/v1/options/export
   - `authentication` 字段 → wp-admin 在 www.scribbr.nl (跨域线索, .nl 是 WP 管理后台域名)
4. redash 深挖: /api/config 未授权 200 → org_slug=default, disablePublicUrls=false, basePath 泄露; /ping 200 "PONG." 确认 Redash 指纹; /api/* 业务接口全 404 "Couldn't find resource. Please login and try again." (登录墙, 仅 Google OAuth)
5. support-kb: /readme.html 200 泄露 WP 安装, /wp-content/plugins|themes 200 空目录, 其余全 403 (Site Access Restricted), XFF/X-Real-IP 伪造头绕过无效
6. app.cgs: React SPA, props JSON 泄露匿名 user UUID (59afd935-...), JS 静态资源从 assets.quillbot.com 加载, JS 内 fetch 调用点 (/folders /guest-data/transfer /new/source /summarize /text-case) 全部 404 需会话; staging-app 401 Basic realm=Protected + stage.connect.sid cookie, OPTIONS → allow: GET,HEAD

## 有效技术点
- **spray 被 WAF 挡时直接放弃爆破**, 转向 FOFA 反查源站 — 所有真实战果都来自直连源站
- **wp-json 索引是 CF 后主站的富矿**: 自定义命名空间 (scribbr/v1) 才是业务接口, 逐个 GET 找未授权
- **page-translations 这类 ID 参数接口可枚举**, 泄露内部页面架构
- **authentication 字段泄露 wp-admin 域名** → 多语言域名体系浮出
- redash /api/config 是稳定的未授权信息泄露点 (不依赖登录)

## 落库 (pentrack b2294420661d)
- 资产 28 条: 15 FOFA 子域 + 7 多语言域名 + 6 fscan 端口
- 事实 5 条: redash-config未授权 / support-kb WP指纹 / cgs-app栈 / wp-rest全量泄露 / scribbr-v1接口

## 未完成方向 (下次继续)
1. .nl 域名 wp-admin 登录面 (有实际后台价值)
2. redash 公开 dashboard token 枚举 (disablePublicUrls=false)
3. FOFA cert 反查 scribbr.nl/.se 更多子域
