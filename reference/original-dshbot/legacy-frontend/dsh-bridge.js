// dsh-bridge.js — dual-mode AUTO (自动二选, 读 dsh-port.json) 【零后端 / 零模板 / web-static即时】
// 定义: 同一份桥同时服务两种 DSH 形态, 运行时自动判定, 无需改任何 .go、无需重启模板:
//   ① Desktop 形态(DSH Desktop 随机端口 + ?token= 鉴权): base = 后端 rediscoverDSH 已写进
//      web/static/dsh-port.json 的 URL(含 token)(权威, 前端只 fetch 不自己探测/不写文件).
//   ② web 命令形态(命令行 dsh-flash node web --port 3081/3080, 无 token 裸 200):
//      dsh-port.json 缺失/不可达/内容失效 时 → fallback 写死本地固定 127.0.0.1:PORT(见 WEB_FALLBACK_PORTS).
// 判定串(前端内自洽, 不跑 /dsh/rediscover, 不依赖后端新逻辑):
//   1) fetch('/dsh-port.json') → {url}/alive → 用 json.url(base 权威).  (desktop token url OR web 3081)
//   2) 否则按 WEB_FALLBACK_PORTS 逐个 fetch 探活(alive 即用).
//   3) 全失败 → 弹"DSH 未连通"提示, 页面留空(不硬链误导白屏).
// 用途切换: 若后端实际只跑 desktop 或固定 web, 本桥会自动选, 无需任何人为切换.
(function () {
  'use strict';

  // 可在此收窄兜底优先级(web 命令行固定端口走这些; desktop 不会落到这, 因为 json 优先).
  var WEB_FALLBACK_PORTS = ['3081', '3080'];
  // 后端 rediscover 产物(同源静态), 前端只读。
  // [2026-09-11 端口匹配] 后端把它放在 web/static/ 下 => 实际 URL 是 /static/dsh-port.json;
  // 只试 /dsh-port.json 会 404, 使 json 永远读不到、只能靠 fallback 碰运气。按序试两个路径。
  var NET_JSON_CANDIDATES = ['/static/dsh-port.json', '/dsh-port.json'];

  // true: 强制只用固定 web 端口(不受 json/desktop 干扰). 默认 false=auto.
  var FORCE_WEB_FIXED = false;

  function isLocalHost(h) {
    if (!h) return true;
    var ip = String(h).replace(/:\d+$/i, '').replace(/^\[|\]$/g, '').toLowerCase();
    if (ip === 'localhost' || ip === '::1' || ip === '127.0.0.1') return true;
    var m = /^(\d+)\.(\d+)\.(\d+)\.(\d+)$/.exec(ip);
    if (m) { var a=[+m[1],+m[2],+m[3],+m[4]]; if(a[0]===10||a[0]===127)return true; if(a[0]===172&&a[1]>=16&&a[1]<=31)return true; if(a[0]===192&&a[1]===168)return true; }
    return false;
  }

  // 把子路径插到 query 之前(保留 ?token=, 防 DSH Desktop 鉴权 query 被拆错 → 401/404 白屏)
  // 暴露给同页其他脚本复用（dashboard 拼 sessions URL 用）—— 2026-09-12
  function appendPath(base, p) {
    if (!base) return '';
    var q='',u=base,i=base.indexOf('?'); if(i>=0){q=base.slice(i);u=base.slice(0,i);}
    if(u.charAt(u.length-1)==='/') u=u.slice(0,-1);
    var pp=p||''; if(pp.charAt(0)!=='/') pp='/'+pp;
    return u+pp+q;
  }
  try { window.appendPath = appendPath } catch (_) {}
  function frameSrc(f){ return f?(f.getAttribute('src')||''):''; }

  /**
   * 把 iframe 的 src 纠正到指定 base，并在随后一小段时间内持续校验。
   *
   * 为什么需要（2026-09-12 实测）：
   *   boot() 早期若 dsh-port.json 尚未就绪，会走 WEB_FALLBACK_PORTS（3081/3080）
   *   → iframe 的 src 被设成 http://127.0.0.1:3081（**用户自己的 GUI**，不是
   *     exe 的 harness）→ DRT Mode / 画板 / 资产页全部空白。
   *   后来 DSH_BASE 修正成真地址（如 57827），但**没人回头改 iframe 的 src**。
   *
   * 所以这里：拿到真 base 后强制纠正一次，并起一个短暂看门狗防止
   * 其他路径又把 src 改回旧值（例如 SPA 路由重建 iframe）。
   */
  function enforceFrameSrc(base){
    if(!base) return;
    var fixed = 0;
    var apply = function(){
      var frame = document.getElementById('dsh-frame');
      if(!frame) return false;
      var want = base;
      // 与 initFrames 的映射保持一致：dsh-frame 直接用 base
      var cur = frame.getAttribute('src') || '';
      /* EMBED_TOKEN_V2: base 带 token 时, src 必须带同一个 token; 否则 401 后永远自愈不了 */
      var same = false;
      try {
        var a = new URL(cur, location.href), b = new URL(want, location.href);
        var wantTok = b.searchParams.get('token');
        same = wantTok ? (a.origin === b.origin && a.searchParams.get('token') === wantTok) : (a.origin === b.origin);
      } catch(_) { same = (cur === want); }
      if(!same){
        frame.setAttribute('src', want);
        fixed++;
        return true;
      }
      return false;
    };
    apply();
    // 看门狗：每 3 秒核对一次，最多 20 次（60 秒）
    var n = 0;
    if(window.__dshFrameWatch) clearInterval(window.__dshFrameWatch);
    window.__dshFrameWatch = setInterval(function(){
      n++;
      apply();
      if(n >= 20){ clearInterval(window.__dshFrameWatch); window.__dshFrameWatch = null; }
    }, 3000);
  }

  /* LAZY_FRAMES_V1: 启动只挂 dsh-frame, 其余按需(避免 5 个重型 SPA 同时 boot 把渲染进程撑爆) */
  var EAGER_FRAMES = { 'dsh-frame': 1 };
  window.__DRT_PENDING_FRAMES = window.__DRT_PENDING_FRAMES || {};
  function withThemeParam(u){
    try{
      if(!u || u === 'about:blank') return u;
      var th = (document.documentElement.getAttribute('data-theme') === 'light') ? 'light' : 'dark';
      if(/[?&]theme=/.test(u)) return u.replace(/([?&])theme=[^&]*/, '$1theme=' + th);
      return u + (u.indexOf('?') >= 0 ? '&' : '?') + 'theme=' + th;
    }catch(_){ return u; }
  }
  window.__drtFlushPendingFrames = window.__drtFlushPendingFrames || function(){
    var pend = window.__DRT_PENDING_FRAMES || {};
    for(var id in pend){ if(!Object.prototype.hasOwnProperty.call(pend,id)) continue;
      var f = document.getElementById(id);
      if(f && frameSrc(f) !== pend[id]) f.setAttribute('src', pend[id]);
      delete pend[id];
    }
  };
  /* INTERACTIONS_ANSWER_V1: 让内嵌 DSH 以 answer 交互模式连接.
   * api-gateway 客户端里 `if (connection.interactions === "none") return;` 会直接不启动事件泵,
   * 于是从不请求 $events -> 服务端 ready 帧发不出去 -> generation 永不就绪 -> 界面空白 + 无限重连. */
  function withInteractions(u){
    try{
      if(!u) return u;
      if(/[?&]interactions=/.test(u)) return u.replace(/([?&])interactions=[^&]*/, '$1interactions=answer');
      return u + (u.indexOf('?') >= 0 ? '&' : '?') + 'interactions=answer';
    }catch(_){ return u; }
  }
  function initFrames(base, force){
    base = withInteractions(base);
    var map={
      'dsh-frame': base,
      'drt-frame': appendPath(base,'/synapse/'),
      'am-frame':  appendPath(base,'/synapse/assets'),
      'vv-frame':  appendPath(base,'/synapse/vulns'),
      /* SINGLE_HOST_V1: 不把 #drt-chat-frame 指向 DSH, 避免两个 iframe 抢同一条 mux */};
    for(var id in map){ if(!Object.prototype.hasOwnProperty.call(map,id)) continue;
      var f=document.getElementById(id); if(!f)continue;
      var want = withThemeParam(map[id]);
      var cur = frameSrc(f);
      if(cur===want) continue;
      if(!EAGER_FRAMES[id] && cur === ''){
        window.__DRT_PENDING_FRAMES[id] = want;   // 懒加载: 等用户切到该页再挂
        continue;
      }
      if(!force && cur!=='' && cur.indexOf(base)===0) continue; // 常驻不刷新
      f.setAttribute('src', want);
    }
  }
  function activePage(){
    var d=document.getElementById('page-deepseek'), m=document.getElementById('page-drt-mode');
    if(d&&d.classList.contains('active'))return 'deepseek';
    if(m&&m.classList.contains('active'))return 'drt-mode'; return 'chat';
  }
  function refit(){ var b=currentBase(); if(b&&frameSrc(document.getElementById('dsh-frame'))==='') initFrames(b,false);
    // 每次切页确保 frame src 已被设(常驻则不动)
    applyByBase();
  }
  function applyByBase(){ var b=currentBase(); if(b){ initFrames(b,false); try{ window.__drtFlushPendingFrames && window.__drtFlushPendingFrames(); }catch(_){} } }
  function hookSwitchPage(){
    if(typeof window.switchPage!=='function')return;
    var orig=window.switchPage;
    window.switchPage=function(page){ var ret=orig.apply(this,arguments);
      if(page==='deepseek'||page==='drt-mode') refit(); return ret; };
  }

  // ========== dual-mode 顶点: currentBase() ==========
  var _base='';
  function aliveOnSameOrigin(u){ // no-cors fetch 同参考原 static 判定真连通(仅本机首轮用)
    return new Promise(function(res){ try{ fetch(u,{method:'GET',cache:'no-store',mode:'no-cors'})
      .then(function(){res(true)}).catch(function(){res(false)});}catch(e){res(false)} });
  }
  function currentBase(){ return _base; }

  // 主拉链: 决定最终 base 并写死到全局
  async function resolveBase(){
    // 1) 强制固定 web(fallback 第一端口)可旁路一切探测
    if(FORCE_WEB_FIXED){ pickWebFixed(); return; }
    // 2) 读后端 rediscover 产物 dsh-port.json(权威 URL: desktop token | web 3081/3080)
    try{
      var j=null;
      for(var ci=0; ci<NET_JSON_CANDIDATES.length && !j; ci++){
        try{
          var r=await fetch(NET_JSON_CANDIDATES[ci],{cache:'no-store'});
          if(r.ok){ var cand=await r.json(); if(cand&&cand.url) j=cand; }
        }catch(e){/* 该路径不可读 -> 试下一个 */}
      }
      if(j){
        // json 的 url 涵盖 desktop token 与 web 固定; 只做根存活 sanity, 失败则落到 fallback
        var ok=await aliveOnSameOrigin(rootOnly(j.url));
        if(ok){ _base=j.url; window.DSH_BASE=_base; try{window.dispatchEvent(new Event('dsh:base-ready'));}catch(_){} try{ enforceFrameSrc(_base); }catch(_){} initFrames(_base,false); return; }
      }
    }catch(e){/* json 没有/不可读 → 走 web fallback */}
    pickWebFixed();  // 2') 无 json 权威 → 写死固定 web 端口探测
  }
  function rootOnly(u){ var i=u.indexOf('?'); return i>=0?u.slice(0,i):u; }
  function pickWebFixed(){
    // 依次看本地固定 web 端口有没有活; 活就在 _base
    var tryPorts=WEB_FALLBACK_PORTS.slice();
    (function next(i){
      if(i>=tryPorts.length){ _base=''; window.DSH_BASE=''; try{window.dispatchEvent(new Event('dsh:base-ready'));}catch(_){} showOffline(true); return; }
      var port=tryPorts[i]; var cand='http://127.0.0.1:'+port;
      aliveOnSameOrigin(cand).then(function(ok){
        if(ok){ _base=cand; window.DSH_BASE=cand; try{window.dispatchEvent(new Event('dsh:base-ready'));}catch(_){} showOffline(false); initFrames(_base,false); }
        else next(i+1);
      });
    })(0);
  }

  // 离线提示(仅当前无任何可达 DSH 时)
  var _btn=null,_miss=0;
  function showOffline(show){
    if(!_btn){ _btn=document.createElement('button'); _btn.id='dsh-tun-offline';
      _btn.textContent='DSH 未连通(未发现 Desktop 随机端口 / 3080·3081 探测失败)';
      _btn.style.cssText='display:none;position:fixed;right:14px;bottom:16px;z-index:99999;padding:9px 16px;font-size:13px;font-weight:600;border-radius:9px;background:rgba(180,120,0,.94);color:#fff;cursor:pointer;font-family:Segoe UI,Microsoft YaHei,sans-serif;';
      _btn.onclick=function(){ _btn.style.display='none'; resolveBase(); };
      document.body.appendChild(_btn);
    }
    _btn.style.display= show?'block':'none';
  }
  function probeLoop(){ if(activePage()==='deepseek'){ if(!_base){ reconStart(); }
    else{ aliveOnSameOrigin(rootOnly(_base)).then(function(ok){ if(!ok){ _base=''; resolveBase(); } }); } } }
  setInterval(function(){ if(activePage()==='deepseek') probeLoop(); },8000);

  // 启动(web/static 即时, 无需重启)
  function boot(){ hookSwitchPage(); resolveBase(); }
  if(document.readyState==='loading'){ document.addEventListener('DOMContentLoaded',boot);} else { boot(); }

  window.REDISCOVER=function(){ return Promise.resolve({ok:true,url:currentBase()}); };
  window.openDshWindow=function(){ var b=currentBase(); if(b) window.open(b,'_blank','noopener'); };
  // 惰性: var reconStart 复用 aliases
  function reconStart(){ resolveBase(); }
})();
