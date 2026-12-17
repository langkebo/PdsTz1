# 案例: 写字楼租赁管理系统弱口令链验证 (<IP>:8080, 2026-08-09)

## 场景
授权目标 (08-02 报告 18 突破之一); 本次复验弱口令 chenyi/Ac123456 + 后台数据可达性。
结论: 弱口令成立, 但发现更严重问题 — 全部 /api 数据接口无鉴权裸奔。

## 指纹与入口
- GET / → 200, `server: uvicorn`, element-plus SPA, 112KB 单文件 HTML (内联 JS, 无独立 app.js)
- /openapi.json → 200 全量路由: /api/contracts, /api/expenses, /api/users, /api/login,
  /api/sync/log, /api/sync/full, /api/upload
- HTML 正则 `(/api/[A-Za-z0-9_/\-\.]*)` 一次扫出全部 /api/* 路径 (内联 JS 无 `${API_BASE}` 拼接坑,
  打法 5b 的宽松匹配场景才需要)

## 弱口令验证
- POST /api/login JSON `{"username":"chenyi","password":"Ac123456"}` → **200**
  `{"success":true,"user":{"id":1,"username":"chenyi","realName":"陈毅","role":"admin","permissions":["all"]}}`
- 响应无 Set-Cookie、无 token 字段 — 后端根本没有会话机制 (第一信号: 登录可能是摆设)

## 关键发现: 登录墙是前端校验, 全接口无鉴权 (critical)
无任何 cookie/token 直测:
- GET /api/users → 200: 3 用户全量**明文密码** (chenyi/Ac123456 admin, xinming/123456 manager,
  luojun/123456 manager)
- GET /api/contracts → 200: 4 合同, 租户 PII (姓名/手机号 18970203049、18979054505、17379234468
  / 月租 24480、6300、4500、3000 元)
- GET /api/expenses → 200: 13 条收支明细 (采购/佣金/收款方)
- GET /api/sync/full → 200: 全量数据导出接口
- 判定: 弱口令 (high) 只是表象, 真实风险 = **未授权访问 + 明文密码泄露 (critical)**;
  结合明文 admin 密码可直接接管账号

## 落库 (pentrack project 4f6d7474d700, 全部显式 project_id)
- asset_add: <IP>:8080 写字楼租赁管理系统 (FastAPI/uvicorn)
- vuln_add ×2: high 弱口令登录 / critical 未授权访问+明文密码泄露
- fact_add ×2: login-chenyi-ac123456 / noauth-api-full-dump
- chain: 3 nodes (asset + 2 vuln) + 3 edges (exploit ×2, pivot ×1)
- report_generate(full) → C:\Users\Administrator\pentrack\reports\写字楼租赁-工作流验证_20260809_032713_bc95.md
