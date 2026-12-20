#!/bin/sh
# start-linux.sh — PdsTz 在 Linux(Kali) 上的启动脚本（Phase 0/2/4）
#
# 说明（对应 docs/跨平台兼容与C2替换方案-2026-12-19.md）：
#   - 起本地运行面：代理池引擎 → C2(vshell，如有) → 后端（pdstz ELF）。
#   - PostgreSQL 用系统 PG（Kali 自带 18，端口 5433），需已建好 pdstz 用户/库。
#   - C2：Linux 用 vshell 替代 DesShell。本脚本在 c2-vshell/vshell 存在时拉起它
#     （cwd=c2-vshell，端口/账号读其 conf/setting.conf，默认 8095），并默认
#     export PdsTz_C2_BACKEND=vshell；若没有 vshell 则跳过（后端 configured=false）。
#   - DSH 内核（Phase 4）：Linux 上以纯 Node 宿主运行（不走 Electron），前置准备见
#     docs/跨平台兼容与C2替换方案-2026-12-19.md Phase 4：
#       1) python3 scripts/dsh-linux/extract_asar.py  → 解出 dsh-linux/
#       2) 在 dsh-linux/node_modules 补齐 5 个 Linux 原生包（见文档）
#       3) python3 scripts/dsh-linux/patch-profile-linux.py  → 打 profile 补丁
#       4) config.json 设 dsh.dsh_home="."、dsh.dsh_auto_start=true
#     就绪后后端会自动拉起 scripts/dsh-linux/dsh-host.mjs（:18813），无需本脚本处理。
#   - DRT：drt-lite.exe 闭源且无 Linux 版；DRT 界面由 PdsTz 自身 Next.js 前端（:18810）承担。
#   - vshell 免登录入口：后端按 env PdsTz_VSHELL_USER/PASS > config.deshell.vshell_user/vshell_pass
#     > c2-vshell/conf/setting.conf 自动起本机反向代理（默认 :8096，SSOURL 自动指向它）。
#   - 代理池引擎默认 18812；若被占则跳过（不阻断后端）。
#
# 用法：
#   ./scripts/start-linux.sh            # PG 检测 → 代理池 → vshell → 后端(前台)
#   ./scripts/start-linux.sh --daemon   # 后端放后台，日志写 data/pdstz.log
set -eu

# `set -u` 下未绑定变量会直接退出：先给 C2 后端一个默认空值（auto），
# 这样未装 vshell 时第 4 步日志里的 `$PdsTz_C2_BACKEND` 不会触发 unbound variable。
PdsTz_C2_BACKEND="${PdsTz_C2_BACKEND:-}"
export PdsTz_C2_BACKEND

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$SCRIPT_DIR/pdstz" ] || [ -f "$SCRIPT_DIR/go.mod" ]; then
  ROOT="$SCRIPT_DIR"
else
  ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
fi
cd "$ROOT"
mkdir -p "$ROOT/data"

PORT="${PdsTz_PORT:-18810}"
POOL_PORT="${POOL_PORT:-18812}"
DAEMON=0
[ "${1:-}" = "--daemon" ] && DAEMON=1

say() { printf '[start-linux] %s\n' "$*"; }

# 端口是否在监听（优先 ss，无 ss 时用 python3 socket 兜底）
port_listening() {
  if command -v ss >/dev/null 2>&1; then
    ss -ltn 2>/dev/null | grep -qE "[:.]${1}[[:space:]]"
    return $?
  fi
  if command -v python3 >/dev/null 2>&1; then
    python3 -c 'import socket,sys
s=socket.socket(); s.settimeout(0.3)
try:
    sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
finally:
    s.close()' "$1"
    return $?
  fi
  return 1
}

# 读取简单的 key=value 配置（vshell conf/setting.conf）
conf_get() {
  [ -f "$1" ] || return 1
  sed -n "s/^[[:space:]]*$2[[:space:]]*=[[:space:]]*//p" "$1" 2>/dev/null \
    | head -1 | tr -d '\r"' | sed 's/[[:space:]]*$//'
}

# 0) 缺 config.json 时从模板生成（仅首次；不覆盖已有配置）
if [ ! -f "$ROOT/config.json" ]; then
  if [ -f "$ROOT/config.json.example" ]; then
    cp "$ROOT/config.json.example" "$ROOT/config.json"
    say "未找到 config.json，已从 config.json.example 生成（请按需修改数据库/端口）"
  elif [ -f "$ROOT/scripts/config.linux.example.json" ]; then
    cp "$ROOT/scripts/config.linux.example.json" "$ROOT/config.json"
    say "未找到 config.json，已从 scripts/config.linux.example.json 生成"
  fi
fi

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

# 3) 代理池引擎（:18812）按需拉起
if command -v python3 >/dev/null 2>&1 && [ -f "$ROOT/resources/proxy-pool/pool-engine.py" ]; then
  if port_listening "$POOL_PORT"; then
    say "代理池引擎已在 :$POOL_PORT"
  else
    say "启动代理池引擎 :$POOL_PORT"
    if command -v setsid >/dev/null 2>&1; then
      nohup setsid python3 "$ROOT/resources/proxy-pool/pool-engine.py" --port "$POOL_PORT" \
        >> "$ROOT/data/pool-engine.log" 2>&1 &
    else
      nohup python3 "$ROOT/resources/proxy-pool/pool-engine.py" --port "$POOL_PORT" \
        >> "$ROOT/data/pool-engine.log" 2>&1 &
    fi
  fi
fi

# 3.5) C2：vshell（Linux 替代 DesShell；cwd=c2-vshell，端口读 conf/setting.conf）
VSHELL_CONF="$ROOT/c2-vshell/conf/setting.conf"
VSHELL_PORT="${VSHELL_PORT:-${PdsTz_VSHELL_PORT:-}}"
if [ -z "$VSHELL_PORT" ] && [ -f "$VSHELL_CONF" ]; then
  VSHELL_PORT=$(conf_get "$VSHELL_CONF" web_port || true)
fi
VSHELL_PORT="${VSHELL_PORT:-8095}"
export PdsTz_VSHELL_PORT="$VSHELL_PORT"

if [ -x "$ROOT/c2-vshell/vshell" ]; then
  if port_listening "$VSHELL_PORT"; then
    say "vshell 已在 :$VSHELL_PORT"
  else
    say "启动 vshell :$VSHELL_PORT（cwd=c2-vshell）"
    if command -v setsid >/dev/null 2>&1; then
      ( cd "$ROOT/c2-vshell" && exec nohup setsid ./vshell >> "$ROOT/data/vshell.log" 2>&1 ) &
    else
      ( cd "$ROOT/c2-vshell" && exec nohup ./vshell >> "$ROOT/data/vshell.log" 2>&1 ) &
    fi
    i=0
    while [ "$i" -lt 30 ]; do
      sleep 0.5
      port_listening "$VSHELL_PORT" && break
      i=$((i + 1))
    done
    if port_listening "$VSHELL_PORT"; then
      say "vshell 就绪 :$VSHELL_PORT"
    else
      say "警告：vshell 启动后 15s 内端口未就绪（见 data/vshell.log）"
    fi
  fi
  export PdsTz_C2_BACKEND="${PdsTz_C2_BACKEND:-vshell}"
else
  say "未找到 c2-vshell/vshell（C2 将 configured=false；见方案 Phase 2）"
fi

# 3.8) DSH(Linux 纯 Node 宿主)启动前检查清单（P1-4 / P1-5）
#   - node 可用、dsh-linux 运行时已抽取；
#   - profile 补丁脚本可重复执行（PTC node 路径 + 停用 0.3.0 不兼容插件）；
#   - profile 内 pnpm 链接就绪（缺失则尝试自动修复）；
#   - .credentials.yaml 权限必须为 600（否则 credentials 组件 pending）。
if [ -f "$ROOT/scripts/dsh-linux/dsh-host.mjs" ]; then
  if ! command -v node >/dev/null 2>&1; then
    say "警告：未找到 node，DSH 宿主无法启动（Linux 需系统 Node）"
  else
    if [ ! -f "$ROOT/dsh-linux/node_modules/@deepseek-ai/dsh-desktop-host/lib/index.js" ]; then
      say "警告：dsh-linux 运行时缺失，请先执行：python3 scripts/dsh-linux/extract_asar.py resources dsh-linux"
    fi
    if [ -f "$ROOT/scripts/dsh-linux/patch-profile-linux.py" ] && [ -f "$ROOT/dsh-home/profiles/desktop/cordis.patch.yml" ]; then
      python3 "$ROOT/scripts/dsh-linux/patch-profile-linux.py" "$ROOT" >/dev/null 2>&1 \
        || say "警告：profile 补丁脚本执行失败（请手动运行 python3 scripts/dsh-linux/patch-profile-linux.py）"
    fi
    if [ -f "$ROOT/scripts/dsh-linux/ensure-linux-addons.py" ]; then
      python3 "$ROOT/scripts/dsh-linux/ensure-linux-addons.py" "$ROOT" >/dev/null 2>&1 \
        || say "警告：DSH Linux 原生包缺失且自动补齐失败（离线？请重试 python3 scripts/dsh-linux/ensure-linux-addons.py \"$ROOT\"）"
    fi
    if [ -f "$ROOT/scripts/fix-pnpm-link.mjs" ]; then
      if node "$ROOT/scripts/fix-pnpm-link.mjs" --check >/dev/null 2>&1; then
        say "DSH 预检通过：node / profile 补丁 / pnpm 链接就绪"
      else
        say "DSH profile 缺 pnpm 链接，尝试自动修复"
        node "$ROOT/scripts/fix-pnpm-link.mjs" >/dev/null 2>&1 \
          || say "警告：pnpm 链接修复失败（请手动运行 node scripts/fix-pnpm-link.mjs）"
      fi
    fi
  fi
  if [ -f "$ROOT/dsh-home/.credentials.yaml" ]; then
    cred_mode=$(stat -c '%a' "$ROOT/dsh-home/.credentials.yaml" 2>/dev/null || true)
    if [ -n "$cred_mode" ] && [ "$cred_mode" != "600" ]; then
      chmod 600 "$ROOT/dsh-home/.credentials.yaml" 2>/dev/null || true
      say "已将 dsh-home/.credentials.yaml 权限修正为 600"
    fi
  fi
else
  say "未发现 scripts/dsh-linux/dsh-host.mjs，跳过 DSH 预检（DSH 功能不可用）"
fi

# 4) 后端（若端口已在听且是本服务，直接提示跳过）
if port_listening "$PORT"; then
  # 开启 HTTP Basic Auth 后 /api/health 会返回 401（不是 200），
  # 用 -f 会把自家后端误判成「端口被其他程序占用」；这里按状态码判定。
  health_code=$(curl -s -o /dev/null -m 3 -w '%{http_code}' "http://127.0.0.1:$PORT/api/health" 2>/dev/null || true)
  if [ "$health_code" = "200" ] || [ "$health_code" = "401" ]; then
    say "后端已在 :$PORT 运行，跳过启动"
    exit 0
  fi
  say "端口 :$PORT 已被占用（非 PdsTz 后端，/api/health 返回 ${health_code:-无响应}），请换 PdsTz_PORT 或释放端口"
  exit 1
fi
say "启动后端 :$PORT（C2=$PdsTz_C2_BACKEND；DSH 走 scripts/dsh-linux 纯 Node 宿主）"
if [ "$DAEMON" = "1" ]; then
  # 后台运行并在退出码 75（自更新请求重启）时自动重新拉起
  if command -v setsid >/dev/null 2>&1; then
    nohup setsid sh -c '
      while :; do
        "$1" -addr ":$2" >> "$3" 2>&1
        rc=$?
        [ "$rc" -eq 75 ] || exit "$rc"
        sleep 1
      done
    ' pdstz-daemon "$ROOT/pdstz" "$PORT" "$ROOT/data/pdstz.log" >/dev/null 2>&1 &
  else
    nohup sh -c '
      while :; do
        "$1" -addr ":$2" >> "$3" 2>&1
        rc=$?
        [ "$rc" -eq 75 ] || exit "$rc"
        sleep 1
      done
    ' pdstz-daemon "$ROOT/pdstz" "$PORT" "$ROOT/data/pdstz.log" >/dev/null 2>&1 &
  fi
  say "后端已后台启动 pid=$!，日志 data/pdstz.log"
else
  # 前台运行：自更新/回滚退出码 75 时自动重新拉起，其余退出码原样返回
  while :; do
    set +e
    "$ROOT/pdstz" -addr ":$PORT"
    rc=$?
    set -e
    if [ "$rc" -eq 75 ]; then
      say "后端请求重启（exit 75，自更新/回滚），重新拉起..."
      sleep 1
      continue
    fi
    exit "$rc"
  done
fi
