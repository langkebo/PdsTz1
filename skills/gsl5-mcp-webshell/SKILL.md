---
name: gsl5-mcp-webshell
description: "管理 GSL5/哥斯拉 WebShell 时用:shell 增删改查、工具 schema 查询法、shell_add 参数铁律与添加后的验证闭环。"
---

# SKILL: GSL5 哥斯拉 WebShell 管理 MCP

## 触发条件
用户要求添加/管理哥斯拉 webshell（url+pass+类型）、调用 gsl5 MCP 工具、
排查 GSL5 弹窗报错（NPE/初始化失败/删除失败/乱码），或验证 DesRedTeam 平台的 GSL5 集成。

## 服务与接入 (DesRedTeam 发布包/本机)
- 服务: `cd gsl5 && java -jar gsl5.jar mcp 9123`（Kali 使用系统 `java`，发布包 `gsl5/` 目录）
- MCP streamable http: `http://127.0.0.1:9123/message`
  - Header: `Authorization: Bearer <REDACTED-GSL5-TOKEN>`
  - token 同值位置: config.yaml `external_mcp.servers.gsl5.headers` 与 `gsl5/profile/mcp.token`
    （两者不同值 = MCP disconnected）
- 平台代理（带平台登录 token）:
  - `POST /api/gsl5/tools` body `{tool, args}` → 自动转 `gsl5::<tool>` 调用（120s 超时）
  - `GET /api/gsl5/status` → connected + tool_count
  - `GET /api/gsl5/shells` → shell_list 快捷
  - 平台侧 MCP 状态: `GET /api/external-mcp`（servers.*.status/tool_count, stats.connected）

## 工具 schema 查询法（重要）
平台 `/api/external-mcp` **不返回工具 schema**（只有 config/status/tool_count）。
要拿工具参数定义 → 直连 9123 发 JSON-RPC:
1. `initialize` {protocolVersion:"2024-11-05", capabilities:{}, clientInfo}
2. `notifications/initialized`
3. `tools/list` → result.tools[].inputSchema（45 个工具全量）
用 urllib 直连即可（execute_code 里无 requests 也 OK）。

## shell_add 参数铁律（核心坑，2026-08-08 实测）
- 两个不同工具别混:
  - `shell_create` = 生成 webshell 文件: 必填 `cryption` + `genFile`（输出路径），**支持模糊名** aesbase64/java_c2/gzip
  - `shell_add` = 添加已有 webshell: 必填 `url, password, secretKey, payload, cryption`，**cryption 必须准确名**
- **用模糊名调 shell_add → gsl5 内部 `getCryption` 返回 null → NPE 弹窗**:
  `初始化shell时发生异常 java.lang.NullPointerException at core.ApplicationContext.getCryption(...)`
  （shell_test 时也报 "连接测试失败: Shell 初始化失败"）
- 准确名查法: `payload_list` 工具直接列出全部 payload+cryption 对
- 常用组合:
  - Java: `payload=JavaDynamicPayload` + `cryption=JAVA_AES_BASE64`
  - PHP: `PhpDynamicPayload` + `PHP_XOR_BASE64`
  - C#: `CSharpDynamicPayload` + `CSHARP_AES_BASE64`
- secretKey 不敏感时用 `key`（哥斯拉默认），password 按用户给的

## 验证闭环（添加后必测）
1. `shell_add` → 返回 "添加成功! Shell ID: <uuid>"
2. `shell_test` {shellId} → 期望 `连接测试成功 | encoding=GBK | FileRoot : /;`（Linux 目标返回 Linux 根路径）
   - 失败且目标端口 TCP 可达 → 优先怀疑 cryption/payload 名不对
3. `shell_exec` {shellId, command:"whoami"} → 期望真实输出（如 win-xxx\administrator）
4. `shell_list` 确认条目 + encoding 正确（GBK+ 表示已自适应）

## 排障
- **平台 external_mcp 显示 disconnected 但 gsl5 服务正常**（9123 监听 + 直连 202）：
  = **启动竞态**：平台先启、gsl5 后启（java JVM 慢），初始 connectClient 拨号被拒后**不自动重试**
  （scheduleReconnect 只由已注册客户端断连触发，初始失败只记日志）→ 一直 disconnected，
  工具调用报 `外部MCP客户端不存在: gsl5`，tool_executions 全 failed。
  修复 = **PUT /api/external-mcp/gsl5 触发重连**（body `{"config": <原config>}`，PUT 自动持久化+重连；
  **不要 POST /start** 防双进程链），等 4s 验证 status=connected / tool_count=45。
- **NPE 弹窗**（getCryption）= cryption 名不对 → shell_delete 坏记录 + 用准确名重加
- **shell_delete 返回"删除失败"** = 该 shell 被 shell_test 初始化过，gsl5 内存锁定
  → 重启 gsl5（taskkill /F /PID <java pid> → 重新 `java -jar gsl5.jar mcp 9123`）清内存状态 → 再删成功
- **弹窗乱码"锟斤拷"** = gsl5 返回 GBK 中文被前端按 UTF-8 渲染，显示层问题，功能正常
- 删不掉的坏记录会污染 shell_list（同 URL 两条），清理干净再交差

## 持久化
gsl5 重启后 shell 配置持久化正常（profile/ 下数据库），重启无需重新添加；
但被锁 shell 的重启清理也正因如此安全——只清内存状态，不丢配置。

## 关联
- DesRedTeam 平台集成: desredteam-dev skill（user-owned）; 发布包三服务验证
  （8080 平台 / 8095+8084 DesShell / 9123 gsl5）+ MCP 2/2 + C2 桥接见该 skill 与发布包 VERIFY.md
