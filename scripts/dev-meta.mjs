#!/usr/bin/env node
/**
 * dev-meta.mjs — 二开元层回写（只改经验资产：skills/、docs/、二开 Bot 提示词）
 *
 * HyperAgents 的「元层」在 PdsTz 的受控版本：只允许把二开经验回写到
 *   - skills/pdstz-dev/SKILL.md（二开技能）
 *   - docs/（经验文档，但 dev-archive / dev-loop-patches / dev-backlog / dev-meta.json 等运行档案除外）
 *   - db/team_bots_dev_seed.go（二开 Bot 提示词模板；不进库，改完需 `go test ./db/ -run TestTeamDevBotSeedsShape` 与人工触发迁移）
 *   - scripts/fix-dev-prompts.mjs（可选：一次性提示词迁移脚本，仅当需要给存量库补丁时由人工评审）
 * 严禁碰业务安全代码、评测器、运行态数据与凭据 —— 由 `dev-guard.mjs --mode meta` 机器强制。
 *
 * 元层闭环与候选闭环同构：prepare（dev/meta<N> 分支 + worktree）→ 修改 → collect
 * （meta-guard + dev-lock verify + 定向校验 → 存补丁 → 入档 docs/dev-archive.jsonl）→ cleanup。
 *
 * 子命令：
 *   node scripts/dev-meta.mjs prepare --task "<经验回写说明>" [--base <ref>] [--worktree-root <dir>] [--root <dir>] [--json]
 *   node scripts/dev-meta.mjs collect --gen <N> [--root <dir>] [--json]
 *   node scripts/dev-meta.mjs cleanup --gen <N> [--root <dir>] [--json]
 *   node scripts/dev-meta.mjs status [--root <dir>] [--json]
 *
 * 退出码：0=成功/通过；1=门禁失败或 guard 拒绝；2=用法/环境错误。
 */
import { spawnSync } from 'node:child_process'
import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const SCRIPT_ROOT = path.dirname(HERE)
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
const cmd = args._[0] || 'status'
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || SCRIPT_ROOT)
const jsonOnly = Boolean(args.json)

function die(msg, code = 2) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  else console.error('[dev-meta] ' + msg)
  process.exit(code)
}

function git(dir, gitArgs, opts = {}) {
  return spawnSync('git', ['-C', dir, '-c', 'core.quotepath=false', ...gitArgs], {
    encoding: opts.encoding || 'utf8',
    timeout: opts.timeout || 120000,
    maxBuffer: 64 * 1024 * 1024,
  })
}

function sha256(buf) {
  return crypto.createHash('sha256').update(buf).digest('hex')
}

function readJsonFile(p) {
  return JSON.parse(fs.readFileSync(p, 'utf8'))
}

function metaStateDir(root) {
  return path.join(root, 'data', 'dev-loop', 'meta')
}

function stateFile(root, genid) {
  return path.join(metaStateDir(root), 'gen' + genid + '.json')
}

/** 元层 genid 与候选档案共用同一序列（都是 dev-archive 的记录）；另存 data/dev-loop/meta/genN.json */
function nextGenId(root) {
  const recs = readArchive(root)
  const maxArchive = recs.reduce((m, r) => Math.max(m, Number(r.genid) || 0), 0)
  let maxState = 0
  const sd = metaStateDir(root)
  if (fs.existsSync(sd)) {
    for (const f of fs.readdirSync(sd)) {
      const m = /^gen(\d+)\.json$/.exec(f)
      if (m) maxState = Math.max(maxState, Number(m[1]))
    }
  }
  return Math.max(maxArchive, maxState) + 1
}

function readArchive(root) {
  const p = path.join(root, 'docs', 'dev-archive.jsonl')
  if (!fs.existsSync(p)) return []
  const out = []
  for (const line of fs.readFileSync(p, 'utf8').split(/\r?\n/)) {
    if (!line.trim()) continue
    try {
      out.push(JSON.parse(line))
    } catch {
      // 忽略损坏行
    }
  }
  return out
}

function appendArchive(root, rec) {
  const p = path.join(root, 'docs', 'dev-archive.jsonl')
  let prefix = ''
  if (fs.existsSync(p)) {
    const cur = fs.readFileSync(p, 'utf8')
    if (cur.length && !cur.endsWith('\n')) prefix = '\n'
  }
  fs.appendFileSync(p, prefix + JSON.stringify(rec) + '\n')
}

function readState(root, genid) {
  const p = stateFile(root, genid)
  if (!fs.existsSync(p)) die('找不到元层 gen' + genid + ' 的状态文件: ' + p + '（是否先跑了 dev-meta prepare？）')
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

function assertGitRoot(root) {
  const r = git(root, ['rev-parse', '--is-inside-work-tree'])
  if (r.status !== 0 || r.stdout.trim() !== 'true') die('不是 git 仓库: ' + root)
}

function runNode(scriptPath, scriptArgs, opts = {}) {
  return spawnSync(process.execPath, [scriptPath, ...scriptArgs], {
    encoding: 'utf8',
    timeout: opts.timeout || 600000,
    maxBuffer: 32 * 1024 * 1024,
    cwd: opts.cwd || rootDir,
  })
}

/** 元层改动只注入运行期目录链接（不复制 webui/dist，因为元层不允许改前端）；不注入 dsh-home 等敏感目录 */
function linkRuntime(root, wt) {
  for (const rel of ['web/node_modules']) {
    const src = path.join(root, rel)
    const dst = path.join(wt, rel)
    if (!fs.existsSync(src) || fs.existsSync(dst)) continue
    fs.mkdirSync(path.dirname(dst), { recursive: true })
    fs.symlinkSync(path.resolve(src), dst, process.platform === 'win32' ? 'junction' : 'dir')
  }
}

/** 元层定向校验：只读经验资产与二开提示词 seed 的形状测试 + go vet 该包 */
function runMetaChecks(wt) {
  const go = process.env.PDSTZ_GO || (process.platform === 'win32' ? 'C:/Users/tzd/sdk/go/bin/go.exe' : fs.existsSync('/usr/local/go/bin/go') ? '/usr/local/go/bin/go' : 'go')
  const out = []
  const goTest = spawnSync(go, ['test', './db/', '-run', 'TestTeamDevBotSeedsShape', '-count=1'], {
    cwd: wt,
    encoding: 'utf8',
    timeout: 180000,
    maxBuffer: 16 * 1024 * 1024,
  })
  out.push({
    label: 'meta-go-test-dev-seeds',
    ok: goTest.status === 0,
    detail: goTest.status === 0 ? '' : ((goTest.stdout || '') + (goTest.stderr || '')).trim().slice(-500),
  })
  const vet = spawnSync(go, ['vet', './db/'], { cwd: wt, encoding: 'utf8', timeout: 120000 })
  out.push({
    label: 'meta-go-vet-db',
    ok: vet.status === 0,
    detail: vet.status === 0 ? '' : ((vet.stdout || '') + (vet.stderr || '')).trim().slice(-500),
  })
  return out
}

function runGuard(wt, base, mode) {
  const guardScript = path.join(rootDir, 'scripts', 'dev-guard.mjs')
  if (!fs.existsSync(guardScript)) die('找不到 dev-guard.mjs: ' + guardScript)
  const guardArgs = ['--root', wt, '--base', base, '--json', ...(mode ? ['--mode', mode] : [])]
  const r = runNode(guardScript, guardArgs, { timeout: 120000 })
  try {
    return JSON.parse(r.stdout)
  } catch {
    return {
      ok: false,
      violations: [{ path: '(guard)', kind: 'error', pattern: '', reason: 'dev-guard 输出无法解析: ' + (r.stdout || r.stderr || '').slice(0, 300) }],
      sensitive: [],
      files: [],
    }
  }
}

function cmdPrepare() {
  assertGitRoot(rootDir)
  const task = typeof args.task === 'string' ? args.task.trim() : ''
  if (!task) die('dev-meta prepare 需要 --task "<经验回写说明>"')
  const dirty = git(rootDir, ['status', '--porcelain', '--untracked-files=no'])
  if (dirty.status === 0 && dirty.stdout.trim() !== '') {
    die('主工作区有未提交的已跟踪改动，请先提交基线再 prepare：\n' + dirty.stdout.trim().split('\n').slice(0, 8).join('\n'))
  }
  const baseRef = String(args.base || 'HEAD')
  const baseRev = git(rootDir, ['rev-parse', '--verify', baseRef + '^{commit}'])
  if (baseRev.status !== 0) die('无效的 base ref: ' + baseRef)
  const base = baseRev.stdout.trim()

  const genid = nextGenId(rootDir)
  const wtRoot = path.resolve(
    args['worktree-root'] || process.env.PDSTZ_DEV_WORKTREE_ROOT || path.join(path.dirname(rootDir), path.basename(rootDir) + '-worktrees')
  )
  const wt = path.join(wtRoot, 'meta' + genid)
  const branch = 'meta/gen' + genid
  if (fs.existsSync(wt)) die('worktree 路径已存在: ' + wt)
  fs.mkdirSync(wtRoot, { recursive: true })
  const add = git(rootDir, ['worktree', 'add', '-f', '-b', branch, wt, base])
  if (add.status !== 0) die('创建 worktree 失败: ' + (add.stderr || add.stdout).trim())
  linkRuntime(rootDir, wt)

  const state = {
    genid,
    kind: 'meta',
    task,
    base,
    baseRef,
    branch,
    worktree: wt,
    status: 'pending',
    createdAt: new Date().toISOString(),
  }
  writeState(rootDir, state)

  const taskPrompt = [
    '=== PdsTz 元层经验回写任务包 meta' + genid + ' ===',
    'kind: meta（只改经验资产；不碰业务代码/评测器/运行态）',
    'base: ' + base + ' (' + baseRef + ')',
    'branch: ' + branch,
    'worktree: ' + wt,
    'task: ' + task,
    '',
    '允许改动的文件（白名单，机器强制）：',
    '- skills/pdstz-dev/SKILL.md（二开技能：命令、红线、常见坑、经验）',
    '- docs/** 下的经验/方案文档（但 docs/dev-archive.jsonl、docs/dev-backlog.json、docs/dev-loop-patches/**、docs/dev-meta*.json 等运行档案不可改）',
    '- db/team_bots_dev_seed.go（二开 3 个 Bot 的提示词模板；只改提示词文本，不改 seed 结构与 key）',
    '',
    '要求：',
    '1. 只在上面 worktree 内改文件（cd 到该目录）；不要动主工作区源码、服务与二进制。',
    '2. 先读 skills/pdstz-dev/SKILL.md 与 docs/优化方案-2026-12-20-二开团队自改进.md；经验必须写成可执行的命令/规则/坑位，不要空泛总结。',
    '3. 改完在 worktree 内自检：node scripts/dev-guard.mjs --base ' + base + ' --mode meta；不允许出现 protected/forbidden/非白名单文件。',
    '4. 回报：改了哪些文件、改了什么、guard 结果、需要人工复核的点；不要 commit 主分支。',
    '5. 主控收口：node scripts/dev-meta.mjs collect --gen ' + genid + '（会跑 meta-guard、dev-lock verify、定向校验并写入档案，标记 review_required=true 供人工合并）。',
  ].join('\n')

  if (jsonOnly) {
    process.stdout.write(
      JSON.stringify({ ok: true, genid, kind: 'meta', base, baseRef, branch, worktree: wt, stateFile: stateFile(rootDir, genid), taskPrompt }, null, 2) + '\n'
    )
  } else {
    console.log(taskPrompt)
  }
}

function runLockVerify() {
  const lockScript = path.join(rootDir, 'scripts', 'dev-lock.mjs')
  if (!fs.existsSync(lockScript)) return { ok: false, error: '缺少 scripts/dev-lock.mjs' }
  const r = runNode(lockScript, ['verify', '--root', rootDir, '--json'], { timeout: 60000 })
  try {
    return JSON.parse(r.stdout)
  } catch {
    return { ok: false, error: 'dev-lock 输出无法解析: ' + (r.stderr || r.stdout || '').slice(0, 200) }
  }
}

function cmdCollect() {
  assertGitRoot(rootDir)
  const genid = Number(args.gen)
  if (!genid) die('dev-meta collect 需要 --gen <N>')
  const state = readState(rootDir, genid)
  const wt = state.worktree
  if (!fs.existsSync(wt)) die('worktree 不存在: ' + wt)
  const base = state.base

  // 1) 元层守门：白名单之外任何改动（含 protected/forbidden）即拒绝
  const guardRes = runGuard(wt, base, 'meta')
  if (!guardRes.ok) {
    state.lastGuardErrorAt = new Date().toISOString()
    writeState(rootDir, state)
    if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, genid, kind: 'meta', guard: guardRes }, null, 2) + '\n')
    else {
      console.log('[dev-meta] collect 被 meta-guard 拒绝（未入档）：')
      for (const v of guardRes.violations || []) console.log('  FAIL  ' + v.kind + '  ' + v.path + ' — ' + v.reason)
    }
    process.exit(2)
  }
  const files = guardRes.files || []
  if (!files.length) {
    if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, genid, kind: 'meta', error: 'no changes' }) + '\n')
    else console.log('[dev-meta] meta' + genid + ' 没有改动文件，未入档')
    process.exit(2)
  }

  // 2) 评测器锁定仍须一致（元层禁止改评测器；这里再兜底一次）
  const lockRes = runLockVerify()
  if (!lockRes.ok) {
    if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, genid, kind: 'meta', lock: lockRes }, null, 2) + '\n')
    else console.log('[dev-meta] 评测器锁定校验失败（禁止元层改评测器或被改坏）：' + (lockRes.error || ''))
    process.exit(1)
  }

  // 3) 生成并保存补丁
  const add = git(wt, ['add', '-A', '--', '.', ':(exclude)web/node_modules'])
  if (add.status !== 0) die('git add 失败: ' + (add.stderr || add.stdout).trim())
  const diff = git(wt, ['diff', '--cached', '--binary', base, '--'], { encoding: 'buffer' })
  if (diff.status !== 0) die('生成补丁失败: ' + String(diff.stderr || '').slice(0, 300))
  const patchRel = path.join('docs', 'dev-loop-patches', 'meta' + genid + '.patch').replace(/\\/g, '/')
  const patchAbs = path.join(rootDir, patchRel)
  fs.mkdirSync(path.dirname(patchAbs), { recursive: true })
  fs.writeFileSync(patchAbs, diff.stdout)
  const patchInfo = { path: patchRel, bytes: diff.stdout.length, sha256: sha256(diff.stdout) }

  // 4) 定向校验
  const checks = runMetaChecks(wt)
  const passed = checks.filter((c) => c.ok).length
  const total = checks.length
  const allPass = total > 0 && passed === total
  const score = total > 0 ? Number((passed / total).toFixed(4)) : 0

  // 5) 入档（与候选档案同构；meta 一律 review_required=true，等人工合并）
  const rec = {
    genid,
    ts: new Date().toISOString(),
    task: state.task,
    parent: null,
    kind: 'meta',
    agent: 'team_dev_lead',
    files,
    patch: patchInfo,
    eval: { dev_eval: passed + '/' + total, score, results: checks },
    guard: { ok: true, mode: 'meta', sensitive: [] },
    lock: { ok: true },
    valid_parent: false, // 元层记录不作为候选父代
    review_required: true,
    commit: '',
    notes: 'dev-meta collect; kind=meta; files=' + files.length + '; checks=' + passed + '/' + total + '; 人工复核后合并并提交基线',
  }
  appendArchive(rootDir, rec)

  state.status = 'collected'
  state.collectedAt = rec.ts
  state.checks = checks
  state.patch = patchInfo
  writeState(rootDir, state)

  if (jsonOnly) {
    process.stdout.write(
      JSON.stringify({ ok: allPass, genid, kind: 'meta', score, passed, total, checks, files, patch: patchInfo, review_required: true, archive: path.join(rootDir, 'docs', 'dev-archive.jsonl') }, null, 2) + '\n'
    )
  } else {
    console.log('[dev-meta] meta' + genid + ' collect 完成：checks=' + passed + '/' + total + ' files=' + files.length)
    for (const c of checks) console.log('  ' + (c.ok ? 'PASS' : 'FAIL') + '  ' + c.label + (c.ok ? '' : '  ' + (c.detail || '').slice(0, 120)))
    console.log('  补丁: ' + patchRel + ' (' + patchInfo.bytes + ' bytes)')
    console.log('  下一步：人工复核 worktree diff 与补丁 → 合并到基线 → node scripts/dev-meta.mjs cleanup --gen ' + genid)
  }
  process.exit(allPass ? 0 : 1)
}

function cmdStatus() {
  assertGitRoot(rootDir)
  const states = []
  const sd = metaStateDir(rootDir)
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
  if (jsonOnly) {
    process.stdout.write(JSON.stringify({ ok: true, total: states.length, pending, states }, null, 2) + '\n')
    return
  }
  console.log('[dev-meta] 元层记录 ' + states.length + ' 条，待收口 ' + pending.length + ' 条')
  for (const s of pending) console.log('  meta' + s.genid + ' ' + s.worktree + ' — ' + String(s.task || '').slice(0, 60))
}

function cmdCleanup() {
  assertGitRoot(rootDir)
  const genid = Number(args.gen)
  if (!genid) die('dev-meta cleanup 需要 --gen <N>')
  const state = readState(rootDir, genid)
  const wt = state.worktree
  if (fs.existsSync(wt)) {
    const rm = git(rootDir, ['worktree', 'remove', '--force', wt])
    if (rm.status !== 0) {
      try {
        fs.rmSync(wt, { recursive: true, force: true })
      } catch {
        // 继续尝试 prune/删分支
      }
    }
  }
  git(rootDir, ['worktree', 'prune'])
  git(rootDir, ['branch', '-D', state.branch])
  state.status = 'removed'
  state.removedAt = new Date().toISOString()
  writeState(rootDir, state)
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, genid, removed: wt, branch: state.branch }) + '\n')
  else console.log('[dev-meta] 已清理 meta' + genid + ' worktree=' + wt + ' branch=' + state.branch)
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
  default:
    die('未知子命令: ' + cmd + '（可用：prepare / collect / status / cleanup）')
}
