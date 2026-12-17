---
name: platform-backup-export
description: "导出或备份 DesRedTeam 源码包与 Hermes 渗透全家桶时用:排除清单、自包含检查、迁移提示词生成。"
---

# 平台导出备份 — DesRedTeam 源码包 + Hermes 渗透全家桶

> 用户要求"导出 desredteam"或"导出全家桶"做备份/移植时执行。
> 2026-08-11 首次实测打包, 产物放 `C:\av\DesRedTeam-Source-All\`(desredteam 隔壁目录)。
> 配套盘点/迁移安全知识: redteam-platform-data-migration skill。

## 触发条件
- 用户说"导出/打包 desredteam"、"导出全家桶"、"备份 skills"、"移植到新机器"
- 与 redteam-platform-data-migration(盘点密钥/评估泄露) 配套, 本 skill 是**实际操作命令**

## 导出 1: DesRedTeam 源码包

```bash
cd /c/av/DesRedTeam-Source-All
tar -czf desredteam-src-YYYYMMDD.tar.gz \
  --exclude='desredteam/gsl5' \
  --exclude='desredteam/tmp' \
  --exclude='desredteam/desredteam.exe' \
  --exclude='desredteam/desredteam.exe~' \
  desredteam
```

**排除清单(用户确认的 4 项)**:
| 排除 | 体积 | 原因 |
|---|---|---|
| gsl5/ | 281M | 哥斯拉二开(JRE8 205M + jar 77M), 新机器重新部署 |
| tmp/ | 123M | tmp/workspace 临时工作区 |
| desredteam.exe + .exe~ | 174M | 编译产物, 新机器重编 |
| venv/ | 82M | Python 虚拟环境, 新机器重建 |

**其余全带**(用户确认"其余都带上"): internal/web/cmd/vendor/desshell/desworkflow/
data/conversations.db(config 层) / config.yaml / skills。

**验证**(必做):
```bash
tar -tzf desredteam-src-YYYYMMDD.tar.gz | grep -cE "desredteam/(gsl5|tmp)/|desredteam/desredteam\.exe"  # 应为 0
for f in "desredteam/internal" "desredteam/web" "desredteam/go.mod" "desredteam/data/conversations.db"; do
  tar -tzf *.tar.gz | grep -q "^$f" && echo "✓ $f" || echo "✗ 缺 $f"
done
```

## 导出 2: Hermes 渗透全家桶

**打包源**(全部存在才打):
```bash
~/AppData/Local/hermes/skills          # 14M 全量 skills(含修复的 equity-supply-pentrack 等)
~/AppData/Local/hermes/memories        # 120K MEMORY.md + USER.md(含 .lock 一并拷!)
~/AppData/Local/hermes/config.yaml     # MCP 服务器注册段
~/pentrack                             # 30M MCP 服务器 + pentrack.db + scripts
~/workflow-pipeline                    # 24M 流水线 MCP
~/chrome-hack                          # Hermes 侧工具链
~/.claude/skills/chrome-hack           # Claude Code 侧副本
~/.claude.json                         # CC MCP 配置
~/.claude/CLAUDE.md                    # 渗透铁律
```

**复制 + 打包**:
```bash
cd /c/av/DesRedTeam-Source-All
mkdir -p hermes-backup-YYYYMMDD
cp -r <上面各源> hermes-backup-YYYYMMDD/<对应名>
tar -czf hermes-backup-YYYYMMDD.tar.gz --exclude='*/__pycache__' --exclude='*.pyc' hermes-backup-YYYYMMDD
```

**自包含检查**(必做 — 用户要求"独立文件夹不依赖其他路径"):
```bash
grep -rl "C:\\Users\\test\|C:/Users/test" hermes-backup-YYYYMMDD/ | head
```
- pentrack/ workflow-pipeline/ chrome-hack/ 内部**零绝对路径**(相对 cwd 工作), 拷到任意目录即可跑
- 路径依赖集中在 config 层: hermes-config.yaml(3 处 MCP 命令) + claude.json(burp 路径)

**迁移提示词**(必写 — 用户要求"路径依赖用提示词提醒异地 AI", 不写自动适配脚本):
生成 `MIGRATE-说明-提示词.md` 放备份目录内, 含:
1. 目录内容表(每个目录 → 新机器目标位置)
2. 路径依赖清单(哪些文件写死了 C:\Users\test / C:\Users\Administrator, 替换规则 yaml 正斜杠/json 反斜杠)
3. 给异地 AI 的提示词(整段复制即用): 复制目录 → 路径替换 → 注册 MCP → 验证 → 记忆恢复 → 敏感 token 重配提醒

## 打包纪律
- **后台跑**: tar 大目录用 background=true + notify_on_complete=true, 不卡前台
- **目录外打包**: 产物放 desredteam 隔壁(C:\av\DesRedTeam-Source-All\), 不污染源码目录
- **敏感提醒**: 两个包都含敏感数据(conversations.db 明文 admin 密码/POC + config.yaml token), 传输建议加密
- **记忆文件**: hermes-memories 里 .lock 文件一并拷, 缺了可能报错
- 打包前先 `du -sh */` 盘点体积, 汇报体积分布再动手(用户会问"体积占用最大的是")
