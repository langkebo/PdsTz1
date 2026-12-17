---
name: standard-pipeline-workflow
description: A线→B线→收割→浏览→验证 标准管线流程，不得跳过或乱序
metadata: 
  node_type: memory
  type: reference
  originSessionId: <SESSION_ID>
  modified: 2026-07-22T16:02:19.810Z
---

# 标准渗透管线流程（A线→B线→收割→浏览→验证）

## 铁律：流程不可跳过、不可乱序

命令行 `A线<IP>` 触发后，必须严格按以下流程执行，**不得**在 B 线完成前跳去浏览或手动验证。

---

## 流程步骤

### Step 1: A线扫描

```python
workflow_scan_a(targets=["<IP>"])
```

等待 A 线完成。检查 `workflow_status`：

- ✅ fscan → 端口/服务探测
- ✅ spray → 目录爆破
- ✅ ehole → 指纹识别
- ✅ filtered_targets → 排序分组

**A线未完成 → 不能启动B线，不能开始浏览**

### Step 2: 启动B线（覆盖全部A线发现的Web端口）

```python
# 从A线结果提取全部http URL（排除21/22/3306等非Web端口）
workflow_launch_b(urls=["http://<IP>:8001", "http://<IP>:8081", ...])
```

**B线的目标是A线发现的所有Web端口，一个都不能少。**

每个端口跑3个工具：fetch-js + route-scan + jjjjjjs

### Step 3: 设 ScheduleWakeup 自动轮询 B 线

```python
# 每2分钟轮询一次B线进度
CronCreate(cron="*/2 * * * *", prompt="轮询B线进度。调 workflow_poll，若 need_continue=false 或 all_done=true 则通知我并取消定时")
```

**不可用 `time.sleep`，不可在等待期间做其他操作。**

### Step 4: B线完成 → 收割

```python
workflow_harvest_bline()   # 获取全量结构化数据
```

B线三路融合（route-scan + jjjjjjs + mcp_collector）输出到各个端口目录的 `_merged_apis.txt`

### Step 5: candidates 分组

```python
workflow_candidates()   # 按 CRITICAL/HIGH/MEDIUM/LOW 排序, 3个/组
```

### Step 6: 逐组 Chrome 浏览（3组/批）

每组3个URL，用 `new_page` 打开，`take_snapshot` 查看内容。

```python
# 3组一批打开，不停顿直到全部扫完
for group in groups:
    open_all_3_in_group()
    check_each_page()
    workflow_check(mode="new")   # 每批查一次B线增量
```

**Chrome为主，curl仅辅助。** 先打开浏览器看页面，需要验证时才用 curl。

### Step 7: 分配 Agent 验证发现

对高危发现（无认证API、硬编码密钥、默认口令等）分配 Agent 深入验证。

---

## 流程校验清单

| # | 步骤 | 完成标准 | 跳过条件 |
|---|------|---------|---------|
| 1 | A线扫描 | filtered_targets + ehole 就绪 | - |
| 2 | B线启动 | 全部Web端口已入队列 | 无Web端口 |
| 3 | 自动轮询 | ScheduleWakeup 已设置 | B线同步完成 |
| 4 | 收割 | _merged_apis.txt 就绪 | B线无产出 |
| 5 | 分组 | candidates 输出 3个/组 | 无候选 |
| 6 | 浏览 | 每组Chrome打开+截图 | - |
| 7 | Agent验证 | 发现已分配 | 无有效发现 |

---

## 🦎 浏览器断连恢复

完整方案和判断树见 [[browser-restart-standard]]。这里只记要点：

- `ERR_PROXY_CONNECTION_FAILED` → **不动浏览器**，关系统代理（`Reqable proxy_set(false)`）
- `Could not connect to Chrome` → `netstat` 查 9222
  - 有 LISTENING → `list_pages()` 恢复
  - 无 LISTENING → 重启 Edge（持久 profile `$env:USERPROFILE\.claude\edge-profile`）
- 重启后插件/Cookie/会话丢失，需手动恢复

## 编码铁律

所有 Python 脚本处理本地文件时：

```python
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

with open(file, 'rb') as f:
    raw = f.read()
    try:
        text = raw.decode('utf-8') if raw[:3] != b'\xef\xbb\xbf' else raw.decode('utf-8-sig')
    except:
        text = raw.decode('gbk', errors='replace')
```
