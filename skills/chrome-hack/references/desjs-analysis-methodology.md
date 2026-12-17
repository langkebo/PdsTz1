---
name: desjs-analysis-methodology
description: DesJsFinder 产出分析 → 攻击决策的完整方法论（响应分类/API命名/版本映射/变形策略/决策模板）
metadata: 
  node_type: memory
  type: reference
  originSessionId: <SESSION_ID>
---

# DesJsFinder 产出分析 → 攻击决策方法论

## 流程全景

```
read_desjs.py 读取产出
  ↓
Step 1: 响应分类去噪（9种响应类型判定）
Step 2: 提取真实 API 路径（去伪存真）
Step 3: API 路径命名模式分析（推断未发现模块）
Step 4: 版本号提取 + 漏洞映射
Step 5: 字典变形策略（参数追加+方法变形+路径推断）
Step 6: 攻击决策模板输出
  ↓
下一步攻击计划
```

---

## Step 1：响应分类矩阵

对每条命中的 `status_code + response_body` 做分类判断：

| 响应特征 | 判定 | AI 决策 |
|:---------|:-----|:---------|
| `{"code":"900","msg":"服务不存在"}` | 网关路由不到服务 | ❌ 跳过 |
| `{"code":"401","msg":"登录失效/认证失败"}`（含版本号） | API真实存在，需Token | 🔑 先拿Token重放 |
| `{"code":"LICENSE_VALIDATION_ERROR"}` | 模块存在但许可证失效 | ⚠️ 尝试绕过 |
| `200 + HTML + app.js/main.js` | SPA前端路由(nginx fallback) | ❌ 假阳性跳过 |
| `405 + Method Not Allowed` | API存在，HTTP方法不对 | ✅ 记下路径换方法 |
| `403 + Forbidden` | 路径存在禁止访问 | ✅ 403 bypass尝试 |
| `502 + Yakit MITM页面` | 后端异常或代理拦截 | ⚠️ 重点排查 |
| `200 + JSON数据` | 完全开放的API | 🚨 最高优先级 |
| `200 + 验证码base64` | 登录验证码 | 🔑 需要处理/OCR |

**关键判断逻辑（AI内部规则）：**
```python
def classify_hit(status, body, size):
    if status == 502 and 'Yakit MITM' in body:  return 'SKIP_proxy_block'
    if status == 405:                            return 'VALID_wrong_method'
    if status == 403:                            return 'VALID_forbidden_bypass'
    if size < 150 and 'code' in body:
        if '900' in body or '服务不存在' in body: return 'SKIP_gateway_miss'
        if '401' in body:                        return 'VALID_need_auth'
        if 'LICENSE' in body:                    return 'VALID_license_error'
    if 'DOCTYPE' in body or '<html' in body:
        if 'app.' in body or 'main.' in body:    return 'SKIP_spa_fallback'
        return 'VALID_html_page'
    if status == 200 and size > 0:
        return 'VALID_open_api'
    return 'UNCERTAIN'
```

---

## Step 2：API 路径命名模式分析

从发现的 API 路径中提取**路由结构**，推断未发现的模块。

### 命名模式提取规则

```python
模式 = 固定前缀 + 分隔符 + 模块名 + 分隔符 + 动作

常见结构:
  /api/{module}/{action}
  /api/v1/{module}/{action}
  /api/system/sys_{module}/{action}
  /admin/{module}/{action}
  /gateway/{service}/{module}/{action}
```

### 模块名推断规则库

从已发现路径中提取模块名前缀，与以下规则库组合推断：

```
# 常用后端模块（与发现的前缀组合）
COMMON_MODULES = [
  'config', 'log', 'dict', 'notice', 'cache', 'file',
  'dept', 'post', 'role', 'user', 'menu', 'org',
  'tenant', 'sms', 'mail', 'job', 'task',
  'monitor', 'online', 'logininfor', 'operlog',
  'database', 'setting', 'profile', 'message',
]

# 常用动作
COMMON_ACTIONS = [
  'list', 'page', 'tree', 'get', 'save',
  'update', 'delete', 'remove', 'export',
  'import', 'reset', 'status', 'select',
]

# 从已有路径提取的前缀
# 如发现 /api/system/sys_role/save → 前缀=/api/system/sys_ , 模块=role
```

### 推断新路径的方法

```
1. 从所有发现路径中提取公共前缀
   /api/system/sys_    → 多个路径有此前缀
   /api/extend/        → 多个路径有此前缀
   
2. 对每个前缀 × 每个未发现的模块名 × 每个动作
   /api/system/sys_config/list
   /api/system/sys_config/page
   /api/system/sys_log/page
   ...

3. 在 curl 验证前先过滤掉已知路径
```

---

## Step 3：版本号提取 + 漏洞映射

### 版本号定位

401 响应体中通常包含版本号：
```json
{"version":"2.10.100","code":"401","msg":"用户登录信息失效"}
{"version":"1.8.238","success":false,"code":"401"}
```

### 版本号分析

```
核心系统   v2.10.100   ← 主版本
消息模块   v1.8.238    ← 较老
基础数据   v1.5.8      ← 较老，漏洞概率大
文件模块   无版本      ← 可能静态文件服务
流程模块   v2.5.7      ← 中间版本
会议模块   v1.0.0      ← 新模块
```

**规则：** 版本号越低 → 漏洞概率越大 → 优先查 wpoc

---

## Step 4：字典变形策略

对每个发现的 API 路径，自动应用以下变形组合：

### 参数追加（5种通用参数）
```
{原始路径}?status=1
{原始路径}?type=1
{原始路径}?channel=MOBILE
{原始路径}?channel=APP
{原始路径}?id=1                （仅list/info类路径）
{原始路径}?pageNo=1&pageSize=10 （仅list类路径）
{原始路径}?pageNo=1&pageSize=100
```

### 方法变形
```
原始: GET /api/user/save
尝试: POST /api/user/save
      PUT  /api/user/save
      DELETE /api/user/save
```

### 路径变形
```
原始: /api/system/sys_role/save
尝试: /api/system/sys_roles/save             复数
      /api/system/sys_role/save/1            ID注入
      /api/system/sys_role/admin/save        路径拼接
      /api/system/sys_role/saveAll          动作变形
```

---

## Step 5：攻击决策模板（输出格式）

AI 分析完所有命中后必须输出以下格式：

```markdown
## 攻击决策: {target}

### 前阶段（必须先做）
  [ ] 1. 登录入口: POST {base}/api/auth/login（验证码: {有/无}）
  [ ] 2. 注册入口: POST {base}/api/auth/register（若有）
  [ ] 3. 获取 Token → 重放 401 接口

### 攻击路线（按价值排序）
  P0 - {完全开放的非认证API}
  P0 - {认证后可拿数据的API}
  P1 - 405接口 → 换方法
  P1 - 403接口 → bypass
  P2 - 许可证异常模块

### 模块推断（建议curl验证）
  {列表}

### 关键发现
  - 路径模式: {如 /api/system/sys_{module}/{action}}
  - 核心版本: {version}
  - 认证方式: {Bearer/Session/JWT}
  - 特征模块: {发现的子模块名}
```

---

## 相关文件

- `read_desjs.py` — 产出读取和合并脚本
- `Bline.md` — 完整 B 线使用说明
- [[attack-workflow]] — 攻击管线 v3.8
