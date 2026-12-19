#!/usr/bin/env node
// fix-dsh-linux.mjs — 在 Linux 上本地化从 Windows 迁移来的 dsh-home 状态（幂等）。
//
// 背景（与 Windows 端 tools/fix-session-cwd.mjs 同类问题）：
//   1) DSH 的会话目录名由会话 cwd 编码（projectKey，形如 --root-Desktop-PdsTz-...--），
//      会话日志首行 header 也记录绝对 cwd；Windows 机器上的 dsh-home 复制到 Linux 后，
//      storages/workspace.json 与会话 header.cwd 仍指向 Windows 路径（如
//      D:\PdsTz\dsh-home\bot\workspace、I:\REA\...\dsh-home\bot\workspace），
//      DSH 在 Linux 无法按 cwd 解析这些会话 → 渗透 Bot 打不开（详情抽屉提示
//      「这个对话不属于你的 Bot 团队」）、模型/思考强度不显示、日志刷 session not-found。
//   2) 旧版本写出的会话日志把 header 和正文压在同一 zstd 帧里，DSH 0.3.0-rc.4
//      会判为 corrupt（见 scripts/src-tools/reframe-sessions.mjs，本脚本之后由
//      dsh-host.mjs 顺带调用它重分帧）。
//
// 本脚本只做两件事（幂等）：
//   - 规范化 storages/workspace.json：把 dsh-home\bot\workspace 等 Windows 路径改写到
//     本机 <root>/dsh-home/bot/workspace，并合并映射到同一路径的重复工作区；
//   - 扫描 sessions/<project>/<session>/session.v4.jsonl.zstd，把 header.cwd 为
//     Windows 路径（或 Linux 下误拼接的 ...I:\... 路径）的会话改写为本机工作区，
//     并把会话目录移动到对应的 projectKey 目录。
//
// 用法：node scripts/dsh-linux/fix-dsh-linux.mjs [<PdsTz 根目录>]
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import zlib from "node:zlib";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(process.argv[2] || join(here, "..", ".."));
const dshHome = join(root, "dsh-home");
if (!existsSync(dshHome)) {
  console.log("[dsh-linux-fix] no dsh-home, skip");
  process.exit(0);
}
const workspace = join(dshHome, "bot", "workspace");
const docsPath = join(root, "reference", "original-dshbot", "docs");
mkdirSync(workspace, { recursive: true });

function mapStoredPath(p) {
  if (typeof p !== "string" || p === "") return null;
  const norm = p.replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
  if (norm === "dsh-home/bot/workspace" || norm.endsWith("/dsh-home/bot/workspace")) return workspace;
  if (norm.endsWith("/reference/original-dshbot/docs") && existsSync(docsPath)) return docsPath;
  return null;
}

// ---- 1) workspace.json ----
function normalizeWorkspaceJson() {
  const wp = join(dshHome, "storages", "workspace.json");
  if (!existsSync(wp)) {
    console.log("[dsh-linux-fix] workspace.json absent, skip");
    return;
  }
  let data;
  try {
    data = JSON.parse(readFileSync(wp, "utf8"));
  } catch (e) {
    console.warn(`[dsh-linux-fix] workspace.json unreadable: ${e?.message || e}`);
    return;
  }
  const tbl = data?.tables?.workspaces;
  if (!tbl || typeof tbl !== "object") return;
  let changed = false;
  for (const ws of Object.values(tbl)) {
    if (typeof ws?.path !== "string") continue;
    const mapped = mapStoredPath(ws.path);
    if (mapped && mapped !== ws.path) {
      ws.path = mapped;
      changed = true;
    }
  }
  let preferred;
  try {
    preferred = JSON.parse(readFileSync(join(dshHome, "bot", "state.json"), "utf8")).workspaceId;
  } catch {}
  const ids = [];
  for (const id of Array.isArray(data.global?.workspaceIds) ? data.global.workspaceIds : []) {
    if (tbl[id] && !ids.includes(id)) ids.push(id);
  }
  for (const id of Object.keys(tbl)) if (!ids.includes(id)) ids.push(id);
  const groups = new Map();
  for (const id of ids) {
    const p = tbl[id]?.path;
    if (typeof p !== "string") continue;
    if (!groups.has(p)) groups.set(p, []);
    groups.get(p).push(id);
  }
  const keepOf = new Map();
  for (const [, list] of groups) {
    if (list.length <= 1) {
      if (list[0]) keepOf.set(list[0], list[0]);
      continue;
    }
    const keep = list.includes(preferred) ? preferred : list[0];
    keepOf.set(keep, keep);
    const merged = [];
    for (const id of list) {
      for (const sid of Array.isArray(tbl[id]?.sessionIds) ? tbl[id].sessionIds : []) {
        if (!merged.includes(sid)) merged.push(sid);
      }
    }
    for (const id of list) {
      if (id === keep) continue;
      keepOf.set(id, keep);
      delete tbl[id];
      changed = true;
    }
    if (Array.isArray(tbl[keep].sessionIds) || merged.length > 0) tbl[keep].sessionIds = merged;
  }
  if (changed) {
    const newIds = [];
    for (const id of ids) {
      const k = keepOf.get(id) ?? id;
      if (tbl[k] && !newIds.includes(k)) newIds.push(k);
    }
    data.global = data.global ?? {};
    data.global.workspaceIds = newIds;
    const bak = `${wp}.bak-linux`;
    if (!existsSync(bak)) copyFileSync(wp, bak);
    writeFileSync(`${wp}.tmp`, JSON.stringify(data), "utf8");
    renameSync(`${wp}.tmp`, wp);
    console.log(`[dsh-linux-fix] workspace.json normalized (${newIds.length} workspaces)`);
  } else {
    console.log("[dsh-linux-fix] workspace.json already localized");
  }
}

// ---- 2) 会话 cwd 与目录 ----
// 与 @deepseek-ai/dsh-session-persistence-jsonl 的 projectKey 完全一致。
function projectKey(cwd) {
  let readable = "";
  let separatorRun = false;
  for (let i = 0; i < cwd.length; i++) {
    const code = cwd.charCodeAt(i);
    const ch = cwd[i];
    if (ch === "/" || ch === "\\" || ch === ":") {
      if (!separatorRun) readable += "-";
      separatorRun = true;
    } else if (ch !== "~" && /^[A-Za-z0-9._-]$/.test(ch)) {
      readable += ch;
      separatorRun = false;
    } else {
      readable += "~" + code.toString(16).toUpperCase().padStart(4, "0");
      separatorRun = false;
    }
  }
  return `--${(readable.replace(/^-+/, "") || "root").slice(0, 251)}--`;
}

function frameBounds(buf) {
  const out = [];
  let i = 0;
  while (i < buf.length) {
    if (buf.length - i < 5 || buf.readUInt32LE(i) !== 0xfd2fb528) throw new Error("bad zstd magic");
    const start = i;
    i += 4;
    const fhd = buf[i++];
    const contentSizeFlag = fhd >>> 6;
    const singleSegment = (fhd & 0x20) !== 0;
    const checksum = (fhd & 0x04) !== 0;
    const dictFlag = fhd & 0x03;
    i += singleSegment ? 0 : 1;
    i += dictFlag === 3 ? 4 : dictFlag;
    if (contentSizeFlag === 0) i += singleSegment ? 1 : 0;
    else i += 1 << contentSizeFlag;
    for (;;) {
      if (buf.length - i < 3) throw new Error("truncated zstd block");
      const bh = buf.readUIntLE(i, 3);
      i += 3;
      const last = (bh & 1) !== 0;
      const type = (bh >>> 1) & 0x03;
      const size = bh >>> 3;
      if (type === 3) throw new Error("reserved zstd block type");
      i += type === 1 ? 1 : size;
      if (last) break;
    }
    if (checksum) i += 4;
    if (i > buf.length) throw new Error("truncated zstd frame");
    out.push(buf.subarray(start, i));
  }
  return out;
}

function migrateSessions() {
  const sessionsRoot = join(dshHome, "sessions");
  if (!existsSync(sessionsRoot)) {
    console.log("[dsh-linux-fix] sessions absent, skip");
    return;
  }
  let moved = 0;
  let rewritten = 0;
  let scanned = 0;
  let already = 0;
  for (const proj of readdirSync(sessionsRoot, { withFileTypes: true })) {
    if (!proj.isDirectory()) continue;
    const projDir = join(sessionsRoot, proj.name);
    for (const sess of readdirSync(projDir, { withFileTypes: true })) {
      if (!sess.isDirectory()) continue;
      const sdir = join(projDir, sess.name);
      const logPath = join(sdir, "session.v4.jsonl.zstd");
      if (!existsSync(logPath)) continue;
      scanned++;
      let raw;
      try {
        raw = readFileSync(logPath);
      } catch {
        continue;
      }
      let frames;
      let firstText;
      try {
        frames = frameBounds(raw);
        if (frames.length === 0) continue;
        firstText = zlib.zstdDecompressSync(frames[0]).toString("utf8");
      } catch (e) {
        console.warn(`[dsh-linux-fix] ${sess.name}: unreadable session log (${e?.message || e})`);
        continue;
      }
      const nl = firstText.indexOf("\n");
      if (nl <= 0) continue;
      let head;
      try {
        head = JSON.parse(firstText.slice(0, nl));
      } catch {
        continue;
      }
      if (typeof head.cwd !== "string") continue;
      const targetCwd = mapStoredPath(head.cwd);
      let currentCwd = head.cwd;
      if (targetCwd && targetCwd !== head.cwd) {
        const before = head.cwd;
        head.cwd = targetCwd;
        const newFirst = JSON.stringify(head) + firstText.slice(nl);
        const rebuilt = Buffer.concat([
          zlib.zstdCompressSync(Buffer.from(newFirst, "utf8")),
          ...frames.slice(1),
        ]);
        try {
          writeFileSync(logPath, rebuilt);
        } catch (e) {
          console.warn(`[dsh-linux-fix] ${sess.name}: rewrite failed (${e?.message || e})`);
          continue;
        }
        rewritten++;
        currentCwd = targetCwd;
        console.log(`[dsh-linux-fix] cwd ${sess.name}  ${before} -> ${targetCwd}`);
      } else {
        already++;
      }
      // 会话目录名由 cwd 决定，位置不对则搬到正确目录
      const wantedProj = projectKey(currentCwd);
      if (wantedProj !== proj.name) {
        const destDir = join(sessionsRoot, wantedProj, sess.name);
        if (existsSync(destDir)) {
          console.warn(`[dsh-linux-fix] ${sess.name}: target dir exists, skip move`);
          continue;
        }
        try {
          mkdirSync(dirname(destDir), { recursive: true });
          renameSync(sdir, destDir);
          moved++;
        } catch (e) {
          console.warn(`[dsh-linux-fix] ${sess.name}: move failed (${e?.message || e})`);
        }
      }
    }
  }
  // 清理空的旧项目目录
  for (const proj of readdirSync(sessionsRoot, { withFileTypes: true })) {
    if (!proj.isDirectory()) continue;
    const p = join(sessionsRoot, proj.name);
    try {
      if (statSync(p).isDirectory() && readdirSync(p).length === 0) rmSync(p, { recursive: true, force: true });
    } catch {}
  }
  console.log(
    `[dsh-linux-fix] sessions scanned=${scanned} rewritten=${rewritten} moved=${moved} already-ok=${already}`,
  );
}

normalizeWorkspaceJson();
migrateSessions();
