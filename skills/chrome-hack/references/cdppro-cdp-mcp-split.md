---
name: cdppro-cdp-mcp-split
description: cdppro.py CDP直连工具 + CDP/MCP分工铁律(交互走MCP/采集并发走CDP/卡死兜底)
metadata: 
  node_type: memory
  type: project
  originSessionId: <SESSION_ID>
  modified: 2026-08-03T04:17:11.571Z
---

# cdppro.py — CDP 直连浏览器工具 + 分工铁律

**路径**: `C:\Users\<用户>\.claude\skills\chrome-hack\scripts\cdppro.py`
**前置**: Edge :9222 启动时加 `--remote-allow-origins=*`（否则 websocket 握手 403）

## 分工铁律（2026-08-03 实战定稿）

```
交互主战场 → MCP chrome-devtools
  快照/uid点击/fill_form/wait/上传/截图/Lighthouse/console分类
  这些 CDP 难替代: a11y语义快照+稳定uid(SPA动态渲染selector漂移)/条件等待/多字段表单/专用工具集成
CDP 并发+采集 → cdppro.py
  netnav 监听+导航同进程(加载期全部请求+响应体落库) / batch多tab / document-start注入 / cookie / Fetch拦截改包
  MCP 卡死时 → cdppro 交互兜底(ax/click/fill/wait/shot)
```

## 核心命令

| 命令 | 用途 |
|:---|:---|
| `netnav <sec> <url> [out] [idx]` | **监听+导航同进程**, 捕获加载期所有请求+响应体落库(jsonl每行{url,method,status,body}), 接口标色 |
| `batch url1,url2` | 多tab并发开目标(Target.createTarget, /json/new在新版CDP是405) |
| `inject default|file [idx]` | document-start持久hook(fetch/xhr/Vue守卫/crypto), 后续导航自动执行 |
| `netdump [idx]` | 导出 hook 捕获的 window.__apis |
| `ws / cookie / setcookie / netmod` | WebSocket/cookie/请求拦截 |
| `ax/click/fill/wait/shot` | MCP 卡死时交互兜底 |

## 踩坑

- **netnav 必须"监听先于导航"同进程**（一个命令内 Page.navigate + Network监听），分开调用会漏加载期请求（实测分开=0 req）
- `/json/new` 新版 CDP 405 → 用 Target.createTarget
- document-start 注入在**页面索引漂移**(subagent并发操作浏览器)时失效 → 用 batch 目标隔离
- 后台 subprocess 起 cdppro 监听不稳定，改 netnav 单进程模式
- **并发 ws 握手超时**(3 tab 同时连, 2个 Connection timed out) → 修: targetId直连ws_url + connect 3次重试 + sweep错开0.4s
- **索引竞态**: 并发时 /json/list 顺序变, 按 idx 连错 target → sweep 用 targetId 直连
- **落库不全**: 窗口内 status==200 未 loadingFinished 丢失 → 修: 结束前 pending-flush 补落库

## sweep 真并发 (2026-08-03)

`sweep <sec> url1,url2 [outdir]` — 每目标开 tab + 独立线程 netnav + 汇总 API。实测 3 目标 12s 并发全完成(非串行累加), <DOMAIN> 2 API 完整落库。登录页目标 0 API 正常(跨域/需登录触发)。

## 实战验证

- **<DOMAIN> netnav 15s** → 83 请求捕获，未授权 `/open-platform/banner`+`component` 200 + `<OBS_BUCKET>` OBS桶地址（前端JS也泄露 arpa-log OBS桶）
- **<IP>** 化工安全平台: `/bp/enterprise/companyList` 未授权 + `/coolscreen/home.html` 大屏未授权 + 60+API面全提取(`/bp /base /risk /mh /wwyt /monitoring-center`) + `loginBycode`工号免密通道(IP锁5次/5min)
- **<IP>** 共享设备SaaS(ThinkPHP): `/commonapi/get_platform_config` 未授权 + `/agentapi/login` 无锁无验证码可爆破 + TP路径泄露

相关: [[browser-restart-standard]] [[open-browser-mcp-template]] [[logic-execution-separation]]
