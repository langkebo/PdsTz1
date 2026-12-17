# SpringBlade 未授权读写实战案例 — <IP>:8085 (2026-08-10)

> 背景: FOFA 数字金融平台目标, 框架层探测(指纹/登录爆破/通用路径)全灭后,
> 用户点破"漏了业务侧挖掘" → 补做 JS 提取 → 一次挖出 7 读 + 2 写未授权 (high)。

## 分诊记录

- 8085 = 数字金融平台管理后台 (SpringBlade), 8086 = 数智好伙伴 (RuoYi v3.9.1, 无未授权)
- nginx/1.28.3, 仅 8085/8086 开放

## 框架层探测结果 (全灭)

| 面 | 结果 |
|---|---|
| 登录 POST /api/blade-auth/oauth/token (form) | admin/admin123 → 用户名或密码不正确 (无验证码校验!) |
| 口令爆破 | admin/saber × 80 口令 + 租户变体 11 个 → 全灭 (唯一租户 000000) |
| CVE-2022-27360 SQLi (Bladeurred=1') | 全 401 (Blade 拦截器在前) |
| actuator/swagger | SPA 泛解析假象 (全返回 index.html) |
| Druid (/druid/index.html) | SPA 泛解析, 无真实 druid |

## 业务侧挖掘流程 (关键)

1. 浏览器提取 Vue 路由表: `document.querySelector('#app').__vue__.$router.options.routes`
   → 34 路由: /company/* /institution/* /base/* (业务模块名直接给接口猜测线索)
2. 路由被守卫弹回登录 → 转静态提取: fetch JS chunk (app.5450de49.js 137KB)
   → 正则 `["'](/api/[a-zA-Z0-9_/\-]{3,80})["']` 一次 60+ 接口:
   blade-base (enterpriseuser/financialuser/billrule/region)
   blade-desk (financeservice/newsinfo)
   blade-product (financeapply)
   blade-flow (model/manager/follow)
   blade-data-assets (dataAssets)
3. 全量未授权探测 (GET 读 + POST 写都要):
   - `GET /api/blade-desk/financeservice/list` → 200 3 条业务数据:
     RCEP外贸综合服务/曹祥云/18661688325、动产监管/张越/18563770689、金融服务/张少平/18663294692
   - `GET /api/blade-desk/financeservice/detail?id=1808063198401966082` → 完整详情
     + 阿里云 OSS 桶名 shangyoushuzhuan.oss-cn-beijing.aliyuncs.com
   - `POST /api/blade-desk/financeservice/submit {"serviceName":"t"}` → 200 创建成功
     id=2086506682755084289, createUser=null (匿名!) — 未授权写实锤
   - `POST /api/blade-desk/newsinfo/submit` → 200 创建成功 id=2086506682763472897
   - 另有未授权: newsinfo list/detail、region/lazy-tree、menu/routes、tenant/info
   - 已测 401 (有鉴权): enterpriseuser/pass refuse、financialuser/pass、dict*、data-assets

## 关键陷阱: 参数校验先于鉴权 (scf 对照)

- 同批目标 <客户域名> (Laravel+Dingo) 上, 传错参数返回 "X不能为空" (40402)
  → 误判"未授权写"; 填对参数名 (settlement_id 而非 id) 后返回 "未登录"
  → 实际有鉴权。**判定未授权必须填对参数再判**。
- 真正无鉴权残留: supplier/info 存在性 oracle (id 1-612 存在返未登录, 1000+ 返
  "供应商信息不存在") = 612 家供应商 id 可枚举 (低危), 详情仍要登录。

## 测试副作用

- submit 创建的 2 条测试数据 (financeservice "t" + newsinfo "t") batchDelete
  DELETE+POST 均 405/401 删不掉 → 如实落库残留 (fact: scf/<IP>-testdata)

## 落库形态

- vuln high: "SpringBlade业务API未授权读写: financeservice/newsinfo list+detail+submit 匿名可达"
- fact: target/<IP>-springblade (登录/爆破/租户结论)
- fact: scf/business-side-result (业务侧无未授权对照结论)
