#!/usr/bin/env node
/**
 * sanitize-seed.mjs — 清洗 seed / 运行态 state.json 里的「参考环境死引用」（P1-4）
 *
 * 背景（docs/优化方案-2026-12-18.md 问题 4/15）：
 *   出厂 Bot 团队 state.json 的 instructions 里残留了原开发机的路径/地址：
 *     - /root/collab/learning/worker-2-Au2-brief.md   （本机不存在的案例库）
 *     - http://127.0.0.1:8099/memory                  （本机无 8099 监听）
 *     - 运行态还把 8099 漂成了 http://10.10.1.114:8099（别的内网主机地址）
 *     - 落盘路径 /root/Downloads/... 与 /root/.dsh/... 是 Linux 家目录，Windows/便携包里不存在
 *   换机器后 Bot 会去读不存在的路径/服务 → 误导。按 docs/DSBOT-TEAM-PRESETS.md §6.3
 *   「洗数据」要求把它们换成中性占位或相对路径。
 *
 * 用法：
 *   node scripts/sanitize-seed.mjs --check   # 只报告是否还有死引用（不写）
 *   node scripts/sanitize-seed.mjs           # 清洗 seed + 运行态（幂等）
 *   node scripts/sanitize-seed.mjs --seed    # 只洗 dsh-home-seed
 *   node scripts/sanitize-seed.mjs --run     # 只洗 dsh-home
 *   node scripts/sanitize-seed.mjs --root <PdsTz根目录>
 *
 * 幂等：已洗过的字符串替换后不会再命中；重复执行无副作用。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = process.env.PDSTZ_ROOT || path.dirname(HERE)

const args = process.argv.slice(2)
const checkOnly = args.includes('--check')
let onlySeed = args.includes('--seed')
let onlyRun = args.includes('--run')
let rootDir = ROOT
const rootIdx = args.indexOf('--root')
if (rootIdx >= 0 && args[rootIdx + 1]) rootDir = path.resolve(args[rootIdx + 1])

const seedFile = path.join(rootDir, 'dsh-home-seed', 'bot', 'state.json')
const runFile = path.join(rootDir, 'dsh-home', 'bot', 'state.json')

// 替换规则：把参考环境的死引用换成中性/相对占位。
// 顺序有意义：先替换更具体的，再替换通用前缀。
const RULES = [
  // 8099 memory 服务（127.0.0.1 与 10.10.1.114 两种写法都清）
  { re: /http:\/\/127\.0\.0\.1:8099\/memory\?limit=20/g, to: '（共享记忆服务，本机未启用）' },
  { re: /http:\/\/10\.10\.1\.114:8099\/memory\?limit=20/g, to: '（共享记忆服务，本机未启用）' },
  { re: /http:\/\/127\.0\.0\.1:8099/g, to: '（共享记忆服务，本机未启用）' },
  { re: /http:\/\/10\.10\.1\.114:8099/g, to: '（共享记忆服务，本机未启用）' },
  // 案例库绝对路径（Linux 家目录，本机不存在）
  { re: /\/root\/collab\/learning\/worker-2-Au2-brief\.md/g, to: 'docs/bot-briefs/worker-2-Au2-brief.md（可选，本机可无）' },
  { re: /\/root\/collab\/learning\//g, to: 'docs/bot-briefs/' },
  // 落盘/库路径（Linux 家目录 → 相对占位）
  { re: /\/root\/Downloads\/evidence\/dsh-findings\//g, to: 'dsh-home/bot/workspace/evidence/dsh-findings/' },
  { re: /\/root\/\.dsh\/storages\//g, to: 'dsh-home/storages/' },
  { re: /\/root\/\.dsh\//g, to: 'dsh-home/' },
]

// 检测是否仍存在死引用（用于 --check 与洗后断言）
const DEAD_PATTERNS = [
  /\/root\//,
  /127\.0\.0\.1:8099/,
  /10\.10\.1\.114/,
]

function countDead(s) {
  return DEAD_PATTERNS.map((re) => (s.match(re) || []).length)
}

function sanitize(text) {
  let out = text
  let changed = 0
  for (const r of RULES) {
    const before = out
    out = out.replace(r.re, r.to)
    if (out !== before) changed++
  }
  return { out, changed }
}

function processFile(file, label) {
  if (!fs.existsSync(file)) {
    console.log(`[sanitize-seed] ${label}: 不存在，跳过 (${file})`)
    return { found: false, changed: false }
  }
  const raw = fs.readFileSync(file, 'utf8')
  const deadBefore = countDead(raw)
  if (checkOnly) {
    console.log(`[sanitize-seed] ${label}: 死引用 /root/=${deadBefore[0]} 8099=${deadBefore[1]} 10.10.1.114=${deadBefore[2]}`)
    return { found: true, changed: false, deadBefore }
  }
  const { out, changed } = sanitize(raw)
  if (changed > 0 || out !== raw) {
    fs.writeFileSync(file, out)
    console.log(`[sanitize-seed] ${label}: 已清洗（${changed} 条规则命中）`)
  } else {
    console.log(`[sanitize-seed] ${label}: 无需清洗`)
  }
  const deadAfter = countDead(out)
  console.log(`[sanitize-seed] ${label}: 洗后残留 /root/=${deadAfter[0]} 8099=${deadAfter[1]} 10.10.1.114=${deadAfter[2]}`)
  return { found: true, changed: changed > 0 || out !== raw }
}

if (!onlySeed && !onlyRun) onlySeed = onlyRun = true

let any = false
if (onlySeed) {
  const r = processFile(seedFile, 'seed')
  any = any || (r.changed ?? false)
}
if (onlyRun) {
  const r = processFile(runFile, 'run ')
  any = any || (r.changed ?? false)
}

if (checkOnly) {
  // --check 时若还有死引用，退出码 1 便于 CI/自检判定
  const dirty = [seedFile, runFile]
    .filter((f) => fs.existsSync(f))
    .map((f) => countDead(fs.readFileSync(f, 'utf8')))
    .some((d) => d.some((n) => n > 0))
  process.exit(dirty ? 1 : 0)
}
process.exit(0)
