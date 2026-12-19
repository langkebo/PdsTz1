#!/bin/sh
# test-linux.sh — 在 Linux 上复跑 go test（每个包用独立 PG 库，包间串行）
#
# 背景：多数 *_test.go 通过 db.DSN() 共用同一个库，且部分测试 (NewManager /
# 全局 settings / 残留 tasks) 会互相污染 → 全量并行跑在 Windows/Linux 都会
# 出现随机 FAIL。这里给每个包建一个独立空库并逐包跑，得到可重复的基线。
#
# 用法：
#   ./scripts/test-linux.sh                    # 默认跑 6 个 Windows 平台差异包
#   ./scripts/test-linux.sh ./...               # 跑全部包
#   PG_ADMIN_DSN=... PG_PREFIX=... ./scripts/test-linux.sh [包...]
#
# 需要：Go 1.26+、PostgreSQL（Kali 自带 16/18，端口 5433）、psql 客户端
set -eu

PG_ADMIN_DSN="${PG_ADMIN_DSN:-postgres://pdstz:pdstz@127.0.0.1:5433/postgres?sslmode=disable}"
PG_PREFIX="${PG_PREFIX:-pdstz_tl}"

DEFAULT_PKGS="./internal/toolguard/ ./internal/sandbox/ ./internal/dockerproxy/ ./intercept/ ./agent/ ./server/"
PKGS="${*:-$DEFAULT_PKGS}"

say() { printf '[test-linux] %s\n' "$*"; }

psql_admin() { psql "$PG_ADMIN_DSN" -tAc "$1" 2>/dev/null | tr -d '[:space:]'; }

psql_admin "SELECT 1" >/dev/null 2>&1 || {
  echo "[test-linux] ERROR: 无法连接管理库 $PG_ADMIN_DSN（检查 PG 是否运行/账号）" >&2
  exit 1
}

say "go: $(go version)"
say "psql: $(psql --version)"

failed=0
for pkg in $PKGS; do
  name=$(printf '%s' "$pkg" | tr -c 'A-Za-z0-9' '_' | sed 's/^_*//;s/_*$//')
  db="${PG_PREFIX}_${name}"
  psql_admin "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)" >/dev/null 2>&1 || true
  psql_admin "CREATE DATABASE \"$db\" OWNER pdstz" >/dev/null
  dsn="postgres://pdstz:pdstz@127.0.0.1:5433/${db}?sslmode=disable"
  say "=== $pkg  (db=$db) ==="
  out=$(mktemp)
  if PdsTz_PG_DSN="$dsn" go test "$pkg" -count=1 >"$out" 2>&1; then
    grep -E "^ok " "$out" || true
  else
    failed=1
    grep -E "^(--- FAIL|FAIL)" "$out" || true
  fi
  rm -f "$out"
done

if [ "$failed" -eq 0 ]; then say "ALL PASS"; else say "SOME FAIL"; fi
exit "$failed"
