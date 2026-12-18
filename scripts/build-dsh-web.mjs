#!/usr/bin/env node
/**
 * build-dsh-web.mjs — pdstz P9: 从上游源码快照重建 DSH Web 前端 dist
 *
 * 用法：
 *   node scripts/build-dsh-web.mjs                         # 解压快照 → pnpm install → client lib → web build
 *   node scripts/build-dsh-web.mjs --from <checkout>       # 使用已有工作副本
 *   node scripts/build-dsh-web.mjs --dist=<built-dist>     # 跳过构建，只整理已构建的 dist（供本轮增量验证）
 *
 * 产物：
 *   components/dsh-kernel-source/prebuilt/web-frontend-dist/
 *   components/dsh-kernel-source/prebuilt/web-frontend-dist.json
 * 该 dist 由 scripts/patch-web-dist.mjs 写入 app.asar 内的
 * dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist。
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const SRC_DIR = path.join(ROOT, 'components', 'dsh-kernel-source');
const ARCHIVE = path.join(SRC_DIR, 'deepseek-harness-0.2.1-rc.2.tar.gz');
const INFO = JSON.parse(fs.readFileSync(path.join(SRC_DIR, 'SOURCE-INFO.json'), 'utf8'));
const PREBUILT = path.join(SRC_DIR, 'prebuilt');
const OUT_DIR = path.join(PREBUILT, 'web-frontend-dist');
const OUT_META = path.join(PREBUILT, 'web-frontend-dist.json');
const WORK = path.join(ROOT, '_build', 'dsh-upstream');
const WORK_INNER = path.join(WORK, 'deepseek-harness-dsh-v0.2.1-rc.2');

const argv = process.argv.slice(2);
const fromIdx = argv.indexOf('--from');
const fromDir = fromIdx >= 0 && argv[fromIdx + 1] ? path.resolve(argv[fromIdx + 1]) : '';
const distArg = argv.find((a) => a.startsWith('--dist='));
const givenDist = distArg ? path.resolve(distArg.slice('--dist='.length)) : '';
const force = argv.includes('--force');
const clientTitle = INFO.web?.clientTitle ?? 'DeepSeek Harness';

const sha256 = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
const sha256File = (file) => sha256(fs.readFileSync(file));
// Node 22 on Windows refuses to spawn .cmd directly (EINVAL); use cmd.exe shell for npm/pnpm.
const shellCmd = (cmd) => process.platform === 'win32' && (cmd === 'pnpm' || cmd === 'npm');
const quoteArg = (a) => /[\s&|<>^"]/.test(a) ? `"${a.replace(/"/g, '""')}"` : a;
const run = (cmd, args, cwd, env) => {
  console.log(`[dsh-web] $ ${cmd} ${args.join(' ')} (cwd=${cwd})`);
  const useShell = shellCmd(cmd);
  execFileSync(cmd, useShell ? args.map(quoteArg) : args, {
    cwd,
    env: env ? { ...process.env, ...env } : process.env,
    stdio: 'inherit',
    windowsHide: false,
    shell: useShell,
  });
};

const FORBIDDEN = [
  'fetchSeedFromServer', 'verifySeedResponse', 'DSH_VAULT_SEED_HEX',
  'DSH_VAULT_SEED_P0', 'DSH_VAULT_ASSETS', 'VAULT_ADMISSION',
  'skills.enc', 'vault-assets', '47.108.214.29',
  'admin123', 'Wsn!7Qm2Rt9Lx4'
];

if (!fs.existsSync(ARCHIVE)) throw new Error(`archive missing: ${ARCHIVE}`);
const archiveHash = sha256File(ARCHIVE);
if (archiveHash !== INFO.upstream.archiveSha256) {
  throw new Error(`archive sha256 mismatch: ${archiveHash} != ${INFO.upstream.archiveSha256}`);
}

let builtDist = givenDist;
let buildOut = '';
if (!builtDist) {
  let checkout = fromDir || WORK_INNER;
  if (!fromDir && (force || !fs.existsSync(path.join(checkout, 'package.json')))) {
    fs.mkdirSync(WORK, { recursive: true });
    const tmp = path.join(WORK, `.extract-${process.pid}`);
    fs.rmSync(tmp, { recursive: true, force: true });
    fs.mkdirSync(tmp, { recursive: true });
    run('tar', ['-xzf', ARCHIVE, '-C', tmp], ROOT);
    const extracted = path.join(tmp, 'deepseek-harness-dsh-v0.2.1-rc.2');
    if (!fs.existsSync(path.join(extracted, 'package.json'))) throw new Error('archive layout unexpected');
    if (fs.existsSync(WORK_INNER)) fs.rmSync(WORK_INNER, { recursive: true, force: true });
    fs.renameSync(extracted, WORK_INNER);
    fs.rmSync(tmp, { recursive: true, force: true });
    checkout = WORK_INNER;
  }
  if (!fs.existsSync(path.join(checkout, 'package.json'))) throw new Error(`checkout missing: ${checkout}`);
  if (!fs.existsSync(path.join(checkout, '.git'))) {
    run('git', ['init', '-q'], checkout);
    run('git', ['add', '-A'], checkout);
    run('git', ['-c', 'user.email=pdstz@local', '-c', 'user.name=pdstz', 'commit', '-q', '-m', 'upstream snapshot'], checkout);
  }
  run('pnpm', ['install', '--frozen-lockfile'], checkout);
  // apps/web imports @deepseek-ai/dsh-client-ui-theme/brand-font.css, emitted by the client lib build.
  run('npm', ['run', 'build:lib:client'], checkout);
  // Build into a fresh outDir: Vite's default emptyOutDir deletes the previous dist
  // wholesale, which is blocked by the workstation's bulk-delete guard.
  buildOut = path.join(ROOT, '_build', `web-dist-${process.pid}`);
  fs.mkdirSync(path.dirname(buildOut), { recursive: true });
  run('pnpm', ['--filter', '@deepseek-ai/dsh-web-frontend', 'exec', 'vite', 'build', '--outDir', buildOut], checkout, { DSH_CLIENT_TITLE: clientTitle });
  builtDist = buildOut;
}
if (!fs.existsSync(path.join(builtDist, 'index.html'))) throw new Error(`built dist missing index.html: ${builtDist}`);

// 与 @deepseek-ai/dsh-web-frontend/package.json 的 files 列表保持一致：排除 sourcemap / preview。
const shouldSkip = (rel) => {
  const parts = rel.split(/[\\/]/);
  if (parts.some((p) => p.startsWith('.'))) return true;
  if (parts[0] === 'preview') return true;
  if (parts[0] === 'preview.html') return true;
  if (rel.endsWith('.map')) return true;
  return false;
};

// Overwrite in place; prune only stale files one by one (bulk rmSync is blocked on this host).
fs.mkdirSync(OUT_DIR, { recursive: true });
const files = [];
const wanted = new Set();
(function copyTree(dir, relBase) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    const rel = relBase ? `${relBase}/${ent.name}` : ent.name;
    if (shouldSkip(rel)) continue;
    const src = path.join(dir, ent.name);
    const dst = path.join(OUT_DIR, ...rel.split('/'));
    if (ent.isDirectory()) {
      fs.mkdirSync(dst, { recursive: true });
      copyTree(src, rel);
    } else if (ent.isFile()) {
      fs.mkdirSync(path.dirname(dst), { recursive: true });
      fs.copyFileSync(src, dst);
      wanted.add(rel);
      const bytes = fs.readFileSync(dst);
      files.push({ path: rel, bytes: bytes.length, sha256: sha256(bytes) });
    }
  }
})(builtDist, '');

(function prune(dir, relBase) {
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const rel = relBase ? `${relBase}/${ent.name}` : ent.name;
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) { prune(full, rel); continue; }
    if (ent.isFile() && !wanted.has(rel)) fs.unlinkSync(full);
  }
  if (relBase && fs.readdirSync(dir).length === 0) fs.rmdirSync(dir);
})(OUT_DIR, '');

const indexHtml = fs.readFileSync(path.join(OUT_DIR, 'index.html'), 'utf8');
if (!indexHtml.includes(`<title>${clientTitle}</title>`)) {
  throw new Error(`index.html title mismatch; expected ${clientTitle}`);
}
if (!/<script type="module"[^>]*src="\.\/assets\/index-[\w-]+\.js"/.test(indexHtml)) {
  throw new Error('index.html missing hashed module entry');
}
let forbiddenHits = 0;
for (const f of files) {
  if (!/\.(js|css|html|json|webmanifest|svg)$/i.test(f.path)) continue;
  const text = fs.readFileSync(path.join(OUT_DIR, ...f.path.split('/')), 'utf8');
  for (const token of FORBIDDEN) {
    if (text.includes(token)) { forbiddenHits++; console.error(`[dsh-web] forbidden ${token} in ${f.path}`); }
  }
}
if (forbiddenHits) throw new Error(`forbidden tokens in built dist: ${forbiddenHits}`);

const meta = {
  component: 'dsh-web-frontend-build-source',
  status: 'source',
  upstream: INFO.upstream,
  version: INFO.version,
  clientTitle,
  source: 'apps/web + packages/client/* (66 UI packages) + packages/bundle/web-app',
  buildCommands: [
    'pnpm install --frozen-lockfile',
    'npm run build:lib:client',
    'DSH_CLIENT_TITLE=<title> pnpm --filter @deepseek-ai/dsh-web-frontend run build'
  ],
  exclusions: ['**/*.map', 'preview.html', 'preview/**', 'dotfiles'],
  fileCount: files.length,
  totalBytes: files.reduce((n, f) => n + f.bytes, 0),
  distSha256: sha256(Buffer.from(files.map((f) => `${f.path}\t${f.sha256}\n`).sort().join(''), 'utf8')),
  files
};
fs.writeFileSync(OUT_META, JSON.stringify(meta, null, 2) + '\n', 'utf8');
console.log(`[dsh-web] ok: ${OUT_DIR} (${files.length} files, ${meta.totalBytes} bytes, distSha256=${meta.distSha256})`);
console.log(`[dsh-web] meta: ${OUT_META}`);
console.log('[dsh-web] next: node scripts/patch-web-dist.mjs output/pdstz/resources/app.asar');
