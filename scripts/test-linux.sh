#!/bin/sh
# test-linux.sh — 在 Linux 上复跑 go test（每个包用独立 PG 库，包间串行）
#
# 背景：多数 *_test.go 通过 db.DSN() 共用同一个库，且部分测试 (NewManager /
# 全局 settings / 残留 tasks) 会互相污染 → 全量并行跑在 Windows/Linux 都会
# 出现随机 FAIL。这里给每个包建一个独立空库并逐包跑，得到可重复的基线。
#
# 用法：
#   ./scripts/test-linux.sh                    # 默认跑 8 个基础/平台差异包（含 db/config）
#   ./scripts/test-linux.sh ./...               # 跑全部包
#   PG_ADMIN_DSN=... PG_PREFIX=... ./scripts/test-linux.sh [包...]
#
# 说明：./db/ 与 ./config/ 也已纳入默认范围（P2-8），此前未纳入导致回归范围
# 不全；全量基线仍可用 ./scripts/test-linux.sh ./... 单独跑。
#
# 需要：Go 1.26+、PostgreSQL（Kali 自带 16/18，端口 5433）、psql 客户端
set -eu

PG_ADMIN_DSN="${PG_ADMIN_DSN:-postgres://pdstz:pdstz@127.0.0.1:5433/postgres?sslmode=disable}"
PG_PREFIX="${PG_PREFIX:-pdstz_tl}"

DEFAULT_PKGS="./db/ ./config/ ./internal/toolguard/ ./internal/sandbox/ ./internal/dockerproxy/ ./intercept/ ./agent/ ./server/"
PKGS="${*:-$DEFAULT_PKGS}"

say() { printf '[test-linux] %s\n' "$*"; }

# 保留 psql 失败信息并返回非 0（不能 `| tr` 吞掉退出码，脚本无 pipefail）。
psql_admin() {
  out=$(psql "$PG_ADMIN_DSN" -X -v ON_ERROR_STOP=1 -tAc "$1" 2>&1) || {
    printf '[test-linux] psql 失败: %s\n' "$out" >&2
    return 1
  }
  printf '%s' "$out" | tr -d '[:space:]'
}

psql_admin "SELECT 1" >/dev/null || {
  echo "[test-linux] ERROR: 无法连接管理库 $PG_ADMIN_DSN（检查 PG 是否运行/账号）" >&2
  exit 1
}

# 从 PG_ADMIN_DSN 解析连接信息（host/port/user/password/库名替换），
# 不再硬编码 pdstz:pdstz@127.0.0.1:5433 与 OWNER pdstz。
PG_OWNER=$(psql_admin "SELECT current_user") || exit 1
eval "$(python3 - "$PG_ADMIN_DSN" <<'PY'
import shlex, sys
dsn = sys.argv[1]
q = dsn.find("?")
base, suffix = (dsn[:q], dsn[q:]) if q >= 0 else (dsn, "")
if "://" in base:
    slash = base.rfind("/")
    prefix = base[:slash + 1]
else:
    # keyword conninfo：追加 dbname=...
    prefix = dsn + (" " if dsn and not dsn.endswith(" ") else "") + "dbname="
    suffix = ""
print("PG_DSN_PREFIX=" + shlex.quote(prefix))
print("PG_DSN_SUFFIX=" + shlex.quote(suffix))
PY
)"
[ -n "${PG_DSN_PREFIX:-}" ] || { echo "[test-linux] ERROR: 无法解析 PG_ADMIN_DSN" >&2; exit 1; }

say "go: $(go version)"
say "psql: $(psql --version)"
say "owner: $PG_OWNER"

failed=0
for pkg in $PKGS; do
  name=$(printf '%s' "$pkg" | tr -c 'A-Za-z0-9' '_' | sed 's/^_*//;s/_*$//')
  db="${PG_PREFIX}_${name}"
  psql_admin "DROP DATABASE IF EXISTS \"$db\" WITH (FORCE)" >/dev/null 2>&1 || true
  psql_admin "CREATE DATABASE \"$db\" OWNER \"$PG_OWNER\"" >/dev/null || { failed=1; continue; }
  dsn="${PG_DSN_PREFIX}${db}${PG_DSN_SUFFIX}"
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
