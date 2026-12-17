---
name: privilege-escalation
description: "拿到低权限 shell 或 webshell 后提权时用:Windows/Linux 双平台决策顺序、近三年高概率清单、CVE 权威查证 API(不编造)。"
---

# 权限提升(Privilege Escalation)双平台打法

> 触发: 拿到 webshell / 低权限 shell(www-data、service、普通用户、IIS apppool)
> 后要提权到 root/SYSTEM; 整理或验证提权漏洞情报; 设计提权自动化。


## 何时使用

- 已拿到低权限 shell 或 webshell,需要提权
- 需要按 Windows/Linux 决策顺序挑下一步,而不是盲目上脚本

**不适用**: 还没有立足点时,先做 `chrome-hack` / `api-attack-playbooks`。

## 决策顺序(优先级铁律)

```
1. 配置类(不依赖补丁、不蓝屏、动静小): whoami /priv · sudo -l · SUID ·
   可写服务/计划任务/注册表 —— 一碰一个准, 永远优先
2. 凭据类: history · 配置文件 · 浏览器/DPAPI · 数据库账号 · SSH key
3. 漏洞类(最后): wesng/les.sh 补丁比对 → 选 exp → 执行; 内核 exp 前先跑
   存活探针, 超时/断连即视为蓝屏回滚
4. 容器/云: docker 组 · docker.sock · 特权容器 · kubelet 匿名 · NFS no_root_squash
```

## Windows 要点

- **whoami /priv 见 SeImpersonate/SeAssignPrimaryToken**(服务/IIS 权限常见)→ 土豆家族:
  GodPotato(Win10/11/2012R2~2022 全覆盖, 首选) > EfsPotato / SigmaPotato(免杀友好) >
  JuicyPotatoNG(老系统) > PrintSpoofer; **JuicyPotato 原版已废**(Win10 1809+ 失效)
- 服务错误配置: 未加引号路径 / 服务二进制可写 / DLL 劫持(sc qc 枚举后查 icacls)
- AlwaysInstallElevated: 两条注册表查询值=1 → msfvenom -f msi 安装 → SYSTEM(遇到必成)
- UACME Akagi 23/41/61: **com 接口法优先**(白名单注册表法动注册表会被杀软拦);
  钓鱼/本地管理员组成员但受限场景
- 补丁比对: `python3 wes.py systeminfo.txt --impact "Elevation of Privilege" --exploits-only`

## Linux 要点

- `sudo -l` → GTFOBins(find -exec / vi -c / awk / man / nmap --interactive /
  python -c / tcpdump -z 等)
- SUID: `find / -perm -u=s -type f` → GTFOBins
- 可写定时任务: /etc/crontab · /etc/cron.d · cron.daily
- 容器: docker 组 → `docker run -v /:/mnt --privileged -it alpine chroot /mnt sh`;
  特权容器 → cgroup release_agent / nsenter
- **exp 必须目标机编译**(发行版环境差异大), 不要本地编译上传
- 2026 热门: Copy Fail(CVE-2026-31431)algif_aead, 内核 4.14~6.19 未打补丁,
  短 Python PoC 即提权可容器逃逸, 优先于传统内核 exp —— 详情见 reference

## CVE 情报查证(不编造)

用户提到"最近很火的洞"或要写漏洞文档时, **先走官方 API 核实再落笔, 不要凭名称/记忆猜**。
(实测踩坑: 用户说 "copy fail", 被猜成 GTFOBins 的 cp/mv, 实际是 CVE-2026-31431)

- MITRE: `https://cveawg.mitre.org/api/cve/CVE-xxxx-xxxxx`(JSON)
- NVD: `https://services.nvd.nist.gov/rest/json/cves/2.0?cveId=xxx`
- 本机无 web 工具时用 win_fallback 的 `wf.curl`; 解析 affected versions 拿修复版本号
- 细节见 `references/cve-verification-api.md`

## AI 自动化提权(架构方向)

五层闭环: 侦察 → 分析 → 决策 → 执行 → 验证。
- 侦察输出必须**结构化 JSON**(脚本解析, 不让 AI 裸读 systeminfo 乱码)
- 决策 = 规则兜底(SeImpersonate → 土豆)+ AI 排序; 每个尝试 ≤5min 止损
- 验证 = 身份实质变化(getuid/id euid=0), 不是"命令没报错"
- 成功 → pentrack fact_add + chain_edge(显式 project_id); 失败 → 尝试清单记录防重复

## 参考文件

- `references/privesc-playbook-2023-2026.md` — 近3年高概率提权速查全文(双平台手法表 +
  热门 CVE 表 + Copy Fail 详情 + 容器/云侧)
- `references/cve-verification-api.md` — MITRE/NVD API 用法与解析要点

## 踩坑

- "Copy Fail" ≠ GTFOBins cp/mv: 用户说"最近很火的洞"先联网核实 CVE 身份, 再动手
- 内核 exp 默认最后且需人工确认门槛; 已打补丁系统直接跳过, 别浪费时间
- Windows 提权成功判定: getuid=SYSTEM + whoami /groups 对比, 不是进程被杀干净
