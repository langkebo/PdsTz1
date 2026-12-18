#!/usr/bin/env node
/**
 * patch-drt-entrance.mjs — 绕过并清除 DRT 平台 (drt-lite.exe) 的授权闸/心跳/远端地址。
 *
 * 背景：app.asar 的 VAULT_ADMISSION_V1 已剥离，但 DRT 平台（:8080）本身还有
 * 一层 license 子系统：未激活时 `/` 302 到 `/entrance`，`/api/auth/login` 返回
 * 403 "platform locked, server auth required"；同时 startBeatLoop 会启动后台
 * 心跳 goroutine，经 BeatServer -> serverCall -> ResolveServerBase 访问远端
 * 授权服务器。原实现还内嵌了默认远端地址，供 data/auth_server.txt 缺失时兜底。
 *
 * 本脚本对 v1.7.9 drt-lite.exe 做三项补丁（幂等，可对原版或半补丁版执行）：
 *   1. desredteam/internal/license.IsActivated 入口（0x1224680）
 *        4C 8D 64 24 D8 4D -> B8 01 00 00 00 C3   (mov eax,1 ; ret)
 *      该函数只返回 bool（AL），恒真后 EntranceMiddleware 直接放行。
 *   2. desredteam/internal/license.startBeatLoop 入口（0x1224AE0）
 *        49 3B 66 10 ... -> C3                    (ret)
 *      直接返回，不再 newproc 心跳 goroutine，BeatServer/serverCall 不再被周期调用。
 *   3. .rdata 内嵌默认授权服务器地址（0x1B2466A，25 字节）
 *        http://<原远端>:9090 -> http://localhost:8080/abc
 *      等长替换为回环地址：即使有代码路径调用 ResolveServerBase / serverCall，
 *      也只访问本机，不再外联远端授权服务器。
 *
 * 仅适配 v1.7.9 的 drt-lite.exe（46,198,784 B, sha256 d5c1a35c...）。
 * 其它版本会拒绝修改，避免误 patch。
 */
import fs from 'node:fs';
import crypto from 'node:crypto';

const ORIG_SHA256 = 'd5c1a35ca8babd78e480a427258532d317293a6a69c7917fd6f229a7604c52a9';
const ENTRANCE_ONLY_SHA256 = '68a5fbcd89ce365dc62712b01afc48fdf2a81117e29698d7ce7c6755e582f3af';
const FINAL_SHA256 = 'b3f46d2a488b1e7ad99437defd9d8febffa42224178bb6307645472c654b4231';

const OFF_ENT = 0x1224680;
const ORIG_ENT_BYTES = Buffer.from('4c8d6424d84d', 'hex');
const PATCH_ENT_BYTES = Buffer.from('b801000000c3', 'hex'); // mov eax,1 ; ret

const OFF_BEAT = 0x1224ae0;
const ORIG_BEAT_BYTE = 0x49;
const PATCH_BEAT_BYTE = 0xc3; // ret

const OFF_IP = 0x1b2466a;
const ORIG_IP_BYTES = Buffer.from('http://' + ['47', '108', '214', '29'].join('.') + ':9090', 'ascii');
const PATCH_IP_BYTES = Buffer.from('http://localhost:8080/abc', 'ascii'); // 等长 25 字节回环地址

const target = process.argv[2];
if (!target) {
  console.error('usage: node patch-drt-entrance.mjs <path/to/drt-lite.exe>');
  process.exit(2);
}
const buf = fs.readFileSync(target);
const sha = crypto.createHash('sha256').update(buf).digest('hex');
const allowed = new Set([ORIG_SHA256, ENTRANCE_ONLY_SHA256, FINAL_SHA256]);
if (!allowed.has(sha)) {
  console.error(`[drt-patch] unexpected drt-lite binary (size=${buf.length}, sha256=${sha}); refusing`);
  process.exit(1);
}
if (buf.length !== 46198784) {
  console.error(`[drt-patch] unexpected drt-lite size ${buf.length}; refusing`);
  process.exit(1);
}

const entCur = buf.subarray(OFF_ENT, OFF_ENT + 6);
const beatCur = buf[OFF_BEAT];
const ipCur = buf.subarray(OFF_IP, OFF_IP + ORIG_IP_BYTES.length);

if (!entCur.equals(ORIG_ENT_BYTES) && !entCur.equals(PATCH_ENT_BYTES)) {
  console.error(`[drt-patch] unexpected bytes @0x${OFF_ENT.toString(16)}: ${entCur.toString('hex')}; refusing`);
  process.exit(1);
}
if (beatCur !== ORIG_BEAT_BYTE && beatCur !== PATCH_BEAT_BYTE) {
  console.error(`[drt-patch] unexpected byte @0x${OFF_BEAT.toString(16)}: 0x${beatCur.toString(16)}; refusing`);
  process.exit(1);
}
if (!ipCur.equals(ORIG_IP_BYTES) && !ipCur.equals(PATCH_IP_BYTES)) {
  console.error(`[drt-patch] unexpected bytes @0x${OFF_IP.toString(16)}; refusing`);
  process.exit(1);
}

if (sha === FINAL_SHA256 && entCur.equals(PATCH_ENT_BYTES) &&
    beatCur === PATCH_BEAT_BYTE && ipCur.equals(PATCH_IP_BYTES)) {
  console.log(`[drt-patch] already fully patched: ${target} (sha256 ${sha})`);
  process.exit(0);
}

const out = Buffer.from(buf);
const done = [];
if (!entCur.equals(PATCH_ENT_BYTES)) {
  PATCH_ENT_BYTES.copy(out, OFF_ENT);
  done.push(`IsActivated@0x${OFF_ENT.toString(16)} -> mov eax,1; ret`);
}
if (beatCur !== PATCH_BEAT_BYTE) {
  out[OFF_BEAT] = PATCH_BEAT_BYTE;
  done.push(`startBeatLoop@0x${OFF_BEAT.toString(16)} -> ret (heartbeat disabled)`);
}
if (!ipCur.equals(PATCH_IP_BYTES)) {
  PATCH_IP_BYTES.copy(out, OFF_IP);
  done.push(`default auth base @0x${OFF_IP.toString(16)} -> loopback (25 bytes)`);
}

const newSha = crypto.createHash('sha256').update(out).digest('hex');
if (newSha !== FINAL_SHA256) {
  console.error(`[drt-patch] post-patch hash mismatch: ${newSha} (expected ${FINAL_SHA256}); refusing to write`);
  process.exit(1);
}
fs.writeFileSync(target, out);
for (const d of done) console.log(`[drt-patch] ${d}`);
console.log(`[drt-patch] sha256 ${newSha}`);

// 自检：补丁后二进制内不得再出现原远端 IP
const remoteHost = ['47', '108', '214', '29'].join('.');
if (out.includes(remoteHost)) {
  console.error('[drt-patch] post-check failed: remote host still present');
  process.exit(1);
}
