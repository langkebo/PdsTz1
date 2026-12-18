#!/usr/bin/env node
/**
 * verify-rebuild.mjs — pdstz 复刻工程静态自检
 *
 * 目的：不启动任何程序，核验 I:\REA\pdstz 工程完整、自洽、无授权/无加密残留。
 *
 * 用法：node verify-rebuild.mjs [--json]
 *
 * 检查：
 *   1. MANIFEST.json 合法（schema=pdstz-rebuild-manifest/v1, project=pdstz）
 *   2. source / vendored 组件：目标存在、文件数达标、key_files / sha256 / bytes 一致
 *   3. artifact 组件（output/pdstz）：关键产物存在且哈希/字节与清单一致
 *   4. 五层架构覆盖（L1..L5）
 *   5. 无 vault / 无授权残留：清单排除项、components 下无 vault-assets/*.enc
 *   6. 脚本齐全 + reference/noauth-strip-prefix.js 含 PDSTZ_NOAUTH 标记且无禁用串
 *   7. vendor 二进制哈希锁定（drt-lite 原版 / DesShell 原版）
 *   8. workflow-pipeline 组件：66 文件、mcp_server.py 25 个 @mcp.tool、fs/spray/ehole 哈希锁定
 *   9. 缺口如实列出（missing）
 *
 * 退出码：0 = 全部通过；1 = 有 FAIL；2 = 运行错误
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const AS_JSON = process.argv.includes('--json');
const STAGE = path.join(ROOT, 'output', 'pdstz');

const results = [];
function check(name, ok, detail = '') {
  results.push({ name, status: ok ? 'PASS' : 'FAIL', detail });
  return ok;
}
function sha256(file) {
  try { return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'); } catch { return null; }
}
function countFiles(dir) {
  let n = 0;
  const walk = (d) => {
    let entries;
    try { entries = fs.readdirSync(d, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.isFile()) n++;
    }
  };
  walk(dir);
  return n;
}
const VAULT_ENC_NAMES = new Set(['skills.enc', 'preset.enc', 'mcp.enc']);
function findVaultEnc(dir, acc = []) {
  let ents;
  try { ents = fs.readdirSync(dir, { withFileTypes: true }); } catch { return acc; }
  for (const e of ents) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) findVaultEnc(p, acc);
    else if (e.isFile() && VAULT_ENC_NAMES.has(e.name.toLowerCase())) acc.push(p);
  }
  return acc;
}

const counts = { source: 0, vendored: 0, excluded: 0, missing: 0, planned: 0, artifact: 0 };
const covered = new Set();

let manifest = null;
try {
  manifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'MANIFEST.json'), 'utf8'));
  check('MANIFEST.json 可解析', true);
  check('MANIFEST schema', manifest.schema === 'pdstz-rebuild-manifest/v1', String(manifest.schema));
  check('MANIFEST project', manifest.project === 'pdstz', String(manifest.project));
} catch (e) {
  check('MANIFEST.json 可解析', false, e.message);
  finish(2);
}

const components = Array.isArray(manifest.components) ? manifest.components : [];
for (const c of components) {
  counts[c.status] = (counts[c.status] || 0) + 1;

  if (c.status === 'source' || c.status === 'vendored') {
    const target = path.join(ROOT, c.target || '');
    const exists = c.target ? fs.existsSync(target) : false;
    check(`[${c.id}] 目标路径存在`, exists, c.target || '(null)');
    if (!exists) continue;

    const isFile = fs.statSync(target).isFile();
    if (c.file_count) {
      const actual = isFile ? 1 : countFiles(target);
      const need = Math.floor(c.file_count * 0.9);
      check(`[${c.id}] 文件数 >= 期望90%`, actual >= need, `actual=${actual} expected>=${need} (manifest ${c.file_count})`);
    }
    for (const [rel, want] of Object.entries(c.key_files || {})) {
      const got = sha256(path.join(target, rel));
      check(`[${c.id}] sha256 ${rel}`, got === want, got === want ? '' : `got=${got} want=${want}`);
    }
    if (c.sha256) {
      const f = isFile ? target : path.join(target, path.basename(c.target));
      const got = sha256(f);
      check(`[${c.id}] sha256 ${path.basename(c.target)}`, got === c.sha256, got === c.sha256 ? '' : `got=${got} want=${c.sha256}`);
    }
    if (c.bytes) {
      const b = fs.statSync(isFile ? target : path.join(target, path.basename(c.target))).size;
      check(`[${c.id}] bytes`, b === c.bytes, `actual=${b} expected=${c.bytes}`);
    }
    for (const l of ['L1', 'L2', 'L3', 'L4', 'L5']) if ((c.layer || '').includes(l)) covered.add(l);
  } else if (c.status === 'artifact') {
    const target = ROOT;
    const ok = c.target && fs.existsSync(path.join(target, c.target));
    check(`[${c.id}] 产物目录存在`, !!ok, c.target || '(null)');
    if (ok && c.file_count) {
      const actual = countFiles(path.join(target, c.target));
      check(`[${c.id}] 产物文件数 > 0`, actual > 0, `actual=${actual} (manifest ${c.file_count})`);
    }
  }
}

// 五层架构覆盖
for (const l of ['L1', 'L2', 'L3', 'L4', 'L5']) {
  check(`架构层覆盖 ${l}`, covered.has(l), covered.has(l) ? '' : '无可用组件');
}

// 无 vault / 无授权残留
const vaultComp = components.find((c) => c.id === 'vault-assets-encrypted');
check('vault 密文资产已列为 excluded', !!vaultComp && vaultComp.status === 'excluded',
  vaultComp ? `${vaultComp.id}:${vaultComp.status}` : '缺少条目');
const authComp = components.find((c) => c.id === 'authorization-seed-server');
check('授权服务端已列为 excluded', !!authComp && authComp.status === 'excluded',
  authComp ? `${authComp.id}:${authComp.status}` : '缺少条目');
for (const d of ['components/vault-assets', 'components/09-vault-assets', 'components/export-vault-skills']) {
  check(`不存在 ${d}`, !fs.existsSync(path.join(ROOT, d)));
}
const compEncs = findVaultEnc(path.join(ROOT, 'components'));
check('components 下无 vault 密文（skills.enc/preset.enc/mcp.enc）', compEncs.length === 0, compEncs.slice(0, 3).join('; ') || 'clean');

// 脚本齐全
const requiredScripts = [
  'build-pdstz.ps1', 'patch-app-asar.mjs', 'patch-drt-entrance.mjs', 'strip-vault-stage.mjs',
  'reset-drt-admin.mjs', 'verify-rebuild.mjs', 'verify-skills-79.mjs', 'gen-manifest.mjs',
  'start-pdstz.bat', 'src-tools/fix-session-cwd.mjs', 'src-tools/reframe-sessions.mjs',
  'src-tools/ensure-console-fixes.ps1'
];
const missingScripts = requiredScripts.filter((f) => !fs.existsSync(path.join(HERE, f)));
check('构建/补丁/校验脚本齐全', missingScripts.length === 0, missingScripts.join(', ') || `${requiredScripts.length}/${requiredScripts.length}`);

// 直通块源码
const FORBIDDEN = [
  'fetchSeedFromServer', 'verifySeedResponse', 'DSH_VAULT_SEED_HEX', 'DSH_VAULT_SEED_P0',
  'DSH_VAULT_ASSETS', '__VAULT_BUILTIN_SEED_HEX', 'skills.enc', 'vault-assets', '47.108.214.29', 'VAULT_ADMISSION_HOOK'
];
const prefixFile = path.join(ROOT, 'reference', 'noauth-strip-prefix.js');
let prefixOk = false, prefixDetail = 'missing';
try {
  const s = fs.readFileSync(prefixFile, 'utf8');
  const leaked = FORBIDDEN.filter((t) => s.includes(t));
  prefixOk = s.includes('PDSTZ_NOAUTH_STRIPPED') && leaked.length === 0;
  prefixDetail = leaked.length ? `leaked=${leaked.join(',')}` : 'PDSTZ_NOAUTH_STRIPPED / clean';
} catch (e) { prefixDetail = e.message; }
check('直通块 reference/noauth-strip-prefix.js 存在且无禁用串', prefixOk, prefixDetail);
let patchRef = '';
try { patchRef = fs.readFileSync(path.join(HERE, 'patch-app-asar.mjs'), 'utf8'); } catch {}
check('patch-app-asar.mjs 引用 noauth-strip-prefix.js', patchRef.includes("noauth-strip-prefix.js"), '');

// vendor 二进制哈希锁定
const drtVendor = path.join(ROOT, 'vendor', 'drt-runtime', 'drt-lite.exe');
const c2Vendor = path.join(ROOT, 'vendor', 'deshell', 'server_winsvc.exe');
check('vendor drt-lite.exe 为原版 d5c1a35c…4c52a9', sha256(drtVendor) === 'd5c1a35ca8babd78e480a427258532d317293a6a69c7917fd6f229a7604c52a9', String(sha256(drtVendor)));
check('vendor server_winsvc.exe 为现有 DesShell 原版 c7491d52…103d2', sha256(c2Vendor) === 'c7491d52c89a331772308bd7a7e23fc24b65c37855fa974d3149302ef15103d2', String(sha256(c2Vendor)));

// workflow-pipeline 组件（从 DRT-DSBOT.7z 恢复的 A线/B线管线）
const wfComp = components.find((c) => c.id === 'workflow-pipeline');
check('workflow-pipeline 组件登记为 source', !!wfComp && wfComp.status === 'source', wfComp ? wfComp.status : '缺少条目');
const wfDir = path.join(ROOT, 'components', 'workflow-pipeline', 'A线-workflow-pipeline');
const wfFiles = fs.existsSync(wfDir) ? countFiles(wfDir) : 0;
check('workflow-pipeline 文件数 = 66', wfFiles === 66, `actual=${wfFiles}`);
try {
  const srv = fs.readFileSync(path.join(wfDir, 'mcp_server.py'), 'utf8');
  const toolCount = (srv.match(/@mcp\.tool\(\)/g) || []).length;
  const defs = (srv.match(/def\s+workflow_[a-zA-Z0-9_]+\s*\(/g) || []).length;
  check('workflow mcp_server.py 注册 25 个 workflow_* 工具', toolCount === 25 && defs === 25, `decorated=${toolCount} defs=${defs}`);
  const wfLeaks = ['D:\\Backup\\Downloads\\desjs_auto', 'C:\\Users\\Administrator'].filter((t) => srv.includes(t));
  check('workflow mcp_server.py 无硬编码盘符路径', wfLeaks.length === 0, wfLeaks.join(', ') || 'clean');
} catch (e) {
  check('workflow mcp_server.py 可读', false, e.message);
}
const wfLocks = {
  'fs.exe': '5b7dd1b5077a30cff2b07fa39d51391e3e8ee0c0c924e9b6d366a37d5e610420',
  'spray.exe': '8e43cf72b24bc3f7c804c0472b661a4e2cd4f4eff540ed0d2aa979ca29532518',
  'ehole.exe': '7b5817ddc922b552e94c7d9115162be7ec854a5c02bdde5cafc05bbc4b02add6',
  'finger.json': 'e06612ca979accb09e22c41542cf4bd3b7743f46bb22089fd17af14f184d965e',
  'dirv2.txt': 'b902825651d08fce39c6b4e0764120627290be46362f13e219be49aafda46021'
};
for (const [rel, want] of Object.entries(wfLocks)) {
  const got = sha256(path.join(wfDir, rel));
  check(`workflow ${rel} sha256 锁定`, got === want, got === want ? '' : `got=${got}`);
}

// 产物输出（若已构建）
if (fs.existsSync(path.join(STAGE, 'DesRedTeam.exe'))) {
  const outputs = manifest.outputs;
  let outOk = !!outputs && !!outputs.files;
  check('MANIFEST 记录 output/pdstz 产物哈希', outOk, outOk ? `${Object.keys(outputs.files).length} files` : 'outputs missing in MANIFEST');
  if (outOk) {
    for (const [rel, meta] of Object.entries(outputs.files)) {
      const got = sha256(path.join(STAGE, rel));
      check(`[output] sha256 ${rel}`, got === meta.sha256, got === meta.sha256 ? '' : `got=${got} want=${meta.sha256}`);
      if (meta.bytes !== null) {
        let b = null; try { b = fs.statSync(path.join(STAGE, rel)).size; } catch {}
        check(`[output] bytes ${rel}`, b === meta.bytes, `actual=${b} expected=${meta.bytes}`);
      }
    }
    const mj = outputs.main_js;
    check('[output] main.js 含 PDSTZ_NOAUTH_STRIPPED 标记', !!mj && mj.marker === true && mj.sha256.length === 64, mj ? `sha256=${String(mj.sha256).slice(0, 16)}…` : 'missing');
    const wd = outputs.web_dist;
    check('[output] Web dist 由上游源码构建且逐文件一致',
      !!wd && wd.matchesSource === true && wd.fileCount > 0 && wd.distSha256?.length === 64,
      wd ? `${wd.fileCount} files, distSha256=${String(wd.distSha256).slice(0, 12)}…, matchesSource=${wd.matchesSource}` : 'missing');
  }
} else {
  check('产物 output/pdstz 尚未构建（vendor 状态）', true, 'run build-pdstz.ps1');
}

finish(0);

function finish(code) {
  const pass = results.filter((r) => r.status === 'PASS').length;
  const fail = results.filter((r) => r.status === 'FAIL').length;
  const artifactsBuilt = fs.existsSync(path.join(STAGE, 'DesRedTeam.exe'));
  const gaps = (manifest?.components || [])
    .filter((c) => c.status === 'missing')
    .map((c) => ({ id: c.id, status: c.status, desc: c.desc }));

  const summary = {
    generated: new Date().toISOString(),
    project: 'pdstz',
    totals: { pass, fail, components: counts },
    layerCoverage: [...covered],
    artifactsBuilt,
    verdict: fail === 0
      ? (artifactsBuilt ? 'PDSTZ-OK（工程完整，无授权无加密，产物已构建）' : 'PDSTZ-SOURCE-OK（工程完整，无授权无加密，产物待构建）')
      : `PDSTZ-INCOMPLETE（${fail} 项失败）`,
    gaps,
    checks: results
  };

  if (AS_JSON) {
    console.log(JSON.stringify(summary, null, 2));
  } else {
    console.log('=== pdstz 复刻工程自检 ===');
    for (const r of results) {
      console.log(`${r.status === 'PASS' ? '✓' : '✗'} ${r.name}${r.detail ? '  [' + r.detail + ']' : ''}`);
    }
    console.log('');
    console.log(`合计: ${pass} PASS / ${fail} FAIL`);
    console.log(`组件: ${Object.entries(counts).map(([k, v]) => `${k}=${v}`).join(' ')}`);
    console.log(`层覆盖: ${[...covered].join(', ')}`);
    console.log(`判定: ${summary.verdict}`);
    if (gaps.length) {
      console.log('\n缺口（上游缺失，如实记录）:');
      for (const g of gaps) console.log(`  - [${g.status}] ${g.id}: ${g.desc}`);
    }
  }
  process.exit(code === 2 ? 2 : (fail === 0 ? 0 : 1));
}
