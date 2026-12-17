// deshell-bridge.js — DesShell C2 控制台 iframe 桥 (2026-09-19)
//
// 作用: 把 #page-deshell-console 里的 #deshell-frame 指向 DessShell 管理面,
//       并用 SSO 路径免登录进控制台。
//
// ⚠️ 三条实测结论(决定本文件为什么这么写, 别改错):
//
// ① **不走 DRT 的 /deshell 反代**。
//    本机 exe 实测: /deshell/ 及任意子路径(含 /deshell/does-not-exist-xyz)
//    全部返回 DRT 自己的 index.html(243190B, md5 与首页逐字节一致),
//    即 registerDeshellProxy 未生效、被 SPA catch-all 吞掉。故此处直连 8095。
//
// ② **免登录是 hash 路由的 path 参数, 不是查询串**。
//    DessShell SPA(arco/vue) 的路由表里:
//        { path: "/loginSSO/:token", name: "LoginSSO", meta: { ignoreAuth: true } }
//    组件 LoginSSO 读 `route.params.token` → `setToken()` → `afterLoginAction()`。
//    实测 `?token=xxx` 完全无效(返回的 HTML 与不带 token 逐字节相同),
//    正确形态是 `#/loginSSO/<token>`。**改成查询串会静默失败(能开但停在登录页)**。
//
// ③ token 必须与 exe 主进程启动 DessShell 时的 `-t` 一致。
//    当前两侧都是 `<REDACTED_VSHELL_TOKEN>`(主进程常量 DESSHELL_TOKEN)。
//    不一致时表现为"页面打开但 API 401"。
//
// 地址解析顺序(便于换机/反代):
//   1) window.DESHELL_BASE      —— 运行期覆盖(公网反代/异地部署时注入)
//   2) window.__DESHELL_BASE__  —— 兼容旧写法
//   3) 默认 http://127.0.0.1:8095
//     ⚠️ 用 127.0.0.1 而非 localhost: 与主进程健康检查、MCP 的 VSHELL_URL 保持
//        字面一致, 也避免 IPv6 解析差异导致 iframe 连到不同监听。
(function () {
  'use strict';

  var DEFAULT_PORT = 8095;
  var DEFAULT_TOKEN = '<REDACTED_VSHELL_TOKEN>';

  function resolveBase() {
    var b = '';
    try {
      if (typeof window.DESHELL_BASE === 'string') b = window.DESHELL_BASE;
      else if (typeof window.__DESHELL_BASE__ === 'string') b = window.__DESHELL_BASE__;
    } catch (_) { /* ignore */ }
    b = (b || '').trim();
    if (!b) b = 'http://127.0.0.1:' + DEFAULT_PORT;
    // 去掉尾部斜杠, 便于拼 hash
    return b.replace(/\/+$/, '');
  }

  function resolveToken() {
    var t = '';
    try {
      if (typeof window.DESHELL_TOKEN === 'string') t = window.DESHELL_TOKEN;
    } catch (_) { /* ignore */ }
    t = (t || '').trim();
    return t || DEFAULT_TOKEN;
  }

  /**
   * 构造 SSO 直登 URL。
   *
   * ⚠️ 必须是 hash + path 参数: `#/loginSSO/<token>`。
   *    用 `?token=` 会静默停在登录页(见文件头 ②)。
   *    token 走 encodeURIComponent —— token 里若出现特殊字符, 不编码会截断路由。
   */
  function buildSsoUrl(base, token) {
    return base + '/#/loginSSO/' + encodeURIComponent(token);
  }

  /**
   * 同步 iframe.src。
   *
   * 幂等: 已是目标 URL 就不动 —— 避免每次切页都重载 iframe(会丢控制台状态、
   * 且断掉正在看的终端会话)。
   */
  function applyDeshellFrame(force) {
    var f = document.getElementById('deshell-frame');
    if (!f) return false;
    var want = buildSsoUrl(resolveBase(), resolveToken());
    var cur = f.getAttribute('src') || '';
    if (!force && cur === want) return true;
    f.setAttribute('src', want);
    return true;
  }

  /**
   * 切到 DesShell 页时调用(由 router.js 的 initPage 挂)。
   *
   * 首次进入才写 src: 这样"切走再切回"不会重载, 保持控制台现场。
   * 需要强制重载时调 window.deshellReload()。
   */
  function initDeshellPage() {
    applyDeshellFrame(false);
  }

  window.deshellInit = initDeshellPage;
  window.deshellReload = function () { applyDeshellFrame(true); };
  window.deshellResolveUrl = function () { return buildSsoUrl(resolveBase(), resolveToken()); };
})();

/* ── 夜间模式同步（2026-09-20）───────────────────────────────────────
 * DesShell 的 UI 是独立 SPA，打包的 CSS 里已有完整深色主题
 * （html[data-theme=dark]，271KB 主 CSS 里 48 处），只是没人设这个属性。
 * 这里给 iframe URL 追加 &theme=，由它 index.html 里的引导脚本读取。
 * 用 MutationObserver 同步改写 src —— 必须在**首次加载之前**写入，
 * 否则会二次加载出现白闪（synapse 那三个页面就是这么踩过的）。 */
(function () {
  var V = '20260920-deshell1';
  if (window.__drtDeshellTheme === V) return;
  window.__drtDeshellTheme = V;
  function theme(){ return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark' }
  function fix(f){
    if (!f) return;
    var s = f.getAttribute('src') || '';
    if (!s || s === 'about:blank') return;
    var want = /[?&]theme=/.test(s) ? s.replace(/([?&])theme=[^&]*/, '$1theme=' + theme())
                                   : s + (s.indexOf('?') >= 0 ? '&' : '?') + 'theme=' + theme();
    if (want !== s) f.setAttribute('src', want);
  }
  function watch(){
    var f = document.getElementById('deshell-frame');
    if (!f || f.__drtThemeWatched) return;
    f.__drtThemeWatched = true;
    fix(f);
    new MutationObserver(function(muts){
      for (var i = 0; i < muts.length; i++) if (muts[i].attributeName === 'src') fix(f);
    }).observe(f, { attributes: true, attributeFilter: ['src'] });
  }
  var n = 0, t = setInterval(function(){ n++; watch(); if (n > 40) clearInterval(t) }, 200);
  watch();
  document.addEventListener('cyberstrike-themechange', function(){ setTimeout(function(){ fix(document.getElementById('deshell-frame')) }, 0) });
})();
