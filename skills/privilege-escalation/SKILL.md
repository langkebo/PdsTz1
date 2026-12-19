---
name: privilege-escalation
description: "拿到低权限 shell 或 webshell 后提权时用:Linux/Kali 决策顺序、近三年高概率清单、CVE 权威查证 API(不编造)。"
---

# 权限提升(Privilege Escalation · Linux/Kali)

> 触发: 拿到 webshell / 低权限 shell(www-data、service、普通用户)后要提权到 root；整理或验证提权漏洞情报；设计提权自动化。

## 何时使用
- 已拿到低权限 shell 或 webshell，需要提权
- 需要按 Linux/Kali 决策顺序挑下一步，而不是盲目上脚本

## 决策顺序（Linux/Kali）
1. **信息收集**：`id`、`uname -a`、`cat /etc/os-release`、`sudo -l`、`find / -perm -4000 -type f 2>/dev/null`、`getcap -r / 2>/dev/null`、cron/systemd 定时任务、可写目录、进程与网络连接。
2. **配置类**：sudo 规则、PATH 劫持、SUID/SGID、capabilities、可写脚本/服务单元、通配符、环境变量与库劫持。
3. **内核/组件 CVE**：按内核、glibc、sudo、polkit、Docker、Kubernetes 等版本查证；**必须用权威 API/公告核实，不编造 CVE 与利用条件**。
4. **凭据/横向**：查找配置文件、环境变量、历史记录、SSH 密钥、数据库口令，再考虑横向。

## 高概率清单（近三年）
- sudo 配置缺陷与 CVE
- SUID 二进制/可写脚本、capabilities 滥用
- cron/systemd timer 可写文件与 PATH 劫持
- polkit / PwnKit / glibc / 内核本地提权（需核版本与补丁状态）
- 容器逃逸：privileged、hostPath、docker.sock、不安全 capabilities

## 验证与判定
- 成功判定：`id` 返回 `uid=0(root)` 且能读取 root 保护文件/执行特权命令。
- 记录提权前版本、补丁、命令与回显；失败也记录原因，便于换路径。
- 只做授权范围内操作，避免破坏目标服务可用性。

## 权威查证
- CVE 查询使用 NVD/CISA 等公开权威接口或系统包公告；对未证实的 PoC/exp 标注不确定，不把猜测当结论。
- 本地验证优先在隔离实验环境进行。
