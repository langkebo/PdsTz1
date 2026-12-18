#!/usr/bin/env node
/**
 * gen-manifest.mjs — 生成/刷新 pdstz MANIFEST.json
 *
 * 动态计算：各 source/vendored 组件的 file_count、key_files、sha256/bytes；
 *           若 output/pdstz 已构建，追加产物条目（关键文件哈希/字节、main.js 补丁信息）。
 * 静态维护：组件元信息、外部输入记录、决策、缺口。
 *
 * 用法：node gen-manifest.mjs
 */
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, '..');
const OUT_STAGE = path.join(ROOT, 'output', 'pdstz');

const sha256 = (p) => {
  try { return crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex'); } catch { return null; }
};
const bytes = (p) => {
  try { return fs.statSync(p).size; } catch { return null; }
};
function countFiles(dir) {
  let n = 0;
  const walk = (d) => {
    let ents;
    try { ents = fs.readdirSync(d, { withFileTypes: true }); } catch { return; }
    for (const e of ents) {
      const p = path.join(d, e.name);
      if (e.isDirectory()) walk(p);
      else if (e.isFile()) n++;
    }
  };
  walk(dir);
  return n;
}
function contentHashSkills(dir) {
  const files = [];
  const walk = (d, prefix = '') => {
    for (const ent of fs.readdirSync(d, { withFileTypes: true })) {
      const rel = prefix ? prefix + '/' + ent.name : ent.name;
      const abs = path.join(d, ent.name);
      if (ent.isDirectory()) walk(abs, rel);
      else if (ent.isFile()) files.push({ rel, buf: fs.readFileSync(abs) });
    }
  };
  walk(dir);
  files.sort((a, b) => (a.rel < b.rel ? -1 : a.rel > b.rel ? 1 : 0));
  let acc = '';
  for (const f of files) acc += f.rel + '\0' + crypto.createHash('sha256').update(f.buf).digest('hex') + '\n';
  return crypto.createHash('sha256').update(acc, 'utf8').digest('hex');
}

const componentDefs = [
  {
    id: 'drt-web-frontend', layer: 'L5-呈现层', status: 'source',
    source: '7z:resources/drt-runtime/web/（随后按 pdstz 表层品牌修改）',
    target: 'components/drt-platform/resources/drt-runtime/web/',
    keyRels: ['templates/index.html', 'static/js/dsh-bridge-fixed3081.js', 'static/js/chat.js'],
    desc: 'DRT 单页应用主界面；pdstz 表层品牌（title/品牌词）已改；无远端隧道地址'
  },
  {
    id: 'drt-platform-config', layer: 'L5-呈现层', status: 'source',
    source: '7z:resources/drt-runtime/config.yaml',
    target: 'components/drt-platform/resources/drt-runtime/config.yaml',
    desc: 'DRT 平台配置（端口 8080；口令 admin/admin123 按用户决策保持不变）'
  },
  {
    id: 'pentrack', layer: 'L1-执行层/知识图谱', status: 'source',
    source: '7z:resources/pentrack/',
    target: 'components/pentrack/resources/pentrack/',
    keyRels: ['mcp_server.py', 'pentrack.py', 'core/db.py'],
    desc: '知识图谱与项目持久化 MCP（66 文件）'
  },
  {
    id: 'vshell-mcp', layer: 'L1-执行层/C2适配', status: 'source',
    source: '7z:resources/desshell/vshell_mcp/',
    target: 'components/c2-deshell/resources/desshell/vshell_mcp/',
    keyRels: ['server.py'],
    desc: 'DesShell C2 HTTP API → 25 个 MCP 工具；默认 base URL 127.0.0.1:8095'
  },
  {
    id: 'c2-panel', layer: 'L5/L1-C2面板', status: 'vendored',
    source: '7z:c2/www（657 个 hash 命名 JS + 32 CSS，编译产物，无 .vue/.ts/.tsx 源码）, c2/start.bat, c2/listeners.json, c2/说明.txt',
    target: 'components/c2-panel/',
    keyRels: ['www/index.html', 'listeners.json', 'start.bat'],
    desc: 'DesShell C2 面板前端（编译产物，原发行包成品）+ 启动脚本 + 监听器配置（699 文件）；前端源码在 7z 与 src 原始树中均不存在，无法从源码重建'
  },
  {
    id: 'skills-plaintext-79', layer: 'L4-团队技能库(明文)', status: 'source',
    source: '明文 79 技能（447 文件 / 79 SKILL.md；Windows + Linux 双平台适配）',
    target: 'components/skills/',
    desc: '79 个明文技能，构建时复制到 dsh-home/skills；唯一技能来源（无 vault 密文）'
  },
  {
    id: 'drt-data-template', layer: 'L5-交付/运维', status: 'source',
    source: 'DRT 模板库 conversations.db（reset-drt-admin.mjs 重置 admin/admin123）',
    target: 'components/drt-data-template/conversations.db',
    desc: '构建时复制到 resources/drt-runtime/data/conversations.db'
  },
  {
    id: 'ds-bot-master', layer: 'L4-团队层', status: 'source',
    source: 'src/04-ds-bot-plugin/',
    target: 'components/ds-bot/',
    desc: 'ds-bot 插件 master（源码参考；运行态使用 LITE 底座内已装版本）'
  },
  {
    id: 'plugin-dev-sources', layer: 'L3-能力层', status: 'source',
    source: 'src/08-plugin-work/',
    target: 'components/plugin-work/',
    desc: '二开插件工作物（源码参考）'
  },
  {
    id: 'runtime-baseline', layer: 'L2/L3-只读基线', status: 'source',
    source: 'src/07-runtime-baseline-20261119/',
    target: 'components/runtime-baseline/',
    desc: '运行时只读基线（2,833 文件）'
  },
  {
    id: 'bundled-resources', layer: 'L5-会话预设/工具', status: 'source',
    source: '7z/REBUILD: resources/（bundled ds-bot 完整版 + agent-presets/tools + work-memory-template）',
    target: 'components/resources/',
    desc: '完整版资源参考（2,795 文件；运行态以 LITE 底座内 resources 为准）'
  },
  {
    id: 'team-seed', layer: 'L4-团队种子', status: 'source',
    source: '7z/REBUILD: 06-team-seed/',
    target: 'components/team-seed/',
    desc: '团队种子（7 Bot / 1 群 / 3 Main Bot + 渗透会话种子库），3 文件'
  },
  {
    id: 'workflow-pipeline', layer: 'L1-执行层', status: 'source',
    source: '7z:resources/workflow/A线-workflow-pipeline/（99 条目 / 90 文件；剔除历史扫描产物与 5 个 404 垃圾 .ts 后 66 文件）',
    target: 'components/workflow-pipeline/',
    keyRels: ['A线-workflow-pipeline/mcp_server.py', 'A线-workflow-pipeline/fs.exe', 'A线-workflow-pipeline/spray.exe', 'A线-workflow-pipeline/ehole.exe', 'A线-workflow-pipeline/finger.json', 'A线-workflow-pipeline/dirv2.txt'],
    desc: 'A 线/B 线 workflow 管线：mcp_server.py 注册 25 个 workflow_* MCP 工具（fs.exe=fscan / spray.exe / ehole.exe / finger.json / dirv2.txt / ~56 个 Python 脚本）。pdstz 已做跨平台适配（python 归一为当前解释器、后台启动/进程探测按平台分派、desjs 目录去盘符），构建到 resources/workflow/A线-workflow-pipeline 并启用 mcp-workflow'
  },
  {
    id: 'drt-lite-binary', layer: 'L1-C2/L5', status: 'vendored',    source: '7z:resources/drt-runtime/drt-lite.exe（46,198,784 B, v1.7.9）',
    target: 'assets-vendor/drt-runtime/drt-lite.exe',
    desc: 'DRT 后端 Go 二进制（原版，构建时复制到 stage 后三项补丁：IsActivated 恒真 / startBeatLoop ret / 内嵌远端地址等长替换为回环 http://localhost:8080/abc；最终 sha256 b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231）'
  },
  {
    id: 'deshell-binary', layer: 'L1-C2', status: 'vendored',
    source: '7z:c2/server_winsvc.exe（34,767,360 B，现有 DesShell 原版）',
    target: 'assets-vendor/deshell/server_winsvc.exe',
    desc: 'DesShell C2 服务端二进制（复用现有实现；构建时复制到 c2/）'
  },
  {
    id: 'vault-assets-encrypted', layer: 'L4-团队技能库(加密)', status: 'excluded',
    source: '7z:resources/vault-assets/ + dsh-home/vault-assets/', target: null,
    desc: '不迁入、不随包：pdstz 不需要加密功能；技能只走明文 dsh-home/skills'
  },
  {
    id: 'vault-plugins', layer: 'L4-团队技能库(加密)', status: 'excluded',
    source: 'dsh-desktop-vault-skills / dsh-desktop-vault-fs / seed-credentials* / dsh-secure preset', target: null,
    desc: '构建时从 stage 移除（strip-vault-stage.mjs），不注册不加载'
  },
  {
    id: 'authorization-seed-server', layer: 'L2-授权', status: 'excluded',
    source: '08-authorization/', target: null,
    desc: '授权服务端不再需要：app.asar 直通块无密钥无外联 + drt-lite 补丁'
  },
  {
    id: 'dsh-kernel-build-source', layer: 'L2-内核', status: 'source',
    source: 'github.com/deepseek-ai/deepseek-harness@dsh-v0.2.1-rc.2 (commit 687f282e8625c6b8d11ff58211a90524be2e4317)',
    target: 'components/dsh-kernel-source/',
    keyRels: ['SOURCE-INFO.json', 'BUILD.md', 'deepseek-harness-0.2.1-rc.2.tar.gz', 'prebuilt/main.js'],
    desc: '上游源码快照 + 可复现构建脚本 + 预构建 main.js；build-pdstz.ps1 用它重建 app.asar/lib/main.js'
  },
  {
    id: 'dsh-web-frontend-build-source', layer: 'L2-内核', status: 'source',
    source: 'github.com/deepseek-ai/deepseek-harness@dsh-v0.2.1-rc.2 (apps/web + packages/client/ui-*)',
    target: 'components/dsh-kernel-source/prebuilt/web-frontend-dist',
    keyRels: ['web-frontend-dist.json', 'index.html', 'assets/index-CN7NIWNw.js', 'assets/vendor-DcuzkuQH.js'],
    desc: 'Web 前端 dist 源码构建产物（90 文件，逐文件 SHA256 与 LITE app.asar 内 dist 完全一致）；patch-web-dist.mjs 校验/替换'
  }
];

const components = [];
for (const def of componentDefs) {
  const entry = { id: def.id, layer: def.layer, status: def.status, source: def.source, target: def.target, desc: def.desc };
  if (def.status === 'source' || def.status === 'vendored') {
    const abs = path.join(ROOT, def.target);
    if (!fs.existsSync(abs)) {
      entry.note = 'target missing at manifest generation time';
    } else if (fs.statSync(abs).isDirectory()) {
      entry.file_count = countFiles(abs);
      if (def.keyRels) {
        entry.key_files = {};
        for (const rel of def.keyRels) entry.key_files[rel] = sha256(path.join(abs, rel));
      }
      if (def.id === 'skills-plaintext-79') {
        entry.content_hash = contentHashSkills(abs);
        entry.note = 'content_hash 算法同 verify-skills-79.mjs（相对路径排序 + 每文件 sha256 拼接后整体 sha256）';
      }
    } else {
      entry.sha256 = sha256(abs);
      entry.bytes = bytes(abs);
    }
  }
  components.push(entry);
}

const references = [];
const refDir = path.join(ROOT, 'reference');
if (fs.existsSync(refDir)) {
  for (const name of fs.readdirSync(refDir).sort()) {
    const p = path.join(refDir, name);
    const st = fs.statSync(p);
    if (st.isFile()) references.push({ file: `reference/${name}`, bytes: st.size, sha256: sha256(p), shipped: false });
  }
}

let outputEntry = {
  id: 'output-pdstz', layer: 'L5-交付/运维', status: 'planned',
  source: 'build-pdstz.ps1（LITE 底座 + pdstz 组件 + vendor 二进制 + 上游源码 main.js + noauth/vault-strip 补丁）',
  target: 'output/pdstz/',
  desc: '运行目录产物（无 EXE / 无 SFX / 无便携版）；运行 start-pdstz.bat'
};
let outputs = null;
if (fs.existsSync(path.join(OUT_STAGE, 'DesRedTeam.exe'))) {
  outputEntry = {
    id: 'output-pdstz', layer: 'L5-交付/运维', status: 'artifact',
    source: 'build-pdstz.ps1',
    target: 'output/pdstz/',
    file_count: countFiles(OUT_STAGE),
    desc: '运行目录产物（无 EXE / 无 SFX / 无便携版）；运行 start-pdstz.bat'
  };
  const outFiles = [
    'DesRedTeam.exe',
    'resources/app.asar',
    'resources/drt-runtime/drt-lite.exe',
    'resources/drt-runtime/data/conversations.db',
    'c2/server_winsvc.exe',
    'start-pdstz.bat',
    'dsh-home/profiles/desktop/cordis.patch.yml',
    'resources/workflow/A线-workflow-pipeline/mcp_server.py',
    'resources/workflow/A线-workflow-pipeline/fs.exe'
  ];
  outputs = { stage: 'output/pdstz', files: {} };
  for (const rel of outFiles) {
    const abs = path.join(OUT_STAGE, rel);
    outputs.files[rel] = { bytes: bytes(abs), sha256: sha256(abs) };
  }
  // main.js patch info
  try {
    const asar = path.join(OUT_STAGE, 'resources', 'app.asar');
    const b = fs.readFileSync(asar);
    const hs = b.readUInt32LE(4), jl = b.readUInt32LE(12);
    const h = JSON.parse(b.subarray(16, 16 + jl).toString('utf8'));
    let n = h;
    for (const seg of 'lib/main.js'.split('/')) n = n.files[seg];
    const base = 8 + hs;
    const js = b.subarray(base + Number(n.offset), base + Number(n.offset) + Number(n.size));
    outputs.main_js = {
      bytes: js.length,
      sha256: crypto.createHash('sha256').update(js).digest('hex'),
      marker: js.toString('utf8').includes('PDSTZ_NOAUTH_STRIPPED')
    };
    // Web 前端 dist（P9）：逐文件哈希，证明 asar 内产物来自上游源码构建
    let dn = h;
    for (const seg of 'dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist'.split('/')) dn = dn.files[seg];
    const lines = [];
    let fileCount = 0, totalBytes = 0;
    (function walk(node, rel) {
      for (const key of Object.keys(node.files ?? {}).sort()) {
        const child = node.files[key];
        const p = rel ? `${rel}/${key}` : key;
        if (child.files) walk(child, p);
        else {
          const buf = b.subarray(base + Number(child.offset), base + Number(child.offset) + Number(child.size));
          lines.push(`${p}\t${crypto.createHash('sha256').update(buf).digest('hex')}\n`);
          fileCount++; totalBytes += buf.length;
        }
      }
    })(dn, '');
    const distSha256 = crypto.createHash('sha256').update(lines.sort().join(''), 'utf8').digest('hex');
    const metaPath = path.join(ROOT, 'components', 'dsh-kernel-source', 'prebuilt', 'web-frontend-dist.json');
    const sourceMeta = fs.existsSync(metaPath) ? JSON.parse(fs.readFileSync(metaPath, 'utf8')) : null;
    outputs.web_dist = {
      path: 'dsh/node_modules/@deepseek-ai/dsh-web-frontend/dist',
      bytes: totalBytes,
      fileCount,
      distSha256,
      source_distSha256: sourceMeta?.distSha256 ?? null,
      matchesSource: sourceMeta?.distSha256 === distSha256
    };
  } catch { /* ignore */ }
}
components.push(outputEntry);

const manifest = {
  schema: 'pdstz-rebuild-manifest/v1',
  project: 'pdstz',
  generated: '2026-12-16',
  note: 'pdstz 复刻工程资产清单。status: source=已完成源码级改造的组件；vendored=从完整版归档提取并哈希锁定的二进制；excluded=不迁入/构建时移除；missing=上游缺失（不重建）；artifact=已构建产物；planned=待构建。',
  source_archive: {
    path: 'I:/REA/DesBot/DRT-DSBOT.7z',
    size_bytes: 1586575751,
    sha256: '37769440298a42adde5c9448e573aab5bc39bb02fb60b6259cd3e9e3dc6e7627',
    note: '完整版安装包归档；vendor 两个二进制与 workflow-pipeline 组件（A线/B线管线）提取自该归档并锁定哈希'
  },
  external_inputs: [
    {
      id: 'lite-base', path: 'I:/REA/DesBot/DSBOT-LITE-20261119/DSBOT-LITE', status: 'external-input',
      key_files: {
        'DesRedTeam.exe': 'df09fd8df7a5c394efcce146bce2a82d8b09d382b6bafdb2c9afb53684f2ffd1',
        'resources/app.asar': '37554cd75e91549f63ed70cfb58ce7b1b69acb8e5813601050f3824ec7281890',
        'resources/python/python.exe': '1a078825122b059f04b6c1545909f1d3ed0838dd24ab80d1c7fa60ca68ff9af5',
        'dsh-home/bot/state.json': 'fa780b7b2e795a6686a4c41e644c08dca70eaeff1b40868659d1bf31da0aa29d',
        version: '3e1e0322d949de3be7e5b9883a0c8014660aafa67e417a7d86b281e9733829a1'
      },
      note: 'LITE 运行底座（只读外部输入，不移动）；构建时 robocopy /E 到 output/pdstz'
    },
    {
      id: 'archive-7z-drt-dsbot', path: 'I:/REA/DesBot/DRT-DSBOT.7z', status: 'external-input',
      size_bytes: 1586575751,
      sha256: '37769440298a42adde5c9448e573aab5bc39bb02fb60b6259cd3e9e3dc6e7627',
      note: '构建不再解压该归档（vendor 二进制与 workflow-pipeline 组件均已提取并锁哈希）；仅作取证与补充来源'
    }
  ],
  decisions: {
    brand: '表层品牌：启动器 start-pdstz.bat、页面/窗口标题、包名、文档与产物名改 pdstz；DesRedTeam.exe 文件名/图标、app.asar productName 不改',
    skills_platform: '技能 Windows + Linux 双平台（Python 脚本 pathlib/sys.platform/os.environ 适配）；宿主二进制仍 Windows PE',
    delivery: '不打包 EXE / 不做便携版单文件自解压；产物为运行目录 output/pdstz/',
    credentials: '口令保持不变：DRT admin/admin123；DesShell admin/Wsn!7Qm2Rt9Lx4（README 明示）',
    workflow: '按完整版实现：archive 内 resources/workflow/A线-workflow-pipeline/ 实际含完整管线（mcp_server.py 注册 25 个 workflow_* 工具 + fs.exe/spray.exe/ehole.exe + 56 个 Python 脚本）。已提取为 components/workflow-pipeline 并跨平台适配，构建到 stage resources/workflow 并启用 mcp-workflow；剔除历史扫描产物（results、url.txt 等）与 5 个 404 垃圾 .ts',
    no_vault: '无加密/无授权：不随包 vault-assets 密文；app.asar 直通块不注入密钥、不设 DSH_VAULT_*；构建时移除 vault 插件/预设/凭据页'
  },
  references,
  components,
  outputs
};

fs.writeFileSync(path.join(ROOT, 'MANIFEST.json'), JSON.stringify(manifest, null, 2) + '\n', 'utf8');
console.log(`[gen-manifest] wrote ${path.join(ROOT, 'MANIFEST.json')}`);
console.log(`[gen-manifest] components=${components.length} references=${references.length} outputs=${outputs ? 'yes' : 'no'}`);
