#!/usr/bin/env node
/**
 * dev-behavior.mjs — 二开「隐藏行为测试」：不依赖业务源码真相，只验证候选是否破坏
 * 仓库的硬约束（提示词引用真实存在、脚本语法、受保护文件哈希）。
 *
 * 由 dev-eval 的 `eval-behavior` 门禁调用。只读检查（不写文件），可对 worktree 运行。
 *
 * 检查项（任一失败 → 该门禁 FAIL）：
 *   b1 提示词工具名存在性：teamDevBotSeeds 的 seed 提示词、存量 DB 的当前提示词不得引用
 *      在代码里不存在的工具名（asset_neighbors / asset_batch_add / spawn_task / update_skill）。
 *   b2 脚本语法：package.json 声明的二开/构建相关脚本存在且 `node --check` 通过；
 *      关键单测符号 TestTeamDevBotSeedsShape 存在。
 *   b3 锁清单完整：dev-lock.mjs verify --root <root> 通过（防评测器/门禁被改）。
 *
 * 用法：node scripts/dev-behavior.mjs [--root <dir>] [--json]
 * 退出码：0=全部通过；1=有失败项；2=用法/环境错误。输出 JSON 含 {ok, root, checks:[{label,ok,detail}]}
 */
import { spawnSync } from 'node:child_process'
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
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || path.dirname(HERE))
const jsonOnly = Boolean(args.json)

function done(checks, code) {
  const ok = checks.every((c) => c.ok)
  const summary = { ok, root: rootDir, checks }
  if (jsonOnly) process.stdout.write(JSON.stringify(summary, null, 2) + '\n')
  else {
    console.log(`[dev-behavior] root=${rootDir} checks=${checks.length}`)
    for (const c of checks) console.log(`  ${c.ok ? 'PASS' : 'FAIL'}  ${c.label}${c.ok ? '' : '  ' + String(c.detail || '').slice(0, 200)}`)
  }
  process.exit(code !== undefined ? code : ok ? 0 : 1)
}

const checks = []

// ---------- b1 提示词幽灵工具引用（只查「提示词字符串」语境，工具实现按全仓代码判定） ----------
{
  const seedFile = path.join(rootDir, 'db', 'team_bots_dev_seed.go')
  const seedText = fs.existsSync(seedFile) ? fs.readFileSync(seedFile, 'utf8') : ''
  const hits = []

  // 1) 工具实现存在性：只认「工具注册处」而不是任意字符串字面量（T2-2 强化）
  //    - agent/ 下 readTool("x" / writeTool("x" 注册即视为实现
  //    - server/ 下 wrTool("x" 或 platformToolKeys 列表中的 "x" 视作平台工具实现
  const toolImpl = new Set()
  const toolRegRe = /\b(?:readTool|writeTool|wrTool)\(\s*"([a-z][a-z0-9_]{2,})"/g
  const scanDirs = ['agent', 'server', 'db']
  for (const d of scanDirs) {
    const dir = path.join(rootDir, d)
    if (!fs.existsSync(dir)) continue
    for (const f of fs.readdirSync(dir)) {
      if (!f.endsWith('.go') || f.endsWith('_test.go')) continue
      const t = fs.readFileSync(path.join(dir, f), 'utf8')
      for (const m of t.matchAll(toolRegRe)) toolImpl.add(m[1])
      // 平台工具键列表（platformToolKeys = []string{ "update_skill_file", ... }）
      const block = t.match(/platformToolKeys\s*=\s*\[\]string\{([\s\S]*?)\}/)
      if (block) {
        for (const m of block[1].matchAll(/"([a-z][a-z0-9_]{2,})"/g)) toolImpl.add(m[1])
      }
    }
  }
  for (const need of ['list_assets', 'insert_assets', 'coverage_mark', 'update_skill_file']) {
    if (!toolImpl.has(need)) hits.push('缺少关键工具实现: ' + need)
  }

  // 2) 提示词反引号字符串块：不得出现幽灵工具名（否定语境「没有 X」「不存在 X」「没有 X 工具」放行）
  const blocks = [...seedText.matchAll(/`([^`]*)`/g)].map((m) => m[1]).join('\n')
  const ghost = ['asset_neighbors', 'asset_batch_add', 'spawn_task']
  for (const g of ghost) {
    if (!blocks.includes(g)) continue
    // 允许否定语境：没有/不存在/没有 X 工具/不得引用
    const re = new RegExp('(没有|不存在|无|不得引用|不要引用|不得使用|不要使用)[^。；\\n]{0,20}' + g + '|' + g + '[^。；\\n]{0,10}不(存在|可用)', 'g')
    const total = blocks.split(g).length - 1
    const negated = (blocks.match(re) || []).length
    if (total > negated) hits.push('提示词命中幽灵工具: ' + g + '（出现 ' + total + ' 次，否定语境 ' + negated + ' 次）')
  }
  // update_skill 必须写成 update_skill_file
  const us = /update_skill(?!_file)/.test(blocks)
  if (us) hits.push('提示词用了 update_skill（应为 update_skill_file）')

  checks.push({
    label: 'b1-prompt-tools',
    ok: hits.length === 0,
    detail: hits.join('; '),
  })
}

// ---------- b2 脚本语法与关键单测 ----------
{
  const bad = []
  const pkgPath = path.join(rootDir, 'package.json')
  let scripts = {}
  try {
    scripts = JSON.parse(fs.readFileSync(pkgPath, 'utf8')).scripts || {}
  } catch {
    // 没有 package.json 时只做文件存在性检查
  }
  const mustScripts = ['dev-eval.mjs', 'dev-guard.mjs', 'dev-loop.mjs', 'dev-meta.mjs', 'dev-backlog.mjs', 'dev-lock.mjs', 'dev-behavior.mjs', 'dev-sync.mjs', 'dev-sandbox.mjs']
  for (const f of mustScripts) {
    const p = path.join(rootDir, 'scripts', f)
    if (!fs.existsSync(p)) {
      bad.push('缺少脚本 scripts/' + f)
      continue
    }
    const r = spawnSync(process.execPath, ['--check', p], { encoding: 'utf8', timeout: 60000 })
    if (r.status !== 0) bad.push('node --check 失败: scripts/' + f + ' — ' + ((r.stderr || r.stdout || '').trim().slice(0, 160)))
  }
  const testFile = path.join(rootDir, 'db', 'team_bots_dev_seed_test.go')
  if (!fs.existsSync(testFile) || !fs.readFileSync(testFile, 'utf8').includes('func TestTeamDevBotSeedsShape')) {
    bad.push('缺少关键测试 TestTeamDevBotSeedsShape')
  }
  // T2-1 条件附加校验：按本次改动路径触发 Python/Node 语法检查（不新增 result 标签，避免扰动 eval-integrity 的 expected 集合）
  {
    const git = spawnSync('git', ['-C', rootDir, 'status', '--porcelain'], { encoding: 'utf8', timeout: 30000 })
    const changed = []
    if (git.status === 0) {
      for (const line of (git.stdout || '').split(/\r?\n/)) {
        if (!line.trim()) continue
        let f = line.slice(3).trim()
        if (f.includes(' -> ')) f = f.split(' -> ').pop()
        changed.push(f.replace(/^"|"$/g, ''))
      }
    }
    const pyTargets = changed.filter((f) => f.endsWith('.py') && !f.includes('__pycache__'))
    for (const f of pyTargets.slice(0, 40)) {
      const p = path.join(rootDir, f)
      if (!fs.existsSync(p)) continue
      const r = spawnSync('python3', ['-m', 'py_compile', p], { encoding: 'utf8', timeout: 60000 })
      if (r.status !== 0) bad.push('py_compile 失败: ' + f + ' — ' + ((r.stderr || r.stdout || '').trim().slice(0, 160)))
    }
    const nodeTargets = changed.filter((f) => f.startsWith('scripts/') && f.endsWith('.mjs'))
    for (const f of nodeTargets.slice(0, 40)) {
      const p = path.join(rootDir, f)
      if (!fs.existsSync(p)) continue
      const r = spawnSync(process.execPath, ['--check', p], { encoding: 'utf8', timeout: 60000 })
      if (r.status !== 0) bad.push('node --check 失败: ' + f + ' — ' + ((r.stderr || r.stdout || '').trim().slice(0, 160)))
    }
  }
  checks.push({ label: 'b2-scripts-syntax', ok: bad.length === 0, detail: bad.join('; ') })
}

// ---------- b3 锁清单校验 ----------
{
  const lockScript = path.join(rootDir, 'scripts', 'dev-lock.mjs')
  if (!fs.existsSync(lockScript)) {
    checks.push({ label: 'b3-lock', ok: false, detail: '缺少 scripts/dev-lock.mjs' })
  } else {
    const r = spawnSync(process.execPath, [lockScript, 'verify', '--root', rootDir, '--json'], { encoding: 'utf8', timeout: 60000 })
    let j
    try {
      j = JSON.parse(r.stdout)
    } catch {
      j = null
    }
    checks.push({
      label: 'b3-lock',
      ok: Boolean(j && j.ok),
      detail: j && j.ok ? '' : '锁定不一致或校验失败: ' + ((r.stdout || r.stderr || '').slice(0, 200)),
    })
  }
}

done(checks)
