#!/usr/bin/env node
/**
 * verify-skills-79.mjs — pdstz: 校验 79 个明文技能（源码级 + 包级）与无授权/无加密产物。
 *
 * 源码级证据链（始终执行）：
 *   1. components/skills：79 目录 / 447 文件 / 79 SKILL.md
 *   2. 每个 SKILL.md 的 YAML frontmatter name 与目录名一致且唯一
 *   3. contentHash 与 EXPECT_HASH 一致（skills 内容基线；跨平台适配后已更新）
 *   4. components/drt-data-template/conversations.db 存在
 *   5. DRT 前端源码（index.html / dsh-bridge）不含远端隧道地址
 *   6. 技能脚本跨平台静态检查：80 个 .py 可被 python3 编译；无 winreg/msvcrt/win32api/ctypes.windll 等 Windows-only 直接调用；gh-env.sh 通过 bash -n
 *
 * 包级证据链（stage 存在时执行；不存在时显式 SKIP，--require-package 则判 FAIL）：
 *   7.  stage dsh-home/skills：79 目录 / 447 文件 / 79 SKILL.md
 *   8.  stage 无 vault 资产/插件/凭据页/*.enc
 *   9.  stage app.asar/lib/main.js 含 PDSTZ_NOAUTH_STRIPPED 且禁用串为 0
 *  10.  stage drt-lite.exe Entrance 补丁（0x1224680 = b801000000c3）
 *  11.  stage drt-lite.exe 心跳禁用（0x1224ae0 = c3）+ 最终哈希 b3f46d2a…4de1edf
 *  12.  stage 运行链路无远端地址（drt-lite / auth_server.txt / web）
 *  13.  stage cordis.patch.yml：vault-skills/DSH_VAULT_/10.10.1.157 为 0；mcp-workflow 保留且启用
 *  14.  stage workflow-pipeline：66 文件、mcp_server.py 25 个 @mcp.tool、fs/spray/ehole 哈希锁定、无历史扫描产物
 *  15.  stage c2/server_winsvc.exe 存在且哈希为 c7491d52…103d2
 *
 * 用法：
 *   node verify-skills-79.mjs [源目录] [--stage <stage 目录>] [--require-package]
 *   --stage <dir>        默认 <pdstz>/output/pdstz
 *   --require-package    stage 不存在时把包级校验判为 FAIL
 *
 * 退出码：0 = 无 FAIL；1 = 有 FAIL；2 = 运行错误
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');

const argv = process.argv.slice(2);
let srcArg = null, stageArg = null, requirePkg = false;
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === '--stage') { stageArg = argv[++i] || null; }
  else if (a === '--require-package') { requirePkg = true; }
  else if (a === '--help' || a === '-h') {
    console.log('usage: node verify-skills-79.mjs [源目录] [--stage <stage 目录>] [--require-package]');
    process.exit(0);
  } else if (!a.startsWith('-') && srcArg === null) { srcArg = a; }
}

const SRC = srcArg ? path.resolve(srcArg) : path.join(ROOT, 'components', 'skills');
const STAGE = stageArg ? path.resolve(stageArg) : path.join(ROOT, 'output', 'pdstz');
// 跨平台适配后（P3·5）的 447 文件基线；gen-manifest.mjs 会记录同一值
const EXPECT_HASH = 'edc314e7114aa03e79c501ad5274e4c8ecc1e4462395fbfaf6154b97ca48e830';
const REMOTE_HOST = ['47', '108', '214', '29'].join('.');
const FORBIDDEN_MAIN = [
  'fetchSeedFromServer', 'verifySeedResponse', 'DSH_VAULT_SEED_HEX', 'DSH_VAULT_SEED_P0',
  'DSH_VAULT_ASSETS', '__VAULT_BUILTIN_SEED_HEX', 'skills.enc', 'vault-assets', 'VAULT_ADMISSION_HOOK',
  REMOTE_HOST
];

if (!fs.existsSync(SRC) || !fs.statSync(SRC).isDirectory()) {
  console.error(`[error] 技能源目录不存在: ${SRC}`);
  process.exit(2);
}

let pass = 0, fail = 0, skipped = 0;
const check = (name, ok, detail = '') => {
  console.log(`${ok ? '✓' : '✗'} ${name}${detail ? '  [' + detail + ']' : ''}`);
  ok ? pass++ : fail++;
};
const skip = (name, detail = '') => {
  console.log(`⏭ SKIP ${name}${detail ? '  [' + detail + ']' : ''}`);
  skipped++;
};

function walk(dir, prefix = '') {
  const out = [];
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const rel = prefix ? prefix + '/' + ent.name : ent.name;
    const abs = path.join(dir, ent.name);
    if (ent.isDirectory()) out.push(...walk(abs, rel));
    else if (ent.isFile()) out.push({ rel, abs, buf: fs.readFileSync(abs) });
  }
  return out;
}
function countDirs(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory()).length;
}

// ---------- 源码级校验 ----------
const dirs = fs.readdirSync(SRC, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name);
check('技能目录数 = 79', dirs.length === 79, `actual=${dirs.length}`);

const files = walk(SRC);
check('文件总数 = 447', files.length === 447, `actual=${files.length}`);

let skillMd = 0;
const mismatch = [];
const names = new Set();
for (const d of dirs) {
  const p = path.join(SRC, d, 'SKILL.md');
  if (!fs.existsSync(p)) { mismatch.push(`${d}: no SKILL.md`); continue; }
  skillMd++;
  const t = fs.readFileSync(p, 'utf8');
  const m = t.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  const nm = m && m[1].match(/^name:\s*(.+)$/m);
  const n = nm ? nm[1].trim().replace(/^['"]|['"]$/g, '') : null;
  if (n !== d) mismatch.push(`${d} => ${n}`);
  if (n) names.add(n);
}
check('SKILL.md 数 = 79', skillMd === 79, `actual=${skillMd}`);
check('frontmatter name 与目录一致且唯一', mismatch.length === 0 && names.size === 79, mismatch.slice(0, 5).join('; '));

const sorted = [...files].sort((a, b) => (a.rel < b.rel ? -1 : a.rel > b.rel ? 1 : 0));
let acc = '';
for (const f of sorted) acc += f.rel + '\0' + crypto.createHash('sha256').update(f.buf).digest('hex') + '\n';
const contentHash = crypto.createHash('sha256').update(acc, 'utf8').digest('hex');
check('contentHash 与基线一致', contentHash === EXPECT_HASH, contentHash);

const tpl = path.join(ROOT, 'components', 'drt-data-template', 'conversations.db');
check('components/drt-data-template/conversations.db 模板存在', fs.existsSync(tpl));

const webSrcFiles = [
  path.join(ROOT, 'components', 'drt-platform', 'resources', 'drt-runtime', 'web', 'templates', 'index.html'),
  path.join(ROOT, 'components', 'drt-platform', 'resources', 'drt-runtime', 'web', 'static', 'js', 'dsh-bridge-fixed3081.js')
];
const webSrcLeak = [];
for (const f of webSrcFiles) {
  try { if (fs.readFileSync(f, 'utf8').includes(REMOTE_HOST)) webSrcLeak.push(path.basename(f)); }
  catch (e) { webSrcLeak.push(`${path.basename(f)}:${e.code || e.message}`); }
}
check('DRT 前端源码无远端隧道地址', webSrcLeak.length === 0, webSrcLeak.join('; ') || 'clean');

// 技能脚本跨平台静态检查
const pyFiles = files.filter((f) => f.rel.endsWith('.py'));
let pyCompileOk = false, pyCompileDetail = '';
try {
  const script = 'import sys,pathlib\nfor p in sys.argv[1:]:\n    src=pathlib.Path(p).read_text(encoding="utf-8")\n    compile(src, p, "exec")\n';
  execFileSync('python3', ['-c', script, ...pyFiles.map((f) => f.abs)], { stdio: 'pipe' });
  pyCompileOk = true;
  pyCompileDetail = `${pyFiles.length} files`;
} catch (e) {
  pyCompileDetail = String(e.stderr || e.message).split('\n').slice(0, 3).join(' | ');
}
check('全部 .py 脚本 python3 编译通过（80 个）', pyCompileOk && pyFiles.length === 80, pyCompileDetail);

const badWin = [];
for (const f of pyFiles) {
  const t = f.buf.toString('utf8');
  if (/(^|\n)\s*(import|from)\s+(winreg|msvcrt|win32api|win32con|win32com|pywintypes)\b/.test(t) || /ctypes\.windll/.test(t)) {
    badWin.push(f.rel);
  }
}
check('无未分支的 Windows-only 模块直接调用（winreg/msvcrt/win32api/ctypes.windll 等）', badWin.length === 0, badWin.slice(0, 5).join('; ') || 'clean');

const shFiles = files.filter((f) => f.rel.endsWith('.sh'));
let shOk = false, shDetail = '';
try {
  for (const f of shFiles) execFileSync('bash', ['-n', f.abs], { stdio: 'pipe' });
  shOk = shFiles.length === 1;
  shDetail = `${shFiles.length} file`;
} catch (e) { shDetail = String(e.stderr || e.message).split('\n')[0]; }
check('平台脚本 gh-env.sh 通过 bash -n 语法检查', shOk, shDetail);

// ---------- 包级校验（stage 不存在时显式 SKIP / 按 --require-package 判 FAIL） ----------
const PKG_CHECKS = [
  'stage dsh-home/skills 含 79 目录 / 447 文件 / 79 SKILL.md',
  'stage 无 vault 资产/插件/凭据页/*.enc',
  'stage app.asar/lib/main.js 含 PDSTZ_NOAUTH_STRIPPED 且禁用串为 0',
  'stage drt-lite.exe Entrance 授权闸已 patch（IsActivated 恒真）',
  'stage drt-lite.exe 心跳已禁用且哈希为最终版 b3f46d2a…4de1edf',
  'stage 运行链路无远端地址（drt-lite / auth_server.txt / web）',
  'stage cordis.patch.yml 无 vault 残留且 mcp-workflow 保留并启用',
  'stage workflow-pipeline 25 工具与 fs/spray/ehole 哈希锁定',
  'stage c2/server_winsvc.exe 为现有 DesShell 原版'
];

if (!fs.existsSync(STAGE)) {
  for (const name of PKG_CHECKS) {
    if (requirePkg) check(name, false, `stage 不存在: ${STAGE}（--require-package）`);
    else skip(name, `stage 不存在: ${STAGE}`);
  }
} else {
  // 1) skills
  const dst = path.join(STAGE, 'dsh-home', 'skills');
  const dstDirs = fs.existsSync(dst) ? countDirs(dst) : 0;
  const dstFiles = fs.existsSync(dst) ? walk(dst) : [];
  const dstMds = dstFiles.filter((f) => f.rel.endsWith('SKILL.md')).length;
  check(PKG_CHECKS[0], dstDirs === 79 && dstFiles.length === 447 && dstMds === 79,
    `dirs=${dstDirs} files=${dstFiles.length} skillmd=${dstMds}`);

  // 2) vault assets
  const vaultErrs = [];
  for (const rel of ['resources/vault-assets', 'dsh-home/vault-assets', 'resources/dsh-desktop-vault.patch.yml',
    'resources/seed-credentials.html', 'resources/seed-credentials-preload.cjs', 'resources/agent-presets/dsh-secure',
    'dsh-home/profiles/desktop/node_modules/dsh-desktop-vault-fs',
    'dsh-home/profiles/desktop/node_modules/dsh-desktop-vault-skills']) {
    if (fs.existsSync(path.join(STAGE, rel))) vaultErrs.push(`exists:${rel}`);
  }
  for (const sub of ['resources', 'dsh-home', 'c2']) {
    const vaultEncNames = new Set(['skills.enc', 'preset.enc', 'mcp.enc']);
    (function scan(d) {
      let ents;
      try { ents = fs.readdirSync(d, { withFileTypes: true }); } catch { return; }
      for (const e of ents) {
        const p = path.join(d, e.name);
        if (e.isDirectory()) scan(p);
        else if (e.isFile() && vaultEncNames.has(e.name.toLowerCase())) vaultErrs.push(`enc:${path.relative(STAGE, p)}`);
      }
    })(path.join(STAGE, sub));
  }
  check(PKG_CHECKS[1], vaultErrs.length === 0, vaultErrs.slice(0, 3).join('; ') || 'clean');

  // 3) app.asar main.js
  let mainOk = false, mainDetail = 'app.asar missing';
  try {
    const asar = path.join(STAGE, 'resources', 'app.asar');
    const b = fs.readFileSync(asar);
    const hs = b.readUInt32LE(4), jl = b.readUInt32LE(12);
    const h = JSON.parse(b.subarray(16, 16 + jl).toString('utf8'));
    let n = h;
    for (const seg of 'lib/main.js'.split('/')) n = n.files[seg];
    const base = 8 + hs;
    const js = b.subarray(base + Number(n.offset), base + Number(n.offset) + Number(n.size)).toString('utf8');
    const leaked = FORBIDDEN_MAIN.filter((t) => js.includes(t));
    mainOk = js.includes('PDSTZ_NOAUTH_STRIPPED') && leaked.length === 0;
    mainDetail = leaked.length ? `leaked=${leaked.join(',')}` : `main.js=${n.size}B marker=ok`;
  } catch (e) { mainDetail = e.message; }
  check(PKG_CHECKS[2], mainOk, mainDetail);

  // 4/5) drt-lite
  let drt = null, drtOk = false, drtDetail = 'drt-lite missing';
  let beatOk = false, beatDetail = 'drt-lite missing';
  try {
    drt = fs.readFileSync(path.join(STAGE, 'resources', 'drt-runtime', 'drt-lite.exe'));
    const hex = drt.subarray(0x1224680, 0x1224680 + 6).toString('hex');
    drtOk = hex === 'b801000000c3';
    drtDetail = `bytes@0x1224680=${hex}`;
    const beat = drt[0x1224ae0].toString(16).padStart(2, '0');
    const sha = crypto.createHash('sha256').update(drt).digest('hex');
    beatOk = beat === 'c3' && sha === 'b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231';
    beatDetail = `bytes@0x1224ae0=${beat} sha256=${sha.slice(0, 16)}…`;
  } catch (e) { drtDetail = e.message; beatDetail = e.message; }
  check(PKG_CHECKS[3], drtOk, drtDetail);
  check(PKG_CHECKS[4], beatOk, beatDetail);

  // 6) no remote host in runtime chain
  const leakDetail = [];
  try { if (drt && drt.includes(Buffer.from(REMOTE_HOST, 'ascii'))) leakDetail.push('drt-lite.exe'); }
  catch { leakDetail.push('drt-lite.exe:read-error'); }
  for (const rel of ['resources/drt-runtime/data/auth_server.txt', 'resources/drt-runtime/auth_server.txt']) {
    if (fs.existsSync(path.join(STAGE, rel))) leakDetail.push(rel);
  }
  for (const rel of [
    'resources/drt-runtime/web/templates/index.html',
    'resources/drt-runtime/web/static/js/dsh-bridge-fixed3081.js'
  ]) {
    try { if (fs.readFileSync(path.join(STAGE, rel), 'utf8').includes(REMOTE_HOST)) leakDetail.push(path.basename(rel)); }
    catch (e) { leakDetail.push(`${path.basename(rel)}:${e.code || e.message}`); }
  }
  check(PKG_CHECKS[5], leakDetail.length === 0, leakDetail.join('; ') || 'clean');

  // 7) cordis
  let cordisOk = false, cordisDetail = '';
  try {
    const c = fs.readFileSync(path.join(STAGE, 'dsh-home', 'profiles', 'desktop', 'cordis.patch.yml'), 'utf8');
    const bad = ['vault-skills', 'DSH_VAULT_', '10.10.1.157'].filter((t) => c.includes(t));
    const lines = c.split(/\r?\n/);
    const idx = lines.findIndex((l) => /^\s*- id: mcp-workflow\s*$/.test(l));
    let kept = false, blockText = '';
    if (idx >= 0) {
      const bi = lines[idx].match(/^(\s*)/)[1].length;
      const block = [lines[idx]];
      for (let i = idx + 1; i < lines.length; i++) {
        const l = lines[i];
        if (l.trim() === '') break;
        if ((l.match(/^(\s*)/)[1].length) <= bi) break;
        block.push(l);
      }
      blockText = block.join('\n');
      kept = /serverName:\s*workflow-pipeline/.test(blockText) && !/disabled:\s*true/.test(blockText);
    }
    cordisOk = bad.length === 0 && kept;
    cordisDetail = bad.length ? `contains=${bad.join(',')}` : (kept ? 'clean / mcp-workflow enabled' : 'mcp-workflow missing or disabled');
  } catch (e) { cordisDetail = e.message; }
  check(PKG_CHECKS[6], cordisOk, cordisDetail);

  // 7.5) workflow-pipeline
  {
    const wfDir = path.join(STAGE, 'resources', 'workflow', 'A线-workflow-pipeline');
    const wfErrs = [];
    if (!fs.existsSync(wfDir)) wfErrs.push('missing dir');
    else {
      const wfFiles = walk(wfDir);
      if (wfFiles.length !== 66) wfErrs.push(`files=${wfFiles.length}`);
      const srv = wfFiles.find((f) => f.rel === 'mcp_server.py');
      const srvText = srv ? srv.buf.toString('utf8') : '';
      if ((srvText.match(/@mcp\.tool\(\)/g) || []).length !== 25) wfErrs.push('tool-count!=25');
      const locks = {
        'fs.exe': '5b7dd1b5077a30cff2b07fa39d51391e3e8ee0c0c924e9b6d366a37d5e610420',
        'spray.exe': '8e43cf72b24bc3f7c804c0472b661a4e2cd4f4eff540ed0d2aa979ca29532518',
        'ehole.exe': '7b5817ddc922b552e94c7d9115162be7ec854a5c02bdde5cafc05bbc4b02add6'
      };
      for (const [rel, want] of Object.entries(locks)) {
        const f = wfFiles.find((x) => x.rel === rel);
        const got = f ? crypto.createHash('sha256').update(f.buf).digest('hex') : null;
        if (got !== want) wfErrs.push(`${rel}:sha-mismatch`);
      }
      for (const stale of ['url.txt', 'result.txt', 'res.json', '_des_target.txt', '_bline_epoch.json', 'filtered_targets.txt']) {
        if (fs.existsSync(path.join(wfDir, stale))) wfErrs.push(`stale:${stale}`);
      }
      const resDir = path.join(wfDir, 'results');
      if (fs.existsSync(resDir) && walk(resDir).length > 0) wfErrs.push('stale:results/*');
    }
    check(PKG_CHECKS[7], wfErrs.length === 0, wfErrs.slice(0, 4).join('; ') || '66 files / 25 tools / hashes ok / clean runtime');
  }

  // 8) c2 binary
  let c2Ok = false, c2Detail = 'missing';
  try {
    const sha = crypto.createHash('sha256').update(fs.readFileSync(path.join(STAGE, 'c2', 'server_winsvc.exe'))).digest('hex');
    c2Ok = sha === 'c7491d52c89a331772308bd7a7e23fc24b65c37855fa974d3149302ef15103d2';
    c2Detail = sha;
  } catch (e) { c2Detail = e.message; }
  check(PKG_CHECKS[8], c2Ok, c2Detail);
}

const skipNote = skipped ? `（${skipped} 项包级校验已显式跳过，可用 --stage 指定 stage 目录）` : '';
console.log(`\n合计: ${pass} PASS / ${fail} FAIL / ${skipped} SKIP${skipNote}`);
process.exit(fail === 0 ? 0 : 1);
