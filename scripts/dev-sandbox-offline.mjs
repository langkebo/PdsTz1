#!/usr/bin/env node
/**
 * dev-sandbox-offline.mjs — 离线构建 dev-sandbox 镜像（无 Docker Hub 外网时使用）
 *
 * 场景：Kali 等隔离环境无法访问 registry-1.docker.io，但本机有：
 *   - docker + 本地 alpine 基础镜像
 *   - 本机 node（v22+）、go、git
 * 做法：用临时构建上下文，把本机二进制与 Go 工具链拷贝进 alpine 镜像，生成
 *   pdstz-dev-sandbox:latest —— 与 Dockerfile.dev-sandbox 等价（node + go + git，非 root）。
 *
 * 注意：这是「离线降级构建」；有网络时仍建议 `docker build -f Dockerfile.dev-sandbox`。
 *
 * 用法：
 *   node scripts/dev-sandbox-offline.mjs [--image pdstz-dev-sandbox:latest] [--base alpine:latest] [--json]
 *
 * 退出码：0=成功；1=构建失败；2=环境不满足。
 */
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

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
const jsonOnly = Boolean(args.json)
const image = String(args.image || process.env.PDSTZ_DEV_SANDBOX_IMAGE || 'pdstz-dev-sandbox:latest')
const base = String(args.base || 'alpine:latest')
const baseExplicit = typeof args.base === 'string'

function sh(cmd, cmdArgs, opts = {}) {
  return spawnSync(cmd, cmdArgs, { encoding: 'utf8', timeout: opts.timeout || 120000, maxBuffer: 64 * 1024 * 1024 })
}

function die(msg, code = 2) {
  if (jsonOnly) process.stdout.write(JSON.stringify({ ok: false, error: msg }) + '\n')
  else console.error('[dev-sandbox-offline] ' + msg)
  process.exit(code)
}

// 环境检查
const dockerV = sh('docker', ['version', '--format', '{{.Server.Version}}'])
if (dockerV.status !== 0) die('docker 不可用')
const localBase = sh('docker', ['image', 'inspect', base])
if (localBase.status !== 0 && !baseExplicit) die('本地缺少基础镜像 ' + base + '；可用 --base <本地镜像> 指定')
for (const [cmd, hint] of [['node', 'node'], ['go', 'go'], ['git', 'git']]) {
  if (sh('sh', ['-c', 'command -v ' + cmd]).status !== 0) die('本机缺少 ' + cmd + '（' + hint + '），无法离线构建')
}
const goRoot = sh('go', ['env', 'GOROOT']).stdout.trim()
if (!goRoot || !fs.existsSync(goRoot)) die('无法定位 GOROOT')
const nodePath = sh('sh', ['-c', 'command -v node']).stdout.trim()
const gitPath = sh('sh', ['-c', 'command -v git']).stdout.trim()

const ctx = fs.mkdtempSync(path.join(os.tmpdir(), 'pdstz-sbx-offline-'))
try {
  fs.mkdirSync(path.join(ctx, 'bin'), { recursive: true })
  fs.copyFileSync(nodePath, path.join(ctx, 'bin', 'node'))
  fs.chmodSync(path.join(ctx, 'bin', 'node'), 0o755)
  fs.copyFileSync(gitPath, path.join(ctx, 'bin', 'git'))
  fs.chmodSync(path.join(ctx, 'bin', 'git'), 0o755)
  // Go 工具链（整套 GOROOT，含 pkg/tool 编译器）
  fs.cpSync(goRoot, path.join(ctx, 'go'), { recursive: true })
  // 可选 npm（alpine 下 npm 是 JS 脚本，需要 node 解释；没有也能跑 dev-eval）
  const npmDir = sh('sh', ['-c', 'dirname $(dirname $(readlink -f $(command -v npm 2>/dev/null) 2>/dev/null)) 2>/dev/null']).stdout.trim()
  const npmAvailable = npmDir && fs.existsSync(path.join(npmDir, 'lib', 'node_modules', 'npm'))
  if (npmAvailable) fs.cpSync(path.join(npmDir, 'lib', 'node_modules', 'npm'), path.join(ctx, 'npm'), { recursive: true })

  const dockerfile = [
    'FROM ' + base,
    '# 离线构建：本机 node/go/git 拷贝进 alpine（无外网）',
    'RUN apk add --no-cache bash 2>/dev/null || true',
    'COPY bin/node /usr/local/bin/node',
    'COPY bin/git /usr/local/bin/git',
    'COPY go /usr/local/go',
    ...(npmAvailable ? ['COPY npm /usr/local/lib/node_modules/npm', 'RUN ln -sf /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && ln -sf /usr/local/lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx'] : []),
    'ENV PATH=/usr/local/go/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin TZ=Asia/Shanghai',
    'RUN mkdir -p /workspace && adduser -D -u 1000 dev 2>/dev/null || true',
    'WORKDIR /workspace',
    'USER 1000:1000',
    'RUN node --version && go version && git --version',
  ].join('\n')
  fs.writeFileSync(path.join(ctx, 'Dockerfile'), dockerfile)

  const build = sh('docker', ['build', '--network=host', '-f', path.join(ctx, 'Dockerfile'), '-t', image, ctx], { timeout: 600000 })
  const ok = build.status === 0
  if (jsonOnly) {
    process.stdout.write(JSON.stringify({ ok, image, base, offline: true, node: sh('sh', ['-c', 'node --version']).stdout.trim(), goRoot, output: [build.stdout, build.stderr].join('\n').trim().split('\n').slice(-6) }, null, 2) + '\n')
  } else {
    console.log(ok ? '[dev-sandbox-offline] 镜像构建完成: ' + image + '（离线，基于 ' + base + '）' : '[dev-sandbox-offline] 构建失败')
    if (!ok) console.error((build.stdout || build.stderr || '').trim().split('\n').slice(-10).join('\n'))
  }
  process.exit(ok ? 0 : 1)
} finally {
  fs.rmSync(ctx, { recursive: true, force: true })
}
