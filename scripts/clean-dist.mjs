#!/usr/bin/env node
/**
 * clean-dist.mjs — 分发卫生（P2-11）
 *
 * 外发前把开发机的「运行态数据 / 凭据 / 会话」清掉，避免整目录拷贝把开发数据带走
 * （docs/开发方案.md §5.2 明确要求剔除）。
 *
 * 用法：
 *   node scripts/clean-dist.mjs --check     # 只列出会被清理的项（不删）
 *   node scripts/clean-dist.mjs --apply     # 真正清理（先备份到 <root>/.clean-backup/<ts>/）
 *
 * 原则：
 *   - 只清理「运行态产物」，绝不碰源码/运行时（server/、web/、resources/、dsh-home-seed 等）。
 *   - 先备份再删；备份目录清晰可回滚。
 *   - 清理清单与 docs/开发方案.md §5.2 对齐。
 */
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const ROOT = process.env.PDSTZ_ROOT || path.dirname(HERE)

const args = process.argv.slice(2)
const checkOnly = args.includes('--check') || !args.includes('--apply')

// 分发卫生要清的路径（相对 ROOT）。分「目录」与「文件」两类。
const DIRS = [
  'dsh-home/sessions',          // 会话（含 Bot 历史，可能带内网地址/目标信息）
  'dsh-home/userData',          // Electron 用户数据（conversations.db / 缓存 / 单实例锁）
  'dsh-home/bot/workspace',     // Bot 工作区产物（evidence 等）
  'dsh-home/bot/logs',          // Bot 日志
  'dsh-home/bot/memory',        // Bot 记忆
  'dsh-home/bot/learning',      // Bot 学习记录
  'dsh-home/bot/group-lines',   // 群消息行
  'dsh-home/logs',              // DSH 日志
  'dsh-home/coverage',          // 覆盖台账（运行态）
  'dsh-home/fence',             // 围栏运行态
  'dsh-home/storages',          // storages/*.db
  'data/.tmp',
  'data/traffic',
  'data/logs',
]

const FILES = [
  'dsh-home/dsh-auth.json',     // host 认证 cookie（含会话 cookie）
  'dsh-home/bot/state.lock',    // 运行时锁
  'dsh-home/bot/inflight.json',
  'dsh-home/bot/chat-index.sqlite',
  'dsh-home/bot/usage.sqlite',
  'data/dsh-port.json',
  'data/selfcheck.json',
  '.credentials.yaml',
]

// 必须保留但需提醒的（不删、只是标注）
const KEEP = [
  'dsh-home-seed',   // 出厂预设（客户要拿）
  'dsh-home/vendor', // 第三方 tgz（profile 依赖）
]

function rel(p) {
  return path.relative(ROOT, p) || '.'
}

const existingDirs = DIRS.map((d) => path.join(ROOT, d)).filter((p) => fs.existsSync(p))
const existingFiles = FILES.map((f) => path.join(ROOT, f)).filter((p) => fs.existsSync(p))

console.log(`[clean-dist] root=${ROOT}`)
console.log(`[clean-dist] 待清目录 ${existingDirs.length} 个，待清文件 ${existingFiles.length} 个:`)
for (const d of existingDirs) console.log('  DIR  ' + rel(d))
for (const f of existingFiles) console.log('  FILE ' + rel(f))
console.log(`[clean-dist] 保留（勿删）: ${KEEP.join(', ')}`)

if (checkOnly) {
  console.log('[clean-dist] --check（未清理，隐藏选项 --apply 才真正删除）')
  process.exit(0)
}

// --apply：先备份再删
const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 19)
const backupRoot = path.join(ROOT, '.clean-backup', stamp)
fs.mkdirSync(backupRoot, { recursive: true })

function backupAndRemove(p) {
  const r = rel(p)
  const dst = path.join(backupRoot, r)
  fs.mkdirSync(path.dirname(dst), { recursive: true })
  fs.cpSync(p, dst, { recursive: true })
  fs.rmSync(p, { recursive: true, force: true })
  console.log(`[clean-dist] 已备份并清理 ${r}`)
}

for (const d of existingDirs) backupAndRemove(d)
for (const f of existingFiles) backupAndRemove(f)

console.log(`[clean-dist] 完成，备份在 ${backupRoot}`)
process.exit(0)
