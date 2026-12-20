#!/usr/bin/env node
/**
 * fix-bot-model-effort.mjs — 幂等补齐 DSH 出厂/运行态 Bot 的 model 与 effort（P2）
 *
 * 背景（2026-12-19）：
 *   dsh-home/bot/state.json 的 7 个渗透 Bot 里，仅 4 个显式配置了
 *   model=deepseek-official/deepseek-flash + effort=low；「信息收集」「C2」完全缺
 *   model/effort，「pentestdb」有 model 但缺 effort。ds-bot 的行为：
 *     - 缺 model      → desiredModel() 返回 undefined → 会话打开停在模型选择卡，
 *                        Bot 不会自动应答（聊天看似“卡住/不显示模型”）；
 *     - 缺 effort     → 用模型自身默认思考强度，UI 等级栏空白，与其余 Bot 不一致。
 *   出厂种子(dsh-home-seed)、组件源(components/team-seed)、运行态(dsh-home)三份
 *   state.json 必须一致，否则首次自举(ensureDSHSeed)复制的是旧种子，Bug 复发。
 *
 * 本脚本对三份文件做幂等补齐：
 *   - 只补“缺失或 null”的字段，绝不覆盖用户已显式设置的模型/强度；
 *   - 四个字段：model / appliedModel / effort / appliedEffort（与 4 个正常 Bot 同构）；
 *   - 按原文件字节风格序列化（紧凑 vs `: ` 带空格），避免整文件 diff；
 *   - 备份原文件为 state.json.bak-bot-effort（仅首次，已存在则不覆盖）。
 *
 * 用法：
 *   node scripts/fix-bot-model-effort.mjs --check   # 只报告，不写（CI/自检门禁）
 *   node scripts/fix-bot-model-effort.mjs           # 修复 seed + 运行态（幂等）
 *   node scripts/fix-bot-model-effort.mjs --seed     # 只修 dsh-home-seed
 *   node scripts/fix-bot-model-effort.mjs --run      # 只修 dsh-home
 *   node scripts/fix-bot-model-effort.mjs --root <PdsTz根目录>
 *
 * --check 退出码：0=全部 Bot 已齐全；1=存在缺失（便于 CI/自检判定）；2=文件损坏。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const DEFAULT_ROOT = process.env.PDSTZ_ROOT || path.dirname(HERE)

const args = process.argv.slice(2)
const checkOnly = args.includes('--check')
const onlySeed = args.includes('--seed')
const onlyRun = args.includes('--run')
let rootDir = DEFAULT_ROOT
const rootIdx = args.indexOf('--root')
if (rootIdx >= 0 && args[rootIdx + 1]) rootDir = path.resolve(args[rootIdx + 1])

const MODEL = 'deepseek-official/deepseek-flash'
const EFFORT = 'low'
const FIELDS = {
  model: MODEL,
  appliedModel: MODEL,
  effort: EFFORT,
  appliedEffort: EFFORT,
}

// 三份 state.json：seed（出厂种子）、component（组件源）、run（运行态）。
const TARGETS = [
  { key: 'seed', file: path.join(rootDir, 'dsh-home-seed', 'bot', 'state.json') },
  { key: 'component', file: path.join(rootDir, 'components', 'team-seed', 'bot', 'state.json') },
  { key: 'run', file: path.join(rootDir, 'dsh-home', 'bot', 'state.json') },
].filter((t) => {
  if (onlySeed) return t.key === 'seed' || t.key === 'component'
  if (onlyRun) return t.key === 'run'
  return true
})

// 按原文件字节风格序列化：spaced 用 ": " / ", "，否则紧凑 ":"/","。
// 已对三份 state.json 做过 round-trip 字节比对，可无损复现源文件风格。
function serialize(value, col, comma) {
  if (value === null) return 'null'
  if (typeof value === 'string') return JSON.stringify(value)
  if (typeof value === 'number' || typeof value === 'boolean') return String(value)
  if (Array.isArray(value)) return '[' + value.map((v) => serialize(v, col, comma)).join(comma) + ']'
  return (
    '{' +
    Object.entries(value)
      .map(([k, v]) => JSON.stringify(k) + ':' + col + serialize(v, col, comma))
      .join(comma) +
    '}'
  )
}

function processFile(target) {
  if (!fs.existsSync(target.file)) {
    console.log(`[bot-effort] ${target.key}: 不存在，跳过 (${target.file})`)
    return { missing: 0, broken: 0 }
  }
  let raw
  try {
    raw = fs.readFileSync(target.file, 'utf8')
  } catch (e) {
    console.error(`[bot-effort] ${target.key}: 读取失败: ${e.message}`)
    return { missing: 0, broken: 1 }
  }
  let doc
  try {
    doc = JSON.parse(raw)
  } catch (e) {
    console.error(`[bot-effort] ${target.key}: JSON 解析失败: ${e.message}`)
    return { missing: 0, broken: 1 }
  }
  if (!doc || !doc.bots || typeof doc.bots !== 'object') {
    console.error(`[bot-effort] ${target.key}: 缺少 bots 对象`)
    return { missing: 0, broken: 1 }
  }

  const spaced = /":\s/.test(raw.slice(0, 200))
  const col = spaced ? ' ' : ''
  const comma = spaced ? ', ' : ','

  let missing = 0
  const touched = []
  for (const [id, bot] of Object.entries(doc.bots)) {
    if (!bot || typeof bot !== 'object') continue
    const need = []
    for (const [field, value] of Object.entries(FIELDS)) {
      if (bot[field] === undefined || bot[field] === null || bot[field] === '') need.push(field)
    }
    if (need.length === 0) continue
    missing += need.length
    touched.push(`${bot.name || id}[${need.join('+')}]`)
    if (!checkOnly) {
      for (const field of need) bot[field] = FIELDS[field]
    }
  }

  if (checkOnly) {
    console.log(`[bot-effort] ${target.key}: 缺失字段 ${missing} 个${touched.length ? ' → ' + touched.join(', ') : '（全部齐全）'}`)
    return { missing, broken: 0 }
  }

  if (missing === 0) {
    console.log(`[bot-effort] ${target.key}: 无需改动`)
    return { missing: 0, broken: 0 }
  }

  const bak = target.file + '.bak-bot-effort'
  if (!fs.existsSync(bak)) fs.writeFileSync(bak, raw, 'utf8')
  const out = serialize(doc, col, comma)
  fs.writeFileSync(target.file, out, 'utf8')
  console.log(`[bot-effort] ${target.key}: 已补齐 ${missing} 个字段 → ${touched.join(', ')}（备份 ${path.basename(bak)}）`)
  return { missing, broken: 0 }
}

let totalMissing = 0
let totalBroken = 0
for (const target of TARGETS) {
  const r = processFile(target)
  totalMissing += r.missing
  totalBroken += r.broken
}

if (checkOnly) {
  console.log(`[bot-effort] --check 汇总：缺失 ${totalMissing} / 损坏 ${totalBroken}`)
  process.exit(totalBroken > 0 ? 2 : totalMissing > 0 ? 1 : 0)
}
