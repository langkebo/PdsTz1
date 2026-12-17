# 共享设备SaaS <客户域名> 复验案例 (2026-08-09)

## 目标
- 已授权 (08-03 报告新增)。后端 <客户域名>, 前端服务器 <IP> (宝塔按 Host 分站)。

## 关键路径 (含教训)
1. GET https://<客户域名>/ → 200 ThinkPHP "Hello World" 壳 (nginx + HSTS)
2. 裸 IP http://<IP>/ → 宝塔默认页 "没有找到站点" (Last-Modified 2017) — **不是前端下线**, 是宝塔按 Host 分发虚拟主机
3. Host 头枚举: `Host: <客户域名>` → 共享设备SaaS管理后台 (Vue SPA, <客户公司>); `Host: <客户域名>` → SPA 壳 "Hi! loading..."
4. admin 后台 app.js (/static/js/app.1cf857e1.js, 254KB) 正则提取 API → /commonapi/get_platform_config + /agentapi/login 等 6 个
5. **路径猜解全灭过程 (教训)**: /api/get_platform_config、/get_platform_config、s=/index/Index/get_platform_config 全部 "module not exists"/"not function action" — 因为真实模块名是 commonapi/agentapi, 字典猜不到, 必须靠前端 JS
6. TP5 错误差分: `controller not exists:app\agentapi\controller\Login` → 暴露模块名 agentapi; `/admin/Login/login` → controller not exists → admin 模块存在但无 Login 控制器

## 漏洞验证
- **配置泄露 [high]**: GET /commonapi/get_platform_config?agent_id=1 → 200 8.7KB JSON (44 字段: 全部设备计费方案 wash_fee_plan/zhen_fee_plan/thread_fee_plan/condom_fee_plan/humidifier_fee_plan、zfb_template_appid=2021001168677327、wx/zfb_third_api_switch、押金上下限 limit_deposit_amount、提现配置)。agent_id=0 → code=1 平台参数错误。**零认证** (无 token/cookie)。
- **登录无锁定 [medium]**: POST /agentapi/login JSON {username,password} → 15 连发全 `{"code":2,"msg":"用户名或密码错误"}`, 无锁定/无验证码/无频率限制/无 Set-Cookie。弱口令 10 组 (admin 系列) 未命中。
- 状态: 两漏洞均未修复 (08-03 验证 → 08-09 复验 200 正常返回)。

## 前端提取的完整 API 面
/agentapi/login, /agentapi/my_user_info, /agentapi/ucenter/my_device_type, /agentapi/log/add_record, /commonapi/get_platform_config, /commonapi/register/check_captche

## 产出
- pentrack 项目 8cdc62068d84 (共享设备SaaS-工作流验证), 全部调用显式 project_id
- 证据文件: <客户品牌>_app.js (前端 JS 254KB), <客户品牌>_platform_config.json (配置泄露 8.7KB), <客户品牌>_report_20260809.md (完整报告) — E:\BaiduNetdiskDownload\Ai\
