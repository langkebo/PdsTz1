#!/usr/bin/env node
// dsh-host.mjs — 在 Linux(Kali) 上以纯 Node 方式拉起 DSH 0.3.0 desktop host。
//
// 背景（docs/跨平台兼容与C2替换方案-2026-12-19.md Phase 4）：
//   Windows 上 DSH 内核是 Electron 应用（PdsTzTeam.exe），由 Electron 主进程用
//   utilityProcess 拉起 `@deepseek-ai/dsh-desktop-host/lib/index.js`，并通过
//   IPC 完成两步握手：
//     1) host 发 {type:"starting"} → 父进程回 {type:"desktop-auth", secret}（43 字符 base64url）
//     2) host 发 {type:"ready", url, injections} → 父进程拿 url/端口
//   host 内 canPublish() 要求 process.connected（有 IPC 通道），所以直接 `node index.js`
//   会静默退出 0。本脚本就是 Electron 主进程的最小替代：
//     - 用 node:child_process spawn(..., stdio:[...,'ipc']) 建立 IPC；
//     - 回 desktop-auth secret（随机生成，仅本机内存）；
//     - 收到 ready 后把 {url, port, pid, ts} 原子写入 data/dsh-linux.json 并同步 data/dsh-port.json。
//
// 运行时来源：scripts/dsh-linux/extract_asar.py 从 resources/app.asar 抽出 dsh/ 子树到
// <root>/dsh-linux（含 node_modules/@deepseek-ai/dsh-desktop-host）。
//
// 用法（后端 server/dsh.go 在非 Windows 平台会这样拉起）：
//   node <root>/scripts/dsh-linux/dsh-host.mjs
// 可用环境变量覆盖：
//   PdsTz_DSH_ROOT       项目根（默认脚本上两级）
//   PdsTz_DSH_RUNTIME    抽出的运行时目录（默认 <root>/dsh-linux）
//   PdsTz_DSH_HOME       DSH_HOME（默认 <root>/dsh-home）
//   PdsTz_DSH_PRIMARY    primary-runtime 目录（默认 <root>/resources/runtime/primary-runtime）
//   PdsTz_DSH_DRT_URL    回连地址（默认 http://127.0.0.1:${PdsTz_PORT:-18810}）
//   PdsTz_DATA_DIR       数据目录（默认 <root>/data）

import { spawn, spawnSync } from "node:child_process";
import { randomBytes } from "node:crypto";
import {
  appendFileSync,
  chmodSync,
  existsSync,
  mkdirSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { delimiter, dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(process.env.PdsTz_DSH_ROOT || join(here, "..", ".."));
const runtimeDir = resolve(process.env.PdsTz_DSH_RUNTIME || join(root, "dsh-linux"));
const dshHome = resolve(process.env.PdsTz_DSH_HOME || join(root, "dsh-home"));
const profileDir = join(dshHome, "profiles", "desktop");
const primaryRuntime = resolve(
  process.env.PdsTz_DSH_PRIMARY || join(root, "resources", "runtime", "primary-runtime"),
);
const dataDir = resolve(process.env.PdsTz_DATA_DIR || join(root, "data"));
const stateFile = join(dataDir, "dsh-linux.json");
const portFile = join(dataDir, "dsh-port.json");
const logFile = join(dataDir, "dsh-host.log");

const entry = join(
  runtimeDir,
  "node_modules",
  "@deepseek-ai",
  "dsh-desktop-host",
  "lib",
  "index.js",
);
const pnpmEntry = join(primaryRuntime, "dependencies", "pnpm", "bin", "pnpm.mjs");

let child = null;
let ready = false;
let childExited = false;
let shuttingDown = false;

function log(tag, msg) {
  const line = `[${new Date().toISOString()}] [${tag}] ${msg}`;
  try {
    mkdirSync(dataDir, { recursive: true });
    appendFileSync(logFile, line + "\n");
  } catch {
    /* 日志失败不阻断 */
  }
  if (tag === "fatal" || tag === "warn") console.error(line);
}

function writeJSONAtomic(file, obj) {
  try {
    mkdirSync(dirname(file), { recursive: true });
    const tmp = `${file}.tmp-${process.pid}`;
    // 桥文件/运行态文件可能含 launch token：仅属主可读写
    writeFileSync(tmp, JSON.stringify(obj, null, 2), { mode: 0o600 });
    try {
      chmodSync(tmp, 0o600);
    } catch {}
    renameSync(tmp, file);
  } catch (e) {
    log("warn", `写 ${file} 失败: ${e?.message || e}`);
  }
}

function cleanupFiles() {
  for (const f of [stateFile, portFile]) {
    try {
      rmSync(f, { force: true });
    } catch {}
  }
}

function fail(msg, code = 1) {
  log("fatal", msg);
  cleanupFiles();
  try {
    if (child && !childExited) child.kill("SIGKILL");
  } catch {}
  process.exit(code);
}

if (!existsSync(entry)) {
  fail(
    `未找到 DSH desktop host 入口: ${entry}\n` +
      `请先运行: python3 scripts/dsh-linux/extract_asar.py resources dsh-linux`,
  );
}
if (!existsSync(profileDir)) {
  fail(`未找到 DSH profile 目录: ${profileDir}`);
}

// 组装子进程环境：与 Electron 主进程 desktopNodeEnvironment + HOST env 对齐。
const env = { ...process.env };
delete env.ELECTRON_RUN_AS_NODE;
env.DSH_HOME = dshHome;
env.DSH_DESKTOP_NODE_EXECUTABLE = process.execPath;
env.DSH_PRIMARY_RUNTIME = primaryRuntime;
// Linux：系统 python3；Windows：随包 python.exe（dsh-host.mjs 现在也用于 Windows）。
const bundledPython = join(primaryRuntime, "dependencies", "python", "python.exe");
env.DSH_PYTHON =
  process.env.DSH_PYTHON ||
  (process.platform === "win32" && existsSync(bundledPython) ? bundledPython : "python3");
env.DSH_PENTRACK_DIR = (process.env.DSH_PENTRACK_DIR || join(root, "resources", "pentrack"))
  .replace(/\\/g, "/");
env.DSH_PENTRACK_DB = (
  process.env.DSH_PENTRACK_DB || join(dataDir, "dsh-linux", "pentrack.db")
).replace(/\\/g, "/");
env.DSH_PLATFORM_DB = (
  process.env.DSH_PLATFORM_DB || join(dataDir, "dsh-linux", "conversations.db")
).replace(/\\/g, "/");
env.DSH_DRT_URL =
  process.env.DSH_DRT_URL || `http://127.0.0.1:${process.env.PdsTz_PORT || "18810"}`;
// Electron 主进程原本会注入客户端版本；纯 Node 宿主不设会让 telemetry 插件
// 因 serviceVersion 为空而 pending。这里从 dsh-desktop-host 的 package.json 读取。
if (!env.DSH_CLIENT_VERSION) {
  try {
    const hostPkg = JSON.parse(
      readFileSync(
        join(runtimeDir, "node_modules", "@deepseek-ai", "dsh-desktop-host", "package.json"),
        "utf8",
      ),
    );
    if (hostPkg?.version) env.DSH_CLIENT_VERSION = hostPkg.version;
  } catch {
    /* 读不到则不注入 */
  }
}
// pnpm 的 PATH 前置用系统 node 所在目录（随包 dependencies/node 是 Windows PE）。
env.PATH = `${dirname(process.execPath)}${delimiter}${process.env.PATH || ""}`;

// Linux 启动前置（幂等，失败仅告警不阻断）：
//   1) fix-dsh-linux：把从 Windows 迁移来的 dsh-home 本地化（workspace.json 路径、
//      会话 header.cwd 与 projectKey 目录，否则 Bot 会话解析失败、模型/思考强度不显示）；
//   2) reframe-sessions：旧版单帧会话日志重分帧（首帧必须仅为 header 行，否则被判 corrupt）；
//   3) fix-bot-model-effort：补齐旧 Bot 缺失的 model/effort（信息收集/C2/pentestdb），
//      否则这些 Bot 停在模型选择卡、不自动应答（2026-12-19 修复）。
function runPrep(label, script, prepArgs) {
  if (!existsSync(script)) {
    log("warn", `prep ${label}: 缺少脚本 ${script}`);
    return;
  }
  try {
    const r = spawnSync(process.execPath, [script, ...prepArgs], {
      cwd: root,
      env,
      encoding: "utf8",
      timeout: 120000,
    });
    const text = `${r.stdout || ""}${r.stderr || ""}`.trim();
    const tail = text ? text.split("\n").slice(-2).join(" | ") : "";
    if (r.status === 0) log("info", `prep ${label}: ${tail || "ok"}`);
    else log("warn", `prep ${label} 退出码 ${r.status}: ${tail}`);
  } catch (e) {
    log("warn", `prep ${label} 失败: ${e?.message || e}`);
  }
}
// fix-dsh-linux / reframe-sessions 是「Windows→Linux 迁移 + 旧版单帧会话」专用，
// 在 Windows 上跑会把 dsh-home 路径与会话改写成本机 Linux 形态，故仅非 Windows 执行。
if (process.platform !== "win32") {
  runPrep("fix-dsh-linux", join(root, "scripts", "dsh-linux", "fix-dsh-linux.mjs"), [root]);
  runPrep("reframe-sessions", join(root, "scripts", "src-tools", "reframe-sessions.mjs"), [
    dshHome,
    "--apply",
    "--quiet",
  ]);
}
runPrep("fix-bot-model-effort", join(root, "scripts", "fix-bot-model-effort.mjs"), ["--root", root]);

const args = [
  "--expose-internals",
  entry,
  runtimeDir, // argv[2] runtimeDir
  profileDir, // argv[3] projectDir(profile)
  primaryRuntime, // argv[4] primaryRuntime
];
if (existsSync(pnpmEntry)) {
  args.push(pnpmEntry, dirname(process.execPath));
}

log("info", `拉起 DSH host: node ${args.join(" ")}`);
child = spawn(process.execPath, args, {
  cwd: root,
  env,
  stdio: ["ignore", "pipe", "pipe", "ipc"],
});

const secret = randomBytes(32).toString("base64url"); // 43 字符 base64url

child.stdout?.setEncoding("utf8");
child.stderr?.setEncoding("utf8");
child.stdout?.on("data", (d) => log("out", String(d).trimEnd()));
child.stderr?.on("data", (d) => log("err", String(d).trimEnd()));

child.on("message", (msg) => {
  if (shuttingDown || typeof msg !== "object" || msg === null) return;
  switch (msg.type) {
    case "starting":
      log("info", `host starting runId=${msg.runId}`);
      try {
        child.send({ type: "desktop-auth", secret });
      } catch (e) {
        fail(`发送 desktop-auth 失败: ${e?.message || e}`);
      }
      break;
    case "ready": {
      if (shuttingDown) break;
      ready = true;
      let port = 0;
      try {
        port = Number(new URL(msg.url).port || 0);
      } catch {}
      const st = {
        url: msg.url,
        port,
        pid: child.pid,
        launcherPid: process.pid,
        src: "dsh-linux",
        ts: Date.now(),
      };
      writeJSONAtomic(stateFile, st);
      // 与 Windows Electron 的 publishHarnessPort 对齐：dsh-port.json 用 dataDir 桥文件
      writeJSONAtomic(portFile, {
        port: String(port),
        src: "dsh-linux",
        ts: Date.now(),
        url: msg.url,
      });
      log("info", `host ready url=${msg.url} port=${port} pid=${child.pid}`);
      break;
    }
    case "fatal":
      log("fatal", `host fatal: ${msg.message}`);
      break;
    default:
      break;
  }
});

child.on("error", (e) => fail(`spawn DSH host 失败: ${e?.message || e}`));

child.on("close", (code, signal) => {
  childExited = true;
  cleanupFiles();
  log("info", `DSH host 退出 code=${code} signal=${signal} ready=${ready}`);
  if (shuttingDown) {
    process.exit(0);
  }
  // 保留子进程真实退出码（正常退出 0 不再被改成 1）
  if (typeof code === "number") {
    process.exit(code);
  }
  process.exit(signal ? 128 : 1);
});

function shutdown(sig, exitCode = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  log("info", `收到 ${sig}，关闭 DSH host`);
  cleanupFiles();
  if (!child || childExited || child.exitCode !== null || child.signalCode !== null) {
    process.exit(exitCode);
  }
  try {
    if (child.connected) child.send({ type: "shutdown" });
  } catch {}
  const killTimer = setTimeout(() => {
    try {
      child.kill("SIGTERM");
    } catch {}
    const hardTimer = setTimeout(() => {
      try {
        child.kill("SIGKILL");
      } catch {}
      cleanupFiles();
      process.exit(exitCode);
    }, 1500);
    hardTimer.unref?.();
  }, 3000);
  killTimer.unref?.();
  child.once("close", () => {
    clearTimeout(killTimer);
    cleanupFiles();
    process.exit(exitCode);
  });
}

process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
process.on("SIGHUP", () => shutdown("SIGHUP"));
// 父进程异常退出时尽力清理状态/端口文件与子进程，避免残留假 Running 状态。
process.on("exit", () => {
  cleanupFiles();
  try {
    if (child && !childExited) child.kill("SIGKILL");
  } catch {}
});
process.on("uncaughtException", (e) => {
  fail(`uncaughtException: ${e?.stack || e}`);
});
process.on("unhandledRejection", (e) => {
  fail(`unhandledRejection: ${e?.stack || e}`);
});
