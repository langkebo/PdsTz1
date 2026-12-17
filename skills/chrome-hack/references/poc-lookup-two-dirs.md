---
name: poc-lookup-two-dirs
description: POC 查找只看 2 个目录（AIENV\poc 下），旧 wpoc-nday-exploit skill 已删除
metadata: 
  node_type: memory
  type: reference
  originSessionId: <SESSION_ID>
  modified: 2026-08-03T03:59:31.480Z
---

# POC 查找唯一来源 — 只看 2 个目录

以后任何 POC 查找（指纹识别后匹配漏洞、搜漏洞模板）**只在这 2 个目录**里找，不再使用其他 POC 库：

| 目录 | 规模 | 说明 |
|------|------|------|
| `E:\BaiduNetdiskDownload\Ai\AIENV\poc\Nuclei-Poc-13.5w-2025.10\` | 125,096 文件 | Nuclei 模板库（含 cve/分类子目录） |
| `E:\BaiduNetdiskDownload\Ai\AIENV\poc\xray-poc-new\` | 6,433 文件 | xray POC（含 FINAL_YAML 目录） |

## 历史已删除
- 旧 `wpoc-nday-exploit` skill（引用 D:\BaiduNetdiskDownload\desktop\000\POC\... 死路径）已从 `AIENV\skills`、`.claude\skills`、部署教程副本 3 处删除。
- 不要再用 D:\ 下的 wpoc / nuclei_poc-main / 01-CMS漏洞 等旧目录（已不存在）。

## 查找方法
- 目录名/文件名模糊匹配：`Get-ChildItem -Recurse` + `-Filter *关键词*`
- 内容搜索：`Select-String -Pattern 关键词 -Path ... -Recurse`
- 指纹应用名（如"禅道"）→ 在 xray-poc-new\FINAL_YAML 或 Nuclei 库中按名称定位 → 读 yaml 转 curl

## 配套 Skill
- [[poc-lookup]] skill（`C:\Users\<用户>\.claude\skills\poc-lookup\skill.md`）— POC 查找执行手册，包含 3 步查找法 + yaml 转 curl 模板
