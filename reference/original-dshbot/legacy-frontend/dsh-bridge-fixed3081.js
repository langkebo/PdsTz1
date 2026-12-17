// dsh-bridge-fixed3081.js — 【写死版 v6.1】(供内嵌 DeepSeek Harness 命令行形态: DSH web 固定监听 3081)
// 由 dsh-bridge.js(v6, 动态 rediscover)演化: 本地 origin 直接写死 http://127.0.0.1:3081,
// 不再调后端 /dsh/rediscover 去发现 Desktop 随机端口/写 dsh-port.json —— 让内嵌 iframe 启动即直连。
// ⚠️ 适用: 你明确只用「DSH web 固定 3081」这一形态(无 token, 已验证裸 200)。
//    若还要兼容 Desktop 随机端口(token) / 公网隧道, 请切回原 dsh-bridge.js。
// 切换: index.html 底部 <script src="/static/js/dsh-bridge*.js"> 注释/解注释 + 改版本号?v=...。
// 该文件部署到 web/static/js/ 磁盘即时生效(web/static 非模板, 不重启 exe).
(function () {
  'use strict';

  // ===== 写死本地直连端口 =====
  var FIXED_PORT = '3081';           // ← 你要内嵌的 DSH web 端口(命令行 dsh: node ... web --port 3081)
  var LOCAL_BASE = 'http://127.0.0.1:' + FIXED_PORT;
  var PUBLIC_BASE = window.DSH_PUBLIC_URL || 'https://47.108.214.29:8079'; // 公网隧道(仅极少数部署, 可留空置)

  function isLocalHost(h) {
    if (!h) return true;
    var ip = String(h).replace(/:\d+$/i, '').replace(/^\[|\]$/g, '').toLowerCase();
    if (ip === 'localhost' || ip === '::1' || ip === '127.0.0.1') return true;
    var m = /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/.exec(ip);
    if (m) {
      var a = [+m[1], +m[2], +m[3], +m[4]];
      if (a[0] === 10 || a[0] === 127) return true;
      if (a[0] === 172 && a[1] >= 16 && a[1] <= 31) return true;
      if (a[0] === 192 && a[1] === 168) return true;
    }
    return false;
  }

  // 若页面已由 index.html 预置了 DSH_BASE 且非空(如公网), 尊重它; 否则本地一律写死 LOCAL_BASE。
  var currentBase = function () {
    var pre = (typeof window.DSH_BASE === 'string' && window.DSH_BASE) ? window.DSH_BASE : '';
    if (pre) return pre;                                   // index/外层已给(公网隧道)
    return isLocalHost(window.location.host) ? LOCAL_BASE : '';
  };
  var BASE = currentBase();
  window.DSH_BASE = BASE;                                   // 全局兜底(base 为空时后续按需再填)
  window.__DSH_MODE__ = isLocalHost(window.location.host) ? 'local-fixed-3081' : 'public';

  // ===== 工具: URL 上插子路径于 query 前(PNA 下同 dsh-bridge v6)=====
  function appendPath(base, p) {
    if (!base) return '';
    var q = '', u = base, i = base.indexOf('?');
    if (i >= 0) { q = base.slice(i); u = base.slice(0, i); }
    if (u.charAt(u.length - 1) === '/') u = u.slice(0, -1);
    var pp = p || '';
    if (pp.charAt(0) !== '/') pp = '/' + pp;
    return u + pp + q;
  }
  function setFrameSrc(frame, want) { if (frame && frame.getAttribute('src') !== want) frame.setAttribute('src', want); }
  function frameSrc(f) { return f ? (f.getAttribute('src') || '') : ''; }

  // ===== 4-frame 常驻惰性初始化(资产/漏洞 也直连)=====
  function initFrames(base) {
    var map = {
      'dsh-frame': base,
      'drt-frame': appendPath(base, '/synapse/'),
      'am-frame':  appendPath(base, '/synapse/assets'),
      'vv-frame':  appendPath(base, '/synapse/vulns')
    };
    for (var id in map) {
      if (!Object.prototype.hasOwnProperty.call(map, id)) continue;
      var f = document.getElementById(id);
      if (!f) continue;
      var cur = frameSrc(f);
      if (cur === map[id]) continue;
      if (cur !== '' && cur.indexOf(base) === 0) continue; // 已指向当前 base, 常驻不刷新
      setFrameSrc(f, map[id]);
    }
  }

  // ===== 双页驱动(V6 结构: activePage + applyDshUrl + hook switchPage)=====
  function activePage() {
    var d = document.getElementById('page-deepseek');
    var m = document.getElementById('page-drt-mode');
    if (d && d.classList.contains('active')) return 'deepseek';
    if (m && m.classList.contains('active')) return 'drt-mode';
    return 'chat';
  }

  function applyDshUrl() {
    var base = currentBase();
    if (!base) { initFrames(); }      // 兜底(理论上 local 一定有 base)
    initFrames(base);
  }

  function hookSwitchPage() {
    if (typeof window.switchPage !== 'function') return;
    var orig = window.switchPage;
    window.switchPage = function (page) {
      var ret = orig.apply(this, arguments);
      if (page === 'deepseek' || page === 'drt-mode') applyDshUrl();
      return ret;
    };
  }

  // ===== 仅本机 3081 连通性探活(失败给提示条; 不做 rediscover/换端口)=====
  var _miss = 0, _btn = null;
  function refreshBtn() {
    if (_btn) return _btn;
    _btn = document.createElement('button');
    _btn.id = 'dsh-fixed-offline-btn';
    _btn.textContent = '⚠️ DSH 3081 未连通(请确认端口/服务)';
    _btn.style.cssText = 'display:none;position:fixed;right:14px;bottom:16px;z-index:99999;padding:9px 16px;font-size:13px;font-weight:600;border-radius:9px;border:1px solid rgba(255,255,255,.2);background:rgba(180,120,0,.92);color:#fff;cursor:pointer;font-family:Segoe UI,Microsoft YaHei,sans-serif;';
    _btn.onclick = function () { _btn.style.display = 'none'; _miss = 0; };
    document.body.appendChild(_btn);
    return _btn;
  }
  function probeLocal() {
    try {
      fetch(LOCAL_BASE, { method: 'GET', cache: 'no-store', mode: 'no-cors' })
        .then(function () { _miss = 0; refreshBtn().style.display = 'none'; })
        .catch(function () { _miss++; if (_miss >= 2) refreshBtn().style.display = 'block'; });
    } catch (e) { _miss++; if (_miss >= 2) refreshBtn().style.display = 'block'; }
  }
  setInterval(function () { if (activePage() === 'deepseek') probeLocal(); }, 8000);

  // ===== 启动 =====
  function boot() {
    initFrames(currentBase());
    hookSwitchPage();
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }

  // 暴露(兼容旧调用方; openDshWindow 直开写死 base... 亦可无)
  window.REDISCOVER = function () { return Promise.resolve({ ok: true, url: currentBase() }); };
  window.openDshWindow = function () { var b = currentBase(); if (b) window.open(b, '_blank', 'noopener'); };
})();
