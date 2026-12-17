---
name: des-cli-reference
description: des — Des_workflow 统一 CLI v1.0 命令速查与设计理念
metadata: 
  node_type: memory
  type: reference
  originSessionId: <SESSION_ID>
  modified: 2026-07-19T18:33:38.489Z
---

# des CLI v2.0 参考

## 持久化架构（冷启动可用）

### WORK_DIR 动态检测
所有脚本用 `os.path.dirname(os.path.abspath(__file__))` 代替硬编码路径。
**已修6个文件**：des.py / _launch_b.py / _bline_check.py / _bline_poll.py / _fire_bline.py / attack_summary.py

### MCP 配置持久化
`C:\Users\<用户>\.claude\mcp.json` 已写死 chrome-devtools 配置：
- 指定 Edge 可执行路径
- `--category-extensions=true` 启用扩展管理

### jjjjjjs 自动发现
`run_jjjjjjs.py` 自动搜索 Downloads/Desktop/Documents 目录下的 jjjjjjs.py，
不依赖特定用户名或路径。

### des 命令全局可用
`C:\Users\<用户>\Desktop\Des_workflow` 已加入用户 PATH 环境变量
（新终端/新 Claude Code 会话自动生效）

## 设计理念

- **入口统一**：30+ 零散脚本 → 一个 `des` 命令，子命令模式
- **异步不阻塞**：所有长任务弹窗启动，AI 0等待
- **即时反馈**：有结果显示结果，没结果说"无产出"，不等
- **JSON 兼容**：AI 层可解析输出，也可供人类读

## 所有子命令

### 管线类

| 命令 | 功能 | 调用的脚本 |
|:-----|:-----|:----------|
| `des attack <IP> [PORT2 ...]` | 完整管线：A线+B线+轮询标记 | `_launcher.py` + `_launch_b.py` |
| `des scan <IP> [target2 ...]` | 仅 A线：fscan→spray→ehole | `_launcher.py` |
| `des bline <URL> [url2 ...]` | 仅 B线：fetch-js+route-scan+jjjjjjs | `_launch_b.py` |
| `des poll` | 轮询一次（供 ScheduleWakeup） | `_bline_poll.py` |

### 状态/检查类

| 命令 | 功能 | 调用的脚本 |
|:-----|:-----|:----------|
| `des status` | 看 A线+B线 整体状态 | 自实现（读文件+进程检测） |
| `des check [--new\|--status\|--watch]` | 查 B线 产出 | `_bline_check.py` / `_bline_status.py` |
| `des browse <URL>` | 提示 MCP 导航到目标 | 自实现（打印提示） |

### 分析类

| 命令 | 功能 | 调用的脚本 |
|:-----|:-----|:----------|
| `des summary <target>` | 汇总报告 | `attack_summary.py` |
| `des plan <target>` | 攻击决策（三路融合） | `_attack_plan.py` |
| `des desjs [--list] [--target x]` | DesJsFinder 产出 | `read_desjs.py` |

### 工具类

| 命令 | 功能 | 调用的脚本 |
|:-----|:-----|:----------|
| `des fuzz <url>` | 参数模糊测试 | `param-fuzz.py` |
| `des brute <url> [--mode f\|j\|c]` | 密码爆破 | `local-brute.py` |
| `des extract <dir>` | URI/参数提取 | `uri-extract.py` |

## 物理位置

```
CLI 入口: C:\Users\<用户>\Desktop\Des_workflow\des.py
批处理:   C:\Users\<用户>\Desktop\Des_workflow\des.cmd
PATH 注册: 用户环境变量已添加 C:\Users\<用户>\Desktop\Des_workflow
```

## 新旧对照

| 旧写法 | 新写法 |
|:-------|:-------|
| `python _launcher.py "ip1 ip2"` | `des scan ip1 ip2` |
| `python _launch_b.py ip port` | `des bline http://ip:port` |
| `python _bline_check.py --new` | `des check --new` |
| `python _bline_status.py` | `des status` 或 `des check` |
| `python _bline_poll.py` | `des poll` |
| `python attack_summary.py ip` | `des summary ip` |
| `(无)` | `des attack ip port` — 一键全管线 |

## 相关文件
- [[attack-workflow]] — 攻击管线工作流
- [[open-browser-mcp-template]] — 浏览器打开方式
