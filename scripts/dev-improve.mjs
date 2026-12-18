#!/usr/bin/env node
/**
 * dev-improve.mjs — 二开自改进周期（P2-13 / HyperAgents 式档案闭环）
 *
 * 做什么（每次运行）：
 *   1. 跑 `scripts/dev-eval.mjs --json`（go vet/build/test + 三个 patch --check + sanitize + fix-pnpm-link）
 *   2. 把这次结果作为一条新记录追加到 `docs/dev-archive.jsonl`（genid 递增、parent = 上一条、score/valid_parent）
 *   3. 打印「与上一条对比」：哪些项从 pass→fail（回归）、fail→pass（修复），给出下一步建议
 *
 * 用法：
 *   node scripts/dev-improve.mjs            # 跑一轮（写档案）
 *   node scripts/dev-improve.mjs --dry      # 只评估，不写档案
 *   node scripts/dev-improve.mjs --root <PdsTz根目录>
 *
 * 说明：本脚本只做「评估 + 归档」，不改代码（自改进「改什么」由人/agent 决定，见 docs/优化方案 13.5 红线）。
 * 定时执行可用系统计划任务 / WorkBuddy automation 跑它；dev-archive 就是 HyperAgents 的 archive.jsonl。
 */
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = process.env.PDSTZ_ROOT || path.dirname(HERE)
const args = process.argv.slice(2)
const dry = args.includes('--dry')
const ri = args.indexOf('--root')
const rootDir = ri >= 0 && args[ri + 1] ? path.resolve(args[ri + 1]) : ROOT

const archivePath = path.join(rootDir, 'docs', 'dev-archive.jsonl')
const evalScript = path.join(rootDir, 'scripts', 'dev-eval.mjs')

// 1) 读旧档案最后一条（作为 parent）
function readArchive() {
  if (!fs.existsSync(archivePath)) return []
  return fs
    .readFileSync(archivePath, 'utf8')
    .split(/\r?\n/)
    .filter((l) => l.trim())
    .map((l) => {
      try {
        return JSON.parse(l)
      } catch {
        return null
      }
    })
    .filter(Boolean)
}
const before = readArchive()
const last = before[before.length - 1]
const prevGenId = last ? Number(last.genid) || 0 : 0
const prevResults = new Map((last && last.eval && last.eval.results ? last.eval.results : []).map((r) => [r.label, r.ok]))

// 2) 跑 dev-eval（--json 输出）
const r = spawnSync(process.execPath, [evalScript, '--json'], { cwd: rootDir, encoding: 'utf8', timeout: 600000 })
let summary
try {
  summary = JSON.parse(r.stdout)
} catch {
  console.error('[dev-improve] dev-eval 输出不是 JSON:', (r.stdout || r.stderr || '').slice(0, 500))
  process.exit(2)
}

// 3) 对比上一条（回归 / 修复）
const cur = summary.results || []
const regressions = []
const fixes = []
for (const x of cur) {
  const prev = prevResults.get(x.label)
  if (prev === true && x.ok === false) regressions.push(x.label + ' (' + (x.detail || '').slice(0, 120) + ')')
  if (prev === false && x.ok === true) fixes.push(x.label)
}

// 4) 写一条新档案（genid 递增、parent、score/valid_parent）
const rec = {
  genid: prevGenId + 1,
  ts: new Date().toISOString(),
  task: 'dev-improve 自改进周期（dev-eval 评估 + 档案归档）',
  parent: prevGenId,
  files: [],
  eval: {
    dev_eval: summary.passed + '/' + summary.total,
    score: summary.score,
    results: cur.map((x) => ({ label: x.label, ok: x.ok, detail: x.ok ? '' : (x.detail || '').slice(0, 300) })),
  },
  valid_parent: summary.score === 1,
  commit: '',
  notes:
    'auto dev-improve; regressions=' + (regressions.length ? regressions.join('; ') : 'none') +
    '; fixes=' + (fixes.length ? fixes.join(', ') : 'none'),
}

if (!dry) fs.appendFileSync(archivePath, JSON.stringify(rec) + '\n')

console.log('[dev-improve] genid=' + rec.genid + ' parent=' + rec.parent + ' score=' + summary.passed + '/' + summary.total)
for (const x of cur) console.log('  ' + (x.ok ? 'PASS' : 'FAIL') + '  ' + x.label + (x.ok ? '' : '  ' + (x.detail || '').slice(0, 120)))
if (regressions.length) {
  console.log('\n[dev-improve] ⚠ 回归: ' + regressions.join('; '))
  console.log('[dev-improve] 建议：先修回归（对比上一条档案 genid=' + (prevGenId - 1 > 0 ? prevGenId - 1 : '?') + '），再决定新改动。')
} else if (fixes.length) {
  console.log('\n[dev-improve] ✅ 修复: ' + fixes.join(', '))
}
console.log('\n[dev-improve] 档案: ' + (dry ? '(dry-run，未写入)' : archivePath + ' ← genid ' + rec.genid))
process.exit(summary.score === 1 ? 0 : 1)
