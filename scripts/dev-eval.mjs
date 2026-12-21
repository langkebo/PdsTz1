#!/usr/bin/env node
/**
 * dev-eval.mjs — 二开评估门禁（P2-13a / HyperAgents 的「评估门控」）
 *
 * 把「改完必须跑」的静态与行为校验汇总成一个可重复执行的脚本，输出 JSON 连续分，
 * 供 docs/dev-archive.jsonl 里的每次二开记录打分（valid_parent / score）。
 *
 * 用法：
 *   node scripts/dev-eval.mjs            # 跑全部校验并打印 JSON
 *   node scripts/dev-eval.mjs --json     # 只输出 JSON（便于管道）
 *   node scripts/dev-eval.mjs --root <PdsTz根目录>
 *
 * 退出码：0 = 达到通过门槛（score>=threshold 且全部 required 门禁通过）；非 0 = 有失败项（结果仍打印 JSON）。
 *
 * 门禁分层（权重来自 scripts/dev-policy.json 的 eval.weights；缺省权重=1）：
 *   必过常驻：eval-lock（受保护文件哈希）、eval-integrity（门禁集合/权重/门槛未被削弱）
 *   常规门禁：go-vet / go-build / go-test / eval-behavior（隐藏行为测试）/ patch-* --check /
 *             sanitize-seed --check / fix-bot-model-effort --check / fix-pnpm-link --check
 * 连续分：score = Σ(通过项权重) / Σ(全部项权重)，按 4 位小数。
 *
 * 注意：不跑 go test ./...（Windows 有 6 个平台差异失败包会噪声），只跑与二开最相关的
 * 新增单测，并对 go vet / go build / 六个 patch/sanitize --check / 隐藏行为测试做门禁。
 */
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const args = process.argv.slice(2)
const jsonOnly = args.includes('--json')
let rootDir = process.env.PDSTZ_ROOT || path.dirname(HERE)
const ri = args.indexOf('--root')
if (ri >= 0 && args[ri + 1]) rootDir = path.resolve(args[ri + 1])

function resolveGo() {
  if (process.env.PDSTZ_GO) return process.env.PDSTZ_GO
  // 跨平台探测：Windows 候选路径先查存在再用，最后回退到 PATH（resolveGo 可移植，见自审 T0-1）
  const candidates = process.platform === 'win32'
    ? ['C:/Users/tzd/sdk/go/bin/go.exe', 'C:/Go/bin/go.exe', 'C:/Program Files/Go/bin/go.exe', 'C:/sdk/go/bin/go.exe']
    : ['/usr/local/go/bin/go', '/usr/bin/go']
  for (const p of candidates) {
    if (fs.existsSync(p)) return p
  }
  return 'go'
}
const GO = resolveGo()
const NODE = process.env.PDSTZ_NODE || process.execPath

function run(label, cmd, cmdArgs, opts = {}) {
  const t0 = Date.now()
  const r = spawnSync(cmd, cmdArgs, {
    cwd: rootDir,
    encoding: 'utf8',
    timeout: opts.timeout || 180000,
    shell: false,
  })
  const ok = r.status === 0
  const out = (r.stdout || '') + (r.stderr || '')
  return {
    label,
    ok,
    code: r.status,
    durationMs: Date.now() - t0,
    detail: ok ? '' : out.trim().slice(-500),
  }
}

function readPolicy() {
  const p = path.join(HERE, 'dev-policy.json')
  try {
    return JSON.parse(fs.readFileSync(p, 'utf8'))
  } catch {
    return null
  }
}

const policy = readPolicy() || {}
const evalCfg = policy.eval || {}
const weights = evalCfg.weights || {}
const thresholds = evalCfg.thresholds || {}
const expectedList = Array.isArray(evalCfg.expected) ? evalCfg.expected : []
const weightOf = (label) => (typeof weights[label] === 'number' ? weights[label] : 1)

function integrityCheck(results) {
  const problems = []
  // eval-integrity 自身不在 results 里（它就是本函数的结果），用加上它的全集判断
  const labels = new Set([...results.map((r) => r.label), 'eval-integrity'])
  if (expectedList.length) {
    for (const e of expectedList) if (!labels.has(e)) problems.push('缺少预期门禁: ' + e)
    for (const l of labels) if (!expectedList.includes(l)) problems.push('出现未登记的额外门禁: ' + l)
  }
  for (const must of ['eval-lock', 'eval-integrity', 'go-vet', 'go-build', 'go-test', 'eval-behavior']) {
    if (!labels.has(must)) problems.push('基线门禁缺失: ' + must)
    if (weightOf(must) < 1) problems.push('基线门禁权重异常: ' + must)
  }
  if (typeof thresholds.score !== 'number' || thresholds.score <= 0) problems.push('thresholds.score 非法')
  if (!Array.isArray(thresholds.required) || thresholds.required.length === 0) problems.push('thresholds.required 为空')
  for (const req of thresholds.required || []) {
    if (expectedList.length && !expectedList.includes(req)) problems.push('required 门禁不在 expected 中: ' + req)
  }
  return problems
}

const results = []

// 评测器锁定校验（受保护文件 sha256 必须与 scripts/dev-lock.json 一致）
const lockScript = path.join(HERE, 'dev-lock.mjs')
if (fs.existsSync(lockScript)) {
  results.push(run('eval-lock', NODE, [lockScript, 'verify', '--root', rootDir, '--json']))
} else {
  results.push({ label: 'eval-lock', ok: false, code: -1, durationMs: 0, detail: '缺少 scripts/dev-lock.mjs' })
}

results.push(run('go-vet', GO, ['vet', './config/', './server/', './cmd/pdstz']))
// T0-2: go-build 输出到临时目录，避免覆盖运行中根 pdstz.exe（--keep-out 保留产物便于排查）
const buildOut = path.join(os.tmpdir(), `pdstz-deveval-build-${process.pid}${process.platform === 'win32' ? '.exe' : ''}`)
results.push(run('go-build', GO, ['build', '-tags', 'embedui', '-o', buildOut, './cmd/pdstz'], { timeout: 300000 }))
if (!args.includes('--keep-out')) {
  try { fs.unlinkSync(buildOut) } catch {}
}
results.push(
  run('go-test', GO, [
    'test', './server/', './db/',
    '-run', 'TestEnsureDSHSeed|TestStaticCheckSeedAndDrift|TestStaticCheckVendorTgz|TestStaticCheckPentest030|TestStaticCheckBotModelEffort|TestDualWriteTokenRenew|TestEnvWithoutElectronRunAsNode|TestTeamDevBotSeedsShape',
    '-count=1',
  ])
)

// 隐藏行为测试（提示词幽灵工具、脚本语法、锁清单）
const behaviorScript = path.join(HERE, 'dev-behavior.mjs')
if (fs.existsSync(behaviorScript)) {
  results.push(run('eval-behavior', NODE, [behaviorScript, '--root', rootDir, '--json']))
} else {
  results.push({ label: 'eval-behavior', ok: false, code: -1, durationMs: 0, detail: '缺少 scripts/dev-behavior.mjs' })
}

for (const sc of [
  'patch-app-asar.mjs',
  'patch-dsbot-dsh030.mjs',
  'patch-dsh-pentest-dsh030.mjs',
  'sanitize-seed.mjs',
  'fix-bot-model-effort.mjs',
  'fix-pnpm-link.mjs',
]) {
  const script = path.join(rootDir, 'scripts', sc)
  if (!fs.existsSync(script)) {
    results.push({ label: sc.replace('.mjs', ''), ok: false, code: -1, durationMs: 0, detail: 'script missing' })
    continue
  }
  results.push(run(sc.replace('.mjs', ''), NODE, [script, '--check']))
}

// 完整性校验：放在最后，看全部结果
{
  const problems = integrityCheck(results)
  results.push({
    label: 'eval-integrity',
    ok: problems.length === 0,
    code: problems.length ? 1 : 0,
    durationMs: 0,
    detail: problems.join('; '),
  })
}

// 计算连续分与有效门禁集合
const totalWeight = results.reduce((s, r) => s + weightOf(r.label), 0)
const passedWeight = results.reduce((s, r) => s + (r.ok ? weightOf(r.label) : 0), 0)
const score = totalWeight > 0 ? Math.round((passedWeight / totalWeight) * 10000) / 10000 : 0
const passed = results.filter((r) => r.ok).length
const total = results.length
const requiredList = Array.isArray(thresholds.required) ? thresholds.required : []
const requiredOk = requiredList.every((l) => {
  const r = results.find((x) => x.label === l)
  return r && r.ok
})
const effectiveGate = requiredOk && score >= (typeof thresholds.score === 'number' ? thresholds.score : 1)

const summary = {
  ts: new Date().toISOString(),
  root: rootDir,
  go: GO,
  score,
  passed,
  total,
  passedWeight,
  totalWeight,
  ok: effectiveGate,
  thresholds: { score: thresholds.score, required: requiredList },
  requiredOk,
  results,
}

if (jsonOnly) {
  process.stdout.write(JSON.stringify(summary, null, 2) + '\n')
} else {
  for (const r of results) {
    console.log(`${r.ok ? 'PASS' : 'FAIL'}  ${r.label} (w=${weightOf(r.label)})${r.ok ? '' : '  ' + r.detail}`)
  }
  console.log(`\nscore ${passed}/${total} passed, weighted=${passedWeight}/${totalWeight} = ${score} (gate=${effectiveGate})`)
  console.log(JSON.stringify({ ts: summary.ts, score, passed, total, ok: effectiveGate }, null, 0))
}

process.exit(effectiveGate ? 0 : 1)
