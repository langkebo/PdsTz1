#!/usr/bin/env node
/**
 * dev-improve.mjs — 二开自改进周期（HyperAgents 式档案闭环的每日心跳）
 *
 * 做什么（每次运行）：
 *   1. 跑 `scripts/dev-guard.mjs --base HEAD --json`（红线守门：protected/forbidden/sensitive）
 *   2. 记 `git diff --numstat HEAD` 的改动摘要（文件数/增删行）
 *   3. 跑 `scripts/dev-eval.mjs --json`（eval-lock 锁定 + go vet/build/test + patch/sanitize 等 10 项门禁）
 *   4. 把结果作为新记录追加到 `docs/dev-archive.jsonl`（guard/diff/eval/valid_parent/review_required）
 *   5. 刷新 `docs/dev-backlog.json`（selfcheck 失败与最近档案失败门禁 → 待办队列）
 *   6. 打印与上一条档案对比：pass→fail（回归）/ fail→pass（修复）
 *
 * 用法：
 *   node scripts/dev-improve.mjs            # 跑一轮（写档案 + 刷新待办）
 *   node scripts/dev-improve.mjs --dry      # 只评估，不写档案/待办
 *   node scripts/dev-improve.mjs --root <PdsTz根目录>
 *
 * 说明：本脚本只做「守门 + 评估 + 归档 + 待办刷新」，不改代码；自改进候选的生成与
 * 修改走 scripts/dev-loop.mjs（隔离 worktree + 二开 Bot）。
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
const guardScript = path.join(rootDir, 'scripts', 'dev-guard.mjs')
const evalScript = path.join(rootDir, 'scripts', 'dev-eval.mjs')
const backlogScript = path.join(rootDir, 'scripts', 'dev-backlog.mjs')

function runJson(script, scriptArgs, label) {
  if (!fs.existsSync(script)) return { ok: false, error: '缺少脚本 ' + path.relative(rootDir, script) }
  const r = spawnSync(process.execPath, [script, ...scriptArgs], {
    cwd: rootDir,
    encoding: 'utf8',
    timeout: 600000,
    maxBuffer: 32 * 1024 * 1024,
  })
  try {
    return JSON.parse(r.stdout)
  } catch {
    return { ok: false, error: label + ' 输出不是 JSON: ' + (r.stdout || r.stderr || '').slice(0, 400) }
  }
}

function git(gitArgs) {
  return spawnSync('git', ['-C', rootDir, '-c', 'core.quotepath=false', ...gitArgs], {
    encoding: 'utf8',
    timeout: 60000,
    maxBuffer: 16 * 1024 * 1024,
  })
}

// 1) 读旧档案：最后一条作为 parent，用于对比回归/修复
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
const prevResults = new Map(((last && last.eval && last.eval.results) || []).map((r) => [r.label, Boolean(r.ok)]))

// 2) 守门（工作区相对 HEAD）与 diff 摘要
const guardRaw = runJson(guardScript, ['--base', 'HEAD', '--json'], 'dev-guard')
const guard = {
  ok: guardRaw.ok === true,
  violations: Array.isArray(guardRaw.violations) ? guardRaw.violations.slice(0, 20) : [],
  sensitive: Array.isArray(guardRaw.sensitive) ? guardRaw.sensitive.map((s) => s.path).slice(0, 20) : [],
  ...(guardRaw.error ? { error: String(guardRaw.error).slice(0, 300) } : {}),
}

const numstat = git(['diff', '--numstat', 'HEAD'])
const diff = { files: [], additions: 0, deletions: 0 }
if (numstat.status === 0 && numstat.stdout.trim()) {
  for (const line of numstat.stdout.trim().split(/\r?\n/)) {
    const parts = line.split('\t')
    if (parts.length < 3) continue
    const add = parts[0] === '-' ? 0 : Number(parts[0]) || 0
    const del = parts[1] === '-' ? 0 : Number(parts[1]) || 0
    diff.files.push(parts[2])
    diff.additions += add
    diff.deletions += del
  }
}
diff.files.sort()
diff.files = diff.files.slice(0, 80)

// 3) 跑 dev-eval（--json 输出）
const summary = runJson(evalScript, ['--json'], 'dev-eval')
if (summary.error && !Array.isArray(summary.results)) {
  console.error('[dev-improve] ' + summary.error)
  process.exit(2)
}

// 4) 对比上一条（回归 / 修复）
const cur = summary.results || []
const regressions = []
const fixes = []
for (const x of cur) {
  const prev = prevResults.get(x.label)
  if (prev === true && x.ok === false) regressions.push(x.label + ' (' + String(x.detail || '').slice(0, 120) + ')')
  if (prev === false && x.ok === true) fixes.push(x.label)
}

const allGood = summary.ok === true && guard.ok
const reviewRequired =
  guard.sensitive.length > 0 || !guard.ok || Boolean(summary.error) || regressions.length > 0

// 4.5) 无工作区改动（guard 通过且 diff 为空）时，不制造重复的「基线心跳」档案：
// 每天 09:00 定时跑会产生大量 genid 与相同内容，污染历史与父代选择。
const noChanges = guard.ok && diff.files.length === 0
if (noChanges) {
  let backlog = null
  if (!dry && fs.existsSync(backlogScript)) backlog = runJson(backlogScript, ['refresh', '--json'], 'dev-backlog')
  console.log('[dev-improve] 工作区无改动（guard=OK，diff=0）：未写入档案')
  console.log('[dev-improve] 评估 score=' + summary.passed + '/' + summary.total)
  for (const x of cur) console.log('  ' + (x.ok ? 'PASS' : 'FAIL') + '  ' + x.label + (x.ok ? '' : '  ' + String(x.detail || '').slice(0, 120)))
  if (backlog) console.log('[dev-improve] 待办队列已刷新: open=' + backlog.open + '/' + backlog.total)
  process.exit(summary.score === 1 ? 0 : 1)
}

// 5) 写一条新档案（genid 递增、parent、guard/diff/eval/valid_parent）
const rec = {
  genid: prevGenId + 1,
  ts: new Date().toISOString(),
  task: 'dev-improve 自改进周期（守门 + dev-eval 评估 + 档案归档 + 待办刷新）',
  parent: prevGenId,
  files: diff.files,
  diff: { files: diff.files.length, additions: diff.additions, deletions: diff.deletions, list: diff.files },
  guard,
  eval: {
    dev_eval: summary.passed + '/' + summary.total,
    score: summary.score,
    weighted: { passed: summary.passedWeight, total: summary.totalWeight },
    gate: Boolean(summary.ok),
    results: cur.map((x) => ({ label: x.label, ok: x.ok, detail: x.ok ? '' : String(x.detail || '').slice(0, 300) })),
    ...(summary.error ? { error: String(summary.error).slice(0, 300) } : {}),
  },
  valid_parent: allGood,
  review_required: reviewRequired,
  commit: '',
  notes:
    'auto dev-improve; guard_ok=' + guard.ok +
    (guard.violations.length ? ' guard_violations=' + guard.violations.map((v) => v.path).join(',') : '') +
    '; diff=' + diff.files.length + ' files (+' + diff.additions + '/-' + diff.deletions + ')' +
    '; regressions=' + (regressions.length ? regressions.join('; ') : 'none') +
    '; fixes=' + (fixes.length ? fixes.join(', ') : 'none'),
}

if (!dry) fs.appendFileSync(archivePath, JSON.stringify(rec) + '\n')

// 6) 刷新待办队列（来源：selfcheck 失败 + 最近档案失败门禁）
let backlog = null
if (!dry && fs.existsSync(backlogScript)) {
  backlog = runJson(backlogScript, ['refresh', '--json'], 'dev-backlog')
}

console.log(
  '[dev-improve] genid=' + rec.genid + ' parent=' + rec.parent + ' score=' + summary.passed + '/' + summary.total + ' weighted=' + summary.passedWeight + '/' + summary.totalWeight + ' (' + summary.score + ')' +
  ' gate=' + (summary.ok ? 'PASS' : 'FAIL') + ' guard=' + (guard.ok ? 'OK' : 'FAIL') + ' diff=' + diff.files.length + ' (+' + diff.additions + '/-' + diff.deletions + ')'
)
for (const x of cur) console.log('  ' + (x.ok ? 'PASS' : 'FAIL') + '  ' + x.label + (x.ok ? '' : '  ' + String(x.detail || '').slice(0, 120)))
for (const v of guard.violations) console.log('  GUARD ' + v.kind + ' ' + v.path + ' — ' + (v.reason || ''))
if (guard.sensitive.length) console.log('  REVIEW 敏感路径: ' + guard.sensitive.join(', '))
if (regressions.length) {
  console.log('\n[dev-improve] ⚠ 回归: ' + regressions.join('; '))
  console.log('[dev-improve] 建议：先修回归（对比上一条档案 genid=' + (prevGenId - 1 > 0 ? prevGenId - 1 : '?') + '），或运行 node scripts/dev-backlog.mjs list 查看已生成的待办。')
} else if (fixes.length) {
  console.log('\n[dev-improve] ✅ 修复: ' + fixes.join(', '))
}
if (backlog) {
  if (backlog.ok) console.log('[dev-improve] 待办队列已刷新: open=' + backlog.open + '/' + backlog.total + ' 来源=' + backlog.activeSources)
  else console.log('[dev-improve] ⚠ 待办刷新失败: ' + (backlog.error || ''))
}
console.log('\n[dev-improve] 档案: ' + (dry ? '(dry-run，未写入)' : archivePath + ' ← genid ' + rec.genid))
process.exit(allGood ? 0 : 1)
