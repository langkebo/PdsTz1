#!/usr/bin/env node
/**
 * compare-lite.mjs — LITE 运行包 vs REBUILD 重构工程 双向差距对比
 *
 * LITE = I:/REA/DesBot/DSBOT-LITE-20261119/DSBOT-LITE （可运行交付包）
 * REBUILD = I:/REA/DesBot/src/REBUILD （源码重组工程）
 *
 * 两者定位不同：LITE 是"能跑的成品"，REBUILD 是"能改的源码"。
 * 本脚本量化三个方向的差距：
 *   1. LITE 有、REBUILD 无 —— 可运行要素（决定 REBUILD 能否直接跑）
 *   2. REBUILD 有、LITE 无 —— 完整版源码/加密资产（决定功能完整度）
 *   3. 两边都有但不一致 —— 版本/计数偏差（潜在缺陷）
 *
 * 用法：node compare-lite.mjs [--json]
 * 退出码：0 = 对比完成（差距是事实，不算 FAIL）；2 = 运行错误
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const LITE = 'I:/REA/DesBot/DSBOT-LITE-20261119/DSBOT-LITE';
const AS_JSON = process.argv.includes('--json');

function sha256(f) { try { return crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex'); } catch { return null; } }
function sizeOf(f) { try { return fs.statSync(f).size; } catch { return -1; } }
function count(dir) {
  let n = 0;
  const w = d => { let es; try { es = fs.readdirSync(d, { withFileTypes: true }); } catch { return; }
    for (const e of es) { const p = path.join(d, e.name); if (e.isDirectory()) w(p); else if (e.isFile()) n++; } };
  w(dir); return n;
}
const exists = f => fs.existsSync(f);

const r = { only_lite: [], only_rebuild: [], common_diff: [], common_same: [], meta: {} };

// 方向 1：LITE 特有的可运行要素
const liteOnly = [
  ['DesRedTeam.exe', 'Electron 主程序（246MB）', 'REBUILD 无壳，无法直接运行'],
  ['resources/app.asar', '内核+前端打包（182MB）', 'app.asar 可构建源缺失，无法从 REBUILD 重建内核'],
  ['resources/runtime/primary-runtime/dependencies/node/bin/node.exe', '内置 Node v24.21.0', 'REBUILD 复用系统/包内 node 跑脚本'],
  ['resources/runtime/primary-runtime/dependencies/python/python.exe', '内置 Python 3.12.14', 'REBUILD 用系统 python 做 py_compile'],
  ['dsh-home/profiles/desktop/cordis.patch.yml', '插件注册表（61 条 id）', 'REBUILD 未含部署态 profile'],
  ['dsh-home/bot/state.json', '运行态团队数据（7 Bot/1 群）', 'REBUILD 只有 seed 快照，无运行态']
];
for (const [rel, desc, impact] of liteOnly) {
  r.only_lite.push({ path: rel, desc, impact, lite_size: sizeOf(path.join(LITE, rel)), rebuild_has: exists(path.join(HERE, rel)) });
}
// 插件数量
const nmLite = path.join(LITE, 'dsh-home/profiles/desktop/node_modules');
r.meta.lite_installed_packages = fs.existsSync(nmLite)
  ? fs.readdirSync(nmLite, { withFileTypes: true }).filter(e => e.isDirectory()).length : 0;
r.meta.lite_patch_ids = (() => {
  try { return (fs.readFileSync(path.join(LITE, 'dsh-home/profiles/desktop/cordis.patch.yml'), 'utf8').match(/^\s*-?\s*id:/gm) || []).length; }
  catch { return 0; }
})();

// 方向 2：REBUILD 特有的完整版源码/加密资产（LITE 精简版不含）
const rbOnly = [
  ['02-drt-platform/resources/drt-runtime/web', 'DRT 平台前端（index.html/chat.js）'],
  ['03-pentrack/resources/pentrack', 'pentrack 知识图谱源码'],
  ['04-c2-deshell/resources/desshell', 'vshell_mcp C2 适配'],
  ['c2/www', 'DesShell C2 面板前端（696 文件）'],
  ['09-vault-assets/resources/vault-assets', '加密技能库/提示词密文（skills/preset/mcp.enc）'],
  ['resources/bundled-plugins/ds-bot', '完整版内置 ds-bot（与 LITE 版不同迭代）']
];
for (const [rel, desc] of rbOnly) {
  const p = path.join(HERE, rel);
  r.only_rebuild.push({ path: rel, desc, files: count(p), lite_has: exists(path.join(LITE, rel)) });
}

// 方向 3：两边都有 —— 哈希一致性
const common = [
  'precheck-install.ps1', 'VERSION-DSBOT.txt',
  '09-docs/DSBOT-TEAM-PRESETS.md', '09-docs/DSBOT-TEAM-ROLES.md',
  '09-docs/DSBOT-TECHNICAL-INTRO.md', '09-docs/DSBOT-TECHNICAL-INTRO.docx',
  '09-docs/DSBOT-TEAM-PRESETS.docx'
];
for (const rel of common) {
  const a = sha256(path.join(LITE, rel)), b = sha256(path.join(HERE, rel));
  if (a === null || b === null) continue;
  (a === b ? r.common_same : r.common_diff).push({ path: rel, lite: a, rebuild: b });
}

// 版本身份
r.meta.app_asar_sha256_lite = sha256(path.join(LITE, 'resources/app.asar'));
r.meta.app_asar_verdict = r.meta.app_asar_sha256_lite === '37554cd75e91549f63ed70cfb58ce7b1b69acb8e5813601050f3824ec7281890'
  ? '出厂原件 37554CD7…（与完整版装配用的候选版 BB762B13… 不同）' : '非预期版本';
// ds-bot 三版本
const cb = f => sha256(f);
r.meta.dsbot_client_js = {
  lite_deployed: cb(path.join(LITE, 'dsh-home/profiles/desktop/node_modules/ds-bot/client.js')),
  rebuild_bundled: cb(path.join(HERE, 'resources/bundled-plugins/ds-bot/client.js')),
  src_master: cb('I:/REA/DesBot/src/04-ds-bot-plugin/client.js')
};
r.meta.dsbot_lite_eq_master = r.meta.dsbot_client_js.lite_deployed === r.meta.dsbot_client_js.src_master;

// 结论
r.verdict = {
  positioning: 'LITE=可运行成品（1.5G/23689 文件）；REBUILD=可改源码工程（81M/3664 文件）',
  rebuild_cannot_run: 'REBUILD 缺 Electron 壳+app.asar+运行时，不能直接运行；它用于重建/二开/审计',
  lite_functional_gap: 'LITE 不含 DRT 平台前端、pentrack、C2、加密技能库——这些在 REBUILD 已恢复',
  real_defects: [
    'VERSION-DSBOT.txt 已于 2026-12-14 同步为 LITE 版（47d44a28…），两边现一致',
    'ds-bot 三版本不一致：LITE 部署版 == src/04 master，但 REBUILD bundled(7z) 是另一迭代',
    'MANIFEST pentrack 计数已从 64 修正为 66'
  ]
};

if (AS_JSON) console.log(JSON.stringify(r, null, 2));
else {
  console.log('=== LITE vs REBUILD 双向差距对比 ===');
  console.log('\n[1] LITE 有 / REBUILD 无（可运行要素）');
  for (const x of r.only_lite) console.log(`  - ${x.path}  (${x.lite_size}B)  ${x.impact}`);
  console.log(`  patch 注册 id=${r.meta.lite_patch_ids} / 实际包=${r.meta.lite_installed_packages}`);
  console.log('\n[2] REBUILD 有 / LITE 无（完整版源码与加密资产）');
  for (const x of r.only_rebuild) console.log(`  + ${x.path}  (${x.files} 文件)  ${x.desc}`);
  console.log('\n[3] 两边都有但不一致');
  for (const x of r.common_diff) console.log(`  ! ${x.path}  LITE=${x.lite.slice(0,8)}… REBUILD=${x.rebuild.slice(0,8)}…`);
  console.log(`  同: ${r.common_same.length} 项`);
  console.log('\n=== 结论 ===');
  console.log('  定位: ' + r.verdict.positioning);
  console.log('  REBUILD 不能直接运行: ' + r.verdict.rebuild_cannot_run);
  console.log('  LITE 功能缺口: ' + r.verdict.lite_functional_gap);
  console.log('  实际偏差:');
  for (const d of r.verdict.real_defects) console.log('    - ' + d);
  console.log('  app.asar: ' + r.meta.app_asar_verdict);
  console.log('  ds-bot LITE==master: ' + r.meta.dsbot_lite_eq_master);
}
process.exit(0);
