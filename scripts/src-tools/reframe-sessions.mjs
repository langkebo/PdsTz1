// Make packaged Bot history readable by this DSH build.
//
// DSH's jsonl session backend asserts that the FIRST Zstandard frame of a
// session log holds exactly the header line (readFirstZstdLine /
// assertZstdHeaderFrame). A log whose header and body share one frame is
// reported as corrupt, and listArtifacts() swallows that error — the session
// silently disappears from session/list, so the Bot that owns it cannot be
// opened and clicking it does nothing at all.
//
// This rewrites such logs into two frames (header line, then the rest). It is
// idempotent, verifies a byte-exact round trip before writing, and keeps a
// .bak-reframe-* copy next to each rewritten file.
//
// usage: node reframe-sessions.mjs <dsh-home> [--apply] [--quiet]
import {
  readdirSync,
  statSync,
  readFileSync,
  writeFileSync,
  copyFileSync,
  existsSync,
} from 'node:fs'
import { join } from 'node:path'
import { zstdCompressSync, zstdDecompressSync, constants } from 'node:zlib'

const args = process.argv.slice(2)
const dshHome = args.find((a) => !a.startsWith('--'))
if (!dshHome) {
  console.error('usage: reframe-sessions.mjs <dsh-home> [--apply] [--quiet]')
  process.exit(2)
}
const APPLY = args.includes('--apply')
const QUIET = args.includes('--quiet')
const CHECKSUM = { params: { [constants.ZSTD_c_checksumFlag]: 1 } }
const ROOT = join(dshHome, 'sessions')

if (!existsSync(ROOT)) {
  if (!QUIET) console.log('sessions: nothing to do')
  process.exit(0)
}

function walk(dir, out = []) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name)
    let s
    try {
      s = statSync(p)
    } catch {
      continue
    }
    if (s.isDirectory()) walk(p, out)
    else if (name === 'session.v4.jsonl.zstd') out.push(p)
  }
  return out
}

// Offset just past the complete Zstandard frame starting at `start`.
function frameEnd(raw, start = 0) {
  const MAGIC = 0xfd2fb528
  if (start + 5 > raw.length || raw.readUInt32LE(start) !== MAGIC) throw new Error('bad magic')
  let offset = start + 4
  const descriptor = raw.readUInt8(offset)
  offset += 1
  const contentSizeFlag = descriptor >>> 6
  const singleSegment = (descriptor & 0x20) !== 0
  const checksum = (descriptor & 0x04) !== 0
  const dictFlag = descriptor & 0x03
  const dictBytes = dictFlag === 3 ? 4 : dictFlag
  const contentSizeBytes = contentSizeFlag === 0 ? (singleSegment ? 1 : 0) : 1 << contentSizeFlag
  offset += (singleSegment ? 0 : 1) + dictBytes + contentSizeBytes
  let last = false
  while (!last) {
    if (offset + 3 > raw.length) throw new Error('truncated block header')
    const bh = raw.readUIntLE(offset, 3)
    offset += 3
    last = (bh & 1) !== 0
    const type = (bh >>> 1) & 0x03
    const size = bh >>> 3
    offset += type === 0x01 ? 1 : size
  }
  if (checksum) offset += 4
  if (offset > raw.length) throw new Error('truncated frame')
  return offset
}

// Decode every frame in the buffer. Node's zstdDecompressSync returns only the
// first frame for concatenated input (seen on Node 22), so multi-frame logs
// must be split explicitly or the round-trip check would compare a partial log.
function decompressFrames(raw) {
  const parts = []
  let offset = 0
  while (offset < raw.length) {
    const end = frameEnd(raw, offset)
    parts.push(zstdDecompressSync(raw.subarray(offset, end)))
    offset = end
  }
  return Buffer.concat(parts)
}

// Count lines carried by the first complete Zstandard frame.
function firstFrameLineCount(raw) {
  const end = frameEnd(raw, 0)
  const plain = zstdDecompressSync(raw.subarray(0, end)).toString('utf8')
  return plain.split('\n').length - 1
}

let already = 0
let rewritten = 0
for (const file of walk(ROOT).sort()) {
  const raw = readFileSync(file)
  let text
  try {
    text = decompressFrames(raw).toString('utf8')
  } catch {
    continue
  }
  let count
  try {
    count = firstFrameLineCount(raw)
  } catch {
    continue
  }
  if (count === 1) {
    already++
    continue
  }
  const nl = text.indexOf('\n')
  if (nl <= 0) continue
  const head = text.slice(0, nl + 1)
  const rest = text.slice(nl + 1)
  const rebuilt = Buffer.concat([
    zstdCompressSync(Buffer.from(head, 'utf8'), CHECKSUM),
    rest.length ? zstdCompressSync(Buffer.from(rest, 'utf8'), CHECKSUM) : Buffer.alloc(0),
  ])
  let back
  try {
    back = decompressFrames(rebuilt).toString('utf8')
  } catch {
    back = ''
  }
  if (back !== text || firstFrameLineCount(rebuilt) !== 1) {
    if (!QUIET) console.log('verify failed, skipped: ' + file)
    continue
  }
  rewritten++
  if (APPLY) {
    const bak = `${file}.bak-reframe-${Date.now()}`
    if (!existsSync(bak)) copyFileSync(file, bak)
    writeFileSync(file, rebuilt)
  }
}

if (!QUIET || rewritten > 0) {
  console.log(`sessions: ok=${already} reframed=${rewritten} applied=${APPLY}`)
}
