#!/bin/sh
# start-linux.sh — PdsTz 在 Linux(Kali) 上的启动脚本（Phase 0 + Phase 2）
#
# 说明（对应 docs/跨平台兼容与C2替换方案-2026-12-19.md）：
#   - 起本地运行面：代理池引擎 → C2(vshell，如有) → 后端（pdstz ELF）。
#   - PostgreSQL 用系统 PG（Kali 自带 18，端口 5433），需已建好 pdstz 用户/库。
#   - DSH 内核 / DRT 前端在 Linux 上没有可用二进制（PE），本脚本不拉起它们；
#     config.json 的 dsh.dsh_auto_start 应为 false。
#   - C2：Linux 用 vshell 替代 DesShell。本脚本在 c2-vshell/vshell 存在时拉起它
#     （cwd=c2-vshell，端口/账号读其 conf/setting.conf，默认 8095），并默认
#     export PdsTz_C2_BACKEND=vshell；若没有 vshell 则跳过（后端 configured=false）。
#   - 代理池引擎默认 19991；若被占则跳过（不阻断后端）。
#
# 用法：
#   ./scripts/start-linux.sh            # PG 检测 → 代理池 → vshell → 后端(前台)
#   ./scripts/start-linux.sh --daemon   # 后端放后台，日志写 data/pdstz.log
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

PORT="${PdsTz_PORT:-8787}"
POOL_PORT="${POOL_PORT:-19991}"
DAEMON=0
[ "${1:-}" = "--daemon" ] && DAEMON=1

say() { printf '[start-linux] %s\n' "$*"; }

# 1) 后端二进制存在？
if [ ! -x "$ROOT/pdstz" ]; then
  say "pdstz 不存在，先编译：go build -tags embedui -o pdstz ./cmd/pdstz"
  go build -tags embedui -o pdstz ./cmd/pdstz || { echo "[start-linux] build failed" >&2; exit 1; }
fi

# 2) PostgreSQL 可达？（取 config.json 的 dsn 或 PdsTz_PG_DSN）
DSN="${PdsTz_PG_DSN:-}"
if [ -z "$DSN" ] && [ -f "$ROOT/config.json" ]; then
  DSN=$(python3 - "$ROOT/config.json" <<'PY' 2>/dev/null || true
import json,sys
try: print(json.load(open(sys.argv[1])).get("database",{}).get("dsn",""))
except Exception: pass
PY
)
fi
[ -n "$DSN" ] || say "警告：未找到 database.dsn（config.json / PdsTz_PG_DSN），后端可能启动失败"
if command -v psql >/dev/null 2>&1 && [ -n "$DSN" ]; then
  if psql "$DSN" -tAc "select 1" >/dev/null 2>&1; then
    say "PostgreSQL 可达"
  else
    say "PostgreSQL 不可达：$DSN —— 请确认系统 PG 运行且库/用户已建"
  fi
fi

# 3) 代理池引擎（:19991）按需拉起
if command -v python3 >/dev/null 2>&1 && [ -f "$ROOT/resources/proxy-pool/pool-engine.py" ]; then
  if ss -ltn 2>/dev/null | grep -q ":$POOL_PORT "; then
    say "代理池引擎已在 :$POOL_PORT"
  else
    say "启动代理池引擎 :$POOL_PORT"
    nohup python3 "$ROOT/resources/proxy-pool/pool-engine.py" --port "$POOL_PORT" \
      > "$ROOT/data/pool-engine.log" 2>&1 &
  fi
fi

# 3.5) C2：vshell（Linux 替代 DesShell；cwd=c2-vshell，端口读 conf/setting.conf）
VSHELL_PORT="${VSHELL_PORT:-8095}"
if [ -x "$ROOT/c2-vshell/vshell" ] || [ -x "$ROOT/c2-vshell/vshell.exe" ]; then
  if ss -ltn 2>/dev/null | grep -q ":$VSHELL_PORT "; then
    say "vshell 已在 :$VSHELL_PORT"
  else
    say "启动 vshell :$VSHELL_PORT（cwd=c2-vshell）"
    mkdir -p "$ROOT/data"
    ( cd "$ROOT/c2-vshell" && nohup ./vshell >> "$ROOT/data/vshell.log" 2>&1 & )
    i=0
    while [ "$i" -lt 30 ]; do
      sleep 0.5
      ss -ltn 2>/dev/null | grep -q ":$VSHELL_PORT " && break
      i=$((i + 1))
    done
    if ss -ltn 2>/dev/null | grep -q ":$VSHELL_PORT "; then
      say "vshell 就绪 :$VSHELL_PORT"
    else
      say "警告：vshell 启动后 15s 内端口未就绪（见 data/vshell.log）"
    fi
  fi
  export PdsTz_C2_BACKEND="${PdsTz_C2_BACKEND:-vshell}"
else
  say "未找到 c2-vshell/vshell（C2 将 configured=false；见方案 Phase 2）"
fi

# 4) 后端（若端口已在听且是本服务，直接提示跳过）
if ss -ltn 2>/dev/null | grep -q ":$PORT "; then
  if curl -sf -m 3 "http://127.0.0.1:$PORT/api/health" >/dev/null 2>&1; then
    say "后端已在 :$PORT 运行，跳过启动"
    exit 0
  fi
  say "端口 :$PORT 已被占用（非 PdsTz 后端），请换 PdsTz_PORT 或释放端口"
  exit 1
fi
say "启动后端 :$PORT（Linux 上 DSH/DRT 不拉起；C2=$PdsTz_C2_BACKEND）"
if [ "$DAEMON" = "1" ]; then
  mkdir -p "$ROOT/data"
  nohup "$ROOT/pdstz" -addr ":$PORT" > "$ROOT/data/pdstz.log" 2>&1 &
  say "后端已后台启动 pid=$!，日志 data/pdstz.log"
else
  exec "$ROOT/pdstz" -addr ":$PORT"
fi
