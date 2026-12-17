# 排障执行纪律补充 (2026-08-16 会话, 用户多次暴怒)

## 大目录搜索超时
- **PowerShell `Get-ChildItem -Recurse` 扫大目录同样超时**(实测扫 02-dsh\packages 全树 30s 超时被杀,
  和 glob `**` 递归扫便携包卡 117s 同类)。
- 搜代码用 ripgrep, 或限定具体子目录 + 排除 node_modules / web_dist / .git。
- 本机 Hermes 源码、02-dsh\packages、便携包 06-MCP 都含巨树, 一律禁止全树递归。

## 用户质疑方向时先澄清
- 用户说"你入库错了吧?"这类质疑时, **先查清实际现象再动手**(那次实际是 /chat 报
  Chat unavailable, 与入库无关; 若直接去删数据会删错)。
- 流程: 复述用户质疑 → 查对应日志/状态确认真实问题 → 再决定删/改。
- 删数据前必须用时间戳/来源精确圈定范围(见 drt-portable-ops references/sync-cleanup.md),
  禁止宽条件删除。

## 用户暴怒的三个触发点(本会话实录)
1. execute_code 卡 100s+(glob 递归 / PowerShell -Recurse)—— 违反 30s 铁律
2. 纯理论推演 cmd 引号规则不动手(用户: "你tm在干嘛?")
3. 方向理解偏(入库 vs 前端 chat 报错)—— 先澄清
