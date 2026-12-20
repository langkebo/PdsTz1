#!/usr/bin/env node
/**
 * dev-guard.mjs — 二开候选改动的红线守门（HyperAgents「契约式防篡改」的 PdsTz 版）
 *
 * 作用：检查一个候选改动（相对 base 的 diff + 新增未跟踪文件）是否触碰：
 *   - protected：评测器/策略/门禁测试文件（候选禁止修改，改动只能人工合入基线）；
 *   - forbidden：运行态/凭据/出厂种子/备份等红线路径（候选 diff 禁止包含）；
 *   - sensitive：敏感路径（允许改，但合并前必须人工复核）。
 *
 * 用法：
 *   node scripts/dev-guard.mjs [--root <dir>] [--base <ref>] [--files a,b,c] [--policy <file>] [--json]
 *
 * 默认 root 为当前工作目录；base 默认 HEAD；policy 默认本脚本同目录的 dev-policy.json
 * （这样从主工作区脚本对 worktree 运行时会用主工作区的可信策略，而非候选目录里的副本）。
 *
 * 退出码：0=通过（可能带 sensitive 提示）；1=命中 protected/forbidden；2=用法/环境错误。
 */
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))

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
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || process.cwd())
const baseRef = String(args.base || 'HEAD')
const policyPath = path.resolve(args.policy || path.join(HERE, 'dev-policy.json'))
const jsonOnly = Boolean(args.json)

// worktree 隔离时由 dev-loop prepare 建立的运行期链接/副本（不属于候选改动）。
const WORKTREE_RUNTIME = ['dsh-home', 'dsh-home-seed', 'resources', 'web/node_modules', 'server/webui/dist']

function failUsage(msg) {
  if (jsonOnly) {
    process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  } else {
    console.error('[dev-guard] ' + msg)
  }
  process.exit(2)
}

function normalize(p) {
  return String(p).replace(/\\/g, '/').replace(/^\.\//, '')
}

function globToRegex(glob) {
  let re = ''
  for (let i = 0; i < glob.length; i++) {
    const c = glob[i]
    if (c === '*') {
      if (glob[i + 1] === '*') {
        i++
        if (glob[i + 1] === '/') {
          i++
          re += '(?:.*/)?'
        } else {
          re += '.*'
        }
      } else {
        re += '[^/]*'
      }
    } else if (c === '?') {
      re += '[^/]'
    } else {
      re += c.replace(/[.+^${}()|[\]\\]/g, '\\$&')
    }
  }
  return new RegExp('^' + re + '$')
}

function git(dir, gitArgs) {
  return spawnSync('git', ['-C', dir, '-c', 'core.quotepath=false', ...gitArgs], {
    encoding: 'utf8',
    timeout: 60000,
  })
}

function splitNul(s) {
  return String(s || '')
    .split('\0')
    .map((x) => x.trim())
    .filter(Boolean)
}

function listChangedFiles() {
  if (args.files) {
    return String(args.files)
      .split(/[,\n]/)
      .map((x) => normalize(x.trim()))
      .filter(Boolean)
  }
  const repo = git(rootDir, ['rev-parse', '--is-inside-work-tree'])
  if (repo.status !== 0 || repo.stdout.trim() !== 'true') {
    failUsage('不是 git 仓库（或无法读取）：' + rootDir + '；可用 --files 传入改动文件列表')
  }
  const baseCheck = git(rootDir, ['rev-parse', '--verify', '--quiet', baseRef + '^{commit}'])
  if (baseCheck.status !== 0) {
    failUsage('无效的 base ref: ' + baseRef)
  }
  const tracked = git(rootDir, ['diff', '--name-only', '-z', baseRef, '--'])
  if (tracked.status !== 0) failUsage('git diff 失败: ' + tracked.stderr.trim())
  const files = new Set(splitNul(tracked.stdout).map(normalize))
  const untracked = git(rootDir, ['ls-files', '--others', '--exclude-standard', '-z'])
  if (untracked.status === 0) {
    for (const f of splitNul(untracked.stdout).map(normalize)) {
      // 跳过 dev-loop worktree 注入的运行期链接（Linux 下 symlink 不会被目录型 ignore 命中）
      if (WORKTREE_RUNTIME.includes(f)) {
        try {
          const st = fs.lstatSync(path.join(rootDir, f))
          if (st.isSymbolicLink() || st.isDirectory()) continue
        } catch {
          continue
        }
      }
      files.add(f)
    }
  }
  return [...files].sort()
}

if (!fs.existsSync(policyPath)) failUsage('找不到策略文件: ' + policyPath)
let policy
try {
  policy = JSON.parse(fs.readFileSync(policyPath, 'utf8'))
} catch (e) {
  failUsage('策略文件不是合法 JSON: ' + e.message)
}

const compiled = {
  protected: (policy.protected || []).map((g) => ({ glob: g, re: globToRegex(normalize(g)) })),
  forbidden: (policy.forbidden || []).map((g) => ({ glob: g, re: globToRegex(normalize(g)) })),
  sensitive: (policy.sensitive || []).map((g) => ({ glob: g, re: globToRegex(normalize(g)) })),
}

const files = listChangedFiles()
const violations = []
const sensitive = []

for (const f of files) {
  const hit = (list) => list.find((r) => r.re.test(f))
  const p = hit(compiled.protected)
  if (p) {
    violations.push({
      path: f,
      kind: 'protected',
      pattern: p.glob,
      reason: '评测器/策略文件受保护，候选不得修改（如需变更由人工改基线）',
    })
    continue
  }
  const fb = hit(compiled.forbidden)
  if (fb) {
    violations.push({
      path: f,
      kind: 'forbidden',
      pattern: fb.glob,
      reason: '命中红线/运行态/凭据路径，候选 diff 禁止包含',
    })
    continue
  }
  const st = hit(compiled.sensitive)
  if (st) {
    sensitive.push({ path: f, pattern: st.glob })
  }
}

const result = {
  ok: violations.length === 0,
  root: rootDir,
  base: baseRef,
  policy: policyPath,
  files,
  violations,
  sensitive,
}

if (jsonOnly) {
  process.stdout.write(JSON.stringify(result, null, 2) + '\n')
} else {
  console.log(`[dev-guard] root=${rootDir} base=${baseRef} files=${files.length}`)
  for (const v of violations) {
    console.log(`  FAIL  ${v.kind.toUpperCase()}  ${v.path}  (rule: ${v.pattern}) — ${v.reason}`)
  }
  for (const s of sensitive) {
    console.log(`  REVIEW  SENSITIVE  ${s.path}  (rule: ${s.pattern})`)
  }
  if (result.ok) {
    console.log(`[dev-guard] OK${sensitive.length ? ` (${sensitive.length} 个敏感文件需人工复核)` : ''}`)
  } else {
    console.log(`[dev-guard] 拒绝：${violations.length} 项违规`)
  }
}

process.exit(result.ok ? 0 : 1)
