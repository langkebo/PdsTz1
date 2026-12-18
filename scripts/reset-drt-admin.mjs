#!/usr/bin/env node
/**
 * reset-drt-admin.mjs — 把 DRT 平台内置 admin 的密码重置为 admin123。
 *
 * 重建包时 stage 的 data/conversations.db 从 LITE 基线复制而来，内置 admin
 * 的 bcrypt 哈希是厂商原始的（未知明文）。这里直接写回 admin123 的 bcrypt
 * 哈希，保证打包后可用 admin / admin123 登录。
 *
 * 需要 Node >= 22.5（使用内置 node:sqlite）。
 */
import { DatabaseSync } from 'node:sqlite';

// bcrypt(cost=10) of "admin123" ($2b$ accepted by Go x/crypto/bcrypt)
const HASH = '$2b$10$ensYPtTpy1eWYsnPwOQxB.wxQm9OnyTJOuehlo/AjimtIbGzj8MQC';
const db = process.argv[2];
if (!db) {
  console.error('usage: node reset-drt-admin.mjs <path/to/conversations.db>');
  process.exit(2);
}
const conn = new DatabaseSync(db);
try {
  const stmt = conn.prepare("UPDATE rbac_users SET password_hash = ?, updated_at = datetime('now') WHERE username = 'admin'");
  const info = stmt.run(HASH);
  if (!info.changes) {
    console.error('[drt-admin] no admin row found in rbac_users');
    process.exit(1);
  }
  console.log(`[drt-admin] reset admin password to admin123 (rows=${info.changes})`);
} finally {
  conn.close();
}
