#!/usr/bin/env node
/**
 * patch-dsbot-dsh030.mjs — ds-bot 插件适配 DSH 0.3.0 的 ctx.tools API
 *
 * 背景（P1，2026-12-18）：
 *   DSH 0.3.0-rc.4 的 ToolsService 移除了 0.2.x 的 `ctx.tools.schemas(agent)` 方法
 *   （改为 `ctx.tools.getAll(agent)` / `ctx.tools.get(name, agent)`）。
 *   ds-bot 的 message_bot / 工具遮罩路径仍调用 `ctx.tools.schemas(agent)`，运行时报
 *   `Error: ctx.tools.schemas is not a function`（见会话日志 session-116e1ea8 seq=473/696、
 *   session-e9f1403b seq=44）。
 *
 * 修补点（每个文件幂等，已标记则跳过）：
 *   src/host/tools.js
 *     - 新增顶层辅助 `dsBotToolNames(ctx, agent)`：优先 0.3.0 `getAll(agent)`，回退 0.2.x
 *       `schemas(agent)`，再回退空数组；返回工具名数组。
 *     - tools.js 中 3 处 `ctx.tools.schemas(agent)` 调用替换为 `dsBotToolNames(ctx, agent)`。
 *   src/host/computer/index.js
 *     - 1 处 `ctx.tools.schemas(agent)` 调用替换为同样的回退逻辑（内联）。
 *
 * 用法：node patch-dsbot-dsh030.mjs [ds-bot 根目录]
 *       默认：<pdstz>/output/pdstz/dsh-home/profiles/desktop/node_modules/ds-bot
 *       也调用 node patch-dsbot-dsh030.mjs --check 只校验不写。
 */
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import os from 'node:os';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
// 布局兼容：① <root>/output/pdstz/dsh-home/...；② <root>/dsh-home/...
function defaultTarget() {
  const a = path.join(ROOT, 'output', 'pdstz', 'dsh-home', 'profiles', 'desktop', 'node_modules', 'ds-bot');
  const b = path.join(ROOT, 'dsh-home', 'profiles', 'desktop', 'node_modules', 'ds-bot');
  return fs.existsSync(a) ? a : (fs.existsSync(b) ? b : a);
}
const ROOT = path.resolve(HERE, '..');
const argv = process.argv.slice(2);
const CHECK_ONLY = argv.includes('--check');
const argDir = argv.find((a) => !a.startsWith('--'));
const DSBOT = argDir
  ? path.resolve(argDir)
  : defaultTarget();

const MARKER = 'DSBOT_DSH030_TOOLS_FIX';

const HELPER = [
  '// ' + MARKER + ': DSH 0.3.0 的 ToolsService 移除了旧版 schemas 方法，改用 getAll(agent)。',
  '// 兼容 helper：0.3.0 getAll -> 0.2.x schemas -> 空数组。',
  'const dsBotToolNames = (ctx, agent) => {',
  '  try {',
  '    if (typeof ctx?.tools?.getAll === \'function\') {',
  '      const all = ctx.tools.getAll(agent)',
  '      if (Array.isArray(all)) return all.map(schema => schema?.name).filter(Boolean)',
  '    }',
  '    if (typeof ctx?.tools?.schemas === \'function\') {',
  '      const all = ctx.tools.schemas(agent)',
  '      if (Array.isArray(all)) return all.map(schema => schema?.name).filter(Boolean)',
  '    }',
  '  } catch { /* 0.3.0 在 PTC root / 未选 root 时 getAll 可能抛错，按空处理 */ }',
  '  return []',
  '}',
  ''
].join('\n');

const COMPUTER_HELPER = [
  '// ' + MARKER + ': DSH 0.3.0 的 ToolsService 移除了旧版 schemas 方法，改用 getAll(agent)。',
  'const dsBotComputerToolNames = (ctx, agent) => {',
  '  try {',
  '    if (typeof ctx?.tools?.getAll === \'function\') {',
  '      const all = ctx.tools.getAll(agent)',
  '      if (Array.isArray(all)) return all.map(schema => schema?.name).filter(Boolean)',
  '    }',
  '    if (typeof ctx?.tools?.schemas === \'function\') {',
  '      const all = ctx.tools.schemas(agent)',
  '      if (Array.isArray(all)) return all.map(schema => schema?.name).filter(Boolean)',
  '    }',
  '  } catch { /* ignore */ }',
  '  return []',
  '}',
  ''
].join('\n');

const log = (m) => console.log(`[patch-dsbot-dsh030] ${m}`);

function syntaxCheck(file, expectedMarker) {
  if (!fs.readFileSync(file, 'utf8').includes(expectedMarker)) throw new Error(`marker missing after patch: ${file}`);
  try {
    execFileSync(process.execPath, ['--check', file], { stdio: 'inherit' });
  } catch (e) {
    throw new Error(`syntax check failed: ${file}: ${e.message}`);
  }
}

function patchTools() {
  const file = path.join(DSBOT, 'src', 'host', 'tools.js');
  if (!fs.existsSync(file)) throw new Error(`not found: ${file}`);
  let s = fs.readFileSync(file, 'utf8');
  let changed = false;

  // 1) 顶层 helper：放在 HIDDEN_TOOL_GROUPS 定义之前（该常量在模块顶层较早位置）
  if (!s.includes('const dsBotToolNames = (ctx, agent) =>')) {
    const anchor = 'const HIDDEN_TOOL_GROUPS = ';
    const at = s.indexOf(anchor);
    if (at < 0) throw new Error('tools.js: HIDDEN_TOOL_GROUPS anchor not found');
    s = s.slice(0, at) + HELPER + '\n' + s.slice(at);
    changed = true;
  }

  // 2) 3 处调用替换（只替换调用点，不动工具名常量/文档字符串）
  const before = s;
  // 2a) maskConnectorTools：guard 条件 + served 集合
  s = s.replace(
    "if (typeof agent.ctx?.tools?.restrict !== 'function' || typeof ctx.tools?.schemas !== 'function') return",
    "if (typeof agent.ctx?.tools?.restrict !== 'function') return"
  );
  s = s.replace(
    "const served = new Set(ctx.tools.schemas(agent).map(schema => schema.name))",
    "const served = new Set(dsBotToolNames(ctx, agent))"
  );
  // 2b) hideBotUnusedTools：maskHiddenTools 入参
  s = s.replace(
    "maskHiddenTools(agent, held, new Set(ctx.tools.schemas(agent).map(schema => schema.name)))",
    "maskHiddenTools(agent, held, new Set(dsBotToolNames(ctx, agent)))"
  );
  // 2c) system-prompt/assemble 补挂隐藏工具
  s = s.replace(
    "if (typeof ctx.tools?.schemas !== 'function') return assembled",
    "/* 0.3.0: getAll 存在即可续跑；两者都没有时 current 为空，下面会原样返回 */"
  );
  s = s.replace(
    "const current = new Map(ctx.tools.schemas(agent).filter(schema => wanted.has(schema.name)).map(schema => [schema.name, schema]))",
    "const __all = dsBotToolNames(ctx, agent).map(name => ({ name }))\n      const current = new Map(__all.filter(schema => wanted.has(schema.name)).map(schema => [schema.name, schema]))"
  );
  if (s !== before) changed = true;

  if (!changed) { log('src/host/tools.js: already patched'); return; }
  if (s.includes('.schemas(')) {
    const left = s.split('\n').filter((l) => l.includes('.schemas('));
    if (left.length) log(`src/host/tools.js: WARN leftover .schemas( lines: ${left.length}`);
  }
  fs.writeFileSync(file, s, 'utf8');
  syntaxCheck(file, MARKER);
  log('src/host/tools.js: patched (dsBotToolNames + 3 call sites)');
}

function patchComputer() {
  const file = path.join(DSBOT, 'src', 'host', 'computer', 'index.js');
  if (!fs.existsSync(file)) { log('src/host/computer/index.js: not found, skip'); return; }
  let s = fs.readFileSync(file, 'utf8');
  if (s.includes('const dsBotComputerToolNames = (ctx, agent) =>')) { log('src/host/computer/index.js: already patched'); return; }
  const anchor = 'const denyNames = agent =>';
  const at = s.indexOf(anchor);
  if (at < 0) throw new Error('computer/index.js: denyNames anchor not found');
  s = s.slice(0, at) + COMPUTER_HELPER + '\n' + s.slice(at);
  const before = s;
  s = s.replace(
    "const denyNames = agent => (typeof ctx.tools?.schemas === 'function' ? ctx.tools.schemas(agent) : [])\n    .map(schema => schema.name).filter(name => isComputerTool(name))",
    "const denyNames = agent => dsBotComputerToolNames(ctx, agent)\n    .filter(name => isComputerTool(name))"
  );
  if (s === before) {
    // 换一种写法再试
    s = s.replace(
      "const denyNames = agent => (typeof ctx.tools?.schemas === 'function' ? ctx.tools.schemas(agent) : [])\n    .map(schema => schema.name).filter(name => isComputerTool(name))",
      "const denyNames = agent => dsBotComputerToolNames(ctx, agent).filter(name => isComputerTool(name))"
    );
  }
  if (s === before) throw new Error('computer/index.js: denyNames replacement did not match');
  fs.writeFileSync(file, s, 'utf8');
  syntaxCheck(file, MARKER);
  log('src/host/computer/index.js: patched (denyNames)');
}

function check() {
  let ok = true;
  const tools = path.join(DSBOT, 'src', 'host', 'tools.js');
  if (fs.existsSync(tools)) {
    const s = fs.readFileSync(tools, 'utf8');
    // 只允许 helper 内保留 0.2.x 回退分支（ctx.tools.schemas(agent) 一行）；其它调用点必须清零
    const good = s.includes('const dsBotToolNames = (ctx, agent) =>') && (s.match(/ctx\.tools\.schemas\(/g) || []).length <= 1;
    console.log(`${good ? 'OK ' : 'MISS'}  tools.js (helper + no ctx.tools.schemas call)`);
    if (!good) ok = false;
  } else { console.log('MISS  tools.js missing'); ok = false; }
  const comp = path.join(DSBOT, 'src', 'host', 'computer', 'index.js');
  if (fs.existsSync(comp)) {
    const s = fs.readFileSync(comp, 'utf8');
    // 同上：只允许 helper 内 1 处回退分支
    const good = (s.match(/ctx\.tools\.schemas\(/g) || []).length <= 1 && !/ctx\.tools\?\.schemas\s*\(/.test(s);
    console.log(`${good ? 'OK ' : 'MISS'}  computer/index.js (no ctx.tools.schemas call)`);
    if (!good) ok = false;
  } else { console.log('SKIP computer/index.js missing'); }
  return ok;
}

if (!fs.existsSync(DSBOT)) throw new Error(`ds-bot dir not found: ${DSBOT}`);
if (CHECK_ONLY) { process.exit(check() ? 0 : 1); }
patchTools();
patchComputer();
process.exit(check() ? 0 : 1);
