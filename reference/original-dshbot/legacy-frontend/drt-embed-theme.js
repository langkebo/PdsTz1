/**
 * 内嵌页面主题桥 —— 让 DRT Mode / 资产管理 / 漏洞视察 跟随夜间模式
 * ═══════════════════════════════════════════════════════════════════════
 * 只做一件事：把当前主题写进三个 iframe 的 URL（?theme=dark|light）。
 * 接收端是 dsh-synapse 三个页面模板里的引导脚本（读该参数设 data-theme）。
 *
 * ⚠️ 为什么必须用 MutationObserver 而不是轮询补参数：
 *   iframe 的 src 由 dsh-bridge.js 异步赋值。若先让它按原地址加载一次、
 *   之后再补 theme= 参数，就会触发**第二次加载** —— 用户看到的就是
 *   "抽搐刷新一下，白→黑"。实测带 theme 参数的 URL 首次加载完全不闪，
 *   所以关键是在**首次加载开始之前**就把参数写进去。
 *   MutationObserver 回调运行在微任务里，而 src 变更引发的网络加载在下一个任务，
 *   因此这里改写能够赶上，iframe 只加载一次。
 *
 * 为什么不用 dsh-bridge.js：服务端发的 index.html 引用的是
 * `dsh-bridge.js?v=202609121926`（版本号写死），浏览器一直命中缓存，改它无效。
 * ═══════════════════════════════════════════════════════════════════════
 */
(function () {
  'use strict';
  var VERSION = '20260920-embed3';
  if (window.__drtEmbedThemeBridge === VERSION) return;
  window.__drtEmbedThemeBridge = VERSION;

  var FRAMES = ['drt-frame', 'am-frame', 'vv-frame'];

  function curTheme() {
    return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
  }

  /** 给地址补上/更新 theme= 参数 */
  function withTheme(src) {
    if (!src || src === 'about:blank' || src.indexOf('javascript:') === 0) return src;
    var t = curTheme();
    if (/[?&]theme=/.test(src)) return src.replace(/([?&])theme=[^&]*/, '$1theme=' + t);
    return src + (src.indexOf('?') >= 0 ? '&' : '?') + 'theme=' + t;
  }

  function watch(id) {
    var f = document.getElementById(id);
    if (!f || f.__drtThemeWatched) return;
    f.__drtThemeWatched = true;

    /* 兜底：若 src 已经被设过但还没加载完，直接改 */
    if (f.getAttribute('src')) {
      var fixed = withTheme(f.getAttribute('src'));
      if (fixed !== f.getAttribute('src')) f.setAttribute('src', fixed);
    }

    new MutationObserver(function (muts) {
      for (var k = 0; k < muts.length; k++) {
        if (muts[k].attributeName !== 'src') continue;
        var cur = f.getAttribute('src');
        var want = withTheme(cur);
        if (want !== cur) {
          f.setAttribute('src', want);   // 微任务内改写，赶在首次加载之前
        }
      }
    }).observe(f, { attributes: true, attributeFilter: ['src'] });
  }

  /* iframe 元素本身可能还没出现（页面骨架由 router 渲染），短暂轮询等它们出现 */
  var tries = 0;
  var timer = setInterval(function () {
    tries++;
    for (var k = 0; k < FRAMES.length; k++) watch(FRAMES[k]);
    if (tries > 40) clearInterval(timer);   // 最多 ~8 秒
  }, 200);
  for (var k0 = 0; k0 < FRAMES.length; k0++) watch(FRAMES[k0]);

  /* 主题切换：改参数即会让 iframe 用新主题重载（切换动作本身可接受一次重载） */
  document.addEventListener('cyberstrike-themechange', function () {
    for (var k = 0; k < FRAMES.length; k++) {
      var f = document.getElementById(FRAMES[k]);
      if (!f) continue;
      var cur = f.getAttribute('src');
      var want = withTheme(cur);
      if (want && want !== cur) f.setAttribute('src', want);
    }
  });

  console.info('[drt-embed-theme] 主题桥已装载 v' + VERSION + '（MutationObserver，避免二次加载）');
})();
