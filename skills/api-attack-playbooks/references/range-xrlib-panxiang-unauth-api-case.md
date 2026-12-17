# XR云库 <客户域名> 未授权 API 链实测 (2026-08-09)

目标: ThinkPHP 5.0.24 / PHP 7.4.3 / Apache / PX_VSCMS 2.0 后台; 前端 SPA 同公网 IP 不同 vhost。

## 发现链(全流程)

1. **主页指纹**: `/` → "后台管理系统" 登录页, 源码注释泄露 `@version: PX_VSCMS 2.0`; 登录
   POST `/admin/login/login.html` {user_number,password} → 匿名可达, 返回 JSON null(错密)。
2. **调试页 Oracle**: GET `/api/notexist123` → 32KB "System Error" ThinkPHP 调试页, 泄露
   `THINK_VERSION 5.0.24`、`DOCUMENT_ROOT /home/wwwroot/PX_Resource_Library/public`、
   `SERVER_ADDR <IP>`(内网 IP)、`X-Powered-By: PHP/7.4.3`、PATH 含 ffmpeg。
3. **消息差分枚举**(状态码恒 404, 必须解析 `<h1>` 文案):
   - `模块不存在:abc` → 该段不是模块(模块白名单: index/api/admin)
   - `控制器不存在:app\api\controller\X` → 模块在、控制器缺 → **模块清单直接暴露**
   - `方法不存在:app\api\controller\Index->index()` → **控制器存在**, 动作缺
   - api 模块枚举出 Index/Resource/Base 三个控制器; 1200+ 常见动作名全"方法不存在"(零 200)
     → 动作不在常规命名, 停止猜测, 转前端 JS
4. **admin 模块**: 全部页面与动作(含上传接口 `/admin/Fileupload/upload_small_file` POST)
   → 302 登录重定向(受保护)。控制器名 `Fileupload` 来自 `/static/js/Tools.js` —
   纯小写词表扫不到驼峰多词控制器, 控制器名从 JS 捞。
5. **前端发现**: DNS 兄弟子域 `<客户域名>` 与 manager 同 IP(<IP>) →
   Vue SPA "XR云资源", 单文件 bundle `/static/js/app.<hash>.js`(1.2MB)。
6. **bundle 配置模块提取(GloablUrl 模式)**: bundle 里搜 `baseURL` → axios 包装模块
   (`679:function...t.Z={baseURL:...}` 或 `r.Z.baseURL`) → 平衡括号提取配置对象
   `t.Z={baseURL:"https://<客户域名>/",search:"search",getIndexData:"getIndexData",
   getResourceList:"getResourceList",...}` → 14 个接口名是**裸单词、无任何 /api/ 前缀**
   → 根级路由别名: GET `baseURL+接口名` 直打。
7. **验证 12 个 GET 接口全 200 匿名有数据**: /getIndexData、/getResourceList(分页)、
   /getResourceInfo?resource_id=171(详情, 参数名 resource_id 不是 id)、/getSeriesData、
   /getSeriesResourceList?series_id=1、/getSolutionData、/getResourceCategoryData(15 分类)、
   /getCarouselData?type=1、/search?keyword=虚拟仿真(中文 OK)、/searchResourceData、
   /searchSeriesData、/searchSolutionData。数据含 user_id=1(管理员)与 /uploads/ 文件路径。
8. **写接口只记状态不触发**: /addResourceViewData、/addCooperation → GET 404
   (仅 POST 路由存在 = 存在性证据, 零副作用)。
9. **宽 CORS**: 所有响应 `Access-Control-Allow-Origin: *`。
10. TP5 经典 RCE 路径(invokefunction/Request input/Container)全 404 — 5.0.24 已修。

## 踩坑

- **批量探测假阳性(限速/keep-alive 中毒)**: keep-alive 突发 ~700 个 GET 后 Apache 连接被毒化,
  后续请求大量 "Request-sent"/timed out → 147 个假 HIT(全在 /api/base/*)。判定前必须控制组:
  新连接 + `Connection: close` 重探嫌疑路径 + 一个必然 404 的对照路径(如 /api/base/zzz_nonexistent);
  全部快速 404 = 之前全是连接假象, 不是真实慢接口。
- http.client keep-alive ≈7 req/s(免 TLS 握手), urllib 每请求握手更慢; 控制组测试换 Connection: close。
- `/api/resource.json` → "控制器不存在:app\api\controller\resource\Json" — 该形态下后缀未剥离,
  .json 被当控制器段(别拿它推断路由)。
- 前端路由(/resource、/search 等)≠ API 路径, 别混。

## 落库与产物

- pentrack 项目 c9031de03e44, 3 漏洞: critical 未授权访问(12 接口) / high TP5-debug 泄露 /
  medium CORS+bundle 泄露; +3 事实 +3 资产 +5 链节点 4 边。
- 报告 `pentrack-report-xrlib-manager.md`, 证据 `xrlib_unauth_evidence.json`(真实响应样例)。
