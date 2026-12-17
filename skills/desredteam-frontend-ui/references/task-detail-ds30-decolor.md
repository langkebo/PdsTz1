# ds30: 任务执行详情展开区去色系 (2026-08-12)

用户需求: 「任务执行详情 展开详情 对话框中 把他的色系干掉 太丑了」
目标区域: 对话页 progress 消息的「📋 任务执行详情」(`.mcp-call-section`) → 点「展开详情」→ `.progress-timeline.expanded` 内的 timeline items。
跳眼来源(computed 实测):
- 第1轮框 `.timeline-item-iteration`(含 `.iteration-merged-header`): `linear-gradient(180deg,#4a4f57,#2b2f36)` 深灰渐变
- 最终回复检查 `.timeline-item-finalization_check`: 橙渐变 `linear-gradient(90deg,rgba(245,124,0,.1),rgba(96,125,139,.043))` + 橙左边框 `#f57c00`

## 1. 先定位: MCP 找目标元素命中的 CSS 规则(用户要求的姿势)
```js
// evaluate_script — 列出目标元素命中的所有匹配规则与色值
() => {
  const el = document.querySelector('.timeline-item-finalization_check');
  const out = [];
  for (const sheet of document.styleSheets) {
    let rules; try { rules = sheet.cssRules; } catch (e) { continue; }
    for (const r of rules) {
      if (!r.selectorText || !r.style) continue;
      try {
        if (el.matches(r.selectorText)) out.push({
          sheet: sheet.href || '<inline>',
          sel: r.selectorText.slice(0, 90),
          bg: r.style.backgroundImage || r.style.backgroundColor,
          borderL: r.style.borderLeftColor || r.style.borderLeft
        });
      } catch (e) {}
    }
  }
  return out;
}
```
用途: 不用翻源码猜, 直接看哪条规则在管颜色; 也能一次遍历所有 timeline item 输出 title→匹配规则映射。

## 2. 确认运行实例目录(改文件前必做)
平台进程可能跑在快照目录而非 `D:\app\desredteam\desredteam`:
```powershell
Get-CimInstance Win32_Process -Filter "name='desredteam.exe'" | Select-Object ProcessId,ExecutablePath
```
本次实测: `D:\app\Des\desredteam-src-20260812-0410\desredteam\desredteam.exe`。
改完文件后用 `wf.curl("http://127.0.0.1:8080/static/css/style.css")` 对比磁盘文件长度/尾部特征验证。

## 3. 落地 CSS(style.css 末尾追加, 两轮)
第一轮(被特异性压住, 见坑):
```css
.progress-timeline.expanded .timeline-item-iteration { background: #f8f9fa !important; background-image: none !important; ... }
.progress-timeline.expanded .timeline-item-finalization_check { background: #f8f9fa !important; ... }
```
⚠️ 结果: backgroundColor 生效但 background-image 仍是渐变 —— `.iteration-merged-header`(0,4,0)!important 渐变 + background-image 单独声明压过(0,3,0)。

最终生效版(html 前缀提特异性 + 显式 background-image: none):
```css
/* ds30-fix: 提特异性强杀渐变 */
html .progress-timeline.expanded .timeline-item,
html .process-details-content .progress-timeline.expanded .timeline-item {
    background-image: none !important;
    background-color: #ffffff !important;
    border-left: 3px solid #e2e4e8 !important;
    border-radius: 8px !important;
    box-shadow: none !important;
}
html .progress-timeline.expanded .timeline-item-iteration,
html .progress-timeline.expanded .timeline-item-iteration.iteration-merged-header,
html .progress-timeline.expanded .timeline-item.timeline-item-iteration.timeline-eino-scope-main,
html .progress-timeline.expanded .timeline-item.timeline-item-iteration.timeline-eino-scope-sub {
    background-image: none !important;
    background-color: #f8f9fa !important;
    border-left: 3px solid #d1d5db !important;
}
html .progress-timeline.expanded .timeline-item-finalization_check {
    background-image: none !important;
    background-color: #f8f9fa !important;
    border-left: 3px solid #d1d5db !important;
}
html .progress-timeline.expanded .timeline-item-finalization_check .timeline-item-title {
    color: #374151 !important;
    font-weight: 500 !important;
}
html .progress-timeline.expanded .timeline-item-iteration .timeline-item-title,
html .progress-timeline.expanded .timeline-item-iteration.iteration-merged-header .timeline-item-title,
html .progress-timeline.expanded .timeline-item-iteration .progress-header,
html .progress-timeline.expanded .timeline-item-iteration.iteration-merged-header .progress-header {
    color: #374151 !important;
}
```

## 4. 生效与验证(不需要 bump 版本号/重启)
- 静态 css 服务端实时读取: 同一 URL `?v=20260812-ds29` curl 已能拿到新内容(ds30 in body: true)
- 浏览器 `location.reload(true)`(或 Ctrl+F5)硬刷后重新点「展开详情」
- 断言(evaluate_script 读 computed style):
  - 第1轮: bg `rgb(248,249,250)` / bgImg `none` / borderLeft `rgb(209,213,219)`(#d1d5db)
  - 推理过程: bg `rgb(255,255,255)` / bgImg none / 浅灰边
  - 最终回复检查: bg 白或 `#f8f9fa` / bgImg none / 浅灰边(橙消失)

## 备份
- `backup_ui_ds30_20260812085644/style.css`(首轮)
- `backup_ui_ds30_20260812085759/style.css`(特异性修复轮)
均在真实运行目录 `D:\app\Des\desredteam-src-20260812-0410\desredteam\` 内。

## 教训小结
1. 单一需求: MCP 定位→改→硬刷→验证, 别扩散(用户:「就这么一个需求」「你干嘛?」)
2. !important 简写 background 只压 backgroundColor, background-image 需单独显式 none
3. 同区域历史规则(.iteration-merged-header)特异性更高时, 新规则要 html 前缀提级
4. 改前备份并告知用户备份位置
