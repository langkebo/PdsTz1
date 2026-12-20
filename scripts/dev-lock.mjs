#!/usr/bin/env node
/**
 * dev-lock.mjs — 评测器/守门脚本 sha256 锁定清单
 *
 * 目的：用机器可校验的清单钉住「评测器、守门脚本、策略与门禁测试」，防止候选或
 * 直接改基线者在不更新锁的情况下篡改评测口径（Goodhart 风险）。人工确需修改时：
 *   node scripts/dev-lock.mjs update      # 重新生成 scripts/dev-lock.json
 * 然后随基线一起提交。
 *
 * 用法：
 *   node scripts/dev-lock.mjs update [--root <dir>] [--json]
 *   node scripts/dev-lock.mjs verify [--root <dir>] [--json]
 *
 * 约定：
 *   - 锁定文件固定为脚本同目录的 dev-lock.json（主工作区可信副本；候选 worktree 里的
 *     副本不影响校验）；
 *   - 清单条目来自脚本同目录的 dev-policy.json 的 `lock` 字段（缺省退回 protected）；
 *   - verify 校验的是 `--root`（默认项目根）下对应文件的实际 sha256；
 *   - 退出码：0=一致；1=有不一致/缺失；2=用法或环境错误。
 */
import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const argv = process.argv.slice(2)
const args = { _: [] }
for (let i = 0; i < argv.length; i++) {
  const a = argv[i]
  if (a.startsWith('--')) {
    const k = a.slice(2)
    if (k.includes('=')) {
      const idx = k.indexOf('=')
      args[k.slice(0, idx)] = k.slice(idx + 1)
    } else if (i + 1 < argv.length && !argv[i + 1].startsWith('--')) {
      args[k] = argv[++i]
    } else {
      args[k] = true
    }
  } else {
    args._.push(a)
  }
}

const cmd = args._[0] || 'verify'
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || path.dirname(HERE))
const jsonOnly = Boolean(args.json)
const policyPath = path.join(HERE, 'dev-policy.json')
const lockPath = path.join(HERE, 'dev-lock.json')

function fail(msg, code = 2) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  else console.error('[dev-lock] ' + msg)
  process.exit(code)
}

function readJson(p, label) {
  if (!fs.existsSync(p)) fail('找不到' + label + ': ' + p)
  try {
    return JSON.parse(fs.readFileSync(p, 'utf8'))
  } catch (e) {
    fail(label + ' 不是合法 JSON: ' + e.message)
  }
}

function lockList() {
  const policy = readJson(policyPath, '策略文件')
  const list = Array.isArray(policy.lock) && policy.lock.length ? policy.lock : policy.protected || []
  return [...new Set(list.map((x) => String(x).replace(/\\/g, '/')))].sort()
}

function hashFile(rel) {
  const p = path.join(rootDir, rel)
  if (!fs.existsSync(p) || !fs.statSync(p).isFile()) return null
  // 统一按 LF 归一后计算：Windows（可能 CRLF）与 Kali（LF）的同一提交哈希一致。
  const text = fs.readFileSync(p, 'utf8').replace(/\r\n/g, '\n')
  return crypto.createHash('sha256').update(Buffer.from(text, 'utf8')).digest('hex')
}

if (cmd === 'update') {
  const files = {}
  const missing = []
  for (const rel of lockList()) {
    const h = hashFile(rel)
    if (h) files[rel] = h
    else missing.push(rel)
  }
  if (missing.length) fail('以下锁定文件不存在，拒绝生成清单: ' + missing.join(', '))
  const lock = {
    version: 1,
    algorithm: 'sha256-lf-normalized',
    note: '评测器/守门脚本/策略/门禁测试的 sha256（按 LF 归一内容计算，跨 Windows/Kali 一致）锁定清单；dev-lock.mjs 生成，dev-eval 首项 eval-lock 校验。人工修改受保护文件后运行 node scripts/dev-lock.mjs update 并随基线提交。',
    updatedAt: new Date().toISOString(),
    files,
  }
  fs.writeFileSync(lockPath, JSON.stringify(lock, null, 2) + '\n')
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, lock: lockPath, count: Object.keys(files).length, files }) + '\n')
  else console.log('[dev-lock] 已更新 ' + lockPath + '（' + Object.keys(files).length + ' 项）')
  process.exit(0)
}

if (cmd !== 'verify') fail('未知子命令: ' + cmd + '（可用：update / verify）')

const lock = readJson(lockPath, '锁定清单')
if (!lock || typeof lock.files !== 'object' || !Object.keys(lock.files).length) {
  fail('锁定清单为空或格式错误: ' + lockPath)
}
const mismatches = []
const missing = []
for (const [rel, expected] of Object.entries(lock.files)) {
  const actual = hashFile(rel)
  if (!actual) missing.push({ path: rel, expected })
  else if (actual !== expected) mismatches.push({ path: rel, expected, actual })
}
const result = {
  ok: mismatches.length === 0 && missing.length === 0,
  root: rootDir,
  lock: lockPath,
  checked: Object.keys(lock.files).length,
  mismatches,
  missing,
}
if (jsonOnly) {
  process.stdout.write(JSON.stringify(result, null, 2) + '\n')
} else {
  if (result.ok) {
    console.log('[dev-lock] OK: ' + result.checked + ' 项评测器/门禁文件与锁定清单一致')
  } else {
    for (const m of mismatches) console.log('  FAIL  哈希不一致  ' + m.path)
    for (const m of missing) console.log('  FAIL  文件缺失    ' + m.path)
    console.log('[dev-lock] 不一致：如为人工修改基线，请运行 node scripts/dev-lock.mjs update 并提交')
  }
}
process.exit(result.ok ? 0 : 1)
