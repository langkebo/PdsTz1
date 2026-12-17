# <IP> 容器靶场实战 (2026-08-09)

Debian 8 / Docker 20.10.7, 31 容器, 29 监听端口。授权练习环境。

## 环境情报获取
- SSH root/root + `netstat -antp` 全量端口(落库必须全量比对, 不能只挑"重要"端口 —
  教训: 首轮按 ss 只落 23 端口, 用户贴 netstat 后补全 80/111/3306/8089-8094/36223/56719)
- Docker 2375 未授权: 直连 `/version` 无认证 → `/containers/json?all=1` 可枚举 31 容器
- Redis 6379 未授权: `redis-cli ping` → PONG

## Web 入口分诊 (15 端口 → 8 应用)
全端口 fetch 抓 title/server/框架特征:
- 8008 Enterprise Management Console (nginx)
- 8089 **JumpServer 堡垒机** (登录含验证码 → 爆破走子 agent 后台 20 分钟硬超时)
- 8090 视频监控汇聚平台 (Vue, 未授权看 256 通道/32 路画面/流地址, GB28181)
- 8091 工业边缘融合平台 (Vue)
- 8092 Shiro 应用分析 / 8094 靶场概要 (druid/swagger)
- 8093 **API 端点速查页** (金矿: 一页列出全部 8 平台 API + 凭据 + 漏洞说明)
- 80 Raven Security 主站 / 8080 shiro 靶场

## 已验证漏洞 (12, critical 3 / high 8 / medium 1)
| 目标 | 漏洞 |
|---|---|
| 8004 | config.js 全套凭据 (admin@2024#Decision/DB/redis/sms) + dashboard.html 未授权访问 (工控数据) |
| 8080 | actuator include=* 全开 (mappings/env/beans) + heapdump 28MB 可下载 + MyRealm 硬编码 user/password |
| 8001 | /api/users 无鉴权 750 用户 + /api/upload 任意上传 |
| 8002 | /api/admin/add 无鉴权建管理员 (返回 JWT, 产生 probe_tmp 残留无删除接口) |
| 8003 | /api/customers 2000 条含身份证 + /api/sms/send 短信轰炸 |
| 8005→8006 | JWT 跨平台复用: 极光 token 直通北斗 200 台设备 (无 token 对照 401) |
| 8010 | Druid 未授权 + /api/users 密码明文 |
| 8089 | JumpServer 指纹 (登录面) |

## Shiro key 提取路径 (8080, 部分完成)
1. `/actuator/heapdump` 下载 28MB (容器内 wget 到 /tmp)
2. 容器 busybox 无 strings → `docker cp` 到宿主再 strings
3. strings grep rememberMe 只命中类名/方法名噪音 → key 不在简单字符串
4. jar 已解压 `app_extract/BOOT-INF/classes/` → `javap -c -p` 反编译:
   - ShiroConfig: 无 setCipherKey/rememberMeManager → 默认 key 候选 kPH+bIxk5D2deZiIxcaaaA==
   - MyRealm 字节码: `ldc String user` / `ldc String password` → 硬编码凭据 user/password
5. 未完成: ysoserial 构造 payload + 默认 key 验证反序列化 (需下载 ysoserial)

## 落库产物
pentrack 项目「172.20.10.3容器靶场」: 41 资产 / 20 事实 / 15 漏洞 / 12 攻击链节点,
报告+JSON 导出留档; heapdump 存 `exports/heapdump_shiro.bin` 备分析。
