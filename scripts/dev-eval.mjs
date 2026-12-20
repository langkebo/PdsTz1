#!/usr/bin/env node
/**
 * dev-eval.mjs — 二开评估门禁（P2-13a / HyperAgents 的「评估门控」）
 *
 * 把「改完必须跑」的静态校验汇总成一个可重复执行的脚本，输出 JSON 分数，
 * 供 docs/dev-archive.jsonl 里的每次二开记录打分（valid_parent / score）。
 *
 * 用法：
 *   node scripts/dev-eval.mjs            # 跑全部校验并打印 JSON
 *   node scripts/dev-eval.mjs --json     # 只输出 JSON（便于管道）
 *   node scripts/dev-eval.mjs --root <PdsTz根目录>
 *
 * 退出码：0 = 全部通过；非 0 = 有失败项（结果仍打印 JSON）。
 *
 * 注意：不跑 go test ./...（Windows 有 6 个平台差异失败包会噪声），只跑与二开最相关的
 * 新增单测，并对 go vet / go build / 三个 patch --check / sanitize --check 做门禁。
 */
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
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
  if (process.platform === 'win32') return 'C:/Users/tzd/sdk/go/bin/go.exe'
  for (const p of ['/usr/local/go/bin/go', '/usr/bin/go']) {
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

const results = []
// 评测器锁定校验：受保护评测脚本/门禁测试的 sha256 必须与 scripts/dev-lock.json 一致，
// 防止直接改基线前篡改评测口径（人工改评测器后须运行 dev-lock.mjs update 并提交）。
const lockScript = path.join(HERE, 'dev-lock.mjs')
if (fs.existsSync(lockScript)) {
  results.push(run('eval-lock', NODE, [lockScript, 'verify', '--root', rootDir, '--json']))
} else {
  results.push({ label: 'eval-lock', ok: false, code: -1, durationMs: 0, detail: '缺少 scripts/dev-lock.mjs（无法校验评测器锁定清单）' })
}
results.push(run('go-vet', GO, ['vet', './config/', './server/', './cmd/pdstz']))
results.push(run('go-build', GO, ['build', '-tags', 'embedui', '-o', 'pdstz.exe', './cmd/pdstz'], { timeout: 300000 }))
results.push(
  run('go-test', GO, [
    'test', './server/', './db/',
    '-run', 'TestEnsureDSHSeed|TestStaticCheckSeedAndDrift|TestStaticCheckVendorTgz|TestStaticCheckPentest030|TestStaticCheckBotModelEffort|TestDualWriteTokenRenew|TestEnvWithoutElectronRunAsNode|TestTeamDevBotSeedsShape',
    '-count=1',
  ])
)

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
  const scArgs = sc === 'sanitize-seed.mjs' ? ['--check'] : ['--check']
  results.push(run(sc.replace('.mjs', ''), NODE, [script, ...scArgs]))
}

const passed = results.filter((r) => r.ok).length
const total = results.length
const failed = results.filter((r) => !r.ok)
const score = total === 0 ? 0 : Math.round((passed / total) * 100) / 100

const summary = {
  ts: new Date().toISOString(),
  root: rootDir,
  score,
  passed,
  total,
  results,
}

if (jsonOnly) {
  process.stdout.write(JSON.stringify(summary, null, 2) + '\n')
} else {
  for (const r of results) {
    console.log(`${r.ok ? 'PASS' : 'FAIL'}  ${r.label}${r.ok ? '' : '  ' + r.detail}`)
  }
  console.log(`\nscore ${passed}/${total} = ${score}`)
  console.log(JSON.stringify({ ts: summary.ts, score, passed, total }, null, 0))
}

process.exit(failed.length === 0 ? 0 : 1)
