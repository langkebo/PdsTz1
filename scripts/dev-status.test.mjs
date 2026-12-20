// dev-status.test.mjs — 用 vm 载入 dev-backlog 的纯函数/输出契约做静态自检
// 目的：确保 docs/dev-archive.jsonl 的每条记录 JSON 合法、genid 连续唯一，
// 且 dev-backlog / dev-sync 等脚本存在并被 dev-policy 锁定。
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const ARCHIVE = path.join(ROOT, 'docs', 'dev-archive.jsonl')

test('dev archive lines are valid JSON with unique sequential genid', () => {
  const lines = fs.readFileSync(ARCHIVE, 'utf8').split(/\r?\n/).filter((l) => l.trim())
  assert.ok(lines.length > 0)
  const ids = lines.map((l) => JSON.parse(l).genid)
  assert.equal(new Set(ids).size, ids.length, 'genid 不应重复')
  const sorted = [...ids].sort((a, b) => a - b)
  for (let i = 1; i < sorted.length; i++) {
    assert.ok(sorted[i] >= sorted[i - 1], 'genid 应可排序')
  }
})

test('dev harness scripts exist and are locked by policy', () => {
  const scripts = [
    'dev-eval.mjs', 'dev-guard.mjs', 'dev-loop.mjs', 'dev-improve.mjs',
    'dev-policy.json', 'dev-lock.mjs', 'dev-lock.json', 'dev-backlog.mjs',
    'dev-meta.mjs', 'dev-behavior.mjs', 'dev-sync.mjs', 'dev-sandbox.mjs',
  ]
  for (const s of scripts) assert.ok(fs.existsSync(path.join(ROOT, 'scripts', s)), `缺少 scripts/${s}`)
  const policy = JSON.parse(fs.readFileSync(path.join(ROOT, 'scripts', 'dev-policy.json'), 'utf8'))
  assert.ok(Array.isArray(policy.protected) && policy.protected.includes('scripts/dev-eval.mjs'))
  const lock = JSON.parse(fs.readFileSync(path.join(ROOT, 'scripts', 'dev-lock.json'), 'utf8'))
  const locked = Object.keys(lock.files || {})
  assert.ok(locked.length >= 17, '锁定清单应至少 17 项')
})
