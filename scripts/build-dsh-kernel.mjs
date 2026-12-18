#!/usr/bin/env node
/**
 * build-dsh-kernel.mjs — pdstz: 从上游源码快照重建 DSH 内核 main.js
 *
 * 用法：
 *   node scripts/build-dsh-kernel.mjs                 # 已有工作副本则复用，否则解压快照
 *   node scripts/build-dsh-kernel.mjs --force         # 强制解压快照并重新构建
 *   node scripts/build-dsh-kernel.mjs --from <dir>    # 使用指定已有工作副本
 *
 * 产物：components/dsh-kernel-source/prebuilt/main.js
 * 该产物由 scripts/patch-app-asar.mjs --upstream-main=... 注入 app.asar。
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
const PREBUILT_DIR = path.join(SRC_DIR, 'prebuilt');
const OUTPUT = path.join(PREBUILT_DIR, 'main.js');
const INFO = JSON.parse(fs.readFileSync(path.join(SRC_DIR, 'SOURCE-INFO.json'), 'utf8'));
const WORK = path.join(ROOT, '_build', 'dsh-upstream');
const WORK_INNER = path.join(WORK, 'deepseek-harness-dsh-v0.2.1-rc.2');

const args = process.argv.slice(2);
const force = args.includes('--force');
const fromIdx = args.indexOf('--from');
const fromDir = fromIdx >= 0 && args[fromIdx + 1] ? path.resolve(args[fromIdx + 1]) : '';

const sha256 = (file) => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
// Node 22 on Windows refuses to spawn .cmd directly (EINVAL); use cmd.exe shell for npm/pnpm.
const shellCmd = (cmd) => process.platform === 'win32' && (cmd === 'pnpm' || cmd === 'npm');
const quoteArg = (a) => /[\s&|<>^"]/.test(a) ? `"${a.replace(/"/g, '""')}"` : a;
const run = (cmd, cmdArgs, cwd) => {
  console.log(`[dsh-kernel] $ ${cmd} ${cmdArgs.join(' ')} (cwd=${cwd})`);
  const useShell = shellCmd(cmd);
  execFileSync(cmd, useShell ? cmdArgs.map(quoteArg) : cmdArgs, { cwd, stdio: 'inherit', windowsHide: false, shell: useShell });
};

if (!fs.existsSync(ARCHIVE)) throw new Error(`archive missing: ${ARCHIVE}`);
const archiveHash = sha256(ARCHIVE);
if (archiveHash !== INFO.upstream.archiveSha256) {
  throw new Error(`archive sha256 mismatch: ${archiveHash} != ${INFO.upstream.archiveSha256}`);
}
console.log(`[dsh-kernel] archive verified: ${archiveHash}`);

let checkout = fromDir || WORK_INNER;

if (!fromDir && (force || !fs.existsSync(path.join(checkout, 'apps', 'desktop', 'lib', 'main.js')))) {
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

// 构建需要 git HEAD 提供 dshBuildCommit；离线快照用本地 commit 补齐。
if (!fs.existsSync(path.join(checkout, '.git'))) {
  run('git', ['init', '-q'], checkout);
  run('git', ['add', '-A'], checkout);
  run('git', ['-c', 'user.email=pdstz@local', '-c', 'user.name=pdstz', 'commit', '-q', '-m', 'upstream snapshot'], checkout);
}

run('pnpm', ['install', '--frozen-lockfile'], checkout);
run('npm', ['run', 'build:lib:host'], checkout);

const built = path.join(checkout, 'apps', 'desktop', 'lib', 'main.js');
if (!fs.existsSync(built)) throw new Error(`build output missing: ${built}`);
const builtText = fs.readFileSync(built, 'utf8');
if (builtText.includes('PDSTZ_NOAUTH_STRIPPED')) throw new Error('built main.js already patched; expected pristine upstream output');
const checkFile = path.join(ROOT, '_build', `dsh-main-check-${process.pid}.mjs`);
fs.mkdirSync(path.dirname(checkFile), { recursive: true });
fs.writeFileSync(checkFile, builtText, 'utf8');
try {
  run(process.execPath, ['--check', checkFile], ROOT);
} finally {
  try { fs.unlinkSync(checkFile); } catch {}
}

fs.mkdirSync(PREBUILT_DIR, { recursive: true });
fs.copyFileSync(built, OUTPUT);
console.log(`[dsh-kernel] ok: ${OUTPUT} (${fs.statSync(OUTPUT).size} bytes, sha256=${sha256(OUTPUT)})`);
console.log('[dsh-kernel] next: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/build-pdstz.ps1');
