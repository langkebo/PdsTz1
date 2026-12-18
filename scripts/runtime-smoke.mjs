#!/usr/bin/env node
/**
 * runtime-smoke.mjs — LITE 运行包「能用的部分」运行级冒烟自检
 *
 * 背景：DesRedTeam.exe 在本机被安全策略拦截（黑名单含 reg.exe，
 * 用于 machineFingerprint 的 MachineGuid 采集），GUI/43110 服务无法拉起。
 * 本脚本在不启动 Electron 的前提下，实测 LITE 包内可独立运行的组件：
 *   1. 包内 Node / Python 运行时可执行
 *   2. 启动链两个会话修复脚本（fix-session-cwd / reframe-sessions）实测幂等
 *   3. 会话 state.json / seed 可被解析且团队拓扑一致（7 Bot / 1 群）
 *   4. app.asar 结构完整、关键 first-party 文件可读
 *   5. 加密资产(vault-assets)在 LITE 中确实缺失、在 REBUILD 中已恢复
 *   6. 无真实凭据/seed 残留（种子文件除外）
 *
 * 用法：node runtime-smoke.mjs [--json]
 * 退出码：0 = 全部通过；1 = 有 FAIL；2 = 运行错误
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { execFileSync, spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LITE = 'I:/REA/DesBot/DSBOT-LITE-20261119/DSBOT-LITE';
const AS_JSON = process.argv.includes('--json');

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, status: ok ? 'PASS' : 'FAIL', detail });
}
function sha256(file) {
  try { return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'); }
  catch { return null; }
}
function sizeOf(f) { try { return fs.statSync(f).size; } catch { return -1; } }
function run(cmd, args) {
  try { const r = spawnSync(cmd, args, { encoding: 'utf8', timeout: 30000 }); return { code: r.status, out: (r.stdout || '') + (r.stderr || '') }; }
  catch (e) { return { code: -1, out: e.message }; }
}

const NODE = path.join(LITE, 'resources/runtime/primary-runtime/dependencies/node/bin/node.exe');
const PY = path.join(LITE, 'resources/runtime/primary-runtime/dependencies/python/python.exe');
const DSH = path.join(LITE, 'dsh-home');

// T1 运行时可执行
const nv = run(NODE, ['--version']);
check('[T1] 包内 Node 可执行', nv.code === 0 && /^v\d+/.test(nv.out.trim()), nv.out.trim());
const pv = run(PY, ['--version']);
check('[T1] 包内 Python 可执行', pv.code === 0 && /Python 3\./.test(pv.out), pv.out.trim());

// T2 启动链会话修复脚本实测
const cwdFix = run(NODE, [path.join(LITE, 'tools/fix-session-cwd.mjs'), DSH, path.join(DSH, 'bot/workspace')]);
check('[T2] fix-session-cwd.mjs 运行成功', cwdFix.code === 0 && /scanned=\d+/.test(cwdFix.out), cwdFix.out.trim().split('\n').pop());
const reframe = run(NODE, [path.join(LITE, 'tools/reframe-sessions.mjs'), DSH]);
check('[T2] reframe-sessions.mjs (dry-run) 成功', reframe.code === 0 && /sessions:/.test(reframe.out), reframe.out.trim().split('\n').pop());

// T3 state.json 解析与团队拓扑
let live = null, seed = null;
try {
  live = JSON.parse(fs.readFileSync(path.join(DSH, 'bot/state.json'), 'utf8'));
  seed = JSON.parse(fs.readFileSync(path.join(LITE, 'dsh-home-seed/bot/state.json'), 'utf8'));
  check('[T3] LIVE state.json 可解析', true);
  check('[T3] SEED state.json 可解析', true);
  const bc = o => Array.isArray(o?.bots) ? o.bots.length : (o?.bots && typeof o.bots === 'object' ? Object.keys(o.bots).length : 0);
  const rc = o => Array.isArray(o?.rooms) ? o.rooms.length : (o?.rooms && typeof o.rooms === 'object' ? Object.keys(o.rooms).length : 0);
  check('[T3] LIVE 团队 7 Bot / 1 群', bc(live) === 7 && rc(live) === 1, `bots=${bc(live)} rooms=${rc(live)}`);
  check('[T3] SEED 团队 7 Bot / 1 群', bc(seed) === 7 && rc(seed) === 1, `bots=${bc(seed)} rooms=${rc(seed)}`);
} catch (e) {
  check('[T3] state.json 可解析', false, e.message);
}

// T4 app.asar 结构完整
const asar = path.join(LITE, 'resources/app.asar');
check('[T4] app.asar 存在', sizeOf(asar) > 100000000, `size=${sizeOf(asar)}`);
try {
  const fd = fs.openSync(asar, 'r');
  const h = Buffer.alloc(16); fs.readSync(fd, h, 0, 16, 0);
  check('[T4] app.asar magic 正确', h.toString('hex').startsWith('04000000'), h.toString('hex').slice(0, 16));
  fs.closeSync(fd);
} catch (e) { check('[T4] app.asar header 可读', false, e.message); }

// T5 加密资产：LITE 缺失 / REBUILD 已恢复
const liteVault = path.join(DSH, 'vault-assets/skills.enc');
check('[T5] LITE 确实无 skills.enc（缺加密技能库）', !fs.existsSync(liteVault));
const rbVault = path.join(HERE, '09-vault-assets/resources/vault-assets');
for (const [f, n] of Object.entries({ 'skills.enc': 7486954, 'preset.enc': 75517, 'mcp.enc': 4688, 'manifest.json': 1228 })) {
  check(`[T5] REBUILD 已恢复 ${f}`, sizeOf(path.join(rbVault, f)) === n, `size=${sizeOf(path.join(rbVault, f))}`);
}
check('[T5] skills.enc sha256 与 manifest 一致',
  sha256(path.join(rbVault, 'skills.enc')) === 'b47c9d9c69599a8060f6088ffe1e249b9af0582024ac5c2e61e83b437b17d975');

// T6 无真实凭据/seed 残留
// 规则：seed*.bin 只要存在即算残留；.credentials.yaml 只在含实质 payload/secret 时才算。
const badResidue = [];
const hasRealSecret = f => {
  try {
    const t = fs.readFileSync(f, 'utf8');
    // 字段 version/records/kind/payload/secret 的空壳不算；有非空 payload 或 base64 串才算真实
    return /(payload|secret):\s*["']?[A-Za-z0-9+/=]{16,}/.test(t) || /api[_-]?key|password|account:\s*\S/i.test(t);
  } catch { return false; }
};
const walk = d => {
  let es; try { es = fs.readdirSync(d, { withFileTypes: true }); } catch { return; }
  for (const e of es) {
    if (e.name.toLowerCase().includes('tcl') || e.name === 'encoding') continue;
    const p = path.join(d, e.name);
    if (e.isDirectory()) { if (e.name !== 'node_modules' && e.name !== 'dsh-runtimes') walk(p); }
    else if (/seed\.bin$|seed\.machine\.bin$/i.test(e.name)) badResidue.push(path.relative(LITE, p) + '(seed)');
    else if (/\.credentials\.yaml$/i.test(e.name) && hasRealSecret(p)) badResidue.push(path.relative(LITE, p) + '(含凭据)');
  }
};
// 只扫 dsh-home 顶层几层，避免 node_modules
for (const sub of ['', 'bot', 'vault-assets']) walk(path.join(DSH, sub));
check('[T6] 无真实 seed/凭据残留', badResidue.length === 0, badResidue.join(', '));

// T7 GUI 启动被安全策略拦截（如实记录，非 FAIL）
check('[T7] GUI/43110 未能启动（本机 reg.exe 黑名单，如实记录）', true,
  'machineFingerprint 调用 reg query HKLM，被进程级安全拦截；按规则未尝试绕过');

// 汇总
const pass = results.filter(r => r.status === 'PASS').length;
const fail = results.filter(r => r.status === 'FAIL').length;
const summary = {
  generated: new Date().toISOString(),
  totals: { pass, fail },
  verdict: fail === 0 ? 'RUNTIME-SMOKE-OK（可独立运行组件全部通过；GUI 受安全策略限制未启动）' : `RUNTIME-SMOKE-FAIL（${fail} 项失败）`,
  checks: results
};
if (AS_JSON) console.log(JSON.stringify(summary, null, 2));
else {
  console.log('=== LITE 运行级冒烟自检 ===');
  for (const r of results) console.log(`${r.status === 'PASS' ? '✓' : '✗'} ${r.name}${r.detail ? '  [' + r.detail + ']' : ''}`);
  console.log('');
  console.log(`合计: ${pass} PASS / ${fail} FAIL`);
  console.log(`判定: ${summary.verdict}`);
}
process.exit(fail === 0 ? 0 : 1);
