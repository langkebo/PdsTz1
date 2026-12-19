---
name: desredteam-frontend-ui
description: "修改 PdsTz/DesRedTeam 平台前端时用:对话页消息渲染、推理/思考过程显示、消息布局(CSS)、流式事件处理与静态导出(Kali/Linux)。"
---

# PdsTz/DesRedTeam 前端开发 (Kali/Linux)

## 适用场景
修改平台前端对话页的消息渲染、推理/思考过程显示、消息布局（CSS）、流式事件处理或构建发布流程。

## 技术栈与目录
- 前端源码：`/root/Desktop/PdsTz/web/`（Next.js App Router + TypeScript）
- 关键目录：`web/src/app/`（页面与布局）、`web/src/components/`（组件）、`web/src/lib/`（请求/状态/流式处理）
- 构建输出：`web/out/` → 同步到 `server/webui/dist/`，由 Go 后端 `-tags embedui` 内嵌
- 后端入口：`:8787`（兼容 `:8080`），traffic 代理 `:8789`

## 开发流程
1. **确认当前运行实例与端口**：
   ```bash
   ps -ef | grep '[p]dstz'
   ss -ltnp | grep -E '8787|8080|8789'
   ```
   避免改到非当前实例的旧快照目录。
2. **定位组件/样式**：用 Grep 查找消息组件、Markdown/代码块渲染、CSS 类名；禁止凭记忆改。
3. **修改后构建**：
   ```bash
   cd /root/Desktop/PdsTz/web
   NEXT_EXPORT=1 npx next build
   ```
   静态导出产物在 `web/out`，同步到 `server/webui/dist` 并按项目脚本重建/重启后端。
4. **编译后端**（如内嵌静态资源）：
   ```bash
   cd /root/Desktop/PdsTz
   go build -tags embedui -ldflags "-s -w -X main.version=0.3.0" -o /tmp/pdstz-check ./cmd/pdstz
   ```
5. **重启与验证**：用 `scripts/start-linux.sh` 或 systemd 重启；`curl -fsS http://127.0.0.1:8787/`；必要时用无缓存方式拉取 JS/CSS 验证：
   ```bash
   curl -fsS http://127.0.0.1:8787/ | head
   ```
   静态资源版本号/缓存生效后再做浏览器验收。

## 浏览器验收（Kali）
- 调试实例用 `/usr/bin/chromium` 或 `/usr/bin/google-chrome`，端口 `9222`，profile `/root/.chromium-debug`（详见 `edge-debug-browser`）。
- 验证：`curl -s http://127.0.0.1:9222/json/version`。
- 清理旧实例时只终止匹配 `remote-debugging-port=9222` 的进程。

## 常见坑
- **只改源码不重新构建**：Next 静态导出后必须重新生成 `web/out` 并同步 `server/webui/dist`，Go `embedui` 还要重编译。
- **缓存**：静态资源带 hash 时确认 HTML 引用与 dist 一致；必要时强刷或清 CDN/浏览器缓存。
- **流式事件处理**：检查流式解析边界、断线重连、`done`/错误事件与 React 状态更新，避免重复消息或丢失最后一段。
- **推理/思考过程显示**：折叠状态、长文本滚动与 Markdown/代码块混合渲染要处理空内容与中断场景。
- **不要用旧开发机路径**：源码统一在 `/root/Desktop/PdsTz/web`；旧快照目录不再使用。
- **构建环境**：Node/npm 使用系统安装版本；`npx next build` 需保持 `NEXT_EXPORT=1`。
- **提交/交付**：`web/out`、`web/node_modules`、`web/.next` 等不纳入源码交付包。

## 关联
- 完整开发/测试门禁见 `pdstz-dev`、`desredteam-dev`。
- 浏览器调试见 `edge-debug-browser`；Chrome MCP 使用见 `chrome-hack`。
