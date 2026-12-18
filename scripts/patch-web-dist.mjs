#!/usr/bin/env node
/**
 * patch-web-dist.mjs — pdstz P9: 把源码重建的 Web 前端 dist 写入 app.asar
 *
 * 用法：
 *   node scripts/patch-web-dist.mjs [app.asar] --dist=<prebuilt/web-frontend-dist>
 *
 * 只替换 asar 内 dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist 子树；
 * 其余 packed 条目字节原样搬运，重算 offset / size / integrity。幂等：
 * 若 asar 内 dist 与目标目录逐文件哈希一致，直接退出 0。
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const ASAR = process.argv[2]
  ? path.resolve(process.argv[2])
  : path.join(ROOT, 'output', 'pdstz', 'resources', 'app.asar');
const DIST_FLAG = '--dist=';
const distArg = process.argv.find((a) => a.startsWith(DIST_FLAG));
const DIST = distArg
  ? path.resolve(distArg.slice(DIST_FLAG.length))
  : path.join(ROOT, 'components', 'dsh-kernel-source', 'prebuilt', 'web-frontend-dist');
const TARGET = 'dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist';

const sha256hex = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
const align4 = (n) => (n + 3) & ~3;
const FORBIDDEN = [
  'fetchSeedFromServer', 'verifySeedResponse', 'DSH_VAULT_SEED_HEX',
  'DSH_VAULT_SEED_P0', 'DSH_VAULT_ASSETS', 'VAULT_ADMISSION',
  'skills.enc', 'vault-assets', '47.108.214.29',
  'admin123', 'Wsn!7Qm2Rt9Lx4'
];

if (!fs.existsSync(ASAR)) throw new Error(`app.asar not found: ${ASAR}`);
if (!fs.existsSync(path.join(DIST, 'index.html'))) throw new Error(`dist index.html not found: ${DIST}`);

const src = fs.readFileSync(ASAR);
const headerPickle = src.readUInt32LE(4);
const jsonLen = src.readUInt32LE(12);
const header = JSON.parse(src.subarray(16, 16 + jsonLen).toString('utf8'));
const base = 8 + headerPickle;

// 定位目标目录及其父节点（asar 里是 dsh 下的 @deepseek-ai/dsh-web-frontend/dist）
const segs = TARGET.split('/');
let parent = header;
for (const seg of segs.slice(0, -1)) {
  if (!parent.files || !parent.files[seg]) throw new Error(`asar entry missing: ${segs.slice(0, segs.indexOf(seg) + 1).join('/')}`);
  parent = parent.files[seg];
}
const oldDistNode = parent.files[segs.at(-1)];
if (!oldDistNode || !oldDistNode.files) throw new Error(`asar dist node is not a directory: ${TARGET}`);

// 读取旧 dist 的逐文件 SHA256（按相对路径排序）
function digestNode(node, readBytes, prefix = '') {
  const out = [];
  (function walk(n, rel) {
    for (const key of Object.keys(n.files ?? {}).sort()) {
      const child = n.files[key];
      const p = rel ? `${rel}/${key}` : key;
      if (child.files) walk(child, p);
      else out.push(`${p}\t${sha256hex(readBytes(child))}\n`);
    }
  })(node, prefix);
  return sha256hex(Buffer.from(out.join(''), 'utf8'));
}
const readOld = (node) => src.subarray(base + Number(node.offset), base + Number(node.offset) + Number(node.size));
const oldDigest = digestNode(oldDistNode, readOld);

// 从本地 dist 构造 asar 节点，并记录 node → Buffer 替换映射
const replacements = new Map();
const localBytes = [];
function buildNode(dir, rel = '') {
  const files = {};
  for (const ent of fs.readdirSync(dir, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name))) {
    if (ent.name.startsWith('.')) continue;
    const p = rel ? `${rel}/${ent.name}` : ent.name;
    if (p === 'preview' || p === 'preview.html' || p.endsWith('.map')) continue;
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      files[ent.name] = buildNode(full, p);
    } else if (ent.isFile()) {
      const buf = fs.readFileSync(full);
      const node = {
        size: String(buf.length),
        integrity: { algorithm: 'SHA256', hash: sha256hex(buf), blockSize: 4194304 }
      };
      files[ent.name] = node;
      replacements.set(node, buf);
      localBytes.push(`${p}\t${sha256hex(buf)}\n`);
    }
  }
  return { files };
}
const newDistNode = buildNode(DIST);
const newDigest = sha256hex(Buffer.from(localBytes.sort().join(''), 'utf8'));
if (oldDigest === newDigest) {
  console.log(`[patch-web-dist] already up to date (${TARGET}, distSha256=${oldDigest})`);
  process.exit(0);
}

parent.files[segs.at(-1)] = newDistNode;

// 收集全部 packed 条目（新 dist 文件已在 header 里）；逐条决定写入来源
const entries = [];
(function collect(node) {
  if (!node || typeof node !== 'object') return;
  if (node.files) { for (const key of Object.keys(node.files)) collect(node.files[key]); return; }
  if (node.link !== undefined || node.unpacked === true) return;
  entries.push(node);
})(header);

let cursor = 0;
const plan = entries.map((node) => {
  const buf = replacements.get(node);
  if (buf) {
    node.offset = String(cursor);
    cursor += buf.length;
    return { node, buf, oldOffset: -1, oldSize: buf.length };
  }
  const oldOffset = Number(node.offset);
  const oldSize = Number(node.size);
  node.offset = String(cursor);
  cursor += oldSize;
  return { node, buf: null, oldOffset, oldSize };
});

const json = Buffer.from(JSON.stringify(header), 'utf8');
const payload = align4(4 + json.length);
const prefix = Buffer.alloc(16);
prefix.writeUInt32LE(4, 0);
prefix.writeUInt32LE(payload + 4, 4);
prefix.writeUInt32LE(payload, 8);
prefix.writeUInt32LE(json.length, 12);
const pad = Buffer.alloc(payload - 4 - json.length);

const outPath = `${ASAR}.new`;
const fd = fs.openSync(outPath, 'w');
try {
  fs.writeSync(fd, prefix);
  fs.writeSync(fd, json);
  if (pad.length) fs.writeSync(fd, pad);
  for (const item of plan) {
    if (item.buf) fs.writeSync(fd, item.buf);
    else fs.writeSync(fd, src, base + item.oldOffset, item.oldSize);
  }
} finally { fs.closeSync(fd); }

// 自检：roundtrip / 哈希 / 标记 / 未改条目字节一致 / 总大小与条目数
const out = fs.readFileSync(outPath);
const oPickle = out.readUInt32LE(4);
const oJsonLen = out.readUInt32LE(12);
const oHeader = JSON.parse(out.subarray(16, 16 + oJsonLen).toString('utf8'));
const oBase = 8 + oPickle;
const readOut = (node) => out.subarray(oBase + Number(node.offset), oBase + Number(node.offset) + Number(node.size));

let oParent = oHeader;
for (const seg of segs.slice(0, -1)) oParent = oParent.files[seg];
const oDist = oParent.files[segs.at(-1)];
if (!oDist.files) throw new Error('verify failed: dist node missing after repack');
if (digestNode(oDist, readOut) !== newDigest) throw new Error('verify failed: dist digest mismatch');

const indexHtml = readOut(oDist.files['index.html']).toString('utf8');
if (!indexHtml.includes('<title>DeepSeek Harness</title>')) throw new Error('verify failed: Web title changed');
if (!/<script type="module"[^>]*src="\.\/assets\/index-[\w-]+\.js"/.test(indexHtml)) {
  throw new Error('verify failed: module entry missing');
}
let checked = 0;
(function checkTokens(node) {
  for (const child of Object.values(node.files ?? {})) {
    if (child.files) { checkTokens(child); continue; }
    const name = Object.keys(node.files).find((k) => node.files[k] === child) ?? '';
    if (!/\.(js|css|html|json|webmanifest|svg)$/i.test(name)) continue;
    const text = readOut(child).toString('utf8');
    for (const token of FORBIDDEN) if (text.includes(token)) throw new Error(`verify failed: forbidden token ${token} in ${name}`);
    checked++;
  }
})(oDist);

let sampled = 0;
for (const item of plan) {
  if (item.buf || item.oldSize < 2000) continue;
  if (sampled >= 5) break;
  const a = out.subarray(oBase + Number(item.node.offset), oBase + Number(item.node.offset) + item.oldSize);
  const b = src.subarray(base + item.oldOffset, base + item.oldOffset + item.oldSize);
  if (!a.equals(b)) throw new Error(`verify failed: untouched entry changed at old offset ${item.oldOffset}`);
  sampled++;
}
let count = 0, total = 0;
(function countNodes(node) {
  if (!node || typeof node !== 'object') return;
  if (node.files) { for (const v of Object.values(node.files)) countNodes(v); return; }
  if (node.link !== undefined || node.unpacked === true) return;
  count++; total += Number(node.size);
})(oHeader);
if (out.length !== oBase + total) throw new Error(`verify failed: size mismatch out=${out.length} expect=${oBase + total}`);
if (count !== entries.length) throw new Error('verify failed: packed entry count changed');

fs.renameSync(outPath, ASAR);
console.log(`[patch-web-dist] ok: ${ASAR} (${out.length} bytes, ${count} packed entries, distSha256=${newDigest}, ${checked} text files checked)`);
