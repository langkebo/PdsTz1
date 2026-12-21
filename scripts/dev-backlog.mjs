#!/usr/bin/env node
/**
 * dev-backlog.mjs — 二开自维护待办队列（异常驱动的任务来源）
 *
 * 把「等人派单」变成「异常驱动」：从自检失败、最近档案的门禁失败/回归自动生成待办，
 * 落盘到 docs/dev-backlog.json；dev-loop prepare --from-backlog 取最优先待办建 worktree，
 * collect 全绿后自动标记完成。
 *
 * 来源（refresh 时重算，按 fingerprint 幂等合并）：
 *   - selfcheck：data/selfcheck.json 中 !ok 的检查项（含 overall/dsh/runner）
 *   - archive：docs/dev-archive.jsonl 最近一条记录里 ok=false 的门禁项
 *   - manual：add 子命令手工加入，刷新时不会自动关闭
 *
 * 用法：
 *   node scripts/dev-backlog.mjs refresh [--root <dir>] [--json]
 *   node scripts/dev-backlog.mjs list [--status open|in_progress|done|dismissed|all] [--json]
 *   node scripts/dev-backlog.mjs next [--json]                     # 最优先的 open 项
 *   node scripts/dev-backlog.mjs add --title "..." [--detail "..."] [--severity P2] [--json]
 *   node scripts/dev-backlog.mjs set --id bl-003 --status done|open|in_progress|dismissed
 *        [--note "..."] [--gen <N>] [--json]
 *
 * 状态机：open → in_progress（prepare / set）→ done（collect 全绿 / 人工）；dismissed=人工忽略。
 * 来源类待办在来源消失时自动标记 done（closedBy=source）；再次出现会自动重开。
 * collect 全绿标记 done 时 closedBy=collect，只有来源产生更新的证据（ts 更新）才重开。
 */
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

const cmd = args._[0] || 'list'
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || SCRIPT_ROOT)
const jsonOnly = Boolean(args.json)
const backlogPath = path.join(rootDir, 'docs', 'dev-backlog.json')
const SEV = { P0: 0, P1: 1, P2: 2, P3: 3 }
const STATUSES = ['open', 'in_progress', 'done', 'dismissed']

function die(msg, code = 2) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  else console.error('[dev-backlog] ' + msg)
  process.exit(code)
}

function now() {
  return new Date().toISOString()
}

function readBacklog() {
  if (!fs.existsSync(backlogPath)) return { version: 1, updatedAt: '', items: [] }
  try {
    const d = JSON.parse(fs.readFileSync(backlogPath, 'utf8'))
    return { version: 1, updatedAt: d.updatedAt || '', items: Array.isArray(d.items) ? d.items : [] }
  } catch (e) {
    die('待办文件损坏: ' + backlogPath + ' — ' + e.message)
  }
}

function writeBacklog(b) {
  b.updatedAt = now()
  fs.mkdirSync(path.dirname(backlogPath), { recursive: true })
  fs.writeFileSync(backlogPath, JSON.stringify(b, null, 2) + '\n')
}

function nextId(items) {
  let max = 0
  for (const it of items) {
    const m = /^bl-(\d+)$/.exec(String(it.id || ''))
    if (m) max = Math.max(max, Number(m[1]))
  }
  return 'bl-' + String(max + 1).padStart(3, '0')
}

function normSeverity(s) {
  const v = String(s || 'P2').toUpperCase()
  return SEV[v] === undefined ? 'P2' : v
}

/** 扫描异常来源，返回 fingerprint -> {source,title,detail,severity} */
function scanSources() {
  const active = new Map()

  // 1) selfcheck 失败项
  const scPath = path.join(rootDir, 'data', 'selfcheck.json')
  if (fs.existsSync(scPath)) {
    try {
      const sc = JSON.parse(fs.readFileSync(scPath, 'utf8'))
      const checks = sc.checks && typeof sc.checks === 'object' ? sc.checks : {}
      for (const [k, v] of Object.entries(checks)) {
        if (v && v.ok === false) {
          const detail = String((v && v.detail) || '').slice(0, 500)
          active.set('selfcheck:' + k, {
            source: 'selfcheck',
            title: '修复自检失败项 ' + k,
            detail,
            severity: k === 'dsh' || k === 'runner' || k === 'c2_backend' ? 'P1' : 'P2',
            ts: String(sc.ts || ''),
          })
        }
      }
      const overallBad = sc.overall && sc.overall !== 'ok'
      const hasItem = [...active.keys()].some((f) => f.startsWith('selfcheck:'))
      if (overallBad && !hasItem) {
        active.set('selfcheck:overall', {
          source: 'selfcheck',
          title: '自检 overall=' + String(sc.overall),
          detail: String(sc.notes || '').slice(0, 500),
          severity: 'P1',
          ts: String(sc.ts || ''),
        })
      }
    } catch {
      // selfcheck.json 损坏/正在写入时不作为任务来源
    }
  }

  // 2) 最近 N 条档案里的失败门禁 / 回归（T2-3：多档案扫描，避免最近一条为空档案时漏掉更早的真实失败）
  const arPath = path.join(rootDir, 'docs', 'dev-archive.jsonl')
  if (fs.existsSync(arPath)) {
    const rows = []
    for (const line of fs.readFileSync(arPath, 'utf8').split(/\r?\n/)) {
      if (!line.trim()) continue
      try {
        rows.push(JSON.parse(line))
      } catch {
        // 忽略损坏行
      }
    }
    // 按 genid 倒序取最近 N 条（默认 3，可用 PDSTZ_BACKLOG_ARCHIVE_SCAN 覆盖）
    const scanN = Math.max(1, Number(process.env.PDSTZ_BACKLOG_ARCHIVE_SCAN) || 3)
    rows.sort((a, b) => Number(b.genid) - Number(a.genid))
    const recent = rows.slice(0, scanN)
    for (const arc of recent) {
      if (!arc.eval || !Array.isArray(arc.eval.results)) continue
      for (const r of arc.eval.results) {
        if (r && r.ok === false) {
          const fp = 'archive:gate:' + r.label
          const prev = active.get(fp)
          // 按 fingerprint 去重取最新 ts
          if (prev && String(prev.ts || '') >= String(arc.ts || '')) continue
          active.set(fp, {
            source: 'archive',
            title: '修复 dev-eval 门禁失败项 ' + r.label + '（档案 gen' + arc.genid + '）',
            detail: String(r.detail || '').slice(0, 500),
            severity: 'P1',
            ts: String(arc.ts || ''),
          })
        }
      }
    }
  }

  return active
}

function refresh(b) {
  const active = scanSources()
  const ts = now()
  const byFp = new Map()
  for (const it of b.items) {
    if (!it.fingerprint) continue
    const prev = byFp.get(it.fingerprint)
    if (!prev || String(it.updatedAt || '') >= String(prev.updatedAt || '')) byFp.set(it.fingerprint, it)
  }

  // 1) 来源中的待办：新建 / 更新 / 重开
  for (const [fp, src] of active) {
    const cur = byFp.get(fp)
    if (!cur) {
      b.items.push({
        id: nextId(b.items),
        fingerprint: fp,
        source: src.source,
        title: src.title,
        detail: src.detail,
        severity: src.severity,
        status: 'open',
        createdAt: ts,
        updatedAt: ts,
        genid: null,
        note: '',
      })
      continue
    }
    if (cur.status === 'dismissed') continue
    if (cur.status === 'done') {
      if (cur.closedBy === 'collect') {
        // collect 刚修完：仅当来源在修复后重新产生（ts 晚于本轮完成时间）才重开，
        // 避免旧 selfcheck.json 未刷新时立刻回弹。
        if (!src.ts || !cur.updatedAt || String(src.ts) <= String(cur.updatedAt)) continue
      } else if (cur.closedBy !== 'source') {
        continue
      }
      cur.status = 'open'
      cur.closedBy = ''
      cur.note = '来源在修复后再次出现，自动重开'
    }
    // open / in_progress：只刷新描述，不覆盖人工设置的严重度
    if (cur.status === 'open' || cur.status === 'in_progress') {
      cur.title = src.title
      cur.detail = src.detail
      cur.updatedAt = ts
    }
  }

  // 2) 来源已消失且未人工处理的 open/in_progress → 自动完成
  for (const it of b.items) {
    if (!it.fingerprint || it.source === 'manual') continue
    if (it.status !== 'open' && it.status !== 'in_progress') continue
    if (active.has(it.fingerprint)) continue
    it.status = 'done'
    it.closedBy = 'source'
    it.updatedAt = ts
    it.note = '来源已恢复，自动关闭'
  }
  writeBacklog(b)
  return { active: active.size, items: b.items }
}

function sortItems(items) {
  return items.slice().sort((a, b) => (SEV[a.severity] ?? 9) - (SEV[b.severity] ?? 9) || String(a.createdAt).localeCompare(String(b.createdAt)) || String(a.id).localeCompare(String(b.id)))
}

function findItem(b, id) {
  const it = b.items.find((x) => x.id === id)
  if (!it) die('找不到待办: ' + id)
  return it
}

if (cmd === 'refresh') {
  const b = readBacklog()
  const r = refresh(b)
  const open = b.items.filter((x) => x.status === 'open').length
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, backlog: backlogPath, activeSources: r.active, open, total: b.items.length }) + '\n')
  else console.log('[dev-backlog] 已刷新 ' + backlogPath + '：来源 ' + r.active + ' 项，open=' + open + '/' + b.items.length)
  process.exit(0)
}

if (cmd === 'list') {
  const b = readBacklog()
  const st = String(args.status || 'open')
  if (st !== 'all' && !STATUSES.includes(st)) die('未知 --status: ' + st)
  const items = sortItems(b.items.filter((x) => st === 'all' || x.status === st))
  if (jsonOnly) {
    process.stdout.write(JSON.stringify({ ok: true, status: st, count: items.length, items }, null, 2) + '\n')
  } else {
    console.log('[dev-backlog] ' + st + ' (' + items.length + ')')
    for (const it of items) {
      console.log('  ' + it.id + ' [' + it.severity + '] ' + it.status + ' ' + it.source + ' — ' + it.title + (it.genid ? ' (gen' + it.genid + ')' : ''))
    }
    if (!items.length) console.log('  （空）')
  }
  process.exit(0)
}

if (cmd === 'next') {
  const b = readBacklog()
  const items = sortItems(b.items.filter((x) => x.status === 'open'))
  const item = items[0] || null
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, item, open: items.length }, null, 2) + '\n')
  else if (!item) console.log('[dev-backlog] 无 open 待办')
  else console.log('[dev-backlog] next: ' + item.id + ' [' + item.severity + '] ' + item.title + (item.detail ? '\n  ' + item.detail : ''))
  process.exit(0)
}

if (cmd === 'add') {
  const title = typeof args.title === 'string' ? args.title.trim() : ''
  if (!title) die('add 需要 --title "..."')
  const b = readBacklog()
  const ts = now()
  const it = {
    id: nextId(b.items),
    fingerprint: 'manual:' + Date.now().toString(36),
    source: 'manual',
    title,
    detail: typeof args.detail === 'string' ? args.detail : '',
    severity: normSeverity(args.severity),
    status: 'open',
    createdAt: ts,
    updatedAt: ts,
    genid: null,
    note: '',
  }
  b.items.push(it)
  writeBacklog(b)
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, item: it }) + '\n')
  else console.log('[dev-backlog] 已添加 ' + it.id + ' [' + it.severity + '] ' + it.title)
  process.exit(0)
}

if (cmd === 'set') {
  const id = typeof args.id === 'string' ? args.id : ''
  if (!id) die('set 需要 --id <bl-NNN>')
  const b = readBacklog()
  const it = findItem(b, id)
  if (args.status !== undefined) {
    const st = String(args.status)
    if (!STATUSES.includes(st)) die('未知 --status: ' + st + '（可选 ' + STATUSES.join('/') + '）')
    it.status = st
    it.closedBy = st === 'done' || st === 'dismissed' ? (typeof args.by === 'string' ? args.by : 'manual') : ''
  }
  if (args.gen !== undefined) it.genid = Number(args.gen) || null
  if (args.note !== undefined) it.note = String(args.note).slice(0, 500)
  it.updatedAt = now()
  writeBacklog(b)
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, item: it }) + '\n')
  else console.log('[dev-backlog] ' + it.id + ' → ' + it.status + (it.genid ? ' (gen' + it.genid + ')' : ''))
  process.exit(0)
}

die('未知子命令: ' + cmd + '（可用：refresh / list / next / add / set）')
