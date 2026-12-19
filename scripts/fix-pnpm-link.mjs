#!/usr/bin/env node
/**
 * fix-pnpm-link.mjs — 修 P2-12：让 dsh-desktop-market-installer 能找到 pnpm
 *
 * 根因：dsh-desktop-market-installer 的 resolvePnpmEntry() 用
 *   require.resolve('pnpm')  ← 从「dsh-home/profiles/desktop/node_modules」找 'pnpm' 包
 * 但 profile 的 node_modules 里没有 pnpm 包（随包 pnpm 在
 *   resources/runtime/primary-runtime/dependencies/pnpm）。
 * 于是插件行报 `Cannot find module 'pnpm'` → 插件面板一直显示 1 个 failed。
 *
 * 做法：把随包 pnpm 目录「联接」到 profile/node_modules/pnpm
 *   - 优先 Windows 目录联接（junction，不占空间、不复制）；
 *   - 失败则回退复制（少量环境不允许 junction）。
 * 幂等：已存在有效链接/目录则跳过。
 *
 * 用法：
 *   node scripts/fix-pnpm-link.mjs --check   # 只报告是否已链好（不写）
 *   node scripts/fix-pnpm-link.mjs           # 修复（默认）
 *   node scripts/fix-pnpm-link.mjs --root <PdsTz根目录>
 */
import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
let rootDir = process.env.PDSTZ_ROOT || path.dirname(HERE)
const args = process.argv.slice(2)
const checkOnly = args.includes('--check')
const ri = args.indexOf('--root')
if (ri >= 0 && args[ri + 1]) rootDir = path.resolve(args[ri + 1])

const profile = path.join(rootDir, 'dsh-home', 'profiles', 'desktop')
const linkPath = path.join(profile, 'node_modules', 'pnpm')
const srcDir = path.join(rootDir, 'resources', 'runtime', 'primary-runtime', 'dependencies', 'pnpm')

function exists(p) {
  try {
    fs.accessSync(p)
    return true
  } catch {
    return false
  }
}

function isLinked() {
  // 已存在且可解析到 package.json 即视为 OK（junction 或普通目录都算）
  if (!exists(linkPath)) return false
  if (!exists(path.join(linkPath, 'package.json'))) return false
  // 验证是从 profile 里能 require.resolve('pnpm')
  try {
    const out = execFileSync(process.execPath, ['-e', "console.log(require.resolve('pnpm'))"], {
      cwd: profile,
      encoding: 'utf8',
      timeout: 15000,
    }).trim()
    return out.toLowerCase().includes('pnpm')
  } catch {
    return false
  }
}

if (!exists(srcDir)) {
  console.log(`[fix-pnpm-link] 随包 pnpm 不存在: ${srcDir}（跳过）`)
  process.exit(0)
}

if (isLinked()) {
  console.log('[fix-pnpm-link] pnpm 链接已就绪（profile 可从 require.resolve 找到）')
  process.exit(0)
}

if (checkOnly) {
  console.log('[fix-pnpm-link] MISS: 未链接（需执行 node scripts/fix-pnpm-link.mjs 修复）')
  process.exit(1)
}

fs.mkdirSync(path.dirname(linkPath), { recursive: true })
if (exists(linkPath)) {
  // 可能是坏链接/空目录：清掉再建
  try {
    fs.rmSync(linkPath, { recursive: true, force: true })
  } catch {
    /* ignore */
  }
}

let ok = false
if (process.platform === 'win32') {
  try {
    // 用 cmd mklink /J 创建目录联接（不需管理员权限）
    execFileSync('cmd.exe', ['/d', '/c', 'mklink', '/J', linkPath, srcDir], { stdio: 'pipe' })
    ok = true
  } catch {
    ok = false
  }
}
if (!ok && process.platform !== 'win32') {
  try {
    // Linux/macOS 用相对软链，避免复制整份随包 pnpm
    fs.symlinkSync(path.relative(path.dirname(linkPath), srcDir), linkPath, 'dir')
    ok = true
  } catch {
    ok = false
  }
}
if (!ok) {
  try {
    fs.cpSync(srcDir, linkPath, { recursive: true })
    ok = true
  } catch (e) {
    console.log(`[fix-pnpm-link] 失败: ${e.message}`)
    process.exit(1)
  }
}
console.log(ok ? `[fix-pnpm-link] 已链接 pnpm → ${linkPath}` : '[fix-pnpm-link] 失败')
process.exit(0)
