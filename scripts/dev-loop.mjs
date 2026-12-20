#!/usr/bin/env node
/**
 * dev-loop.mjs — 二开自改进闭环编排（HyperAgents 式：选父代 → 隔离 worktree → 锁定门禁 → 入档）
 *
 * 定位：只做编排与校验，不调用 LLM、不自动合并主分支。真正的代码修改由二开 Bot 在
 * prepare 生成的隔离 worktree 里完成；collect 负责守门、跑门禁、保存补丁、写档案。
 *
 * 子命令：
 *   node scripts/dev-loop.mjs prepare --task "<任务>" --agent <team_dev_app|team_dev_dsh>
 *        [--from-backlog | --backlog-id bl-NNN]
 *        [--parent <genid>] [--pick score_child_prop|best|last|random] [--base <ref>]
 *        [--worktree-root <dir>] [--root <dir>] [--json]
 *        按档案选父代，基于 base 建 dev/gen<N> 分支与 worktree，打印任务包。
 *        --from-backlog 取 docs/dev-backlog.json 最优先 open 待办作为任务（--backlog-id 指定项），
 *        prepare 时标记 in_progress，collect 全绿自动 done、失败退回 open。
 *
 *   node scripts/dev-loop.mjs collect --gen <N> [--sandbox] [--root <dir>] [--json]
 *        对 worktree 跑 dev-guard（红线/评测器保护）→ 保存 git diff 到
 *        docs/dev-loop-patches/gen<N>.patch → 跑 dev-eval 门禁 → 追加
 *        docs/dev-archive.jsonl（valid_parent / score / review_required）。
 *        --sandbox（或 env PDSTZ_DEV_SANDBOX=1）：优先用 scripts/dev-sandbox.mjs verify 在一次性
 *        Docker 容器（无网络、只读挂载源码、资源上限、运行后销毁）内跑 dev-eval；docker/镜像
 *        不可用时若未设 DEV_SANDBOX_ALLOW_LOCAL=1 则报错（不静默降级、不冒充沙箱通过）。
 *
 *   node scripts/dev-loop.mjs pr --gen <N> [--root <dir>] [--json]
 *        为已 collect 的候选生成 PR 草稿（docs/dev-loop-pr/genN.md），并把 worktree 分支提交到本地 dev/genN。
 *
 *   node scripts/dev-loop.mjs status [--root <dir>] [--json]
 *   node scripts/dev-loop.mjs cleanup --gen <N> [--root <dir>] [--json]
 *        移除 worktree 与分支（合入后清理，或废弃候选）。
 *
 * 约束：主工作区（--root）需为 git 仓库且已跟踪文件干净（先提交基线）；
 * 候选 worktree 中的 protected/forbidden 改动会被 dev-guard 拒绝，不入档。
 */
import { spawnSync } from 'node:child_process'
import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const SCRIPT_ROOT = path.dirname(HERE)
const LINKED_RUNTIME = ['dsh-home', 'dsh-home-seed', 'resources', 'web/node_modules']
const COPIED_RUNTIME = ['server/webui/dist']

function parseArgs(argv) {
  const out = { _: [] }
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]
    if (a.startsWith('--')) {
      const k = a.slice(2)
      if (k.includes('=')) {
        const idx = k.indexOf('=')
        out[k.slice(0, idx)] = k.slice(idx + 1)
      } else if (i + 1 < argv.length && !argv[i + 1].startsWith('--')) {
        out[k] = argv[++i]
      } else {
        out[k] = true
      }
    } else {
      out._.push(a)
    }
  }
  return out
}

const args = parseArgs(process.argv.slice(2))
const cmd = args._[0] || 'status'
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || SCRIPT_ROOT)
const jsonOnly = Boolean(args.json)

function die(msg, code = 2) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  else console.error('[dev-loop] ' + msg)
  process.exit(code)
}

function git(dir, gitArgs, opts = {}) {
  return spawnSync('git', ['-C', dir, '-c', 'core.quotepath=false', ...gitArgs], {
    encoding: 'utf8',
    timeout: opts.timeout || 120000,
    maxBuffer: 32 * 1024 * 1024,
  })
}

function sha256(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex')
}

function archivePath(root) {
  return path.join(root, 'docs', 'dev-archive.jsonl')
}

function readArchive(root) {
  const p = archivePath(root)
  if (!fs.existsSync(p)) return []
  const out = []
  for (const line of fs.readFileSync(p, 'utf8').split(/\r?\n/)) {
    if (!line.trim()) continue
    try {
      out.push(JSON.parse(line))
    } catch {
      // 忽略损坏行，保留其余档案
    }
  }
  return out
}

function appendArchive(root, rec) {
  const p = archivePath(root)
  fs.mkdirSync(path.dirname(p), { recursive: true })
  let prefix = ''
  if (fs.existsSync(p)) {
    const cur = fs.readFileSync(p, 'utf8')
    if (cur.length && !cur.endsWith('\n')) prefix = '\n'
  }
  fs.appendFileSync(p, prefix + JSON.stringify(rec) + '\n')
}

function stateDir(root) {
  return path.join(root, 'data', 'dev-loop')
}

function stateFile(root, genid) {
  return path.join(stateDir(root), 'gen' + genid + '.json')
}

function readState(root, genid) {
  const p = stateFile(root, genid)
  if (!fs.existsSync(p)) die('找不到 gen' + genid + ' 的状态文件: ' + p + '（是否先跑了 prepare？）')
  try {
    return JSON.parse(fs.readFileSync(p, 'utf8'))
  } catch (e) {
    die('状态文件损坏: ' + e.message)
  }
}

function writeState(root, state) {
  const p = stateFile(root, state.genid)
  fs.mkdirSync(path.dirname(p), { recursive: true })
  fs.writeFileSync(p, JSON.stringify(state, null, 2) + '\n')
}

function scoreOf(r) {
  if (r && r.eval && typeof r.eval.score === 'number') return r.eval.score
  if (r && typeof r.score === 'number') return r.score
  if (r && r.eval && typeof r.eval.dev_eval === 'string') {
    const m = r.eval.dev_eval.match(/^(\d+)\s*\/\s*(\d+)$/)
    if (m && Number(m[2]) > 0) return Number(m[1]) / Number(m[2])
  }
  return r && r.valid_parent ? 1 : 0.5
}

function pickParent(records, pickMode, explicit, children) {
  const valid = records.filter((r) => r && r.valid_parent === true && Number(r.genid) > 0)
  if (!valid.length) return null
  if (explicit !== undefined) {
    const g = Number(explicit)
    const hit = valid.find((r) => Number(r.genid) === g)
    if (!hit) die('--parent ' + explicit + ' 不是有效的 valid_parent 档案')
    return hit
  }
  const mode = String(pickMode || 'score_child_prop')
  if (mode === 'last') return valid.slice().sort((a, b) => Number(b.genid) - Number(a.genid))[0]
  if (mode === 'best') {
    return valid
      .slice()
      .sort((a, b) => scoreOf(b) - scoreOf(a) || Number(b.genid) - Number(a.genid))[0]
  }
  if (mode === 'random') return valid[Math.floor(Math.random() * valid.length)]
  if (mode !== 'score_child_prop') die('未知 --pick: ' + mode)
  // score_child_prop：权重 = 分数 × (1 + 子代数)，让「高分且被继续采用」的节点更可能被选为父代
  const weights = valid.map((r) => Math.max(0.05, scoreOf(r)) * (1 + (children.get(Number(r.genid)) || 0)))
  const total = weights.reduce((a, b) => a + b, 0)
  let x = Math.random() * total
  for (let i = 0; i < valid.length; i++) {
    x -= weights[i]
    if (x <= 0) return valid[i]
  }
  return valid[valid.length - 1]
}

function runNode(scriptPath, scriptArgs, opts = {}) {
  return spawnSync(process.execPath, [scriptPath, ...scriptArgs], {
    encoding: 'utf8',
    timeout: opts.timeout || 600000,
    maxBuffer: 32 * 1024 * 1024,
    cwd: opts.cwd || rootDir,
  })
}

function runGuard(wt, base) {
  const guardScript = path.join(rootDir, 'scripts', 'dev-guard.mjs')
  if (!fs.existsSync(guardScript)) die('找不到 dev-guard.mjs: ' + guardScript)
  const r = runNode(guardScript, ['--root', wt, '--base', base, '--json'], { timeout: 120000 })
  let out
  try {
    out = JSON.parse(r.stdout)
  } catch {
    return {
      ok: false,
      violations: [{ path: '(guard)', kind: 'error', pattern: '', reason: 'dev-guard 输出无法解析: ' + (r.stdout || r.stderr || '').slice(0, 300) }],
      sensitive: [],
      files: [],
    }
  }
  return out
}

/** 在一次性 Docker 容器里跑 dev-eval（--sandbox 模式）；不可用时返回 {degraded:true,...} 或失败 */
function runEvalSandbox(wt) {
  const sandboxScript = path.join(rootDir, 'scripts', 'dev-sandbox.mjs')
  if (!fs.existsSync(sandboxScript)) return { ok: false, error: '缺少 scripts/dev-sandbox.mjs（无法进行沙箱校验）' }
  const allowLocal = process.env.DEV_SANDBOX_ALLOW_LOCAL === '1'
  const sArgs = [sandboxScript, 'verify', '--root', wt, '--json', ...(allowLocal ? ['--allow-local'] : [])]
  const r = runNode(sandboxScript, sArgs, { timeout: 600000 })
  let j
  try {
    j = JSON.parse(r.stdout)
  } catch {
    return { ok: false, error: 'dev-sandbox 输出不是 JSON: ' + (r.stdout || r.stderr || '').slice(0, 400), sandbox: { degraded: false } }
  }
  if (!j.eval) return { ok: false, error: j.error || j.note || 'dev-sandbox 校验未产生 eval 结果', sandbox: j.sandbox || { degraded: false } }
  return {
    ts: j.eval.ts || new Date().toISOString(),
    root: wt,
    score: j.eval.score,
    passed: j.eval.passed,
    total: j.eval.total,
    passedWeight: j.eval.passedWeight,
    totalWeight: j.eval.totalWeight,
    ok: j.eval.gate === true,
    results: j.eval.results || [],
    sandbox: j.sandbox || { degraded: false, image: '' },
    ...(j.eval.error ? { error: j.eval.error } : {}),
  }
}

function runEval(wt) {
  const evalScript = path.join(rootDir, 'scripts', 'dev-eval.mjs')
  if (!fs.existsSync(evalScript)) die('找不到 dev-eval.mjs: ' + evalScript)
  const r = runNode(evalScript, ['--root', wt, '--json'], { timeout: 600000 })
  let summary
  try {
    summary = JSON.parse(r.stdout)
  } catch {
    return { ok: false, error: 'dev-eval 输出不是 JSON: ' + (r.stdout || r.stderr || '').slice(-500), passed: 0, total: 0, score: 0, results: [] }
  }
  return summary
}

function linkRuntime(root, wt) {
  for (const rel of LINKED_RUNTIME) {
    const src = path.join(root, rel)
    const dst = path.join(wt, rel)
    if (!fs.existsSync(src) || fs.existsSync(dst)) continue
    fs.mkdirSync(path.dirname(dst), { recursive: true })
    fs.symlinkSync(path.resolve(src), dst, process.platform === 'win32' ? 'junction' : 'dir')
  }
  for (const rel of COPIED_RUNTIME) {
    const src = path.join(root, rel)
    const dst = path.join(wt, rel)
    if (!fs.existsSync(src) || fs.existsSync(dst)) continue
    fs.mkdirSync(path.dirname(dst), { recursive: true })
    fs.cpSync(src, dst, { recursive: true })
  }
}

function assertGitRoot(root) {
  const r = git(root, ['rev-parse', '--is-inside-work-tree'])
  if (r.status !== 0 || r.stdout.trim() !== 'true') die('不是 git 仓库: ' + root)
}

function runBacklog(blArgs) {
  const blScript = path.join(rootDir, 'scripts', 'dev-backlog.mjs')
  if (!fs.existsSync(blScript)) return { ok: false, error: '找不到 dev-backlog.mjs: ' + blScript }
  const r = runNode(blScript, [...blArgs, '--root', rootDir, '--json'], { timeout: 60000 })
  try {
    return JSON.parse(r.stdout)
  } catch {
    return { ok: false, error: 'dev-backlog 输出无法解析: ' + (r.stderr || r.stdout || '').slice(0, 200) }
  }
}

function loadBacklogItem() {
  const wantId = typeof args['backlog-id'] === 'string' ? args['backlog-id'].trim() : ''
  if (!args['from-backlog'] && !wantId) return null
  let item = null
  if (wantId) {
    const bo = runBacklog(['list', '--status', 'all'])
    if (!bo.ok) die(bo.error || '读取待办队列失败')
    item = (bo.items || []).find((x) => x.id === wantId) || null
    if (!item) die('找不到待办: ' + wantId + '（先跑 node scripts/dev-backlog.mjs refresh/list）')
    if (item.status !== 'open') die('待办 ' + item.id + ' 状态为 ' + item.status + '，需为 open 才能派单')
  } else {
    const bo = runBacklog(['next'])
    if (!bo.ok) die(bo.error || '读取待办队列失败')
    item = bo.item || null
    if (!item) die('待办队列没有 open 项；先跑 node scripts/dev-backlog.mjs refresh，或改用 --task 手工任务')
  }
  return item
}

function cmdPrepare() {
  assertGitRoot(rootDir)
  const backlogItem = loadBacklogItem()
  let task = typeof args.task === 'string' ? args.task.trim() : ''
  if (!task && backlogItem) {
    task = backlogItem.title + (backlogItem.detail ? '（' + backlogItem.detail + '）' : '')
  }
  const agent = typeof args.agent === 'string' ? args.agent.trim() : ''
  if (!task) die('prepare 需要 --task "<任务说明>"（或 --from-backlog / --backlog-id 从待办队列取任务）')
  if (!['team_dev_app', 'team_dev_dsh'].includes(agent)) die('--agent 必须是 team_dev_app 或 team_dev_dsh')
  const dirty = git(rootDir, ['status', '--porcelain', '--untracked-files=no'])
  if (dirty.status === 0 && dirty.stdout.trim() !== '') {
    die('主工作区有未提交的已跟踪改动，请先提交基线（git commit）再 prepare：\n' + dirty.stdout.trim().split('\n').slice(0, 8).join('\n'))
  }
  const baseRef = String(args.base || 'HEAD')
  const baseRev = git(rootDir, ['rev-parse', '--verify', baseRef + '^{commit}'])
  if (baseRev.status !== 0) die('无效的 base ref: ' + baseRef)
  const base = baseRev.stdout.trim()

  const records = readArchive(rootDir)
  const maxGen = records.reduce((m, r) => Math.max(m, Number(r.genid) || 0), 0)
  const genid = maxGen + 1
  const children = new Map()
  for (const r of records) {
    const p = Number(r.parent) || 0
    if (p > 0) children.set(p, (children.get(p) || 0) + 1)
  }
  const parentRec = pickParent(records, args.pick, args.parent, children)
  if (!parentRec) die('档案里没有 valid_parent，无法选父代；先按人工基线跑一次 dev-eval 并归档')
  const parent = Number(parentRec.genid)

  const wtRoot = path.resolve(
    args['worktree-root'] || process.env.PDSTZ_DEV_WORKTREE_ROOT || path.join(path.dirname(rootDir), path.basename(rootDir) + '-worktrees')
  )
  const wt = path.join(wtRoot, 'gen' + genid)
  const branch = 'dev/gen' + genid
  if (fs.existsSync(wt)) die('worktree 路径已存在: ' + wt)
  fs.mkdirSync(wtRoot, { recursive: true })
  const add = git(rootDir, ['worktree', 'add', '-f', '-b', branch, wt, base])
  if (add.status !== 0) die('创建 worktree 失败: ' + (add.stderr || add.stdout).trim())
  linkRuntime(rootDir, wt)

  const state = {
    genid,
    parent,
    parentScore: scoreOf(parentRec),
    parentPick: args.parent !== undefined ? 'explicit' : String(args.pick || 'score_child_prop'),
    agent,
    task,
    base,
    baseRef,
    branch,
    worktree: wt,
    status: 'pending',
    backlogId: backlogItem ? backlogItem.id : null,
    createdAt: new Date().toISOString(),
  }
  writeState(rootDir, state)
  if (backlogItem) {
    const setRes = runBacklog(['set', '--id', backlogItem.id, '--status', 'in_progress', '--gen', String(genid), '--note', 'dev-loop prepare gen' + genid])
    if (!setRes.ok) console.error('[dev-loop] 警告：待办 ' + backlogItem.id + ' 状态回写失败: ' + (setRes.error || ''))
  }

  const taskPrompt = [
    '=== PdsTz 二开任务包 gen' + genid + ' ===',
    'agent: ' + agent,
    'parent: gen' + parent + ' (score=' + state.parentScore + ')',
    'base: ' + base + ' (' + baseRef + ')',
    'branch: ' + branch,
    'worktree: ' + wt,
    ...(backlogItem ? ['backlog: ' + backlogItem.id + ' [' + backlogItem.severity + '] source=' + backlogItem.source] : []),
    'task: ' + task,
    '',
    '要求（交给子代理，或主控自己执行）：',
    '1. 只在上面 worktree 内改文件（cd 到该目录）；不要改主工作区源码，不要合并/覆盖运行中的服务与二进制。',
    '2. 先读 skills/pdstz-dev/SKILL.md 与 docs/优化方案-2026-12-20-二开团队自改进.md；遵守全部红线。',
    '3. 禁止修改评测器/策略/门禁测试：scripts/dev-eval.mjs、scripts/dev-guard.mjs、scripts/dev-loop.mjs、scripts/dev-improve.mjs、scripts/dev-policy.json 及 protected 测试文件；禁止触碰 forbidden 路径（dsh-home/**、data/**、pgdata/**、c2-vshell/conf/**、凭据等）。',
    '4. 改完在 worktree 内执行：',
    '   node scripts/dev-guard.mjs --base ' + base,
    '   node scripts/dev-eval.mjs --root ' + wt + ' --json',
    '   以及本次改动对应的定向校验（go test / sh -n / py_compile / node --check 等）。',
    '5. 回报：worktree 路径、base、git diff --name-only 列表、guard 结果、eval 分数与失败项、需要人工复核的点',
    '   （如涉及敏感路径）；不要自行 commit 到主分支。',
    '6. 主控在 PdsTz 根目录收口：node scripts/dev-loop.mjs collect --gen ' + genid,
    '',
    '说明：worktree 是隔离副本（git worktree + 运行目录链接/复制），不会动主工作区；',
    '若处于非 git 环境或 worktree 不可用，请退回人工基线流程并在回报里注明，不要伪装通过。',
  ].join('\n')

  if (jsonOnly) {
    process.stdout.write(
      JSON.stringify(
        { ok: true, genid, parent, agent, base, baseRef, branch, worktree: wt, backlogId: state.backlogId, stateFile: stateFile(rootDir, genid), taskPrompt },
        null,
        2
      ) + '\n'
    )
  } else {
    console.log(taskPrompt)
  }
}

function runtimeExcludes() {
  return [...LINKED_RUNTIME, ...COPIED_RUNTIME].map((p) => ':(exclude)' + p)
}

function cmdCollect() {
  assertGitRoot(rootDir)
  const genid = Number(args.gen)
  if (!genid) die('collect 需要 --gen <N>')
  const state = readState(rootDir, genid)
  const wt = state.worktree
  if (!fs.existsSync(wt)) die('worktree 不存在: ' + wt)
  const base = state.base

  const guardRes = runGuard(wt, base)
  if (!guardRes.ok) {
    state.lastGuardErrorAt = new Date().toISOString()
    writeState(rootDir, state)
    if (jsonOnly) {
      process.stdout.write(JSON.stringify({ ok: false, genid, guard: guardRes }, null, 2) + '\n')
    } else {
      console.log('[dev-loop] collect 被 dev-guard 拒绝（未入档）：')
      for (const v of guardRes.violations || []) {
        console.log('  FAIL ' + v.kind + ' ' + v.path + ' — ' + v.reason)
      }
    }
    process.exit(2)
  }

  const files = guardRes.files || []
  if (!files.length) {
    if (!jsonOnly) console.log('[dev-loop] gen' + genid + ' 没有改动文件，未入档')
    else process.stdout.write(JSON.stringify({ ok: false, genid, error: 'no changes' }) + '\n')
    process.exit(2)
  }

  // 将候选改动（含新增文件）暂存进 worktree 分支索引，便于生成完整补丁
  const add = git(wt, ['add', '-A', '--', '.', ...runtimeExcludes()])
  if (add.status !== 0) die('git add 失败: ' + (add.stderr || add.stdout).trim())
  const diff = spawnSync('git', ['-C', wt, '-c', 'core.quotepath=false', 'diff', '--cached', '--binary', base, '--'], {
    encoding: 'buffer',
    timeout: 120000,
    maxBuffer: 64 * 1024 * 1024,
  })
  if (diff.status !== 0) die('生成补丁失败: ' + String(diff.stderr || '').slice(0, 300))
  const patchDirRel = path.join('docs', 'dev-loop-patches')
  const patchRel = path.join(patchDirRel, 'gen' + genid + '.patch')
  const patchAbs = path.join(rootDir, patchRel)
  fs.mkdirSync(path.dirname(patchAbs), { recursive: true })
  fs.writeFileSync(patchAbs, diff.stdout)
  const patchInfo = { path: patchRel.replace(/\\/g, '/'), bytes: diff.stdout.length, sha256: sha256(diff.stdout) }

  const useSandbox = Boolean(args.sandbox) || process.env.PDSTZ_DEV_SANDBOX === '1'
  const summary = useSandbox ? runEvalSandbox(wt) : runEval(wt)
  if (useSandbox && summary.error && !summary.total) {
    // 沙箱不可用或报错：不要静默降级（除非 DEV_SANDBOX_ALLOW_LOCAL 已让 runner 降级）
    if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, genid, error: summary.error, sandbox: summary.sandbox || null }, null, 2) + '\n')
    else console.error('[dev-loop] 沙箱校验失败: ' + summary.error)
    process.exit(2)
  }
  const results = (summary.results || []).map((r) => ({
    label: r.label,
    ok: Boolean(r.ok),
    durationMs: r.durationMs || 0,
    ...(r.ok ? {} : { detail: String(r.detail || '').slice(0, 300) }),
  }))
  const passed = Number(summary.passed) || 0
  const total = Number(summary.total) || 0
  // 连续分：优先用 dev-eval 的加权分；老版 dev-eval 没有 score 时退回 passed/total
  const score = typeof summary.score === 'number' ? summary.score : total > 0 ? passed / total : 0
  const allPass = summary.ok === true && !summary.error
  const sensitive = (guardRes.sensitive || []).map((s) => s.path)
  const reviewRequired = sensitive.length > 0 || Boolean(summary.error)

  // 与父代档案对比回归/修复
  const records = readArchive(rootDir)
  const parentRec = records.find((r) => Number(r.genid) === Number(state.parent))
  const prevRes = new Map(
    ((parentRec && parentRec.eval && parentRec.eval.results) || []).map((r) => [r.label, Boolean(r.ok)])
  )
  const regressions = []
  const fixes = []
  for (const r of results) {
    const prev = prevRes.get(r.label)
    if (prev === true && r.ok === false) regressions.push(r.label)
    if (prev === false && r.ok === true) fixes.push(r.label)
  }
  const notes =
    'dev-loop collect; agent=' + state.agent + '; parent=gen' + state.parent +
    '; review_required=' + reviewRequired +
    '; regressions=' + (regressions.length ? regressions.join(',') : 'none') +
    '; fixes=' + (fixes.length ? fixes.join(',') : 'none') +
    (summary.error ? '; eval_error=' + String(summary.error).slice(0, 200) : '')

  const rec = {
    genid,
    ts: new Date().toISOString(),
    task: state.task,
    parent: state.parent,
    agent: state.agent,
    files,
    patch: patchInfo,
    eval: {
      dev_eval: passed + '/' + total,
      score: Number(score.toFixed(4)),
      weighted: { passed: summary.passedWeight, total: summary.totalWeight },
      gate: Boolean(summary.ok),
      results,
      ...(summary.error ? { error: String(summary.error).slice(0, 300) } : {}),
    },
    guard: { ok: true, sensitive },
    ...(useSandbox ? { sandbox: { degraded: Boolean(summary.sandbox && summary.sandbox.degraded), image: (summary.sandbox && summary.sandbox.image) || '', network: (summary.sandbox && summary.sandbox.network) || '' } } : {}),
    valid_parent: allPass,
    review_required: reviewRequired,
    commit: '',
    notes,
  }
  appendArchive(rootDir, rec)

  state.status = 'collected'
  state.collectedAt = rec.ts
  state.validParent = allPass
  state.score = rec.eval.score
  state.patch = patchInfo
  state.reviewRequired = reviewRequired
  writeState(rootDir, state)

  let backlogUpdate = null
  if (state.backlogId) {
    backlogUpdate = runBacklog([
      'set', '--id', state.backlogId,
      '--status', allPass ? 'done' : 'open',
      '--by', 'collect',
      '--gen', String(genid),
      '--note', 'dev-loop collect score=' + passed + '/' + total + (allPass ? '' : ' (valid_parent=false，待办退回 open)'),
    ])
    if (!backlogUpdate.ok) console.error('[dev-loop] 警告：待办 ' + state.backlogId + ' 状态回写失败: ' + (backlogUpdate.error || ''))
  }

  if (jsonOnly) {
    process.stdout.write(
      JSON.stringify(
        { ok: allPass, genid, valid_parent: allPass, score: rec.eval.score, passed, total, guard: { ok: true, sensitive }, patch: patchInfo, review_required: reviewRequired, regressions, fixes, backlogId: state.backlogId, archive: archivePath(rootDir) },
        null,
        2
      ) + '\n'
    )
  } else {
    console.log('[dev-loop] gen' + genid + ' collect 完成：parent=gen' + state.parent + ' score=' + passed + '/' + total + ' valid_parent=' + allPass)
    for (const r of results) {
      console.log('  ' + (r.ok ? 'PASS' : 'FAIL') + '  ' + r.label + (r.ok ? '' : '  ' + (r.detail || '').slice(0, 120)))
    }
    if (sensitive.length) console.log('  REVIEW 敏感路径需人工复核: ' + sensitive.join(', '))
    console.log('  补丁: ' + patchRel + ' (' + patchInfo.bytes + ' bytes, sha256=' + patchInfo.sha256.slice(0, 12) + '…)')
    console.log('  档案: ' + archivePath(rootDir) + ' ← genid ' + genid)
    console.log('  下一步：人工合并前在 worktree 复核 diff；合入后运行 dev-loop cleanup --gen ' + genid)
  }
  process.exit(allPass ? 0 : 1)
}

function cmdPr() {
  assertGitRoot(rootDir)
  const genid = Number(args.gen)
  if (!genid) die('pr 需要 --gen <N>')
  const state = readState(rootDir, genid)
  const wt = state.worktree
  if (!fs.existsSync(wt)) die('worktree 不存在: ' + wt)
  const records = readArchive(rootDir)
  const rec = records.find((r) => Number(r.genid) === genid)
  // 重新跑一次守门，确保生成草稿时状态仍合规
  const guardRes = runGuard(wt, state.base)
  if (!guardRes.ok) {
    die('dev-guard 拒绝，不能生成 PR 草稿：' + (guardRes.violations || []).map((v) => v.path + '(' + v.kind + ')').join(', '))
  }
  const files = guardRes.files || []
  if (!files.length) die('gen' + genid + ' 没有改动文件，无法生成 PR 草稿')
  // 提交 worktree 分支（不推主分支）
  const add = git(wt, ['add', '-A', '--', '.', ...runtimeExcludes()])
  if (add.status !== 0) die('git add 失败: ' + (add.stderr || '').trim())
  const hasHead = git(wt, ['rev-parse', '--verify', '--quiet', 'HEAD'])
  if (hasHead.status === 0) {
    const diffQuiet = git(wt, ['diff', '--cached', '--quiet'])
    if (diffQuiet.status !== 0) {
      const commitMsg = 'dev-loop: gen' + genid + ' ' + String(state.task || '').slice(0, 60)
      const commit = git(wt, ['-c', 'user.name=dev-loop', '-c', 'user.email=dev-loop@local', 'commit', '-q', '-m', commitMsg])
      if (commit.status !== 0) die('提交 worktree 分支失败: ' + (commit.stderr || '').trim())
    }
  }
  const body = []
  body.push('## 自动生成（dev-loop gen' + genid + '）')
  body.push('')
  body.push('- task: ' + String(state.task || ''))
  body.push('- agent: ' + String(state.agent || ''))
  body.push('- parent: gen' + state.parent)
  body.push('- base: `' + state.base + '`')
  body.push('- worktree: `' + wt + '`')
  body.push('- branch: `' + state.branch + '`')
  if (rec && rec.eval) {
    body.push('- dev-eval: ' + rec.eval.dev_eval + '，score=' + rec.eval.score + '，gate=' + (rec.eval.gate !== false) + '，valid_parent=' + rec.valid_parent + '，review_required=' + rec.review_required)
  }
  if (rec && rec.patch) body.push('- patch: `' + rec.patch.path + '`（' + rec.patch.bytes + ' bytes，sha256=' + String(rec.patch.sha256).slice(0, 12) + '…）')
  body.push('')
  body.push('### 改动文件（' + files.length + '）')
  for (const f of files) body.push('- `' + f + '`')
  if (guardRes.sensitive && guardRes.sensitive.length) {
    body.push('')
    body.push('### 需人工复核的敏感路径')
    for (const s of guardRes.sensitive) body.push('- `' + s.path + '`（rule: ' + s.pattern + '）')
  }
  body.push('')
  body.push('### 合并前检查')
  body.push('- [ ] 人工复核 worktree diff（或 `docs/dev-loop-patches/gen' + genid + '.patch`）')
  body.push('- [ ] 确认 `dev-guard` 通过、`dev-eval` 12 项全绿（score≥0.999，6 项 required 通过）')
  body.push('- [ ] 敏感路径已由维护者确认')
  body.push('- [ ] 合并后运行 `node scripts/dev-loop.mjs cleanup --gen ' + genid + '`')
  const prBody = body.join('\n')
  const title = 'dev-loop gen' + genid + ': ' + String(state.task || '二开候选').slice(0, 60)
  const outDir = path.join(rootDir, 'docs', 'dev-loop-pr')
  fs.mkdirSync(outDir, { recursive: true })
  const mdPath = path.join(outDir, 'gen' + genid + '.md')
  fs.writeFileSync(mdPath, '# ' + title + '\n\n' + prBody + '\n')
  const ghAvailable = spawnSync('gh', ['--version'], { encoding: 'utf8', timeout: 10000 }).status === 0
  if (jsonOnly) {
    process.stdout.write(JSON.stringify({ ok: true, genid, title, body: prBody, markdown: mdPath, branch: state.branch, ghAvailable }, null, 2) + '\n')
  } else {
    console.log('# ' + title)
    console.log('')
    console.log(prBody)
    console.log('')
    console.log('[dev-loop] PR 草稿已写入: ' + mdPath)
    if (ghAvailable) {
      console.log('[dev-loop] 可用: gh pr create --base main --head ' + state.branch + ' --title "' + title.replace(/"/g, "'") + '" --body-file "' + mdPath + '"')
    } else {
      console.log('[dev-loop] 当前无 gh CLI：将 worktree 分支推送后，用上面正文手动开 PR；或直接按补丁人工合并。')
    }
  }
}

function cmdStatus() {
  assertGitRoot(rootDir)
  const records = readArchive(rootDir)
  const states = []
  const sd = stateDir(rootDir)
  if (fs.existsSync(sd)) {
    for (const f of fs.readdirSync(sd)) {
      if (!/^gen\d+\.json$/.test(f)) continue
      try {
        states.push(JSON.parse(fs.readFileSync(path.join(sd, f), 'utf8')))
      } catch {
        // 忽略损坏状态
      }
    }
  }
  states.sort((a, b) => Number(a.genid) - Number(b.genid))
  const pending = states.filter((s) => s.status === 'pending')
  const last = records[records.length - 1]
  if (jsonOnly) {
    process.stdout.write(JSON.stringify({ ok: true, totalRecords: records.length, last, pending, states }, null, 2) + '\n')
    return
  }
  console.log('[dev-loop] 档案 ' + archivePath(rootDir) + ' 共 ' + records.length + ' 条')
  if (last) {
    console.log('  最近: gen' + last.genid + ' parent=' + last.parent + ' score=' + scoreOf(last) + ' valid_parent=' + last.valid_parent + ' task=' + String(last.task || '').slice(0, 60))
  }
  if (!records.length) console.log('  （空档案：先按人工基线跑 dev-eval 并归档）')
  if (pending.length) {
    console.log('  待收口 worktree：')
    for (const s of pending) console.log('    gen' + s.genid + ' (' + s.agent + ') parent=gen' + s.parent + ' ' + s.worktree + ' — ' + String(s.task || '').slice(0, 50))
  } else {
    console.log('  无待收口 worktree')
  }
}

function cmdCleanup() {
  assertGitRoot(rootDir)
  const genid = Number(args.gen)
  if (!genid) die('cleanup 需要 --gen <N>')
  const state = readState(rootDir, genid)
  const wt = state.worktree
  if (fs.existsSync(wt)) {
    const rm = git(rootDir, ['worktree', 'remove', '--force', wt])
    if (rm.status !== 0) {
      try {
        fs.rmSync(wt, { recursive: true, force: true })
        git(rootDir, ['worktree', 'prune'])
      } catch {
        // 继续尝试删分支
      }
    }
  }
  git(rootDir, ['worktree', 'prune'])
  git(rootDir, ['branch', '-D', state.branch])
  state.status = 'removed'
  state.removedAt = new Date().toISOString()
  writeState(rootDir, state)
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, genid, removed: wt, branch: state.branch }) + '\n')
  else console.log('[dev-loop] 已清理 gen' + genid + ' worktree=' + wt + ' branch=' + state.branch)
}

switch (cmd) {
  case 'prepare':
    cmdPrepare()
    break
  case 'collect':
    cmdCollect()
    break
  case 'status':
    cmdStatus()
    break
  case 'cleanup':
    cmdCleanup()
    break
  case 'pr':
    cmdPr()
    break
  default:
    die('未知子命令: ' + cmd + '（可用：prepare / collect / pr / status / cleanup）')
}
