# Hermes dashboard Web UI 启动与 /chat 修复 (2026-08-16 本机实测)

## 症状
- `hermes dashboard` 启动后 9119 LISTENING + 日志 `HERMES_DASHBOARD_READY port=9119`,
  但浏览器开 `http://127.0.0.1:9119/chat` 报 **"CLI web not available"**;
  `~/AppData/Local/hermes/logs/dashboard.log` 反复刷 `Installing TUI dependencies… npm install failed`。

## 根因链 (源码版 Hermes on Windows)
1. 源码版无预构建 `hermes_cli/web_dist` → dashboard 每次启动尝试 npm build
2. `/chat` 内嵌聊天 = `hermes --tui`, 依赖 `ui-tui/node_modules`; 缺失时 dashboard 自动 `npm install` → 失败
3. 本机 npm 在 `C:\Program Files\nodejs\npm.cmd`, **不在 PATH**(裸 `npm` 报 WinError 2, node 却在 PATH)
4. 项目根 .npmrc `engine-strict=true` + 根 package.json engines 要求
   `node >=22.22.0, npm <11.10.0 || >=11.17.0`, 本机 npm 11.16.0 被 EBADENGINE 拦

## 修复三步 (全用全路径 npm.cmd + 引擎检查绕过)
```bat
REM 1) 构建 web UI (生成 hermes_cli/web_dist)
C:\Program Files\nodejs\npm.cmd install --workspace web --engine-strict=false --force
C:\Program Files\nodejs\npm.cmd run build -w web        REM (install 里通常已带, 保险起见)

REM 2) 有 dist 后启动必须带 --skip-build, 否则每次再尝试构建
hermes dashboard --skip-build --no-open

REM 3) /chat 仍不可用 = ui-tui 依赖缺失, 装它再重启 dashboard
C:\Program Files\nodejs\npm.cmd install --workspace ui-tui --engine-strict=false --force
hermes dashboard --stop && hermes dashboard --skip-build --no-open
```
- `--engine-strict=false` 覆盖项目 .npmrc 的 engine-strict=true(仅 warn, 不阻断)
- `--force` 兜底 peer 冲突; 两个 install 后台跑 + 轮询日志(30s 铁律), 各约 30s
- npm 构建/安装日志落盘: 在 Hermes 源码根 `webui_build.log` / `tui_install.log`(自建包装脚本)

## 最终正解: bundled TUI —— 光装依赖不够, 必须构建并放到 tui_dist (实测收尾)
- 症状残留: 装完 ui-tui 依赖 + 重启 dashboard, dashboard.log **仍刷 `npm install failed`**,
  /chat 仍 "Chat unavailable: 1"(= web_server.py pty_ws spawn TUI 子进程异常, exc=1)
- 残留根因: ① dashboard 进程内 PATH 无 nodejs 目录, 每次进 /chat 仍尝试 npm install(失败被吞);
  ② `ui-tui/dist/entry.js` 从未构建, 依赖齐也起不来
- **正解 = 构建后放到 bundled 位置, 走预构建分支, 彻底绕开 npm**:
```bash
npm="C:\Program Files\nodejs\npm.cmd"
"$npm" run build -w ui-tui --engine-strict=false    # → ui-tui/dist/entry.js (3.5MB)
# main.py _find_bundled_tui 只认 hermes_cli/tui_dist/entry.js — 复制过去即生效:
copy ui-tui\dist\* → hermes_cli\tui_dist\
hermes dashboard --stop && hermes dashboard --skip-build --no-open
```
- 验证: dashboard.log 中 "npm install failed" 计数 = 0, /chat HTTP 200
- ui-tui build 脚本 = `node scripts/build.mjs`(esbuild hoisted 在根 node_modules, 无需额外装)
- 备注: /chat 的 PTY 桥 = `hermes_cli/win_pty_bridge.py`, `from winpty import PtyProcess`
  (import **winpty** 包, 不是 pywinpty; 本机 pywinpty 缺失不影响, is_available()=True);
  hermes-venv 无 pip(`pip install` 报 No module named pip)

## 验证
- `netstat -ano | findstr ":9119"` LISTENING
- `GET http://127.0.0.1:9119/chat` → 200
- dashboard.log 不再出现 "npm install failed"
- 环回访问见登录/授权页 = dashboard 的 OAuth/token 门, 属正常(非故障)

## 相关本机事实
- Hermes 源码: `C:\app\hermes-agent-2026.8.3\hermes-agent-2026.8.3`
- dashboard 内嵌聊天用 `hermes --tui`(ui-tui = Ink TUI workspace)
- `hermes dashboard --status` / `--stop` 管理进程
