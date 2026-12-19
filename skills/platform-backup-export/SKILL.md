---
name: platform-backup-export
description: "导出或备份 PdsTz/DesRedTeam 源码与技能全家桶时用:排除清单、自包含检查、迁移提示词生成(Kali/Linux)。"
---

# 平台导出备份 — PdsTz/DesRedTeam 源码与技能

> 用户要求导出/备份平台源码或技能全家桶时执行；产物放到工作区外或指定备份目录，避免污染源码树。

## 触发条件
- 用户说「导出/打包源码」「备份 skills」「移植到新机器」

## 导出 1: 源码包（排除运行态与密钥）
```bash
cd /root/Desktop
tar -czf pdstz-src-$(date +%Y%m%d).tar.gz   --exclude='PdsTz/output'   --exclude='PdsTz/node_modules'   --exclude='PdsTz/web/node_modules'   --exclude='PdsTz/dsh-linux/node_modules'   --exclude='PdsTz/.git'   --exclude='PdsTz/data'   --exclude='PdsTz/logs'   --exclude='PdsTz/config.json'   --exclude='PdsTz/.env'   --exclude='PdsTz/**/__pycache__'   --exclude='PdsTz/**/*.pyc'   --exclude='PdsTz/pdstz'   PdsTz
```
说明：`data/`、`logs/`、`config.json`、`.env`、运行态二进制与依赖目录不打包；需要迁移配置时另行脱敏导出。

## 导出 2: 技能全家桶
```bash
cd /root/Desktop/PdsTz
tar -czf /root/Desktop/pdstz-skills-$(date +%Y%m%d).tar.gz   components/skills skills pdstz 2>/dev/null || true
tar -czf /root/Desktop/pdstz-skills-$(date +%Y%m%d).tar.gz components/skills skills
```

## 自包含检查
1. 列出包内是否混入密钥/运行态：
   ```bash
   tar -tzf /root/Desktop/pdstz-src-YYYYMMDD.tar.gz | grep -E '(__pycache__|\.pyc|node_modules|/data/|/logs/|config\.json|\.env$|output/|/pdstz$)' || true
   ```
   期望无敏感运行态文件（如确需保留模板，单独脱敏归档）。
2. 检查软链与绝对路径：`tar -tvzf ... | grep -- '->'`，迁移文档注明需按新机器路径调整的配置项。
3. 校验和：`sha256sum /root/Desktop/pdstz-*.tar.gz`。
4. 解压到临时目录做一次启动/预检，确认无本机绝对路径依赖后再交付。

## 迁移提示
- 新 Kali 机器：解压后按 `scripts/install-linux.sh` / `scripts/precheck-linux.sh` 初始化。
- 环境变量与密钥不随包分发，迁移清单单独列出字段名即可。
- 产物放备份目录，不污染源码目录；迁移后清理临时文件。
