# 案例: <IP> 容器靶场完整渗透(2026-08-09, 3 轮迭代)

> 主文件索引: desforhermes「实战案例索引」节。
> 完整流程: 侦察 → 分诊 → chrome 深挖 → API 验证 → 边测边记落库 → 报告导出。

## 最终成果
41 资产(29 端口全覆盖)/22 事实/16 漏洞(critical4+high10+medium2)/13 攻击链节点 10 边。
报告: pentrack/reports/172.20.10.3容器靶场_*.md;导出: exports/*.json;
heapdump 素材: exports/heapdump_shiro.bin(28MB, 已下载本地)。

## 漏洞全景
- 基础设施: Docker 2375 未授权(可逃逸)/ Redis 6379 未授权
- 8004: config.js 全套凭据(admin/DB/redis/sms, critical) + dashboard 未授权(工控数据)
- 8001: /api/users 无鉴权 750 用户 + /api/upload 可传 jsp
- 8002: /api/admin/add 无鉴权建管理员(返回 JWT) + admin/list 枚举
- 8003: 客户 2000 条(含身份证) + 短信轰炸
- 8005→8006: JWT 跨平台复用(极光 token 直通北斗, 无 token 401 对照)
- 8010: Druid 未授权 + 用户密码明文
- 8080: actuator 全开 + heapdump 28MB + 硬编码凭据 user/password + shiro 1.8.0
  默认 key + commons-collections-3.2.2 → 反序列化 RCE 链完整
- 8090: 监控未授权 + 内联 JS 泄露 RTMP 流地址(<IP> 不可达)
- 8092: Shiro 分析说明页(引用 <IP>:8080);8091: 纯静态工控数据页

## 流程要点(可复用)
1. **分诊**: 15 端口批量抓 title/server/框架特征 → 8 个真实应用
2. **金矿页**: 8093 "API 端点速查" 一页列出全平台 API + 凭据 → 按图索骥批量验证
3. **验证**: urllib 短超时模板(见 chrome-hack 0.0a)
4. **反编译提凭据**: javap -c -p -classpath BOOT-INF/classes Xxx.class | grep ldc
5. **gadget 检查**: ls BOOT-INF/lib | grep commons → shiro 反序列化可行性
6. **写操作副作用纪律**: admin/add/sms/send 产生残留(probe_tmp 管理员/测试短信),
   如实记录, 不假装无影响; 靶场无删除接口就注明

## 实战暴露的坑(全部已修, 详见主文件)
1. asset dedup CLI/MCP 不一致 → services 统一
2. .current 测试污染 → PENTRACK_CURRENT 隔离
3. 端口落库不全 → netstat -antp 全量比对
4. assets.dedup_key 全局 UNIQUE 导致 import 冲突 → schema v2 复合唯一(project_id, dedup_key)
5. import 输出两行导致 id 解析错 → 正则提取

## 遗留(未做)
- 8080 实际打 shiro 反序列化(需 ysoserial + 默认 key 验证)
- 8089 JumpServer 验证码爆破(子 agent 后台 20 分钟硬超时)
- 2375 未授权 → 容器逃逸实战验证(docker-escape-jar-secrets skill 已就绪)
