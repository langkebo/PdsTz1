#!/usr/bin/env node
/**
 * strip-vault-stage.mjs — pdstz: 清理 stage 里的 vault（加密技能库）注册与资产，
 * 并完成两处平台配置修正：
 *   1. dsh-home/profiles/desktop/cordis.patch.yml
 *      · 删除 vault-skills 的 insert 条目（不再加载 dsh-desktop-vault-skills）
 *      · 保留 mcp-workflow 同构条目并确保启用（移除 disabled: true；workflow-pipeline 已随包）
 *      · 3 处硬编码 10.10.1.157 改为 127.0.0.1（webserver 兜底 / DESREDTEAM_BASE_URL / VSHELL_URL）
 *   2. 删除 stage 中 vault 相关文件/目录：
 *      resources/vault-assets、dsh-home/vault-assets、resources/dsh-desktop-vault.patch.yml、
 *      resources/seed-credentials*.html/.cjs、resources/agent-presets/dsh-secure、
 *      dsh-home/profiles/desktop/node_modules/dsh-desktop-vault-{fs,skills}、
 *      dsh-home/logs/vault.log
 *   3. 断言：stage 内无 *.enc、无资源/技能库密文目录、cordis.patch.yml 不再含
 *      vault-skills/DSH_VAULT_、mcp-workflow 保留且未禁用。
 *
 * 用法：node strip-vault-stage.mjs [stage 目录]
 *       默认：<pdstz>/output/pdstz
 */
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const STAGE = process.argv[2] ? path.resolve(process.argv[2]) : path.join(ROOT, 'output', 'pdstz');

if (!fs.existsSync(STAGE)) {
  console.error(`[strip-vault] stage not found: ${STAGE}`);
  process.exit(2);
}

function rmTarget(p) {
  let st;
  try { st = fs.lstatSync(p); } catch { return false; }
  if (st.isSymbolicLink()) fs.unlinkSync(p);
  else fs.rmSync(p, { recursive: true, force: true });
  return true;
}

const log = [];
const cordisPath = path.join(STAGE, 'dsh-home', 'profiles', 'desktop', 'cordis.patch.yml');
if (!fs.existsSync(cordisPath)) {
  console.error(`[strip-vault] cordis.patch.yml missing: ${cordisPath}`);
  process.exit(1);
}

let cordis = fs.readFileSync(cordisPath, 'utf8');
const hasBom = cordis.charCodeAt(0) === 0xfeff;
const bom = hasBom ? '\ufeff' : '';
let body = hasBom ? cordis.slice(1) : cordis;

// 1) 删除 vault-skills 的 insert 块
const vaultBlockRe = /^- insert:\r?\n    - id: vault-skills\r?\n      name: dsh-desktop-vault-skills\r?\n      config:\r?\n        providerName: vault\r?\n        assetsDir: !!js [^\r\n]+\r?\n        seedFile: !!js [^\r\n]+\+\r?\n          '\/seed\.bin'\r?\n\r?\n/m;
if (vaultBlockRe.test(body)) {
  body = body.replace(vaultBlockRe, '');
  log.push('removed vault-skills insert block from cordis.patch.yml');
} else if (!/id: vault-skills/.test(body)) {
  log.push('vault-skills entry already absent');
} else {
  // 兜底：逐行删除 vault-skills 条目及其 config 续行
  const lines = body.split('\n');
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    if (/^\s+- id: vault-skills\s*$/.test(lines[i])) {
      i++;
      while (i < lines.length && /^\s{6,}\S/.test(lines[i])) i++;
      i--;
      log.push('removed vault-skills entry (line fallback)');
      continue;
    }
    out.push(lines[i]);
  }
  body = out.join('\n');
}

// 2) mcp-workflow：保留同构条目并确保启用（移除 disabled: true / 相关注释）
{
  const lines = body.split('\n');
  const start = lines.findIndex((l) => /^\s*- id: mcp-workflow\s*$/.test(l));
  if (start < 0) {
    console.error('[strip-vault] mcp-workflow entry missing in cordis.patch.yml');
    process.exit(1);
  }
  const baseIndent = lines[start].match(/^(\s*)/)[1].length;
  let removed = 0;
  for (let i = start + 1; i < lines.length; i++) {
    const l = lines[i];
    if (l.trim() === '') {
      // 空行：块结束（保持原样）
      break;
    }
    const ind = l.match(/^(\s*)/)[1].length;
    if (ind <= baseIndent && !l.trim().startsWith('-')) break;
    if (ind <= baseIndent) break;
    if (/^\s*disabled:\s*true\b/.test(l)) {
      lines.splice(i, 1);
      removed++;
      i--;
    }
  }
  body = lines.join('\n');
  log.push(removed > 0
    ? `mcp-workflow enabled (removed ${removed} disabled: true line)`
    : 'mcp-workflow already enabled (entry kept)');
}

// 3b) 清理提及 vault 的注释行（避免残留误导与断言噪声）
const beforeComment = body;
body = body.split('\n').filter((line) => !(/^\s*#/.test(line) && /vault/i.test(line))).join('\n');
if (body !== beforeComment) log.push('removed vault-related comment lines');

// 3) 硬编码局域网 IP -> 回环
const lanIp = ['10', '10', '1', '157'].join('.');
const lanCount = body.split(lanIp).length - 1;
if (lanCount > 0) {
  body = body.split(lanIp).join('127.0.0.1');
  log.push(`replaced ${lanCount} hardcoded LAN IP(s) with 127.0.0.1`);
}

fs.writeFileSync(cordisPath, bom + body, 'utf8');

// 4) 删除 vault 相关资产 / 插件 / 页面
const targets = [
  ['resources', 'vault-assets'],
  ['dsh-home', 'vault-assets'],
  ['resources', 'dsh-desktop-vault.patch.yml'],
  ['resources', 'seed-credentials.html'],
  ['resources', 'seed-credentials-preload.cjs'],
  ['resources', 'agent-presets', 'dsh-secure'],
  ['dsh-home', 'profiles', 'desktop', 'node_modules', 'dsh-desktop-vault-fs'],
  ['dsh-home', 'profiles', 'desktop', 'node_modules', 'dsh-desktop-vault-skills'],
  ['dsh-home', 'logs', 'vault.log']
];
for (const rel of targets) {
  const p = path.join(STAGE, ...rel);
  if (rmTarget(p)) log.push(`removed ${rel.join('/')}`);
}

// 5) 断言
const errors = [];
const cordisOut = fs.readFileSync(cordisPath, 'utf8');
for (const token of ['vault-skills', 'DSH_VAULT_', 'dsh-desktop-vault']) {
  if (cordisOut.includes(token)) errors.push(`cordis.patch.yml still contains "${token}"`);
}
const wfIdx = cordisOut.split(/\r?\n/).findIndex((l) => /^\s*- id: mcp-workflow\s*$/.test(l));
if (wfIdx < 0) {
  errors.push('mcp-workflow entry missing');
} else {
  const cl = cordisOut.split(/\r?\n/);
  const bi = cl[wfIdx].match(/^(\s*)/)[1].length;
  const block = [cl[wfIdx]];
  for (let i = wfIdx + 1; i < cl.length; i++) {
    const l = cl[i];
    if (l.trim() === '') break;
    if ((l.match(/^(\s*)/)[1].length) <= bi) break;
    block.push(l);
  }
  const blockText = block.join('\n');
  if (/disabled:\s*true/.test(blockText)) errors.push('mcp-workflow still disabled in cordis.patch.yml');
  if (!/serverName:\s*workflow-pipeline/.test(blockText)) errors.push('mcp-workflow block lost serverName: workflow-pipeline');
}
if (cordisOut.includes(lanIp)) errors.push('cordis.patch.yml still contains LAN IP');
for (const rel of targets) {
  if (fs.existsSync(path.join(STAGE, ...rel))) errors.push(`still exists: ${rel.join('/')}`);
}
// 扫描 stage 关键目录是否存在 vault 密文文件（skills.enc / preset.enc / mcp.enc）
const VAULT_ENC_NAMES = new Set(['skills.enc', 'preset.enc', 'mcp.enc']);
function findEnc(dir, acc = []) {
  let ents;
  try { ents = fs.readdirSync(dir, { withFileTypes: true }); } catch { return acc; }
  for (const e of ents) {
    const p = path.join(dir, e.name);
    if (e.isDirectory()) findEnc(p, acc);
    else if (e.isFile() && VAULT_ENC_NAMES.has(e.name.toLowerCase())) acc.push(p);
  }
  return acc;
}
const encs = [];
for (const d of ['resources', 'dsh-home', 'c2']) findEnc(path.join(STAGE, d), encs);
if (encs.length) errors.push(`vault ciphertext still present: ${encs.slice(0, 5).join(', ')}`);

if (errors.length) {
  console.error('[strip-vault] FAILED:');
  for (const e of errors) console.error('  - ' + e);
  process.exit(1);
}
for (const l of log) console.log(`[strip-vault] ${l}`);
console.log(`[strip-vault] ok: ${STAGE}`);
