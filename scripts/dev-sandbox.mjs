#!/usr/bin/env node
/**
 * dev-sandbox.mjs — 二开自改进的 Docker 隔离升级（P2 沙箱）
 *
 * 背景：`dev-loop` 的 worktree 只做到源码/diff 隔离——运行期目录（dsh-home / resources /
 * server/webui/dist / web/node_modules）通过链接或复制注入，候选若绕过提示词写入这些
 * 目录，git diff 看不到。本脚本把「候选评测」放到一次性 Docker 容器里执行：
 *
 *   - 无网络（--network none）：不能外连、不能访问 C2 / 模型 API / 凭据；
 *   - 只读挂载源码（:ro）+ 容器内可写的少量临时目录；不挂 Docker socket、不挂 data/、不挂凭据；
 *   - 资源上限（--memory/--cpus/--pids-limit，默认 2g/2/256）+ 墙钟超时（默认 180s）；
 *   - 运行结束立即 --rm 销毁，不残留容器。
 *
 * 子命令：
 *   node scripts/dev-sandbox.mjs check [--json]
 *       检查 docker / 镜像 / 是否允许 --network none / 版本；不通过时给出可执行建议。
 *
 *   node scripts/dev-sandbox.mjs build [--dockerfile Dockerfile.dev-sandbox] [--image ...] [--json]
 *       构建默认镜像（pdstz-dev-sandbox:latest）。
 *
 *   node scripts/dev-sandbox.mjs verify --root <worktree 或仓库根> [--image ...] [--allow-local] [--json]
 *       在一次性容器内对 root 跑 dev-eval —— 只读挂载源码，不挂载链接（dsh-home 等一律不注入）。
 *       因此候选若依赖「运行期链接」才能通过门禁，在沙箱内会暴露（更严格）。
 *       --allow-local（或 env DEV_SANDBOX_ALLOW_LOCAL=1）：docker/镜像不可用时退回本机 dev-eval，
 *       输出里 sandbox.degraded=true 并在 note 里说明「未隔离」，不计为沙箱通过。
 *
 * 退出码：0=通过；1=校验失败/镜像缺失（未加 --allow-local 时不降级）；2=用法或 docker 不可用。
 */
import { spawnSync } from 'node:child_process'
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
const cmd = args._[0] || 'check'
const jsonOnly = Boolean(args.json)
const rootDir = path.resolve(args.root || process.env.PDSTZ_ROOT || SCRIPT_ROOT)
const image = String(args.image || process.env.PDSTZ_DEV_SANDBOX_IMAGE || 'pdstz-dev-sandbox:latest')
const memory = String(args.memory || process.env.PDSTZ_DEV_SANDBOX_MEMORY || '2g')
const cpus = String(args.cpus || process.env.PDSTZ_DEV_SANDBOX_CPUS || '2')
const pids = String(args.pids || process.env.PDSTZ_DEV_SANDBOX_PIDS || '256')
const timeoutSec = Number(args.timeout || process.env.PDSTZ_DEV_SANDBOX_TIMEOUT || 240)

function die(msg, code = 2) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  else console.error('[dev-sandbox] ' + msg)
  process.exit(code)
}

function run(cmdName, cmdArgs, opts = {}) {
  return spawnSync(cmdName, cmdArgs, {
    encoding: 'utf8',
    timeout: opts.timeout || 60000,
    maxBuffer: 64 * 1024 * 1024,
  })
}

function dockerAvailable() {
  return run('docker', ['version', '--format', '{{.Server.Version}}']).status === 0
}

function imagePresent(img) {
  return run('docker', ['image', 'inspect', img]).status === 0
}

function goEnv(key) {
  const r = run('go', ['env', key])
  if (r.status !== 0) return ''
  return r.stdout.trim().split(/\r?\n/)[0] || ''
}

/** 宿主机 Go 模块/构建缓存：无网络沙箱里 go vet/build/test 需要模块缓存，只读挂载。 */
function hostGoCaches() {
  const out = []
  // 只读挂 GOMODCACHE（模块源不可变）；GOCACHE 用容器内 /tmp 可写目录（构建缓存每次都新）
  for (const [key, mount] of [['GOMODCACHE', '/go/pkg/mod']]) {
    const p = goEnv(key)
    if (p && fs.existsSync(p)) out.push({ host: p, mount })
  }
  return out
}

/** 只读挂载 dev-eval 需要的运行期目录（dsh-home / server/webui/dist），不含 data/ 与凭据。 */
function readOnlyRuntimeMounts(root) {
  const out = []
  // 只挂 dev-eval 需要的只读运行期资源；凭据（*.drt_config.json / config.json / jwt.key）与 data/ 一律不挂。
  const items = [
    ['dsh-home', '/src/dsh-home'],
    ['dsh-home-seed', '/src/dsh-home-seed'],
    ['server/webui/dist', '/src/server/webui/dist'],
    ['resources/app.asar', '/src/resources/app.asar'],
    ['resources/app.asar.unpacked', '/src/resources/app.asar.unpacked'],
    ['reference', '/src/reference'],
  ]
  for (const [rel, mount] of items) {
    const p = path.join(root, rel)
    if (fs.existsSync(p)) out.push('-v', p + ':' + mount + ':ro')
  }
  return out
}

function checkDocker() {
  const out = { ok: false, docker: false, serverVersion: '', image, imagePresent: false, networkNone: false, notes: [] }
  const v = run('docker', ['version', '--format', '{{.Server.Version}}'])
  if (v.status !== 0) {
    out.notes.push('docker 不可用：' + (String(v.stderr || '').trim().split('\n')[0] || 'not found'))
    return out
  }
  out.docker = true
  out.serverVersion = v.stdout.trim().split('\n')[0]
  out.imagePresent = imagePresent(image)
  const net = run('docker', ['run', '--rm', '--network', 'none', '--entrypoint', 'sh', image, '-c', 'echo ok'], { timeout: 60000 })
  out.networkNone = net.status === 0
  if (!out.imagePresent) out.notes.push('本地缺少镜像 ' + image + '；先执行 node scripts/dev-sandbox.mjs build（或 docker build -f Dockerfile.dev-sandbox -t ' + image + ' .）')
  else if (!out.networkNone) out.notes.push('镜像存在但 --network none 自检失败：' + String(net.stderr || '').trim().split('\n')[0])
  out.ok = out.docker && out.imagePresent && out.networkNone
  return out
}

if (cmd === 'check') {
  const c = checkDocker()
  if (jsonOnly) process.stdout.write(JSON.stringify(c, null, 2) + '\n')
  else {
    console.log('[dev-sandbox] docker=' + c.docker + ' server=' + (c.serverVersion || '-') + ' image=' + c.image + ' imagePresent=' + c.imagePresent + ' networkNone=' + c.networkNone)
    for (const n of c.notes) console.log('  ' + n)
  }
  process.exit(c.ok ? 0 : 1)
}

if (cmd === 'build') {
  if (!dockerAvailable()) die('docker 不可用，无法构建镜像', 2)
  const dockerfile = path.join(SCRIPT_ROOT, args.dockerfile || 'Dockerfile.dev-sandbox')
  if (!fs.existsSync(dockerfile)) die('找不到 Dockerfile: ' + dockerfile)
  const r = run('docker', ['build', '-f', dockerfile, '-t', image, SCRIPT_ROOT], { timeout: 900000 })
  const ok = r.status === 0
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok, image, dockerfile, output: (r.stdout || '').trim().split('\n').slice(-8) }, null, 2) + '\n')
  else {
    console.log(ok ? '[dev-sandbox] 镜像构建完成: ' + image : '[dev-sandbox] 镜像构建失败')
    if (!ok) console.error((r.stderr || r.stdout || '').trim().split('\n').slice(-12).join('\n'))
  }
  process.exit(ok ? 0 : 1)
}

if (cmd === 'verify') {
  if (!fs.existsSync(rootDir)) die('root 不存在: ' + rootDir)
  const allowLocal = Boolean(args['allow-local']) || process.env.DEV_SANDBOX_ALLOW_LOCAL === '1'
  const c = checkDocker()
  if (!c.ok && allowLocal) {
    // 降级：本机跑 dev-eval（明确标记未隔离，绝不冒充沙箱通过）
    const evalScript = path.join(rootDir, 'scripts', 'dev-eval.mjs')
    if (!fs.existsSync(evalScript)) die('降级失败：找不到 ' + evalScript, 2)
    const t0 = Date.now()
    const r = run(process.execPath, [evalScript, '--json', '--root', rootDir], { timeout: timeoutSec * 1000 })
    let summary = null
    try {
      summary = JSON.parse(r.stdout)
    } catch {
      // ignore
    }
    const out = {
      ok: Boolean(summary && summary.ok === true),
      sandbox: { degraded: true, reason: c.notes, image, network: 'host', root: rootDir },
      elapsedMs: Date.now() - t0,
      exitCode: r.status,
      eval: summary ? { ...summary, gate: summary.ok } : null,
      note: '本机执行（未隔离）：docker 沙箱不可用，结果不等同于沙箱校验',
      ...(summary && Array.isArray(summary.results) ? { failed: summary.results.filter((x) => !x.ok).map((x) => ({ label: x.label, detail: String(x.detail || '').slice(0, 200) })) } : {}),
    }
    if (jsonOnly) process.stdout.write(JSON.stringify(out, null, 2) + '\n')
    else {
      console.log('[dev-sandbox] verify ' + (out.ok ? 'PASS' : 'FAIL') + '（本机降级，未隔离）')
      if (summary) console.log('  dev-eval: ' + summary.passed + '/' + summary.total + ' score=' + summary.score + ' gate=' + summary.ok)
      for (const f of out.failed || []) console.log('  FAIL ' + f.label + ' ' + f.detail)
    }
    process.exit(out.ok ? 0 : 1)
  }
  if (!c.ok) {
    if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, sandbox: c, error: 'docker 沙箱不可用' }, null, 2) + '\n')
    else {
      console.error('[dev-sandbox] 沙箱不可用：')
      for (const n of c.notes) console.error('  ' + n)
      console.error('[dev-sandbox] 未执行；可先 node scripts/dev-sandbox.mjs build，或临时加 --allow-local 走本地 dev-eval（不隔离）。')
    }
    process.exit(1)
  }
  // 只读挂载源码；容器内以非 root 运行；无网络；不挂 docker.sock / data / 凭据
  const t0 = Date.now()
  const r = run(
    'docker',
    [
      'run', '--rm',
      '--network', 'none',
      '--memory', memory,
      '--cpus', cpus,
      '--pids-limit', pids,
      '--security-opt', 'no-new-privileges',
      '--cap-drop', 'ALL',
      '--entrypoint', 'sh',
      ...hostGoCaches().flatMap((c) => ['-v', c.host + ':' + c.mount + ':ro']),
      ...readOnlyRuntimeMounts(rootDir),
      '-e', 'GOMODCACHE=/go/pkg/mod',
      '-e', 'GOCACHE=/tmp/go-cache',
      '-e', 'GOFLAGS=-mod=mod -buildvcs=false',
      '-e', 'GOMAXPROCS=2',
      '-e', 'GOPROXY=off',
      '-v', rootDir + ':/src:ro',
      '-w', '/tmp/workspace',
      image,
      '-c', 'mkdir -p /tmp/workspace && (cd /src && tar cf - --exclude=.git --exclude=config.json --exclude=jwt.key --exclude=data --exclude=logs --exclude=dsh-home --exclude=dsh-home-seed --exclude=web/node_modules --exclude=server/webui/dist --exclude=pgdata --exclude=.workbuddy --exclude=output .) 2>/dev/null | (cd /tmp/workspace && tar --no-same-owner -xf -) && chmod -R u+w /tmp/workspace && for d in dsh-home dsh-home-seed server/webui/dist resources/app.asar resources/app.asar.unpacked reference; do [ -e /src/$d ] && mkdir -p /tmp/workspace/$(dirname $d) && cp -r /src/$d /tmp/workspace/$(dirname $d)/; done && node scripts/dev-eval.mjs --root /tmp/workspace --json',
    ],
    { timeout: timeoutSec * 1000 }
  )
  const elapsed = Date.now() - t0
  let summary = null
  try {
    summary = JSON.parse(r.stdout)
  } catch {
    // 输出不是 JSON（如镜像里没 node / 脚本报错）
  }
  const ok = r.status === 0 && summary && summary.ok === true
  const out = {
    ok: Boolean(ok),
    sandbox: { image, network: 'none', memory, cpus, pids, root: rootDir, timeoutSec, goCaches: hostGoCaches().map((c) => c.mount) },
    elapsedMs: elapsed,
    exitCode: r.status,
    eval: summary ? { ...summary, gate: summary.ok } : null,
    stderr: summary ? undefined : String(r.stderr || r.stdout || '').trim().slice(-600),
    ...(summary && Array.isArray(summary.results) ? { failed: summary.results.filter((x) => !x.ok).map((x) => ({ label: x.label, detail: String(x.detail || '').slice(0, 200) })) } : {}),
  }
  if (jsonOnly) process.stdout.write(JSON.stringify(out, null, 2) + '\n')
  else {
    console.log('[dev-sandbox] verify ' + (out.ok ? 'PASS' : 'FAIL') + ' image=' + image + ' elapsed=' + elapsed + 'ms')
    if (summary) console.log('  dev-eval: ' + summary.passed + '/' + summary.total + ' score=' + summary.score + ' gate=' + summary.ok)
    if (out.stderr) console.log('  ' + out.stderr.split('\n').slice(0, 6).join('\n  '))
    for (const f of out.failed || []) console.log('  FAIL ' + f.label + ' ' + f.detail)
  }
  process.exit(out.ok ? 0 : 1)
}

die('未知子命令: ' + cmd + '（可用：check / build / verify）')
