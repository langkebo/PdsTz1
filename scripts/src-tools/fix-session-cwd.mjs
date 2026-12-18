#!/usr/bin/env node
/**
 * fix-session-cwd.mjs — make the packaged Bot history portable.
 * Called from start-dsh.bat / Desbot.exe before the desktop app starts:
 *
 *   node tools\fix-session-cwd.mjs "<DSH_HOME>" "<DSH_HOME>\bot\workspace"
 *
 * Why: the packaged sessions were captured on another machine, so each header
 * carries that machine's cwd (for example /root/.dsh/bot/workspace). The
 * dsh-workspace plugin validates every stored session on init and requires its
 * cwd to resolve to the workspace path; ONE mismatch makes the plugin fail,
 * which leaves sessionController pending and turns /api/bot into 404, so the
 * Bot team looks installed but nothing can be opened.
 *
 * What it does, idempotently:
 *   1. merges every session folder under <DSH_HOME>\sessions into the folder
 *      name this installation needs (path -> "--C-...--"), skipping existing
 *      ids, and drops the emptied folders;
 *   2. rewrites the header cwd of EVERY stored session to <workspace-path>;
 *   3. leaves correct sessions untouched.
 */
import fs from 'node:fs'
import path from 'node:path'
import zlib from 'node:zlib'

const [dshHomeArg, workspaceArg] = process.argv.slice(2)
if (!dshHomeArg || !workspaceArg) {
  console.error('usage: fix-session-cwd.mjs <dsh-home> <workspace-path>')
  process.exit(2)
}
const dshHome = path.resolve(dshHomeArg)
const workspace = path.resolve(workspaceArg)
const sessionsRoot = path.join(dshHome, 'sessions')

// "C:\a\b" -> "--C-a-b--" (matches the persistence backend's own encoding)
function encodeDirName(p) {
  const flat = p.replace(/[:\\/]+/g, '-').replace(/^-+|-+$/g, '')
  return `--${flat}--`
}

if (!fs.existsSync(sessionsRoot)) {
  console.log('[sessions] no sessions directory, nothing to do')
  process.exit(0)
}

const wantedDir = encodeDirName(workspace)
const wantedPath = path.join(sessionsRoot, wantedDir)
fs.mkdirSync(wantedPath, { recursive: true })
fs.mkdirSync(workspace, { recursive: true })

// 1) merge every session folder into wantedPath
let moved = 0
for (const entry of fs.readdirSync(sessionsRoot, { withFileTypes: true })) {
  if (!entry.isDirectory() || entry.name === wantedDir) continue
  const from = path.join(sessionsRoot, entry.name)
  for (const inner of fs.readdirSync(from, { withFileTypes: true })) {
    if (!inner.isDirectory()) continue
    const dst = path.join(wantedPath, inner.name)
    if (fs.existsSync(dst)) continue
    fs.renameSync(path.join(from, inner.name), dst)
    moved++
  }
  if (fs.readdirSync(from).length === 0) fs.rmdirSync(from)
}

// 2) rewrite every header cwd, whatever folder it sits in
let scanned = 0
let rewritten = 0
let alreadyOk = 0
for (const name of fs.readdirSync(wantedPath, { withFileTypes: true })) {
  if (!name.isDirectory()) continue
  const dir = path.join(wantedPath, name.name)
  for (const file of fs.readdirSync(dir)) {
    if (!file.endsWith('.zstd')) continue
    const full = path.join(dir, file)
    scanned++
    let text
    try {
      text = zlib.zstdDecompressSync(fs.readFileSync(full)).toString('utf8')
    } catch {
      continue
    }
    const cut = text.indexOf('\n')
    if (cut < 0) continue
    let head
    try {
      head = JSON.parse(text.slice(0, cut))
    } catch {
      continue
    }
    if (head.cwd === workspace) {
      alreadyOk++
      continue
    }
    const before = head.cwd
    head.cwd = workspace
    fs.writeFileSync(full, zlib.zstdCompressSync(Buffer.from(JSON.stringify(head) + text.slice(cut), 'utf8')))
    rewritten++
    console.log(`[sessions] cwd ${name.name}  ${before} -> ${workspace}`)
  }
}

console.log(`[sessions] moved=${moved} scanned=${scanned} rewritten=${rewritten} already-ok=${alreadyOk}`)
