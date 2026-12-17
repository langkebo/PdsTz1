# <IP> 民航绩效系统 — 漏洞链复验案例 (2026-08-09)

项目: pentrack `50a4e6dd8af3 民航绩效系统-工作流验证` (target=<IP>)
系统: 民航飞航席位值班与考评计算系统 (重庆签派), nginx/1.18.0 (Ubuntu), SPA 前端 + 少量 API。
结论: 漏洞链成立, 全链路浏览器实测 (Chrome MCP)。

## 证据链

1. `GET /api/db` → **200**, 4,961,720 字节 JSON。顶层 `{database, versions}`; database 10 张表:
   employees 47 / attendance 300 / seats 39 / passwordLevels 2 / operationPermissions 24 /
   userAccounts 48 / importedFiles 7 (dataBase64) / employeeCategories 6 / dispatchRosterRules 10 / correctionCategoryRules 2。
   存档: `E:\BaiduNetdiskDownload\Ai\evidence\api_db.json` (单次下载 76~83s, 重试注意超时)。
2. `passwordLevels`: 班组长 rank1=`88358252`, 经理 rank3=`771387`。**08-02 报告的"首席 CKGDISP"已不存在** (漂移如实记录)。
3. `userAccounts` 48 行明文: 1 temporary `771387/CKG771387` + 47 employee `工号/CKG+工号`。
4. 登录页明文提示: "员工默认账号为工号，默认密码为 CKG+工号。临时管理账号：771387。"
5. 浏览器登录 771387/CKG771387 成功 → 配置参数后台 → 输入经理密码 771387 → **"后台授权成功"** → 8 模块全可达:
   1 考勤打卡管理(Excel 导入/导出/锁定/清空) / 2 部门分部加减分 / 3 正常性加减分 / 4 文件归档 /
   5 员工名册(47 人增删改) / 6 席位编辑(39 席改分) / 7 同步备份+历史回档(保留 10 版) / 8 密码权限(22 项操作矩阵)。
6. **前端认证确认**: 登录+后台全程仅 1 条网络请求 `GET /api/db [200]` — 无服务端会话, 凭据全在前端比对泄露数据。
7. 新发现: `GET /api/sync/version` 无认证 200 (各表版本号+服务器时间); OPTIONS /api/db|/api/save|/api/import 均 204, CORS `allow-origin:*`。
8. 无害操作验证: 模块1 选单人员"蒲昊晖"→ 导出打卡总表 → toast "已导出 1 人、31 天白/夜班次的打卡记录。"

## 待落库条目 (本会话中断未落, 下次直接执行)

项目已 select, fact/asset/vuln 为空。逐条调 MCP (参数按 schema):

```
asset_add: ip=<IP>, port=80, service=http (nginx/1.18.0 Ubuntu), source=2026-08-09 浏览器+urllib 复验
asset_add: host=<IP>, service=民航人员绩效系统, source=API 指纹

vuln_add: title=未授权访问 /api/db 泄露全库(含明文密码), severity=critical, type=未授权访问/信息泄露,
  target=http://<IP>/api/db, evidence=GET /api/db → 200, 4961720 字节; database{employees47,
  attendance300, passwordLevels2, userAccounts48, importedFiles7(dataBase64)}; 登录后仅 1 条请求 GET /api/db
  → 认证在前端由泄露数据完成, reproduction_steps=无 Cookie GET /api/db,
  impact=47 员工姓名工号+明文密码(CKG+工号)、300 打卡记录、后台等级密码(经理 771387/班组长 88358252)全量泄露

vuln_add: title=默认口令+前端弱认证导致配置后台 8 模块完全接管, severity=critical, type=默认凭据/认证绕过,
  target=http://<IP>, evidence=浏览器 771387/CKG771387 登录成功(头像"蒲昊晖"); 配置后台经理密码 771387
  → "后台授权成功"; 导出验证"已导出 1 人、31 天白/夜班次的打卡记录。"; 全程仅 GET /api/db 一条请求,
  reproduction_steps=登录 → 配置参数后台 → 经理密码 771387,
  impact=考勤/加减分/员工名册(47 人)/席位(39 席)/历史回档/密码权限(22 项矩阵)全部可写, 可清空记录/覆盖 JSON 备份

fact_add: fact_key=intel/api-db-unauthenticated, category=intel, confidence=high,
  summary=GET /api/db 未授权返回 4.9MB 全库 JSON(10 表, 200), body=2026-08-09 复验 200 len=4961720;
  表清单见上; versions 显示每表 441-445 历史版本(归档接口未探, 遗留项); 存档 evidence/api_db.json
fact_add: fact_key=cred/password-levels, category=cred, confidence=high,
  summary=passwordLevels: 经理(rank3)=771387, 班组长(rank1)=88358252; 首席 CKGDISP 已不存在
fact_add: fact_key=cred/user-accounts, category=cred, confidence=high,
  summary=userAccounts 48 行明文: 771387/CKG771387 + 47 员工(CKG+工号)
fact_add: fact_key=arch/frontend-auth-only, category=architecture, confidence=high,
  summary=认证由前端完成, 无服务端会话; 登录+后台全程仅 GET /api/db 一条网络请求; CORS allow-origin:*
fact_add: fact_key=api/sync-version-open, category=general, confidence=high,
  summary=/api/sync/version 无认证 200(版本号+服务器时间); OPTIONS 写接口均 204

chain_node x5: 未授权 /api/db 泄露(vuln,95) → 凭据获取(info) → 默认凭据登录前台(vuln,90) → 经理密码进后台(info)
  → 8 模块完全接管(vuln,100); edges: 1→2 step, 2→3 exploit, 3→4 step, 4→5 exploit
```

## 遗留项
- versions 显示每表 441+ 历史版本但在线库仅 10 表 → 下次探测 /api/archive 类归档接口。
- 落库完成后 report_generate full 出中文报告。
