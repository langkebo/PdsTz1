---
name: desjs-fuzz-optimization
description: desjs fuzz 新框架适配优化 — extract模板字符串/动态拼接/baseURL + dict新框架模板 + 自定义前缀组合 (2026-08-02)
metadata: 
  node_type: memory
  type: project
  originSessionId: <SESSION_ID>
  modified: 2026-08-02T06:48:13.025Z
---

# desjs fuzz 优化（2026-08-02, 保持架构只改fuzz）

**来源**: 用户反馈 desjs 对新前端框架 fuzz 不准 + 结合 chrome-hack 实战（<客户公司>/本地生活AI/宠物医院/隐患系统）

## 核心缺陷（诊断）

`SvAPIFilter.extract` 旧正则只匹配纯路径 `/api/xxx`, 漏:
- 模板字符串 `/api/data/overview?shop_id=${id}` (本地生活AI 23个全漏)
- 动态拼接 `/api/goods/' + id`
- baseURL 变量拼接 (机动车检验 /association)
- Next.js Server Action 带query参数 (隐患系统认证缺陷)

## 改动文件（保持架构, 只改extract+dict+fw识别）

1. **filters/api-filter.js + background.js SvAPIFilter.extract**:
   - 模板字符串 ${} → 归一化 {id} 提取骨架
   - 动态拼接 `'/api/x/' + id` → /api/x/{id}
   - baseURL 变量提取 + 相对路径调用拼接
   - Next.js Server Action 带query

2. **filters/framework-detect.js + background.js SvFwDetect.detect**:
   - 加 Next.js 识别 (main-app/next/dist/?__next)
   - 加 CustomPrefix (association/gui/live-api/admin-api/prod-api)

3. **src/core/dict-generator.js**:
   - 模板加 nextjs (App Router/Server Action/RSC 形态)
   - 模板加 custom_prefix
   - react 模板加 {id} 骨架
   - generate: {id}展开为具体id / Server Action补name/role参数 / 自定义前缀组合(带前缀↔无前缀↔换前缀)

## 验证

- 语法 node --check 4文件全过
- 本地生活AI: 旧3个→新5个 (新增 /api/data/overview?shop_id={id} /api/goods/{id})
- 机动车检验: 提取 /api/user/getUserInfoByUserName + /association
- **端到端实测 (Edge加载desjs插件, 多开5页面)**:
  - 机动车检验 14:26: 自动发现 /association/api/user/getUserInfoByUserName /phoneCode /captchaImage /login /system/dict/data/type/{id} ← 自定义baseURL组合生效
  - 道闸 14:26: 自动发现 /?_rsc= ← Next.js RSC识别生效
  - 隐患系统 14:25: 新增 /api/auth/me ← Next.js认证接口
  - 产出体积: 机动车 438→783B, 隐患 90→137B

## 不动的功能 (用户明确)
- 路径 code200 判定
- diff率打开唯一页面
- 文件下载
- 其余架构

## desjs 结果复查铁律 (2026-08-02 用户明确)
- **desjs fuzz 结果复查 → 必须用 chrome-hack 浏览器验证**（desjs 只输出路径, 真假/利用/数据面靠浏览器核实）
- 流程: desjs 产出 hits → chrome-hack 打开目标 → 双通道验证 → 未授权/逻辑漏洞深挖 → 更新 skill
- 即: desjs 是静态发现引擎, chrome-hack 是动态验证引擎, 两者配合
- **复查发现的新手法/新框架适配 → 同步更新 chrome-hack skill**

## 快速筛选 + 凭据利用工具 (2026-08-02 落地)

### desjs_filter.py — curl 快速筛选 desjs hits
- **SPA泛解析假阳性自动剔除**: desjs 报的 .git/.env/admin 200 在 SPA 站全是假阳性(text/html+DOCTYPE)
- 用法: `python AIENV\toolkit\desjs_filter.py` 或 `--dir D:/Backup/Downloads/desjs_auto`
- 分类: ✅真接口(json/text有数据) / ❌SPA壳(text/html) / 🔒需认证(401/403)
- 验证: 直播. git/.env、销售CRM. git/config 全识别为SPA壳

### cred_exploit.py — 凭据利用自动化
- 密码复用: `--base URL --password xxx --logins "/api/login,/api/auth/login"`
- JWT横向: `--jwt token --paths "/api/users/2,/api/leads"` (解码payload看sub/role可改字段)
- 命中判定: success:true/access_token + 排除 success:false/错误
- 验证: 销售CRM JWT 访问 /api/users /api/leads /api/stats 全可读

### 体系优化判断 (2026-08-02 用户定)
- SPA假阳性 → 不用改desjs, curl快速筛 + diff核实已够
- 凭据利用 → 已工具化 (cred_exploit.py)
- 目标类型判断成本大 → 全量覆盖不判断 (脚本轻量)

### B线工具链 v7 (2026-08-02 更新 bline.py)
- 全量工具集, 传统站+新框架都覆盖:
  ```
  旧三件套 (传统站有效): fetch-js + route-scan + jjjjjjs
  新工具 (新框架): api_docs_probe (openapi) + login_surface (登录面止损)
  desjs fuzz (扩展): 静态fuzz → desjs_filter 筛真假
  chrome-hack: 浏览器验证深挖 (核心)
  cred_exploit: 凭据横向
  ```
- bline.py cmds 已加 api-docs + login-surface, status 同步
- 核心: 不判断目标类型, 全跑覆盖, 让产出说话

## 相关
- [[chrome-hack-mandatory-rule]] — 浏览器 API 发现（desjs 是静态 fuzz 补充）
