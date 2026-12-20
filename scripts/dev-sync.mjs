#!/usr/bin/env node
/**
 * dev-sync.mjs — 二开闭环双端同步（Windows ↔ Kali）：档案、待办、补丁、PR 草稿、元层状态
 *
 * 背景：两端是独立副本（Windows 用 SSH 别名 kali 访问 Kali 的 /root/Desktop/PdsTz）。候选/元层
 * worktree 与档案默认只在执行端产生；本脚本把「可携带产物」在两个副本间对齐，避免一边修完
 * 另一边看不到档案与补丁。
 *
 * 同步对象（相对仓库根）：
 *   docs/dev-archive.jsonl        档案（按 genid 取并集，冲突保留本地并提示）
 *   docs/dev-backlog.json         待办队列（按 id 合并，状态以 updatedAt 更新者为准）
 *   docs/dev-loop-patches/**      补丁（按文件名/哈希，缺失补传，冲突跳过）
 *   docs/dev-loop-pr/**           PR 草稿（同上）
 *   data/dev-loop/**              候选/元层状态（genN.json、meta/genN.json，按 genid 取并集）
 *   data/dev-loop/.sync-ignore    两端忽略项（每行一个 genid 或 meta<N>，本脚本不改）
 *
 * 方向：
 *   --pull          仅从远端拉到本地（本地新条目保留）
 *   --push          仅本地推到远端（远端新条目保留）
 *   --both（默认）  先 pull 再 push（双向并集合并）
 *
 * 用法：
 *   node scripts/dev-sync.mjs [--host kali] [--remote /root/Desktop/PdsTz] [--root <dir>]
 *        [--direction pull|push|both] [--dry-run] [--json]
 *
 * 传输：非 json 模式与 dry-run 都可用；实际传输用平台命令（Windows 调 ssh/scp，Linux 同理）。
 * 退出码：0=成功；1=有冲突/失败；2=用法或环境错误。
 */
import { spawnSync } from 'node:child_process'
import crypto from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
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
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || SCRIPT_ROOT)
const host = String(args.host || process.env.PDSTZ_SYNC_HOST || 'kali')
const remoteRoot = String(args.remote || process.env.PDSTZ_SYNC_REMOTE || '/root/Desktop/PdsTz')
const direction = String(args.direction || 'both')
const dryRun = Boolean(args['dry-run'])
const jsonOnly = Boolean(args.json)
const isWin = process.platform === 'win32'

function die(msg, code = 2) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  else console.error('[dev-sync] ' + msg)
  process.exit(code)
}
if (!['pull', 'push', 'both'].includes(direction)) die('--direction 只能是 pull / push / both')

function hasCmd(cmd) {
  const r = spawnSync(isWin ? 'where' : 'which', [cmd], { encoding: 'utf8' })
  return r.status === 0
}

function sh(cmd, cmdArgs, opts = {}) {
  const r = spawnSync(cmd, cmdArgs, {
    encoding: opts.buffer ? 'buffer' : 'utf8',
    timeout: opts.timeout || 120000,
    maxBuffer: 64 * 1024 * 1024,
  })
  return r
}

function ssh(cmd, opts) {
  return sh('ssh', ['-o', 'ConnectTimeout=8', host, cmd], opts)
}

function scpGet(remoteRel, localAbs) {
  return sh('scp', ['-q', host + ':' + remoteRoot + '/' + remoteRel, localAbs])
}

function scpPut(localAbs, remoteRel) {
  return sh('scp', ['-q', localAbs, host + ':' + remoteRoot + '/' + remoteRel])
}

function sha256File(p) {
  try {
    return crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex')
  } catch {
    return null
  }
}

function readLocal(rel) {
  const p = path.join(rootDir, rel)
  return fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : null
}

function readRemote(rel) {
  const r = ssh('cat ' + JSON.stringify(remoteRoot + '/' + rel) + ' 2>/dev/null')
  if (r.status !== 0) return null
  return r.stdout
}

function parseJsonl(text) {
  const out = []
  if (!text) return out
  for (const line of text.split(/\r?\n/)) {
    if (!line.trim()) continue
    try {
      out.push(JSON.parse(line))
    } catch {
      // 忽略损坏行
    }
  }
  return out
}

/** 按 genid 合并两份 jsonl：本地冲突优先并记录冲突 */
function mergeJsonlByGen(localText, remoteText, conflicts, label) {
  const local = parseJsonl(localText)
  const remote = parseJsonl(remoteText)
  const byGen = new Map()
  const ordered = []
  const hasJson = (r) => r && typeof r === 'object'
  for (const r of local) {
    if (!hasJson(r) || r.genid === undefined) continue
    const k = String(r.genid)
    byGen.set(k, r)
    ordered.push(k)
  }
  for (const r of remote) {
    if (!hasJson(r) || r.genid === undefined) continue
    const k = String(r.genid)
    if (!byGen.has(k)) {
      byGen.set(k, r)
      ordered.push(k)
    } else {
      const a = byGen.get(k)
      const sa = JSON.stringify(a)
      const sb = JSON.stringify(r)
      if (sa !== sb) {
        conflicts.push(label + ' genid=' + k + '（本地与远端内容不同，保留本地）')
      }
    }
  }
  ordered.sort((a, b) => Number(a) - Number(b))
  return ordered.map((k) => JSON.stringify(byGen.get(k))).join('\n') + (ordered.length ? '\n' : '')
}

/** 待办：按 id 合并，updatedAt 更新者胜出 */
function mergeBacklog(localText, remoteText, conflicts) {
  let a = { version: 1, updatedAt: '', items: [] }
  let b = { version: 1, updatedAt: '', items: [] }
  try {
    if (localText) a = JSON.parse(localText)
  } catch {
    // 本地损坏时以远端为准
  }
  try {
    if (remoteText) b = JSON.parse(remoteText)
  } catch {
    // 远端损坏时以本地为准
  }
  const byId = new Map()
  const ts = (x) => String(x.updatedAt || '')
  for (const it of a.items || []) byId.set(it.id, it)
  for (const it of b.items || []) {
    const cur = byId.get(it.id)
    if (!cur) byId.set(it.id, it)
    else if (ts(it) > ts(cur)) byId.set(it.id, it)
    else if (ts(it) < ts(cur)) {
      // 本地更新，保留本地
    } else if (JSON.stringify(it) !== JSON.stringify(cur)) {
      conflicts.push('backlog ' + it.id + '（同时间戳但内容不同，保留本地）')
    }
  }
  const items = [...byId.values()].sort((x, y) => String(x.id).localeCompare(String(y.id)))
  const updatedAt = ts(a) >= ts(b) ? a.updatedAt || '' : b.updatedAt || ''
  return JSON.stringify({ version: 1, updatedAt, items }, null, 2) + '\n'
}

/** 文件类制品：按 md5 比对，缺失补传；不同内容不覆盖，记冲突 */
function syncFileList(relDir, files, fromRemote, conflicts, actions) {
  const localDir = path.join(rootDir, relDir)
  const remoteDir = remoteRoot + '/' + relDir
  const remoteList = ssh('ls -1 ' + JSON.stringify(remoteDir) + ' 2>/dev/null').stdout.split(/\r?\n/).filter(Boolean)
  const localList = fs.existsSync(localDir) ? fs.readdirSync(localDir).filter((f) => fs.statSync(path.join(localDir, f)).isFile()) : []
  const all = new Set([...localList, ...remoteList])
  for (const f of all) {
    const localAbs = path.join(localDir, f)
    const remoteRel = relDir + '/' + f
    const hasLocal = fs.existsSync(localAbs)
    const hasRemote = remoteList.includes(f)
    if (hasLocal && hasRemote) {
      const lh = sha256File(localAbs)
      const rh = ssh('sha256sum ' + JSON.stringify(remoteRoot + '/' + remoteRel) + ' 2>/dev/null').stdout.trim().split(/\s+/)[0]
      if (lh !== rh) conflicts.push(remoteRel + '（两端内容不同，未覆盖）')
      continue
    }
    if (fromRemote && !hasLocal && hasRemote) {
      fs.mkdirSync(localDir, { recursive: true })
      const r = scpGet(remoteRel, localAbs)
      if (r.status === 0) actions.push('pull ' + remoteRel)
      else conflicts.push(remoteRel + '（拉取失败）')
    } else if (!fromRemote && hasLocal && !hasRemote) {
      ssh('mkdir -p ' + JSON.stringify(remoteDir))
      const r = scpPut(localAbs, remoteRel)
      if (r.status === 0) actions.push('push ' + remoteRel)
      else conflicts.push(remoteRel + '（推送失败）')
    }
  }
  void files
}

/** 状态文件：genN.json / meta/genN.json 按 genid 并集，缺的补传 */
function syncStateFiles(fromRemote, conflicts, actions) {
  const relDir = 'data/dev-loop'
  const localDir = path.join(rootDir, relDir)
  const remoteListRaw = ssh('cd ' + JSON.stringify(remoteRoot + '/' + relDir) + ' 2>/dev/null && find . -type f -name "*.json" | sed "s|^\\./||" | sort').stdout || ''
  const remoteList = remoteListRaw.split(/\r?\n/).filter(Boolean)
  const localList = []
  const walk = (d, base) => {
    if (!fs.existsSync(d)) return
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const rel = base ? base + '/' + e.name : e.name
      if (e.isDirectory()) walk(path.join(d, e.name), rel)
      else if (e.name.endsWith('.json')) localList.push(rel)
    }
  }
  walk(localDir, '')
  const all = new Set([...localList, ...remoteList])
  for (const rel of all) {
    const localAbs = path.join(localDir, rel)
    const remoteRel = relDir + '/' + rel
    const hasLocal = fs.existsSync(localAbs)
    const hasRemote = remoteList.includes(rel)
    if (hasLocal && hasRemote) {
      const lh = sha256File(localAbs)
      const rh = ssh('sha256sum ' + JSON.stringify(remoteRoot + '/' + remoteRel) + ' 2>/dev/null').stdout.trim().split(/\s+/)[0]
      if (lh !== rh) conflicts.push(remoteRel + '（两端状态不同，保留本地）')
      continue
    }
    if (fromRemote && !hasLocal && hasRemote) {
      fs.mkdirSync(path.dirname(localAbs), { recursive: true })
      const r = scpGet(remoteRel, localAbs)
      if (r.status === 0) actions.push('pull ' + remoteRel)
      else conflicts.push(remoteRel + '（拉取失败）')
    } else if (!fromRemote && hasLocal && !hasRemote) {
      const rd = path.dirname(remoteRel)
      ssh('mkdir -p ' + JSON.stringify(remoteRoot + '/' + rd))
      const r = scpPut(localAbs, remoteRel)
      if (r.status === 0) actions.push('push ' + remoteRel)
      else conflicts.push(remoteRel + '（推送失败）')
    }
  }
}

function writeLocal(rel, text) {
  const p = path.join(rootDir, rel)
  if (readLocal(rel) === text) return false
  fs.mkdirSync(path.dirname(p), { recursive: true })
  fs.writeFileSync(p, text)
  return true
}

function pushTextToRemote(rel, text) {
  if (getRemoteText(rel) === text) return false
  const tmp = path.join(os.tmpdir(), 'pdstz-sync-' + process.pid + '-' + Math.random().toString(36).slice(2) + '.txt')
  fs.writeFileSync(tmp, text)
  const rd = path.dirname(remoteRoot + '/' + rel)
  ssh('mkdir -p ' + JSON.stringify(rd))
  const r = scpPut(tmp, rel)
  fs.rmSync(tmp, { force: true })
  return r.status === 0
}

function getRemoteText(rel) {
  return readRemote(rel)
}

// ---------- 远端即本机判定（在 Kali 上跑时远端仓库就是当前仓库，无需 ssh） ----------
const realRoot = (() => {
  try {
    return fs.realpathSync(rootDir)
  } catch {
    return rootDir
  }
})()
let remoteIsLocal = false
try {
  remoteIsLocal = path.resolve(remoteRoot) === path.resolve(rootDir) || remoteRoot === realRoot
} catch {
  remoteIsLocal = false
}
// 进一步：如果远端主机名解析失败但 remoteRoot 就是本机目录（Kali 上 /root/Desktop/PdsTz），也视作本机
if (!remoteIsLocal) {
  const ping0 = ssh('echo ok')
  if (ping0.status !== 0 && fs.existsSync(remoteRoot) && path.resolve(remoteRoot) === path.resolve(rootDir)) remoteIsLocal = true
  if (ping0.status !== 0 && !remoteIsLocal) {
    die('无法连接远端 ' + host + '（ssh 失败：' + String(ping0.stderr || '').trim().slice(0, 160) + '）；在远端仓库本机执行时可用 --remote <本机仓库路径>')
  }
}
if (remoteIsLocal) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: true, direction, host, remote: remoteRoot, dryRun, local: true, actions: [], conflicts: [], note: '远端与本地是同一目录，无需同步' }, null, 2) + '\n')
  else console.log('[dev-sync] 远端与本地为同一目录（' + rootDir + '），无需同步')
  process.exit(0)
}

// ---------- 连通性检查 ----------
if (true) {
  const ping = ssh('echo ok')
  if (ping.status !== 0) die('无法连接远端 ' + host + '（ssh 失败：' + String(ping.stderr || '').trim().slice(0, 160) + '）')
  const dir = ssh('test -d ' + JSON.stringify(remoteRoot) + ' && echo yes')
  if (dir.stdout.trim() !== 'yes') die('远端目录不存在: ' + host + ':' + remoteRoot)
}

const actions = []
const conflicts = []
const report = () => {
  const out = { ok: conflicts.length === 0, direction, host, remote: remoteRoot, dryRun, actions, conflicts }
  if (jsonOnly) process.stdout.write(JSON.stringify(out, null, 2) + '\n')
  else {
    for (const a of actions) console.log('  ' + (dryRun ? '[dry] ' : '') + a)
    for (const c of conflicts) console.warn('  CONFLICT ' + c)
    console.log('[dev-sync] ' + (direction) + ' → ' + host + ':' + remoteRoot + '：动作 ' + actions.length + '，冲突 ' + conflicts.length + (dryRun ? '（dry-run，未写入）' : ''))
  }
  process.exit(conflicts.length === 0 ? 0 : 1)
}

// 1) pull：把远端新内容合并进本地（本地独有内容保留）
if (direction === 'pull' || direction === 'both') {
  const remoteArchive = readRemote('docs/dev-archive.jsonl')
  if (remoteArchive !== null && !dryRun) {
    const merged = mergeJsonlByGen(readLocal('docs/dev-archive.jsonl') || '', remoteArchive, conflicts, 'archive')
    if (writeLocal('docs/dev-archive.jsonl', merged)) actions.push('merge docs/dev-archive.jsonl')
  }
  const remoteBacklog = readRemote('docs/dev-backlog.json')
  if (remoteBacklog !== null && !dryRun) {
    const merged = mergeBacklog(readLocal('docs/dev-backlog.json') || '', remoteBacklog, conflicts)
    if (writeLocal('docs/dev-backlog.json', merged)) actions.push('merge docs/dev-backlog.json')
  }
  if (!dryRun) {
    syncFileList('docs/dev-loop-patches', [], true, conflicts, actions)
    syncFileList('docs/dev-loop-pr', [], true, conflicts, actions)
    syncStateFiles(true, conflicts, actions)
  }
}

// 2) push：把本地新内容补到远端（远端独有内容保留）
if (direction === 'push' || direction === 'both') {
  if (!dryRun) {
    const localArchive = readLocal('docs/dev-archive.jsonl')
    if (localArchive) {
      const remoteArchive = readRemote('docs/dev-archive.jsonl')
      // 双向时已合并；单向 push 时同样做并集，避免覆盖远端已有条目
      const merged = mergeJsonlByGen(localArchive, remoteArchive || '', conflicts, 'archive')
      if (pushTextToRemote('docs/dev-archive.jsonl', merged)) actions.push('push docs/dev-archive.jsonl')
    }
    const localBacklog = readLocal('docs/dev-backlog.json')
    if (localBacklog) {
      const remoteBacklog = readRemote('docs/dev-backlog.json')
      const merged = mergeBacklog(localBacklog, remoteBacklog || '', conflicts)
      if (pushTextToRemote('docs/dev-backlog.json', merged)) actions.push('push docs/dev-backlog.json')
    }
    syncFileList('docs/dev-loop-patches', [], false, conflicts, actions)
    syncFileList('docs/dev-loop-pr', [], false, conflicts, actions)
    syncStateFiles(false, conflicts, actions)
  }
}

report()
