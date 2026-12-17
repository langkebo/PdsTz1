// ============================================================
// chrome-hack.js — Chrome MCP 业务 API 发现核心脚本
// 整合自 AntiDebug_Breaker-3.0.8 (Hook_JS by 0xsdeo)
//   - hook_fetch.js / hook_xhr_open.js  → API 捕获
//   - Get_Vue_0.js                      → 运行时 Vue 路由提取
//   - Clear_vue_Navigation_Guards.js    → 路由守卫绕过
// 改造: 原脚本 postMessage 给扩展 → 直接 return 给 evaluate_script
// ============================================================

// ========== 1. 运行时 Vue 实例 + 路由提取 ==========
// 用法: mcp__chrome-devtools__evaluate_script 执行本函数
async () => {
  const result = { framework: null, routes: [], storages: {} };

  // 安全序列化 (处理 Symbol/循环引用)
  const safe = (obj) => {
    try { return JSON.parse(JSON.stringify(obj, (k, v) => typeof v === 'symbol' ? undefined : v)); }
    catch(e) { return String(obj).slice(0, 200); }
  };

  // ---- 找 Vue 实例 (遍历 DOM, 参考 Get_Vue_0 findVueRoot) ----
  function findVueRoot(root, maxDepth = 500) {
    const queue = [{ node: root, depth: 0 }];
    while (queue.length) {
      const { node, depth } = queue.shift();
      if (depth > maxDepth) break;
      if (node.__vue_app__ || node.__vue__ || node._vnode) return node;
      if (node.nodeType === 1 && node.childNodes) {
        for (let i = 0; i < node.childNodes.length; i++)
          queue.push({ node: node.childNodes[i], depth: depth + 1 });
      }
    }
    return null;
  }

  // ---- 路由提取 (参考 Get_Vue_0 listAllRoutes) ----
  function listAllRoutes(router) {
    const list = [];
    try {
      if (typeof router.getRoutes === 'function') {
        router.getRoutes().forEach(r => list.push({ name: r.name, path: r.path, meta: r.meta }));
        return list;
      }
      if (router.options?.routes) {
        function traverse(routes, basePath = '') {
          routes.forEach(r => {
            const fullPath = (!r.path) ? (basePath || '/') :
              (r.path.startsWith('/') ? r.path :
               (!basePath || basePath === '/') ? '/' + r.path : basePath + '/' + r.path);
            list.push({ name: r.name, path: fullPath, meta: r.meta });
            if (Array.isArray(r.children) && r.children.length) traverse(r.children, fullPath);
          });
        }
        traverse(router.options.routes);
        return list;
      }
      if (router.matcher?.getRoutes) {
        router.matcher.getRoutes().forEach(r => list.push({ name: r.name, path: r.path, meta: r.meta }));
        return list;
      }
      if (router.history?.current?.matched) {
        router.history.current.matched.forEach(r => list.push({ name: r.name, path: r.path, meta: r.meta }));
        return list;
      }
    } catch(e) { console.warn('route extract err:', e); }
    return list;
  }

  // ---- 识别框架并提取 ----
  const root = findVueRoot(document);
  const app = document.getElementById('app');
  const nuxt = document.getElementById('__nuxt');

  if (root?.__vue_app__ || app?.__vue_app__) {
    const inst = root?.__vue_app__ || app.__vue_app__;
    result.framework = 'Vue3';
    const router = inst.config?.globalProperties?.$router;
    if (router) result.routes = listAllRoutes(router);
  } else if (root?.__vue__ || nuxt?.firstElementChild?.__vue__) {
    const vm = root?.__vue__ || nuxt.firstElementChild.__vue__;
    result.framework = 'Vue2';
    if (vm?.$router) result.routes = listAllRoutes(vm.$router);
  } else if (document.querySelector('#root')) {
    result.framework = 'React';
  } else {
    result.framework = 'unknown';
  }

  // ---- 存储信息 ----
  try { result.storages.localStorage = safe({...localStorage}); } catch(e) {}
  try { result.storages.sessionStorage = safe({...sessionStorage}); } catch(e) {}
  try { result.storages.cookies = document.cookie; } catch(e) {}

  return result;
}

// ========== 2. API 捕获 Hook (fetch + XHR) ==========
// 用法: navigate_page(initScript="...") 或 evaluate_script 注入后抓取
// 注入后所有 fetch/XHR 请求 URL 存到 window.__hacked_apis__
() => {
  window.__hacked_apis__ = window.__hacked_apis__ || new Set();
  if (window.__hacked_fetch_hooked__) return 'already hooked';
  window.__hacked_fetch_hooked__ = true;

  // ---- fetch hook ----
  const origFetch = window.fetch;
  window.fetch = function(...args) {
    try {
      const url = typeof args[0] === 'string' ? args[0] : args[0]?.url;
      if (url && !url.startsWith('chrome-')) window.__hacked_apis__.add(url);
    } catch(e) {}
    return origFetch.apply(this, args);
  };
  window.fetch.__proto__ = origFetch.__proto__;

  // ---- XHR open hook ----
  const origOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function(method, url, ...rest) {
    try { if (url && !String(url).startsWith('chrome-')) window.__hacked_apis__.add(String(url)); } catch(e) {}
    return origOpen.call(this, method, url, ...rest);
  };

  return 'hooked';
}

// ========== 3. 读取捕获的 API ==========
() => {
  const apis = window.__hacked_apis__ ? [...window.__hacked_apis__] : [];
  return apis.sort();
}

// ========== 4. 路由守卫绕过 (Vue Router beforeEach/beforeResolve) ==========
// 参考 Clear_vue_Navigation_Guards.js 核心: hook Array.push 拦截守卫注册
() => {
  if (window.__guard_cleared__) return 'already cleared';
  window.__guard_cleared__ = true;

  const origPush = Array.prototype.push;
  Array.prototype.push = function(...items) {
    // 拿堆栈判断是否来自 beforeEach/beforeResolve
    const stack = new Error().stack || '';
    if (stack.includes('beforeEach') || stack.includes('beforeResolve')) {
      console.log('[chrome-hack] 已拦截路由守卫注册:', items.map(i => typeof i));
      return this.length; // 不 push, 绕过守卫
    }
    return origPush.apply(this, items);
  };

  return 'guard cleared';
}

// ========== 5. 访问路由触发 API (批量) ==========
// 用法: 传入路由列表, 逐个访问后抓 API
async (routes) => {
  const found = {};
  for (const route of routes) {
    try {
      window.__hacked_apis__ = new Set();
      location.hash = route; // hash 模式
      await new Promise(r => setTimeout(r, 1500));
      found[route] = [...window.__hacked_apis__];
    } catch(e) { found[route] = ['ERR ' + e.message]; }
  }
  return found;
}
