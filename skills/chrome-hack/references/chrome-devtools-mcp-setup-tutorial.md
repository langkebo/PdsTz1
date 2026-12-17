---
name: chrome-devtools-mcp-setup-tutorial
description: Chrome DevTools MCP 完整安装与使用教程 — 让其他AI和环境也能复现这套浏览器控制方案
metadata: 
  node_type: memory
  type: reference
  originSessionId: <SESSION_ID>
  modified: 2026-07-26T09:21:09.513Z
---

# Chrome DevTools MCP 安装与使用教程

## 概述

`chrome-devtools-mcp` 是一个 MCP (Model Context Protocol) 服务器，让 AI 能够通过标准接口控制 Chrome/Edge 浏览器。本环境使用它替代了旧的 CDP 直连方案（`--remote-debugging-port=9222`）。

### 为什么用 MCP 而不是 CDP

| 特性 | CDP 直连（旧） | Chrome DevTools MCP（新） |
|:----|:-------------|:------------------------|
| 启动方式 | 手动起浏览器 + `--remote-debugging-port` | MCP 自动管理浏览器生命周期 |
| 工具集合 | 自己写 Python 调 CDP API | 现成的 45+ 工具（导航/截图/表单/网络/性能） |
| 会话持久 | 断连后浏览器可能关 | AI 重连自动恢复 |
| 扩展管理 | 不支持 | 内置 install_extension / list_extensions |
| 权限控制 | 全开放 | MCP 协议层可控 |

---

## 一、安装

### 1.1 安装 Node.js

需要 Node.js LTS（>= 18）。如果还没有：

```powershell
# 检查是否已安装
node --version
npm --version

# 下载安装: https://nodejs.org/
```

### 1.2 全局安装 chrome-devtools-mcp

```powershell
npm install -g chrome-devtools-mcp@latest
```

验证安装：

```powershell
npx chrome-devtools-mcp --help
```

应该看到配置参数列表。

### 1.3 在 Claude Code 中配置

#### 方式 A：CLI 安装（推荐）

```bash
claude mcp add chrome-devtools --scope user npx chrome-devtools-mcp@latest
```

#### 方式 B：手动写配置

```json
// C:\Users\<用户名>\.claude\mcp.json
{
  "mcpServers": {
    "chrome-devtools": {
      "command": "npx",
      "args": ["-y", "chrome-devtools-mcp@latest"]
    }
  }
}
```

### 1.4 指定 Edge 浏览器（本环境配置）

本环境使用 Edge 而非 Chrome。如果默认系统没有 Chrome，需要指定 Edge 执行路径：

```json
{
  "mcpServers": {
    "chrome-devtools": {
      "command": "npx",
      "args": [
        "-y",
        "chrome-devtools-mcp@latest",
        "--executable-path=C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe"
      ]
    }
  }
}
```

> **注意：** Claude Code 启动时会自动拉起 MCP 服务器，AI 不需要手动启动浏览器。

---

## 二、持久 Profile 配置

每次打开浏览器时，扩展和 Cookie 都需要持久化。本环境使用独立 profile 目录。

### 2.1 创建专门 profile

```powershell
# 创建持久 profile 目录
mkdir C:\Users\<用户>\.claude\edge-profile -Force

# 用这个 profile 启动 Edge（首次需要手动操作）
"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --user-data-dir="C:\Users\<用户>\.claude\edge-profile"
```

### 2.2 首次手动安装扩展（只需一次）

Chrome/Edge 安全机制阻止自动化安装解压扩展（`--load-extension` 被拦截、`Preferences` 篡改被覆盖），**必须手动安装一次**。

1. 用上面的 profile 打开 Edge
2. 导航到 `edge://extensions/`
3. 开启 **"开发者模式"**（右上角开关）
4. 点击 **"加载已解压的扩展程序"**
5. 选择扩展目录（如 `C:\Users\<用户>\Desktop\DesJsFinder-main\DesJsFinder-main`）

完成后关闭 Edge。再次启动时扩展自动加载（因为 profile 中保存了配置）。

### 2.3 验证扩展已加载

```javascript
// 在浏览器中执行
chrome.developerPrivate.getExtensionsInfo(function(exts) {
  console.table(exts.map(e => ({name: e.name, enabled: e.isEnabled})));
});
```

---

## 三、常用 MCP 工具速查

Chrome DevTools MCP 提供 45+ 工具，以下是本环境最常用的：

### 导航类

| 工具 | 用途 | 示例 |
|:----|:----|:----|
| `list_pages` | 列出所有页面标签 | 查看当前有几个标签页 |
| `navigate_page(url)` | 在当前标签导航到 URL | 打开目标网站 |
| `new_page(url)` | 开新标签页并导航 | 需要第二个标签页时 |
| `select_page(pageId)` | 切换到指定标签页 | 多标签切换 |
| `close_page(pageId)` | 关闭指定标签页 | 清理无用页面 |

### 交互类

| 工具 | 用途 | 示例 |
|:----|:----|:----|
| `take_snapshot` | 获取页面无障碍树（HTML 结构） | 看页面有什么元素 |
| `take_screenshot` | 截屏 | 看到页面渲染结果 |
| `click(uid)` | 点击指定元素 | 点按钮、链接 |
| `fill(uid, value)` | 填输入框 | 填表单 |
| `fill_form(elements)` | 批量填表单（比逐个 fill 快） | 填登录表单 |
| `hover(uid)` | 悬停元素 | 触发展开菜单 |
| `press_key(key)` | 按键盘 | 快捷键、回车提交 |
| `type_text(text)` | 在焦点元素上打字 | 填富文本 |

### 提取类

| 工具 | 用途 | 示例 |
|:----|:----|:----|
| `evaluate_script(function)` | 在页面执行 JS | 提取 Vue router 表、axios 配置 |
| `list_network_requests` | 列出所有网络请求 | 看 API 调用记录 |
| `get_network_request(reqid)` | 获取某个请求详情 | 看请求/响应体 |
| `list_console_messages` | 列出控制台日志 | 看报错信息 |

### 扩展管理

| 工具 | 用途 |
|:----|:----|
| `list_extensions` | 列出所有已安装扩展 |
| `reload_extension(id)` | 重载指定扩展 |

---

## 四、标准操作模板

### 模板 1：打开目标网页

```
list_pages                               ← 看当前有啥页面
→ 如果有空白页，直接 navigate_page(url)    ← 导航
→ 如果页面都有用了，new_page(url)          ← 开新标签
```

### 模板 2：登录流程

```
navigate_page("http://target/login")
take_snapshot                            ← 看页面元素
fill_form([{uid: "user-input", value: "admin"}, {uid: "pass-input", value: "admin123"}])
click(login_button_uid)                  ← 点登录按钮
```

### 模板 3：看 API 请求

```
evaluate_script("() => localStorage.getItem('token')")  ← 拿 token
list_network_requests                                    ← 看页面发了啥 API
get_network_request(reqid)                               ← 看具体请求
```

### 模板 4：DesJsFinder 触发

```
navigate_page("http://target:port")       ← 打开目标页面
                                         ← DesJsFinder 自动注入 + Fuzz
wait 30s                                 ← 等 30s 让扩展跑完
evaluate_script("() => desjs_result")     ← 看采集结果
```

---

## 五、常见问题排查

### Q：`list_pages` 返回空或连接失败

```
MCP 服务器可能没启动。重启 Claude Code 试试。
如果还是不行，检查 mcp.json 配置。
```

### Q：扩展不工作（DesJsFinder 不触发）

```
1. navigate_page 到目标页面后，刷新一次
2. 用 list_extensions 确认扩展已加载
3. 如果扩展没加载 → 到 edge://extensions/ 手动检查
```

### Q：导航到 HTTPS 证书错误页面

```
正常导航就行：
1. MCP 内置 CDP Security.setIgnoreCertificateErrors 自动跳过
2. 启动参数 --ignore-certificate-errors 双保险兜底
3. 自签/过期/域名不匹配全部直接进，无需手动点"高级→继续"
如果用 curl 验证，加 -sk 参数。
```

### Q：页面加载太慢，不想等

```
直接超时不纠结。导航后不等页面完全加载。
用 list_network_requests 提取已有数据。
```

---

## 本环境具体配置参考

```
MCP 服务器:    chrome-devtools-mcp@latest (npm global)
目标浏览器:    Microsoft Edge
Profile 目录:  C:\Users\<用户>\.claude\edge-profile\
扩展:         DesJsFinder (手动安装一次，自动持久化)
MCP 配置:     C:\Users\<用户>\.claude\mcp.json 或通过 claude mcp add 命令
```

