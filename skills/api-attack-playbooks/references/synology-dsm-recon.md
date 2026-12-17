# 群晖 Synology DSM 远程识别与登录验证速查 (2026-08-09 实测, 106tv255dj771.vicp.fun)

> 场景: 后端未授权接口泄露 NAS 凭据(本项目 `/api/system/config` 明文返回 host/username/password),
> 需远程确认 NAS 品牌并验证凭据有效性。全部识别均只读 GET, 无副作用。

## 识别特征 (HTTP GET /)

- meta `application-name`: `DS224plus - Synology NAS` → 型号 DS224+ (品牌+型号一次确认)
- `/webman/index.cgi` 返回 200 且与首页同内容 → DSM webman 登录页特征
- 首页含 `webman/...` 前缀资源 (webman/login/dist/style.css、webman/resources/images/icon_dsm_96.png)
- 探活: `GET /webapi/query.cgi?api=SYNO.API.Info&version=1&method=query&query=all`
  → 200 + 大量 `SYNO.*` API 列表 = DSM 正常响应(证明是活 DSM 而非静态页)

## 登录验证 (凭据已拿到后)

- HTTP 80: `GET /webapi/auth.cgi?api=SYNO.API.Auth&version=2&method=login&account=<u>&passwd=<p>&format=sid`
- 返回 `{"error":{"code":103},"success":false}` → **不能单独断言"密码已改"**:
  DSM7 默认禁用 admin 账号 + 禁 HTTP 明文登录, 103 可能是传输限制而非密码错误
- v6 版本端点常超时(DSM7 走 HTTPS/SID 会话流程); v2 是 HTTP 明文下最常响应的版本
- 错误码: 101=账号不存在或密码错误 / 102=账号锁定(多次失败) / 103=密码不正确(HTTP 明文下不可靠)

## 端口与映射

- 群晖默认: HTTP 5000 / HTTPS 5001; **花生壳(Oray)映射常只开 80**, 5000/5001 连接超时
  → 登录验证只能走 80; 若映射了 5001 则优先 HTTPS 再验证

## 处置

- NAS 凭据常从后端未授权 config 类接口明文拿到(前端见 `system/config` 字样 → 首选未授权 GET)
- 登录验证失败 → 落库标注"凭据泄露事实成立 + 登录有效性存疑(103)", 不写死"密码已改"
- 认证方式注意: NAS 类接口(含测试连接端点)常是 **GET+query params** 而非 POST/Basic
