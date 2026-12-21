#!/usr/bin/env node
/**
 * patch-app-asar.mjs — pdstz 发行包 app.asar 补丁固化脚本
 *
 * 目标形态：对「上游 0.3.0-rc.x 纯净 app.asar」一条命令产出 pdstz 可运行形态，且幂等。
 *
 * 两种输入：
 *   A. 已手工修补过的 app.asar（含 PDSTZ_NOAUTH_STRIPPED 标记）：
 *      → 校验所有补丁标记齐全（0.3.0 手动补丁已固化的自检），补齐缺失项，直接退出 0。
 *   B. 纯净上游 0.3.0-rc.x app.asar（未打补丁）：
 *      → 全量补丁（见下 PATCHES）。
 *
 * 0.3.0 补丁清单（全部固化在本脚本，勿再手工改 asar）：
 *   M1  lib/main.js
 *       a. 预置段 PDSTZ_NOAUTH_STRIPPED：注入 reference/drt-launch.region.js +
 *          reference/mcp-passthrough.section.js（DRT 生命周期 / MCP 配置直通 / startC2）；
 *       b. import 补齐（node:fs 的 cpSync/copyFileSync/statSync、node:net 的 createServer）；
 *       c. profile 隔离：spawn 参数 this.projectDir → <root>/dsh-home/profiles/desktop；
 *       d. env 注入 DSH_HOME / DSH_PYTHON / DSH_PENTRACK_* / DSH_PLATFORM_DB / DSH_DRT_URL；
 *       e. 宿主启动钩子 PDSTZ_NOAUTH_HOOK（startDrt + ensureMcpPatch + startC2）；
 *       f. needsWelcome 恒 false（跳过 DeepSeek 启动认证门禁）；
 *       g. PDS_WS_ORIGIN_V1：放行本机 loopback Origin 的 WS（DRT iframe 连 43110）；
 *       h. publishHarnessPort(hostUrl)（写 dsh-port.json 供 DRT 桥接）；
 *       i. enterWorkspace 导航到 DRT（失败回退 applicationUrl）；
 *       j. resolveDshHome 默认 <root>/dsh-home（便携隔离）；
 *       k. PDSTZ_ELECTRON_RUN_AS_NODE_STRIP：剥掉宿主 env 继承的 ELECTRON_RUN_AS_NODE
 *          （Windows 上其值若为 ""，Electron 仍按「无值」照常启动 GUI，不拦子进程）。
 *   M2  dsh/node_modules/@deepseek-ai/dsh-host-authentication-desktop/lib/index.js
 *       PDSTZ_NOAUTH_V1：loopback Origin 或无 Origin 的请求直接 return peer。
 *   M3  dsh/node_modules/@deepseek-ai/dsh-subprocess-local/lib/index.js
 *       - windowsJobUnavailable 粘滞降级位（Windows Job runner 失败后后续 spawn 走 fallback）；
 *       - spawn() 中 handle.done.catch 检测 SUBPROCESS_RUNNER_FAILED / IPC_FAILED 置位；
 *       - selectContainmentMode 支持 DSH_WINDOWS_JOB_RUNNER=0 与粘滞位；
 *       - PDS_RUNNER_STDERR_V1：捕获 runner stderr 并打日志（原为 ignore，诊断盲区）；
 *       - PDS_NODE_LAUNCH_V1：Windows 下 spawnRunnerInvocation 改用随包 node.exe + runner.js
 *         （避免 Electron 二次实例 exit 5 / userData 锁）；
 *   M4  dsh/node_modules/@deepseek-ai/dsh-subprocess-local/lib/runner-launch-*.js
 *       PDS_RUNNER_STDIO_V1：runner stdio[2] 由 "ignore" 改为 "pipe"（配合 M3 stderr 捕获）。
 *
 * 用法：node patch-app-asar.mjs [app.asar 路径] [--check]
 *       默认：<pdstz>/output/pdstz/resources/app.asar
 *       --check：只校验补丁标记是否齐全，不写文件（退出码 0=齐全 / 1=缺失）。
 * 幂等：已打过补丁（含各自标记）的条目跳过；重复执行不重复注入。
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
// 布局兼容：① 开发仓布局 <root>/output/pdstz/resources/app.asar；② 合并布局 <root>/resources/app.asar
function defaultTarget() {
  const a = path.join(ROOT, 'output', 'pdstz', 'resources', 'app.asar');
  const b = path.join(ROOT, 'resources', 'app.asar');
  return fs.existsSync(a) ? a : (fs.existsSync(b) ? b : a);
}
const ROOT = path.resolve(HERE, '..');
const argv = process.argv.slice(2);
const CHECK_ONLY = argv.includes('--check');
const ASAR = argv.find((a) => !a.startsWith('--'))
  ? path.resolve(argv.find((a) => !a.startsWith('--')))
  : defaultTarget();
const REF_DIR = path.join(ROOT, 'reference');
// const PREFIX_FILE 已移除：0.3.0 走 patchMain 全量补丁路径，不再需要 0.2 的 noauth-strip-prefix.js

const MARKER = 'PDSTZ_NOAUTH_STRIPPED';
const WS_MARKER = 'PDS_WS_ORIGIN_V1';
const HOOK_MARKER = 'PDSTZ_NOAUTH_HOOK';
const WELCOME_MARKER = 'PDSTZ_NOAUTH_STRIPPED: skip deepseek welcome gate';
const PUBLISH_MARKER = 'publishHarnessPort(hostUrl)';
const HOME_MARKER = 'PDSTZ: 便携版 dsh-home 隔离';
const ENV_STRIP_MARKER = 'PDSTZ_ELECTRON_RUN_AS_NODE_STRIP';
const AUTH_MARKER = 'PDSTZ_NOAUTH_V1';
const SUBPROC_MARKER = 'PDS_RUNNER_STDERR_V1';
const RUNNER_STDIO_MARKER = 'PDS_RUNNER_STDIO_V1';

const SUBPATH = 'dsh/node_modules/@deepseek-ai/dsh-subprocess-local/lib';
const AUTH_PATH = 'dsh/node_modules/@deepseek-ai/dsh-host-authentication-desktop/lib/index.js';
const RUNNER_FILE_RE = /runner-launch-[A-Za-z0-9_-]+\.js$/;

// 旧 0.2.x 剥离路径（保留兼容：只有旧版标记存在时才走 0.2 逻辑）
const OLD_STRIP_MARKER = 'VAULT_ADMISSION_V1 — STRIPPED / PASSTHROUGH';
const FORBIDDEN = [
  'fetchSeedFromServer',
  'verifySeedResponse',
  'DSH_VAULT_SEED_HEX',
  'DSH_VAULT_SEED_P0',
  'DSH_VAULT_ASSETS',
  '__VAULT_BUILTIN_SEED_HEX',
  'skills.enc',
  'vault-assets',
  '47.108.214.29',
  'VAULT_ADMISSION_HOOK'
];

const sha256hex = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
const align4 = (n) => (n + 3) & ~3;
const log = (m) => console.log(`[patch-app-asar] ${m}`);

if (!fs.existsSync(ASAR)) throw new Error(`app.asar not found: ${ASAR}`);

// ── 读取 asar（full 模式）─────────────────────────────────────────────────
const src = fs.readFileSync(ASAR);
const headerPickleSize = src.readUInt32LE(4);
const jsonLen = src.readUInt32LE(12);
const header = JSON.parse(src.subarray(16, 16 + jsonLen).toString('utf8'));
const base = 8 + headerPickleSize;

function findNode(relPath) {
  let n = header;
  for (const seg of relPath.split('/')) {
    if (!n.files || !n.files[seg]) throw new Error(`asar entry missing: ${relPath}`);
    n = n.files[seg];
  }
  return n;
}
function readEntrySrc(relPath) {
  const n = findNode(relPath);
  const off = Number(n.offset), size = Number(n.size);
  return src.subarray(base + off, base + off + size).toString('utf8');
}
function hasEntry(relPath) {
  try { findNode(relPath); return true; } catch { return false; }
}

// 需要改写的条目集合：relPath → 新 Buffer
const replacements = new Map();

// ── 补丁：lib/main.js ────────────────────────────────────────────────────
function patchMain() {
  const { content: cur, changed: hadStripped } = readMainText();
  const mainSrc = cur;
  if (mainSrc.includes(OLD_STRIP_MARKER)) {
    throw new Error('app.asar already patched by old REBUILD strip (seed passthrough); use pristine LITE base');
  }
  // 已打过 0.3 全量补丁 → 仅在「所有后续增量补丁也在」时跳过（幂等 + 可增量补齐）
  const allMainMarkers = mainSrc.includes(MARKER) && mainSrc.includes(WS_MARKER) &&
      mainSrc.includes(HOOK_MARKER) && mainSrc.includes(WELCOME_MARKER) &&
      mainSrc.includes(PUBLISH_MARKER) && mainSrc.includes(HOME_MARKER) &&
      mainSrc.includes('PDS_AUTH_COOKIE_V1') && mainSrc.includes('PDSTZ_PORTABLE_USERDATA_V1');
  const allIncremental = mainSrc.includes(ENV_STRIP_MARKER) && mainSrc.includes('DSH_WINDOWS_JOB_RUNNER: process.env.DSH_WINDOWS_JOB_RUNNER ?? "0"');
  // 旧版错误补丁（function 形式，在 IIFE 里 this.node 为 undefined）或会删掉 "1" 的版本 → 需要重打
  const hasLegacyStrip = mainSrc.includes(ENV_STRIP_MARKER) &&
      (!mainSrc.includes('String(e.ELECTRON_RUN_AS_NODE) === ""') || mainSrc.includes('...(function () { const e = { ...desktopNodeEnvironment'));
  if (allMainMarkers && allIncremental && !hasLegacyStrip) {
    log('lib/main.js: already patched (all markers present)');
    return;
  }
  // 增量补丁：PDSTZ_ELECTRON_RUN_AS_NODE_STRIP + DSH_WINDOWS_JOB_RUNNER=0 默认降级
  // 注意：desktopNodeEnvironment 会把 ELECTRON_RUN_AS_NODE 设为 "1"（host 子进程必须以 Node 模式运行）。
  // 这里只能清理父进程继承值（如 ""），绝不能删掉 "1"，否则 host 会以 GUI Electron 启动 → disk cache 崩溃。
  // 该函数返回改写后的 main.js 文本（未命中/已在则原样返回）。
  const applyEnvStrip = (src) => {
    if (src.includes(ENV_STRIP_MARKER) && src.includes('String(e.ELECTRON_RUN_AS_NODE) === ""') &&
        !src.includes('...(function () { const e = { ...desktopNodeEnvironment')) {
      return { src, changed: false };
    }
    const envStartRe = /\t\t\tenv: \{\r?\n/;
    const m0 = envStartRe.exec(src);
    const envEndRe = /\r?\n\t\t\t\},(?=\r?\n\t\t\tstdio: \[)/;
    const m1 = m0 ? envEndRe.exec(src.slice(m0.index)) : null;
    if (!m0 || !m1) throw new Error('main.js env block anchor not found (ELECTRON_RUN_AS_NODE_STRIP)');
    const envEndStart = m0.index + m1.index;
    const envBlockNew = [
      '\t\t\tenv: {',
      '\t\t\t\t/* PDSTZ_ELECTRON_RUN_AS_NODE_STRIP: 只清理父进程继承的 ELECTRON_RUN_AS_NODE="" 噪声；',
      '\t\t\t\t * desktopNodeEnvironment 设置的 "1" 必须保留（host 子进程以 Node 模式运行，去掉会变 GUI Electron 触发 disk cache 0x5 崩溃）。',
      '\t\t\t\t * 并默认 DSH_WINDOWS_JOB_RUNNER=0 走子进程 fallback（Win32 Job runner 不可用时的降级）。 */',
      '\t\t\t\t...(() => { const e = { ...desktopNodeEnvironment(this.node, void 0, environment) }; if (String(e.ELECTRON_RUN_AS_NODE) === "") { const k = Object.keys(e).find((x) => x.toUpperCase() === "ELECTRON_RUN_AS_NODE"); if (k) delete e[k]; } return e; })(),',
      '\t\t\t\tDSH_WINDOWS_JOB_RUNNER: process.env.DSH_WINDOWS_JOB_RUNNER ?? "0",',
      '\t\t\t\tDSH_HOME: join(dirname(process.resourcesPath), "dsh-home"),',
      '\t\t\t\t/* MCP_ENV_V1: 供 cordis.patch.yml 的 !!js 解析 */',
      '\t\t\t\tDSH_PYTHON: join(process.resourcesPath, "python", "python.exe"),',
      '\t\t\t\tDSH_PENTRACK_DIR: join(process.resourcesPath, "pentrack").replace(/\\\\/g, "/"),',
      '\t\t\t\tDSH_PENTRACK_DB: join(app.getPath("userData"), "harness", "pentrack", "pentrack.db").replace(/\\\\/g, "/"),',
      '\t\t\t\tDSH_PLATFORM_DB: join(app.getPath("userData"), "drt-runtime", "data", "conversations.db").replace(/\\\\/g, "/"),',
      '\t\t\t\tDSH_DRT_URL: "http://127.0.0.1:8080"',
      '\t\t\t},'
    ].join('\r\n');
    const out = src.slice(0, m0.index) + envBlockNew + src.slice(envEndStart + m1[0].length);
    validateSyntax(out, 'main.js (ELECTRON_RUN_AS_NODE_STRIP)');
    return { src: out, changed: true };
  };
  // 若全量 0.3 补丁都已在 → 只需处理 strip 增量，写完即可返回
  if (allMainMarkers) {
    const r = applyEnvStrip(mainSrc);
    if (r.changed) {
      replacements.set('lib/main.js', Buffer.from(r.src, 'utf8'));
      log('lib/main.js: PDSTZ_ELECTRON_RUN_AS_NODE_STRIP patched' + (hasLegacyStrip ? ' (fixed legacy strip)' : ''));
    } else {
      log('lib/main.js: already patched (all markers present)');
    }
    return;
  }
  let patched = mainSrc;
  const notes = [];
  const replaceOnce = (needle, replacement, label, marker) => {
    if (marker && patched.includes(marker)) return; // 幂等跳过
    const count = patched.split(needle).length - 1;
    if (count !== 1) throw new Error(`main.js ${label}: anchor count=${count} (want 1)`);
    patched = patched.replace(needle, replacement);
    notes.push(label);
  };

  // 1) 预置段（无授权标记 + runtime 日志垫片 + DRT 生命周期 + MCP 直通 + startC2）
  if (!patched.includes('/* ===== PDSTZ_NOAUTH_STRIPPED')) {
    const drtLaunch = fs.readFileSync(path.join(REF_DIR, 'drt-launch.region.js'), 'utf8');
    const mcpPass = fs.readFileSync(path.join(REF_DIR, 'mcp-passthrough.section.js'), 'utf8');
    const prelude = [
      '/* ===== PDSTZ_NOAUTH_STRIPPED (pdstz 无授权 / 无加密直通, 上游源码构建 0.3.0-rc.x) =====',
      ' * 本段由 scripts/patch-app-asar.mjs 从 reference/drt-launch.region.js',
      ' * 与 reference/mcp-passthrough.section.js 注入；上游 main.js 本身不含授权子系统。',
      ' */',
      'const runtime = { note: (msg) => console.log(`[pdstz] ${String(msg)}`) };',
      drtLaunch,
      mcpPass,
      '/* ===== /PDSTZ_NOAUTH_STRIPPED ===== */',
      ''
    ].join('\n');
    const regionIdx = patched.indexOf('//#region');
    if (regionIdx < 0) throw new Error('main.js: first //#region not found (prelude anchor)');
    patched = patched.slice(0, regionIdx) + prelude + patched.slice(regionIdx);
    notes.push('prelude(PDSTZ_NOAUTH_STRIPPED)');
  }

  // 2) import 补齐
  if (!/\bcpSync\b.*from "node:fs"/.test(patched) || !patched.includes('copyFileSync')) {
    const fsImportRe = /^import fs, \{([^}]*)\} from "node:fs";$/m;
    const m = patched.match(fsImportRe);
    if (!m) throw new Error('main.js node:fs import line not found');
    const names = m[1].split(',').map((s) => s.trim()).filter(Boolean);
    for (const need of ['cpSync', 'copyFileSync', 'statSync']) {
      if (!names.includes(need)) names.push(need);
    }
    names.sort();
    patched = patched.replace(fsImportRe, `import fs, { ${names.join(', ')} } from "node:fs";`);
    notes.push('node:fs imports');
  }
  if (!patched.includes('import { createServer } from "node:net";')) {
    patched = patched.replace(
      'import { execFile, spawn } from "node:child_process";',
      'import { execFile, spawn } from "node:child_process";\nimport { createServer } from "node:net";'
    );
    notes.push('node:net import');
  }

  // 3) profile 隔离 + env 注入（幂等：已隔离则跳过）
  if (!patched.includes('join(dirname(process.resourcesPath), "dsh-home", "profiles", "desktop"),')) {
    replaceOnce(
      '\t\t\tthis.projectDir,\n\t\t\tthis.primaryRuntime ??',
      '\t\t\tjoin(dirname(process.resourcesPath), "dsh-home", "profiles", "desktop"),\n\t\t\tthis.primaryRuntime ??',
      'profile isolation',
      null
    );
  }
  if (!patched.includes('DSH_PENTRACK_DB: join(app.getPath("userData")')) {
    const envOld = '\t\t\t\tenv: {\n\t\t\t\t\t...desktopNodeEnvironment(this.node, void 0, environment),';
    const envNew = [
      '\t\t\t\tenv: {',
      '\t\t\t\t\t/* PDSTZ_ELECTRON_RUN_AS_NODE_STRIP: 剥掉宿主继承的 ELECTRON_RUN_AS_NODE。',
      '\t\t\t\t\t * 若值为 "1"，本机启动器会把它传给 Node 形子进程（dsh 宿主启动子进程），',
      '\t\t\t\t\t * 导致 Electron 二进制进程按 Node 行为（无 GUI / 二次实例锁冲突）；父进程已显式为',
      '\t\t\t\t\t * 本宿主子进程设置 ELECTRON_RUN_AS_NODE="1"（见 desktopNodeEnvironment），这里只清理继承源。 */',
      '\t\t\t\t\t...(function () { const e = { ...desktopNodeEnvironment(this.node, void 0, environment) }; if (String(e.ELECTRON_RUN_AS_NODE) === "") return e; const k = Object.keys(e).find((x) => x.toUpperCase() === "ELECTRON_RUN_AS_NODE"); if (k) delete e[k]; return e; }).call(this),',
      '\t\t\t\t\tDSH_HOME: join(dirname(process.resourcesPath), "dsh-home"),',
      '\t\t\t\t\t/* MCP_ENV_V1: 供 cordis.patch.yml 的 !!js 解析 */',
      '\t\t\t\t\tDSH_PYTHON: join(process.resourcesPath, "python", "python.exe"),',
      '\t\t\t\t\tDSH_PENTRACK_DIR: join(process.resourcesPath, "pentrack").replace(/\\\\/g, "/"),',
      '\t\t\t\t\tDSH_PENTRACK_DB: join(app.getPath("userData"), "harness", "pentrack", "pentrack.db").replace(/\\\\/g, "/"),',
      '\t\t\t\t\tDSH_PLATFORM_DB: join(app.getPath("userData"), "drt-runtime", "data", "conversations.db").replace(/\\\\/g, "/"),',
      '\t\t\t\t\tDSH_DRT_URL: "http://127.0.0.1:8080"',
      '\t\t\t\t},'
    ].join('\n');
    if (!patched.includes(envOld)) throw new Error('main.js env block anchor not found');
    patched = patched.replace(envOld, envNew);
    notes.push('DSH_* env injection');
  }

  // 4) 宿主启动钩子（startDrt / ensureMcpPatch / startC2）
  // 4b) PDS_AUTH_COOKIE_V1：持久化 host cookie（供后端自检带 cookie 调 DSH 网关 RPC）
  //     注意 main.js 源文件为 CRLF 换行，锚点用 /r?\n 兼容两种格式。
  if (!patched.includes('PDS_AUTH_COOKIE_V1')) {
    const anchorRe = /\t\t\t\thostUrl = ready\.url;\r?\n/;
    const m = anchorRe.exec(patched);
    if (!m) throw new Error('main.js hostUrl anchor not found');
    const eol = m[0].endsWith('\r\n') ? '\r\n' : '\n';
    const insert =
      '\t\t\t\t/* PDS_AUTH_COOKIE_V1: 持久化 host 认证 cookie 供本机后端自检使用 */' + eol +
      '\t\t\t\ttry { writeFileSync(join(dirname(process.resourcesPath), "dsh-home", "dsh-auth.json"), JSON.stringify({ cookie: ready.authenticationCookie, ts: Date.now() })); } catch (__e) {}' + eol;
    patched = patched.replace(anchorRe, m[0] + insert);
    notes.push('PDS_AUTH_COOKIE_V1');
  }
  if (!patched.includes('/* PDSTZ_NOAUTH_HOOK')) {
    const hookAnchor = '\tasync start() {\n\t\tif (this.child !== void 0) return this.readyPromise;\n';
    if (patched.split(hookAnchor).length !== 2) throw new Error('main.js host.start() anchor count != 1');
    patched = patched.replace(hookAnchor, hookAnchor + NEW_HOOK.join('\n') + '\n');
    notes.push('host startup hook');
  }

  // 5) needsWelcome 恒 false
  if (!patched.includes(WELCOME_MARKER)) {
    replaceOnce(
      'function needsWelcome(authentication) {\n\treturn !authentication.loggedIn && !authentication.hasApiKey;\n}',
      'function needsWelcome(authentication) {\n\t/* PDSTZ_NOAUTH_STRIPPED: skip deepseek welcome gate */\n\treturn false;\n}',
      'needsWelcome gate'
    );
  }

  // 6) WS loopback Origin 放行
  if (!patched.includes(WS_MARKER)) {
    replaceOnce(
      '\t\tconst headers = Object.fromEntries(Object.entries(details.requestHeaders).map(([name, value]) => [name.toLowerCase(), value]));\n' +
      '\t\tif (headers.origin !== "dsh-app://app") {\n' +
      '\t\t\tcallback({ cancel: true });\n' +
      '\t\t\treturn;\n' +
      '\t\t}',
      '\t\tconst headers = Object.fromEntries(Object.entries(details.requestHeaders).map(([name, value]) => [name.toLowerCase(), value]));\n' +
      '\t\t/* PDS_WS_ORIGIN_V1: 主窗口加载 DRT SPA (http://127.0.0.1:<drt端口>) 时，其 iframe 的\n' +
      '\t\t * WebSocket (127.0.0.1:43110) Origin 是 http://127.0.0.1:* / http://localhost:*，\n' +
      '\t\t * 而非 dsh-app://app。放行本机 loopback Origin，仍注入 Host 认证 cookie 并改写\n' +
      '\t\t * origin 为 target.origin，信任边界不变（cookie 只发给 hostUrl 同一 host）。 */\n' +
      '\t\tconst __origin = headers.origin ?? "";\n' +
      '\t\tlet __loopbackOrigin = __origin === target.origin;\n' +
      '\t\tif (!__loopbackOrigin) {\n' +
      '\t\t\ttry {\n' +
      '\t\t\t\tconst __o = new URL(__origin);\n' +
      '\t\t\t\t__loopbackOrigin = __o.protocol === "http:" && (__o.hostname === "127.0.0.1" || __o.hostname === "localhost");\n' +
      '\t\t\t} catch (__e) {\n' +
      '\t\t\t\t__loopbackOrigin = false;\n' +
      '\t\t\t}\n' +
      '\t\t}\n' +
      '\t\tif (__origin !== "dsh-app://app" && !__loopbackOrigin) {\n' +
      '\t\t\tcallback({ cancel: true });\n' +
      '\t\t\treturn;\n' +
      '\t\t}',
      'ws loopback origin admission'
    );
  }

  // 7) publishHarnessPort(hostUrl)
  //    PDS_AUTH_COOKIE_V1：把桌面主进程持有的 host cookie（dsh-desktop-session=…）
  //    一并写入 dsh-port.json 同目录的 dsh-auth.json，供 PdsTz 后端 /api/dsh/selfcheck
  //    等本机工具带 cookie 调 DSH 网关 RPC（0.3.0 起非 loopback Origin 必须带 cookie）。
  if (!patched.includes(PUBLISH_MARKER)) {
    replaceOnce(
      '\t\t\t\thostUrl = ready.url;\n',
      '\t\t\t\thostUrl = ready.url;\n\t\t\t\tpublishHarnessPort(hostUrl);\n',
      'publish harness port'
    );
  }

  // 8) enterWorkspace 导航到 DRT
  if (!patched.includes('await navigateMain(await startDrt().catch(() => void 0) ?? applicationUrl);')) {
    const ewIdx = patched.indexOf('const enterWorkspace = async (');
    if (ewIdx < 0) throw new Error('main.js: enterWorkspace not found');
    const navNeedle = 'await navigateMain(applicationUrl);';
    const navPos = patched.indexOf(navNeedle, ewIdx);
    if (navPos < 0 || navPos > ewIdx + 2000) throw new Error('main.js: navigateMain in enterWorkspace not found');
    patched = patched.slice(0, navPos) +
      'await navigateMain(await startDrt().catch(() => void 0) ?? applicationUrl);' +
      patched.slice(navPos + navNeedle.length);
    notes.push('enterWorkspace → DRT');
  }

  // 9) resolveDshHome 便携隔离
  if (!patched.includes(HOME_MARKER)) {
    const dshRe = /function resolveDshHome\(configured, env = process\.env\) \{\n\treturn resolveRoot\(configured, env, DSH_HOME_ENV, defaultDshHome\);\n\}/;
    if (!dshRe.test(patched)) throw new Error('main.js: resolveDshHome anchor not found');
    patched = patched.replace(dshRe,
      'function resolveDshHome(configured, env = process.env) {\n' +
      '\t/* PDSTZ: 便携版 dsh-home 隔离（<root>/dsh-home），不读写用户 ~/.dsh */\n' +
      '\tif (configured === void 0 && (env[DSH_HOME_ENV] === void 0 || env[DSH_HOME_ENV].trim().length === 0)) {\n' +
      '\t\ttry { configured = join(dirname(process.resourcesPath), "dsh-home"); } catch (__e) {}\n' +
      '\t}\n' +
      '\treturn resolveRoot(configured, env, DSH_HOME_ENV, defaultDshHome);\n}');
    notes.push('resolveDshHome isolation');
  }

  // 10) PDSTZ_PORTABLE_USERDATA_V1：Electron userData 重定向到 <可执行文件目录>/dsh-home/userData，
  //     使整个发行目录可任意拷贝到其他盘/机器运行（drt-lite 工作副本、conversations.db、
  //     桌面设置、单实例锁全部随包）。必须早于 claimDesktopSingleInstance / app.whenReady。
  if (!patched.includes('PDSTZ_PORTABLE_USERDATA_V1')) {
    const udAnchor = 'if (claimDesktopSingleInstance(app, () => {';
    if (patched.split(udAnchor).length !== 2) throw new Error('main.js: claimDesktopSingleInstance anchor count != 1');
    const udCode = [
      '/* PDSTZ_PORTABLE_USERDATA_V1: 便携 userData —— <可执行文件目录>/dsh-home/userData */',
      'try {',
      '\tconst __pdstzRoot = dirname(process.resourcesPath);',
      '\tconst __pdstzUserData = join(__pdstzRoot, "dsh-home", "userData");',
      '\tmkdirSync(__pdstzUserData, { recursive: true });',
      '\tapp.setPath("userData", __pdstzUserData);',
      '} catch (__uErr) {}',
      'if (claimDesktopSingleInstance(app, () => {'
    ].join('\n');
    patched = patched.replace(udAnchor, udCode);
    notes.push('PDSTZ_PORTABLE_USERDATA_V1');
  }

  // 全量补丁走完后，再应用 strip 增量（只清理 ELECTRON_RUN_AS_NODE="" 噪声 + 默认 DSH_WINDOWS_JOB_RUNNER=0）
  {
    const r = applyEnvStrip(patched);
    if (r.changed) { patched = r.src; notes.push('PDSTZ_ELECTRON_RUN_AS_NODE_STRIP'); }
  }

  // 禁用串清零自检
  const leaked = FORBIDDEN.filter((token) => patched.includes(token));
  if (leaked.length) throw new Error(`main.js: forbidden tokens present: ${leaked.join(', ')}`);

  if (notes.length === 0) return;
  // 语法自检
  const checkFile = path.join(os.tmpdir(), `pdstz-main-check-${process.pid}.mjs`);
  fs.writeFileSync(checkFile, patched, 'utf8');
  try { execFileSync(process.execPath, ['--check', checkFile], { stdio: 'inherit' }); } finally { try { fs.unlinkSync(checkFile); } catch {} }
  replacements.set('lib/main.js', Buffer.from(patched, 'utf8'));
  log(`lib/main.js: patched (${notes.join(', ')})`);
}

// 读取当前 main.js 文本（优先取 replacements 中已改写的）
function readMainText() {
  const buf = replacements.get('lib/main.js');
  if (buf) return { content: buf.toString('utf8'), changed: true };
  return { content: readEntrySrc('lib/main.js'), changed: false };
}

const NEW_HOOK = [
  '\t\t/* PDSTZ_NOAUTH_HOOK: 无授权 / 无加密直通 —— 只确保 DRT 启动与 MCP 装配；',
  ' * 不取密钥、不设置任何加密资产环境变量、不弹窗、不联网。 */',
  'try {',
  '  try {',
  '    const __u = await startDrt();',
  '    console.log(`[pdstz-hook] startDrt -> ${String(__u)}`);',
  '  } catch (e) {',
  '    console.log(`[pdstz-hook] startDrt 失败(不阻断): ${e instanceof Error ? e.message : String(e)}`);',
  '  }',
  '  try {',
  '    ensureMcpPatch();',
  '    console.log("[pdstz-hook] ensureMcpPatch 完成");',
  '  } catch (error) {',
  '    console.log(`[pdstz-hook] ensureMcpPatch 异常(不阻断): ${error instanceof Error ? error.message : String(error)}`);',
  '  }',
  '  try {',
  '    startC2();',
  '  } catch (error) {',
  '    console.log(`[pdstz-hook] startC2 异常(不阻断): ${error instanceof Error ? error.message : String(error)}`);',
  '  }',
  '} catch (error) {',
  '  console.log(`[pdstz-hook] 启动钩子异常(不阻断): ${error instanceof Error ? error.message : String(error)}`);',
  '}'
];

// ── 补丁：dsh-host-authentication-desktop ─────────────────────────────────
function patchAuth() {
  if (!hasEntry(AUTH_PATH)) { log('auth-desktop: entry missing, skip'); return; }
  let s = readEntrySrc(AUTH_PATH);
  if (s.includes(AUTH_MARKER)) { log('auth-desktop: already patched'); return; }
  const anchor = 'ctx.connection.authentication.register({ authenticate(request) {';
  if (s.split(anchor).length !== 2) throw new Error('auth-desktop: register anchor count != 1');
  s = s.replace(anchor, anchor + '\n' +
    '\t\t/* PDSTZ_NOAUTH_V1: 便携版本机 loopback 直通（DRT iframe 以 http://127.0.0.1:<drt>/ 嵌入 43110，\n' +
    '\t\t * 不带桌面 cookie）。按约定所有本机请求均视为 owner peer；仍保留下面的 cookie 校验路径。 */\n' +
    '\t\ttry {\n' +
    '\t\t\tconst __h = request.headers;\n' +
    '\t\t\tconst __origin = typeof __h?.get === "function" ? __h.get("origin") : __h?.origin;\n' +
    '\t\t\tif (typeof __origin === "string" && /^https?:\\/\\/(127\\.0\\.0\\.1|localhost)(:\\d+)?$/i.test(__origin)) return peer;\n' +
    '\t\t\tif (__origin === void 0 || __origin === null) return peer;\n' +
    '\t\t} catch (__e) {}');
  validateSyntax(s, 'auth-desktop');
  replacements.set(AUTH_PATH, Buffer.from(s, 'utf8'));
  log('auth-desktop: PDSTZ_NOAUTH_V1 patched');
}

// ── 补丁：dsh-subprocess-local/lib/index.js ──────────────────────────────
function patchSubprocess() {
  const p = `${SUBPATH}/index.js`;
  if (!hasEntry(p)) { log('subprocess-local/index.js: entry missing, skip'); return; }
  let s = readEntrySrc(p);
  const notes = [];

  // M3-1 粘滞降级位
  if (!s.includes('windowsJobUnavailable = false;')) {
    const anchor = '\tfallbackWarningIssued = false;\n';
    if (s.split(anchor).length !== 2) throw new Error('subprocess index: fallbackWarningIssued anchor count != 1');
    s = s.replace(anchor, anchor +
      '\t/** Set once a Win32 Job runner launch dies before proving its range; later spawns degrade. */\n' +
      '\twindowsJobUnavailable = false;\n');
    notes.push('windowsJobUnavailable field');
  }

  // M3-2 spawn() 中 .done.catch 置粘滞位
  if (!s.includes('this.windowsJobUnavailable = true;')) {
    const anchor = '\t\tif (containmentMode === "windows-job") {\n\t\t\thandle.done.catch((error) => {\n';
    if (s.split(anchor).length !== 2) throw new Error('subprocess index: windows-job done.catch anchor count != 1');
    const insertAt = s.indexOf(anchor) + anchor.length;
    s = s.slice(0, insertAt) +
      '\t\t\t\tif (error !== null && typeof error === "object" && (error.code === "SUBPROCESS_RUNNER_FAILED" || error.code === "SUBPROCESS_RUNNER_IPC_FAILED")) {\n' +
      '\t\t\t\t\tthis.windowsJobUnavailable = true;\n' +
      '\t\t\t\t\tthis.ctx.logger.warn(`subprocess-local: Win32 Job runner failed before target start; later spawns use weaker process-tree containment: ${String(error.message ?? error)}`);\n' +
      '\t\t\t\t}\n'
      + s.slice(insertAt);
    notes.push('sticky windowsJobUnavailable on failure');
  }

  // M3-3 selectContainmentMode：DSH_WINDOWS_JOB_RUNNER=0 + 粘滞位
  if (!s.includes('DSH_WINDOWS_JOB_RUNNER === "0"')) {
    const re = /\t\tif \(kind === "ordinary" && platform === "win32"\) \{\n\t\t\tif \(probeWindowsJob\(\)\) return "windows-job";\n\t\t\}/;
    if (!re.test(s)) throw new Error('subprocess index: selectContainmentMode win32 anchor not found');
    s = s.replace(re,
      '\t\tif (kind === "ordinary" && platform === "win32") {\n' +
      '\t\t\tif (process.env.DSH_WINDOWS_JOB_RUNNER === "0") fallbackReason = "DSH_WINDOWS_JOB_RUNNER=0 was set";\n' +
      '\t\t\telse if (this.windowsJobUnavailable) fallbackReason = "the previous Win32 Job runner exited before proving its managed range";\n' +
      '\t\t\telse if (probeWindowsJob()) return "windows-job";\n' +
      '\t\t}');
    notes.push('selectContainmentMode degrade');
  }

  // M3-4 PDS_RUNNER_STDERR_V1
  if (!s.includes('PDS_RUNNER_STDERR_V1')) {
    const anchor = '\tconst targetStdin = child.stdio[4];\n';
    if (s.split(anchor).length !== 2) throw new Error('subprocess index: child.stdio[4] anchor count != 1');
    const insertAt = s.indexOf(anchor) + anchor.length;
    s = s.slice(0, insertAt) +
      '\t/* PDS_RUNNER_STDERR_V1: capture runner stderr for diagnostics (was ignored). */\n' +
      '\ttry {\n' +
      '\t\tif (child.stderr) {\n' +
      '\t\t\tlet __errBuf = "";\n' +
      '\t\t\tchild.stderr.setEncoding?.("utf8");\n' +
      '\t\t\tchild.stderr.on("data", (chunk) => {\n' +
      '\t\t\t\t__errBuf = (__errBuf + String(chunk)).slice(-16384);\n' +
      '\t\t\t\tconsole.error(`[subprocess-local] Windows Job runner stderr: ${String(chunk).trim()}`);\n' +
      '\t\t\t});\n' +
      '\t\t\tchild.once("exit", (code, signal) => {\n' +
      '\t\t\t\tif (code !== 0 && __errBuf.trim()) console.error(`[subprocess-local] Windows Job runner exited code=${String(code)} signal=${String(signal)}; stderr tail: ${__errBuf.trim().slice(-2000)}`);\n' +
      '\t\t\t});\n' +
      '\t\t}\n' +
      '\t} catch (_stderrCaptureFailed) {}\n'
      + s.slice(insertAt);
    notes.push('PDS_RUNNER_STDERR_V1');
  }

  if (notes.length === 0) { log('subprocess-local/index.js: already patched'); return; }
  validateSyntax(s, 'subprocess-local/index.js');
  replacements.set(p, Buffer.from(s, 'utf8'));
  log(`subprocess-local/index.js: patched (${notes.join(', ')})`);
}

// ── 补丁：runner-launch-*.js（runner stdio[2] ignore → pipe）────────────────
function patchRunnerLaunch() {
  const candidates = [];
  (function walk(node, prefix) {
    if (!node || !node.files) return;
    for (const k of Object.keys(node.files)) {
      const rel = prefix ? `${prefix}/${k}` : k;
      if (RUNNER_FILE_RE.test(k) && rel.startsWith(`${SUBPATH}/`)) candidates.push(rel);
      walk(node.files[k], rel);
    }
  })(header, '');
  if (candidates.length === 0) { log('runner-launch: entry missing, skip'); return; }
  for (const rel of candidates) {
    let s = readEntrySrc(rel);
    // 幂等：已出现 "pipe",\n\t\t"ipc" 形态（stderr 已捕获）则跳过
    if (s.includes(RUNNER_STDIO_MARKER) || /\tconst runner = \[\s*\n\s*"ignore",\s*\n\s*"ignore",\s*\n\s*"pipe",\s*\n\s*"ipc"/.test(s)) {
      log(`${rel}: already patched (stderr pipe)`);
      continue;
    }
    const re = /(\tconst runner = \[\n\t\t"ignore",\n\t\t"ignore",\n\t\t)("ignore")/;
    if (re.test(s)) {
      s = s.replace(re, `$1/* PDS_RUNNER_STDIO_V1: runner stderr 由 ignore 改 pipe，供 PDS_RUNNER_STDERR_V1 捕获 */\n\t\t"pipe"`);
    } else if (/"ignore",\s*"ignore",\s*"ignore",\s*"ipc"/.test(s)) {
      s = s.replace(/"ignore",(\s*)"ignore",(\s*)"ignore",(\s*)"ipc"/, `"ignore",$1"ignore",$2/* PDS_RUNNER_STDIO_V1 */ "pipe",$3"ipc"`);
    } else {
      log(`${rel}: runner stdio pattern not found, skip`);
      continue;
    }
    validateSyntax(s, rel);
    replacements.set(rel, Buffer.from(s, 'utf8'));
    log(`${rel}: PDS_RUNNER_STDIO_V1 patched`);
  }
}

function validateSyntax(text, label) {
  const f = path.join(os.tmpdir(), `pdstz-check-${process.pid}-${Math.random().toString(36).slice(2)}.mjs`);
  fs.writeFileSync(f, text, 'utf8');
  try { execFileSync(process.execPath, ['--check', f], { stdio: 'inherit' }); }
  catch (e) { throw new Error(`syntax check failed for ${label}: ${e.message}`); }
  finally { try { fs.unlinkSync(f); } catch {} }
}

// ── 校验所有补丁标记 ──────────────────────────────────────────────────────
function checkAllPatches() {
  const report = [];
  let ok = true;
  const push = (label, good) => { report.push(`${good ? 'OK ' : 'MISS'}  ${label}`); if (!good) ok = false; };
  try {
    const main = readEntrySrc('lib/main.js');
    for (const m of [MARKER, WS_MARKER, HOOK_MARKER, WELCOME_MARKER, PUBLISH_MARKER, HOME_MARKER, 'PDS_AUTH_COOKIE_V1', 'PDSTZ_PORTABLE_USERDATA_V1']) {
      push(`main.js ${m}`, main.includes(m));
    }
    push(`main.js ${ENV_STRIP_MARKER}`, main.includes(ENV_STRIP_MARKER));
    push('main.js DSH_WINDOWS_JOB_RUNNER default', main.includes('DSH_WINDOWS_JOB_RUNNER: process.env.DSH_WINDOWS_JOB_RUNNER ?? "0"'));
  } catch (e) { push(`main.js readable`, false); }
  try {
    const a = hasEntry(AUTH_PATH) ? readEntrySrc(AUTH_PATH) : '';
    push(`auth-desktop ${AUTH_MARKER}`, a.includes(AUTH_MARKER));
  } catch { push(`auth-desktop readable`, false); }
  try {
    const sub = hasEntry(`${SUBPATH}/index.js`) ? readEntrySrc(`${SUBPATH}/index.js`) : '';
    push(`subprocess-local ${SUBPROC_MARKER}`, sub.includes(SUBPROC_MARKER));
    push(`subprocess-local windowsJobUnavailable`, sub.includes('windowsJobUnavailable'));
    push(`subprocess-local DSH_WINDOWS_JOB_RUNNER`, sub.includes('DSH_WINDOWS_JOB_RUNNER'));
  } catch { push(`subprocess-local readable`, false); }
  try {
    let found = false;
    (function walk(node, prefix) {
      if (!node || !node.files) return;
      for (const k of Object.keys(node.files)) {
        const rel = prefix ? `${prefix}/${k}` : k;
        if (RUNNER_FILE_RE.test(k) && rel.startsWith(`${SUBPATH}/`)) {
          const t = readEntrySrc(rel);
          found = found || t.includes(RUNNER_STDIO_MARKER) ||
            /\tconst runner = \[\s*\n\s*"ignore",\s*\n\s*"ignore",\s*\n\s*"pipe",\s*\n\s*"ipc"/.test(t);
        }
        walk(node.files[k], rel);
      }
    })(header, '');
    push(`runner-launch ${RUNNER_STDIO_MARKER}`, found);
  } catch { push(`runner-launch readable`, false); }
  console.log(report.join('\n'));
  return ok;
}

// ── 主流程 ────────────────────────────────────────────────────────────────
if (CHECK_ONLY) {
  const ok = checkAllPatches();
  process.exit(ok ? 0 : 1);
} else {
  patchMain();
  patchAuth();
  patchSubprocess();
  patchRunnerLaunch();
}

if (replacements.size === 0) {
  const ok = checkAllPatches();
  log(`up-to-date: ${ASAR}`);
  process.exit(ok ? 0 : 1);
}

// ── 重打 asar（只换被修改的条目，其余字节原样搬运）────────────────────────
const entries = [];
(function collect(node) {
  if (!node || typeof node !== 'object') return;
  if (node.files) { for (const k of Object.keys(node.files)) collect(node.files[k]); return; }
  if (node.link !== undefined) return;
  if (node.unpacked === true) return;
  entries.push(node);
})(header);

const plan = entries.map((node) => ({ node, oldOffset: Number(node.offset), oldSize: Number(node.size) }));
let cursor = 0;
for (const item of plan) {
  const { node } = item;
  // 通过 offset 定位节点对应的 relPath：直接看 node 是否有 replacements（按引用）
  const hit = [...replacements.keys()].find((rel) => findNode(rel) === node);
  if (hit) {
    const buf = replacements.get(hit);
    node.size = buf.length;
    node.offset = String(cursor);
    node.integrity = { algorithm: 'SHA256', hash: sha256hex(buf), blockSize: 4194304 };
    cursor += buf.length;
  } else {
    node.offset = String(cursor);
    cursor += item.oldSize;
  }
}

const jsonBuf = Buffer.from(JSON.stringify(header), 'utf8');
const newJsonLen = jsonBuf.length;
const newPayloadSize = align4(4 + newJsonLen);
const newHeaderPickleSize = newPayloadSize + 4;
const pad = Buffer.alloc(newPayloadSize - 4 - newJsonLen);

const prefix = Buffer.alloc(16);
prefix.writeUInt32LE(4, 0);
prefix.writeUInt32LE(newHeaderPickleSize, 4);
prefix.writeUInt32LE(newPayloadSize, 8);
prefix.writeUInt32LE(newJsonLen, 12);

const outPath = `${ASAR}.new`;
const fd = fs.openSync(outPath, 'w');
try {
  fs.writeSync(fd, prefix);
  fs.writeSync(fd, jsonBuf);
  if (pad.length) fs.writeSync(fd, pad);
  for (const item of plan) {
    const { node } = item;
    const hit = [...replacements.keys()].find((rel) => findNode(rel) === node);
    if (hit) fs.writeSync(fd, replacements.get(hit));
    else fs.writeSync(fd, src, base + item.oldOffset, item.oldSize);
  }
} finally {
  fs.closeSync(fd);
}

// ── 自检新 asar ────────────────────────────────────────────────────────────
const out = fs.readFileSync(outPath);
const oHdrPickle = out.readUInt32LE(4);
const oJsonLen = out.readUInt32LE(12);
const oHeader = JSON.parse(out.subarray(16, 16 + oJsonLen).toString('utf8'));
const oBase = 8 + oHdrPickle;
function readEntry(relPath) {
  let n = oHeader;
  for (const seg of relPath.split('/')) n = n.files[seg];
  return out.subarray(oBase + Number(n.offset), oBase + Number(n.offset) + Number(n.size));
}
for (const [rel, buf] of replacements) {
  if (!readEntry(rel).equals(buf)) throw new Error(`verify failed: ${rel} roundtrip mismatch`);
}
const backMain = readEntry('lib/main.js').toString('utf8');
for (const token of FORBIDDEN) {
  if (backMain.includes(token)) throw new Error(`verify failed: forbidden token present: ${token}`);
}
const pkgBack = JSON.parse(readEntry('package.json').toString('utf8'));
if (pkgBack.main !== 'lib/main.js') throw new Error('verify failed: package main mismatch');

let sampled = 0;
for (const item of plan) {
  const hit = [...replacements.keys()].find((rel) => findNode(rel) === item.node);
  if (hit) continue;
  if (item.oldSize < 2000) continue;
  if (sampled >= 5) break;
  const newSlice = out.subarray(oBase + Number(item.node.offset), oBase + Number(item.node.offset) + item.oldSize);
  const oldSlice = src.subarray(base + item.oldOffset, base + item.oldOffset + item.oldSize);
  if (!newSlice.equals(oldSlice)) throw new Error(`verify failed: untouched entry changed at old offset ${item.oldOffset}`);
  sampled++;
}
let countNew = 0, totalNew = 0;
(function count(node) {
  if (!node || typeof node !== 'object') return;
  if (node.files) { for (const v of Object.values(node.files)) count(v); return; }
  if (node.link !== undefined || node.unpacked === true) return;
  countNew++; totalNew += Number(node.size);
})(oHeader);
if (out.length !== oBase + totalNew) throw new Error(`verify failed: size mismatch out=${out.length} expect=${oBase + totalNew}`);
if (countNew !== entries.length) throw new Error('verify failed: packed entry count changed');

fs.renameSync(outPath, ASAR);
log(`ok: ${ASAR} (${out.length} bytes, packed entries=${countNew}, changed=${replacements.size})`);
for (const [rel, buf] of replacements) log(`  changed ${rel} sha256=${sha256hex(buf)}`);
