#!/usr/bin/env node
/**
 * build-pdstz-exe.mjs — 把 output/pdstz-stage 运行目录做成 7z SFX 单文件 EXE
 *
 * 方案沿用旧 REBUILD（见 docs/DesRedTeam-技术文档及功能实现细节.md §16.3）：
 *   7zsd_All_x64.sfx stub + sfx-config.txt + stage.7z  ->  PdsTz-Portable.exe
 * 双击后自解压到 EXE 同目录的 pdstz\ 子目录（归档内顶层目录由 pdstz-stage 重命名为 pdstz），
 * 并自动运行 pdstz\start.bat（该 bat 经 run-hidden.vbs 隐藏黑窗，再拉起便携 PG + pdstz.exe）。
 *
 * stage 由 scripts/setup-stage.ps1 生成：
 *   pdstz.exe + skills/ + configs/ + mcp-servers/ + c2/ + pg/ + config.json + start.bat
 *
 * 用法：
 *   node scripts/build-pdstz-exe.mjs
 *   node scripts/build-pdstz-exe.mjs --out I:/REA/pdstz/output/PdsTz-Portable.exe
 *   node scripts/build-pdstz-exe.mjs --stage I:/REA/pdstz/output/pdstz-stage --sfx H:/.../7zsd_All_x64.sfx
 * 选项：
 *   --stage <dir>    stage 目录（默认 <pdstz 根>/output/pdstz-stage）
 *   --out <file>     输出 EXE（默认 <pdstz 根>/output/PdsTz-Portable.exe）
 *   --sfx <file>     SFX stub（默认 <pdstz 根>/vendor/sfx/7zsd_All_x64.sfx）
 *   --7z <file>      7z.exe（默认 H:/RE_Tools/bin/7-Zip/7z.exe）
 *   --level <0-9>    压缩等级（默认 3）
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { once } from 'node:events';
import crypto from 'node:crypto';

const HERE = path.dirname(fileURLToPath(import.meta.url));
// 本脚本会放在两个位置（仓库 scripts/ 与旧 pdstz 根 scripts/），按是否存在 output/ 自动定位 pdstz 根：
//   <pdstz 根>\PdsTz\PdsTz\scripts  → 上三级
//   <pdstz 根>\scripts              → 上一级
const _up3 = path.resolve(HERE, '..', '..', '..');
const _up1 = path.resolve(HERE, '..');
const PDSTZ_ROOT = fs.existsSync(path.join(_up3, 'output')) ? _up3
  : fs.existsSync(path.join(_up1, 'output')) ? _up1
  : _up3;
const OUT_DIR = path.join(PDSTZ_ROOT, 'output');

const getValue = (name, dflt) => {
  const i = process.argv.indexOf(`--${name}`);
  return i >= 0 && process.argv[i + 1] ? process.argv[i + 1] : dflt;
};

// 默认 stage 用新重构的便携目录；输出名避开与原始 pdstz.exe 同名（旧 DRT 时代产物仍留在 output/pdstz.exe）。
const STAGE = path.resolve(getValue('stage', path.join(OUT_DIR, 'pdstz-stage')));
const OUT_EXE = path.resolve(getValue('out', path.join(OUT_DIR, 'PdsTz-Portable.exe')));
// stub 用 7zsfxmm 的 7zsd_All_x64.sfx（Installer 版，支持 RunProgram 自动运行；
// 官方 7z.sfx 是纯解压桩，不解析 RunProgram）。已落盘在 vendor/sfx/。
const SFX_STUB = path.resolve(getValue('sfx', path.join(PDSTZ_ROOT, 'assets-vendor', 'sfx', '7zsd_All_x64.sfx')));
const SEVENZ = path.resolve(getValue('7z', 'H:/RE_Tools/bin/7-Zip/7z.exe'));
const LEVEL = getValue('level', '3');
const WORK = path.join(OUT_DIR, '_sfx-build');
const ARCHIVE = path.join(WORK, 'pdstz.7z');
const CONFIG = path.join(WORK, 'sfx-config.txt');

// 归档内顶层目录名：解压到 EXE 同目录后得到 pdstz\ 子目录
const TOP_DIRNAME = 'pdstz';

function assert(cond, msg) { if (!cond) { console.error(`[pdstz-exe] ERROR: ${msg}`); process.exit(1); } }
const exists = (p) => fs.existsSync(p);

// ── 前置检查 ──
assert(exists(SEVENZ), `7z.exe not found: ${SEVENZ} (use --7z to override)`);
assert(exists(SFX_STUB), `7z.sfx stub not found: ${SFX_STUB} (use --sfx to override)`);
assert(exists(STAGE), `stage dir not found: ${STAGE} (run scripts/setup-stage.ps1 first, or pass --stage)`);
// PdsTz 形态 stage 的必备文件（旧 DRT 形态的 DesRedTeam.exe / resources/app.asar / start-pdstz.bat 不再要求）
for (const rel of ['pdstz.exe', 'start.bat', 'config.json', path.join('pg', 'bin', 'pg_ctl.exe')]) {
  assert(exists(path.join(STAGE, rel)), `stage missing ${rel}: ${STAGE}`);
}
const exeSize = fs.statSync(path.join(STAGE, 'pdstz.exe')).size;
assert(exeSize > 20 * 1024 * 1024, `stage pdstz.exe suspiciously small (${exeSize} B) — not an embedui build?`);

fs.mkdirSync(WORK, { recursive: true });
// 清理旧的中间产物（只删这两个具体文件，不做递归 wipe）
for (const f of [ARCHIVE, CONFIG]) if (exists(f)) fs.unlinkSync(f);

// ── SFX 配置：解压到 EXE 同目录的 pdstz\ 并自动运行启动器 ──
// 7zsfxmm 语法：InstallPath（不是 InstallDir）、GUIMode="2"（静默解压）、RunProgram。
// 实测 7zsfxmm 的 RunProgram/ExecuteFile 只对 .bat 生效（对 .exe 不触发），所以入口是
// start.bat；该 bat 已改为「被双击时经 run-hidden.vbs 自隐藏」，不再留黑窗。
const cfg = [
  ';!@Install@!UTF-8!',
  'Title="PdsTz (portable)"',
  'GUIMode="2"',
  'InstallPath="."',
  `RunProgram="${TOP_DIRNAME}\\\\start.bat"`,
  ';!@InstallEnd@!',
  '',
].join('\r\n');
fs.writeFileSync(CONFIG, cfg, 'utf8');
console.log(`[pdstz-exe] sfx config written: ${CONFIG}`);
console.log(`[pdstz-exe] stage=${STAGE} (${(exeSize / 1048576).toFixed(1)} MB pdstz.exe)`);

// ── 压缩：在 stage 的父目录下打包 stage 目录本身，再把归档内顶层目录改成 pdstz ──
console.log(`[pdstz-exe] compressing ${STAGE} -> ${ARCHIVE} (mx=${LEVEL}, mf=off) ...`);
// -mf=off：禁用 BCJ 等可执行过滤器。否则 7z 会对部分 PE 文件自动选用
// ARM64 BCJ 过滤器（本机 7-Zip 24.09 的默认启发式），7z.sfx stub（x86）不支持 → 双击报
// "7-Zip: Unsupported method"。纯 LZMA2 可被 stub 正常解压。
const stageBase = path.basename(STAGE);
execFileSync(SEVENZ, ['a', '-t7z', `-mx=${LEVEL}`, '-mf=off', '-y', ARCHIVE, stageBase], {
  cwd: path.dirname(STAGE),
  stdio: 'inherit',
  windowsHide: false,
});
assert(exists(ARCHIVE), 'archive was not created');
if (stageBase !== TOP_DIRNAME) {
  // 归档内顶层目录 pdstz-stage → pdstz（7z rn 会同时改目录条目与其下所有文件路径）
  console.log(`[pdstz-exe] renaming archive root: ${stageBase} -> ${TOP_DIRNAME}`);
  execFileSync(SEVENZ, ['rn', ARCHIVE, stageBase, TOP_DIRNAME], {
    cwd: WORK,
    stdio: 'inherit',
    windowsHide: false,
  });
}

// ── 合成：sfx stub + config + archive → EXE ──
async function appendTo(src, ws) {
  await new Promise((resolve, reject) => {
    const rs = fs.createReadStream(src);
    rs.on('error', reject);
    rs.pipe(ws, { end: false });
    rs.on('end', resolve);
  });
}

const ws = fs.createWriteStream(OUT_EXE);
try {
  await appendTo(SFX_STUB, ws);
  await appendTo(CONFIG, ws);
  await appendTo(ARCHIVE, ws);
} finally {
  ws.end();
}
await once(ws, 'finish');

// ── 校验 ──
const bytes = fs.statSync(OUT_EXE).size;
const sha = crypto.createHash('sha256').update(fs.readFileSync(OUT_EXE)).digest('hex');
const head = Buffer.alloc(2);
const fd = fs.openSync(OUT_EXE, 'r');
fs.readSync(fd, head, 0, 2, 0);
fs.closeSync(fd);
assert(head.toString('ascii') === 'MZ', 'output is not a PE executable (missing MZ header)');
const archiveMagic = fs.readFileSync(ARCHIVE).subarray(0, 6).toString('hex');
assert(archiveMagic === '377abcaf271c', `unexpected 7z archive magic: ${archiveMagic}`);

console.log(`[pdstz-exe] OK: ${OUT_EXE}`);
console.log(`[pdstz-exe] bytes=${bytes} (${(bytes / 1048576).toFixed(1)} MB) sha256=${sha}`);
console.log(`[pdstz-exe] stub=${path.basename(SFX_STUB)} archive=${path.basename(ARCHIVE)}`);
console.log(`[pdstz-exe] extract layout: <exe dir>\\${TOP_DIRNAME}\\start.bat`);

// 清理中间产物（逐个文件 + 空目录，不做递归删除）
for (const f of [ARCHIVE, CONFIG]) if (exists(f)) fs.unlinkSync(f);
try { fs.rmdirSync(WORK); } catch { /* 非空则保留，避免误删 */ }
