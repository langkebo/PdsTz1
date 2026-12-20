#!/bin/sh
# install-linux.sh — PdsTz Kali Linux 一键安装/部署脚本
#
# 功能：
#   1. 将交付包安装到 --prefix（默认 /opt/pdstz；源码目录运行则原地安装）
#   2. 检测/初始化 PostgreSQL 角色与数据库（支持 URL DSN；root 可用 postgres 本地账号）
#   3. 生成/修正 config.json（database.dsn、DSH 自动拉起）
#   4. 检查并按需安装 Python 依赖（兼容 Debian/Kali PEP 668）
#   5. 修正脚本与敏感文件权限
#   6. 安装并启用 systemd 单元（可 --no-systemd），默认立即启动并做健康检查
#
# 用法：
#   sudo ./install-linux.sh [选项]
#
# 选项：
#   --prefix <目录>          安装目录，默认 /opt/pdstz
#   --pg-admin-dsn <DSN>     管理员连接串（默认取 PG_ADMIN_DSN，或本机 postgres 账号）
#   --pg-dsn <DSN>           业务库连接串（默认沿用 config.json / 模板自动探测 5433/5432）
#   --force-config           用模板重新生成 config.json（会备份原文件）
#   --no-systemd             不配置 systemd，仅部署文件
#   --no-start               安装完成后不自动启动服务
#   --skip-pip               跳过 Python 依赖安装
#   --dry-run                只打印将要执行的动作，不修改系统
#   -h|--help                显示帮助
#
# 示例：
#   sudo ./install-linux.sh
#   sudo ./install-linux.sh --prefix /opt/pdstz --pg-admin-dsn 'postgres://pdstz:pdstz@127.0.0.1:5433/postgres?sslmode=disable'
#   ./install-linux.sh --prefix /tmp/pdstz-test --no-systemd --no-start --dry-run
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$SCRIPT_DIR/pdstz" ] || [ -f "$SCRIPT_DIR/go.mod" ]; then
  SRC="$SCRIPT_DIR"
else
  SRC="$(cd "$SCRIPT_DIR/.." && pwd)"
fi

PREFIX="${PdsTz_PREFIX:-/opt/pdstz}"
PREFIX_EXPLICIT=0
PG_ADMIN_DSN="${PG_ADMIN_DSN:-}"
PG_DSN_OPT=""
FORCE_CONFIG=0
NO_SYSTEMD=0
NO_START=0
SKIP_PIP=0
DRY_RUN=0

say()  { printf '[install-linux] %s\n' "$*"; }
warn() { printf '[install-linux] 警告：%s\n' "$*" >&2; }
die()  { printf '[install-linux] 错误：%s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
  case "$1" in
    --prefix)
      [ $# -ge 2 ] || die "--prefix 需要目录参数"
      PREFIX="$2"
      PREFIX_EXPLICIT=1
      shift 2
      ;;
    --pg-admin-dsn)
      [ $# -ge 2 ] || die "--pg-admin-dsn 需要连接串"
      PG_ADMIN_DSN="$2"
      shift 2
      ;;
    --pg-dsn)
      [ $# -ge 2 ] || die "--pg-dsn 需要连接串"
      PG_DSN_OPT="$2"
      shift 2
      ;;
    --force-config)
      FORCE_CONFIG=1
      shift
      ;;
    --no-systemd)
      NO_SYSTEMD=1
      shift
      ;;
    --no-start)
      NO_START=1
      shift
      ;;
    --skip-pip)
      SKIP_PIP=1
      shift
      ;;
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    -h|--help)
      sed -n '2,34p' "$0"
      exit 0
      ;;
    *)
      die "未知参数：$1（--help 查看用法）"
      ;;
  esac
done

# 源码目录运行时默认原地安装（避免把开发仓库整目录复制到 /opt）
if [ -f "$SRC/go.mod" ] && [ "$PREFIX_EXPLICIT" = "0" ]; then
  PREFIX="$SRC"
fi
case "$PREFIX" in
  /*) ;;
  *) PREFIX="$(pwd)/$PREFIX" ;;
esac
if [ "$PREFIX" != "/" ]; then
  PREFIX="${PREFIX%/}"
fi

say "源目录：$SRC"
say "安装目录：$PREFIX"
[ "$DRY_RUN" = "1" ] && say "模式：dry-run（只检查与打印，不修改系统）"

[ "$(uname -s)" = "Linux" ] || die "仅支持 Linux（当前 $(uname -s)）"
command -v python3 >/dev/null 2>&1 || die "缺少 python3，请先安装：apt-get install -y python3"
command -v psql >/dev/null 2>&1 || warn "未找到 psql 客户端，数据库初始化将跳过（请安装 postgresql-client）"

# ── 1) 复制交付文件 ─────────────────────────────────────────────
if [ "$SRC" = "$PREFIX" ]; then
  say "原地安装：跳过文件复制"
else
  if [ -f "$SRC/go.mod" ]; then
    die "源码目录只能原地安装；请去掉 --prefix 或 --prefix \"$SRC\"，或先执行 ./scripts/package-linux.sh 生成交付包"
  fi
  if [ "$DRY_RUN" = "1" ]; then
    say "[dry-run] 复制 $SRC/. → $PREFIX/"
  else
    mkdir -p "$PREFIX"
    cp -a "$SRC"/. "$PREFIX"/
    say "已复制交付文件到 $PREFIX"
  fi
fi

[ -f "$PREFIX/pdstz" ] || [ "$DRY_RUN" = "1" ] || die "安装目录缺少 pdstz 二进制：$PREFIX/pdstz"
[ -f "$PREFIX/config.json.example" ] || [ -f "$PREFIX/scripts/config.linux.example.json" ] \
  || [ "$DRY_RUN" = "1" ] || die "安装目录缺少配置模板 config.json.example"

# ── 2) 目录与权限 ───────────────────────────────────────────────
if [ "$DRY_RUN" = "1" ]; then
  say "[dry-run] 创建 data 目录并修正脚本/敏感文件权限"
else
  mkdir -p "$PREFIX/data"
  chmod 750 "$PREFIX/data" 2>/dev/null || true
  for f in "$PREFIX/start-linux.sh" "$PREFIX/precheck-linux.sh" "$PREFIX/install-linux.sh" "$PREFIX/egress-jail.sh"; do
    [ -f "$f" ] && chmod 755 "$f" 2>/dev/null || true
  done
  for f in "$PREFIX/scripts/start-linux.sh" "$PREFIX/scripts/precheck-linux.sh" "$PREFIX/scripts/install-linux.sh"; do
    [ -f "$f" ] && chmod 755 "$f" 2>/dev/null || true
  done
  [ -f "$PREFIX/pdstz" ] && chmod 755 "$PREFIX/pdstz" 2>/dev/null || true
  [ -f "$PREFIX/c2-vshell/vshell" ] && chmod 755 "$PREFIX/c2-vshell/vshell" 2>/dev/null || true
  for f in "$PREFIX/c2-vshell/conf/setting.conf" "$PREFIX/c2-vshell/conf/server.key" \
           "$PREFIX/dsh-home/.credentials.yaml" \
           "$PREFIX/mcp-servers/pentrack/.drt_config.json" \
           "$PREFIX/resources/pentrack/.drt_config.json" \
           "$PREFIX/mcp-servers/pentrack/.drt_project_map.json"; do
    [ -f "$f" ] && chmod 600 "$f" 2>/dev/null || true
  done
fi

# ── 3) 数据库检查与初始化 ───────────────────────────────────────
sql_lit() {
  printf '%s' "$1" | sed "s/'/''/g"
}

parse_dsn() {
  python3 - "$1" <<'PY'
import shlex, sys, urllib.parse
dsn = sys.argv[1]
try:
    u = urllib.parse.urlparse(dsn)
    if u.scheme in ("postgres", "postgresql") and u.username:
        print("DSN_URL=1")
        print("DSN_USER=" + shlex.quote(u.username))
        print("DSN_PASS=" + shlex.quote(urllib.parse.unquote(u.password or "")))
        print("DSN_HOST=" + shlex.quote(u.hostname or "127.0.0.1"))
        print("DSN_PORT=" + shlex.quote(str(u.port or 5432)))
        print("DSN_DB=" + shlex.quote((u.path or "").lstrip("/") or "pdstz"))
    else:
        print("DSN_URL=0")
except Exception:
    print("DSN_URL=0")
PY
}

replace_dsn_port() {
  python3 - "$1" "$2" <<'PY'
import sys
dsn, port = sys.argv[1], sys.argv[2]
if "://" not in dsn:
    print(dsn)
    sys.exit(0)
head, sep, rest = dsn.partition("://")
authority, slash, tail = rest.partition("/")
userinfo, at, hostport = authority.rpartition("@")
if ":" in hostport:
    host = hostport.rsplit(":", 1)[0]
    hostport = host + ":" + port
else:
    hostport = hostport + ":" + port
print(head + sep + userinfo + at + hostport + slash + tail)
PY
}

read_config_dsn() {
  [ -f "$1" ] || return 0
  python3 - "$1" <<'PY' 2>/dev/null || true
import json, sys
try:
    d = json.load(open(sys.argv[1], encoding="utf-8"))
    print((d.get("database") or {}).get("dsn", ""))
except Exception:
    pass
PY
}

ADMIN_MODE=""
ADMIN_DSN=""

detect_admin() {
  if [ -n "$PG_ADMIN_DSN" ]; then
    if psql "$PG_ADMIN_DSN" -X -tAc "select 1" >/dev/null 2>&1; then
      ADMIN_MODE=dsn
      ADMIN_DSN="$PG_ADMIN_DSN"
      return 0
    fi
    warn "指定的 PG_ADMIN_DSN 无法连接，继续尝试本机管理方式"
  fi
  for cand in \
    "postgres://pdstz:pdstz@127.0.0.1:5433/postgres?sslmode=disable" \
    "postgres://pdstz:pdstz@127.0.0.1:5432/postgres?sslmode=disable"; do
    if psql "$cand" -X -tAc "select 1" >/dev/null 2>&1; then
      ADMIN_MODE=dsn
      ADMIN_DSN="$cand"
      return 0
    fi
  done
  if [ "$(id -u)" = "0" ] && command -v runuser >/dev/null 2>&1; then
    if runuser -u postgres -- psql -X -tAc "select 1" >/dev/null 2>&1; then
      ADMIN_MODE=postgres
      return 0
    fi
  fi
  if [ "$(id -u)" = "0" ] && command -v su >/dev/null 2>&1; then
    if su -s /bin/sh postgres -c "psql -X -tAc 'select 1'" >/dev/null 2>&1; then
      ADMIN_MODE=su
      return 0
    fi
  fi
  return 1
}

admin_exec_sqlfile() {
  case "$ADMIN_MODE" in
    dsn)
      psql "$ADMIN_DSN" -X -v ON_ERROR_STOP=1 -f "$1"
      ;;
    postgres)
      runuser -u postgres -- psql -X -v ON_ERROR_STOP=1 -f "$1"
      ;;
    su)
      su -s /bin/sh postgres -c "psql -X -v ON_ERROR_STOP=1 -f '$1'"
      ;;
    *)
      return 1
      ;;
  esac
}

ensure_role_and_db() {
  DSN_URL="${DSN_URL:-0}"
  [ "$DSN_URL" = "1" ] || return 0
  command -v psql >/dev/null 2>&1 || return 0
  if ! detect_admin; then
    warn "未找到可用的 PostgreSQL 管理连接（--pg-admin-dsn / 本机 postgres 账号均不可用）"
    return 1
  fi

  # 角色与库名中可能含特殊字符，用单引号字面量转义后拼进 DO 块
  R_LIT="$(sql_lit "$DSN_USER")"
  P_LIT="$(sql_lit "$DSN_PASS")"
  D_LIT="$(sql_lit "$DSN_DB")"

  TMP_ROLE="$(mktemp /tmp/pdstz-role.XXXXXX)"
  TMP_DB="$(mktemp /tmp/pdstz-db.XXXXXX)"
  chmod 600 "$TMP_ROLE" "$TMP_DB"
  if [ "$ADMIN_MODE" != "dsn" ]; then
    chown postgres "$TMP_ROLE" "$TMP_DB" 2>/dev/null || chmod 644 "$TMP_ROLE" "$TMP_DB"
  fi

  cat > "$TMP_ROLE" <<SQL
DO \$pdstz\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$R_LIT') THEN
    EXECUTE format('CREATE ROLE %I LOGIN PASSWORD %L', '$R_LIT', '$P_LIT');
  END IF;
END
\$pdstz\$;
SQL
  cat > "$TMP_DB" <<SQL
SELECT format('CREATE DATABASE %I OWNER %I', '$D_LIT', '$R_LIT')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = '$D_LIT')\\gexec
SQL

  rc=0
  admin_exec_sqlfile "$TMP_ROLE" >/dev/null 2>&1 || rc=1
  if [ "$rc" -eq 0 ]; then
    admin_exec_sqlfile "$TMP_DB" >/dev/null 2>&1 || rc=1
  fi
  rm -f "$TMP_ROLE" "$TMP_DB"
  return "$rc"
}

TARGET_DSN=""
if [ "$DRY_RUN" = "1" ]; then
  say "[dry-run] 检查 PostgreSQL 可达性，必要时创建角色/数据库并写入 config.json"
else
  command -v psql >/dev/null 2>&1 || warn "缺少 psql，跳过数据库初始化与连通性检查"

  if [ -n "$PG_DSN_OPT" ]; then
    TARGET_DSN="$PG_DSN_OPT"
  else
    TARGET_DSN="$(read_config_dsn "$PREFIX/config.json")"
    if [ -z "$TARGET_DSN" ]; then
      TPL="$PREFIX/config.json.example"
      [ -f "$TPL" ] || TPL="$PREFIX/scripts/config.linux.example.json"
      TARGET_DSN="$(read_config_dsn "$TPL")"
    fi
  fi

  if [ -n "$TARGET_DSN" ] && command -v psql >/dev/null 2>&1; then
    if psql "$TARGET_DSN" -X -tAc "select 1" >/dev/null 2>&1; then
      say "PostgreSQL 可达（现有连接串）"
    else
      # 模板默认 5432，Kali 自带 PostgreSQL 常见 5433：自动探测并切换
      for p in 5433 5432; do
        cand="$(replace_dsn_port "$TARGET_DSN" "$p")"
        [ "$cand" = "$TARGET_DSN" ] && continue
        if psql "$cand" -X -tAc "select 1" >/dev/null 2>&1; then
          TARGET_DSN="$cand"
          say "PostgreSQL 可达（自动探测端口 :$p）"
          break
        fi
      done

      eval "$(parse_dsn "$TARGET_DSN")"
      if [ "${DSN_URL:-0}" = "1" ]; then
        if ensure_role_and_db; then
          say "已确保角色 $DSN_USER 与数据库 $DSN_DB 存在"
        else
          # 老库/无管理权限时再尝试切换端口
          for p in 5433 5432; do
            cand="$(replace_dsn_port "$TARGET_DSN" "$p")"
            [ "$cand" = "$TARGET_DSN" ] && continue
            ss_val=""
            if command -v ss >/dev/null 2>&1; then
              ss_val="$(ss -ltn 2>/dev/null | grep -E "[:.]$p[[:space:]]" | head -1 || true)"
            fi
            [ -n "$ss_val" ] || continue
            TARGET_DSN="$cand"
            parse_dsn "$TARGET_DSN" >/dev/null 2>&1 || true
            eval "$(parse_dsn "$TARGET_DSN")"
            ensure_role_and_db >/dev/null 2>&1 || true
            break
          done
        fi
      fi

      if psql "$TARGET_DSN" -X -tAc "select 1" >/dev/null 2>&1; then
        say "PostgreSQL 连接成功"
      else
        die "PostgreSQL 不可达：$TARGET_DSN
请确认 PostgreSQL 已启动（Kali: systemctl start postgresql），或使用：
  sudo ./install-linux.sh --pg-admin-dsn 'postgres://pdstz:pdstz@127.0.0.1:5433/postgres?sslmode=disable'"
      fi
    fi
  elif [ -z "$TARGET_DSN" ]; then
    warn "未找到 database.dsn（config.json / 模板），跳过数据库初始化"
  fi

  # 生成或修正 config.json
  CFG="$PREFIX/config.json"
  DSH_AUTO=0
  if [ -f "$PREFIX/dsh-linux/node_modules/@deepseek-ai/dsh-desktop-host/lib/index.js" ] \
     && [ -f "$PREFIX/scripts/dsh-linux/dsh-host.mjs" ]; then
    DSH_AUTO=1
  fi
  if [ ! -f "$CFG" ] || [ "$FORCE_CONFIG" = "1" ]; then
    TPL="$PREFIX/config.json.example"
    [ -f "$TPL" ] || TPL="$PREFIX/scripts/config.linux.example.json"
    if [ -f "$CFG" ] && [ "$FORCE_CONFIG" = "1" ]; then
      cp -p "$CFG" "$CFG.bak-$(date +%Y%m%d%H%M%S)"
    fi
    cp "$TPL" "$CFG"
    say "已从模板生成 $CFG"
  fi
  [ -n "$TARGET_DSN" ] || TARGET_DSN="$(read_config_dsn "$CFG")"
  python3 - "$CFG" "$TARGET_DSN" "$DSH_AUTO" <<'PY'
import json, os, sys
cfg, dsn, dsh_auto = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
with open(cfg, encoding="utf-8") as f:
    data = json.load(f)
if dsn:
    data.setdefault("database", {})["dsn"] = dsn
if dsh_auto:
    d = data.setdefault("dsh", {})
    d.setdefault("dsh_home", ".")
    d["dsh_auto_start"] = True
tmp = cfg + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
    f.write("\n")
os.replace(tmp, cfg)
PY
  say "config.json 已就绪（database.dsn / dsh_auto_start=$DSH_AUTO）"
fi

# ── 4) Python 依赖 ──────────────────────────────────────────────
if [ "$SKIP_PIP" = "0" ] && command -v python3 >/dev/null 2>&1; then
  MISSING=""
  for mod in mcp httpx requests urllib3 openpyxl pandas; do
    python3 -c "import $mod" >/dev/null 2>&1 || MISSING="$MISSING $mod"
  done
  if [ -z "$MISSING" ]; then
    say "Python 依赖已齐全"
  else
    REQ="$PREFIX/requirements-linux.txt"
    [ -f "$REQ" ] || REQ="$PREFIX/scripts/requirements-linux.txt"
    if [ ! -f "$REQ" ]; then
      warn "缺少 requirements-linux.txt，无法自动安装缺失依赖：$MISSING"
    elif [ "$DRY_RUN" = "1" ]; then
      say "[dry-run] 安装缺失 Python 依赖：$MISSING（来源 $REQ）"
    else
      say "安装缺失 Python 依赖：$MISSING"
      if python3 -m pip install --break-system-packages -r "$REQ" >/dev/null 2>&1 \
         || python3 -m pip install --user -r "$REQ" >/dev/null 2>&1 \
         || python3 -m pip install --break-system-packages -r "$REQ"; then
        say "Python 依赖安装完成"
      else
        warn "Python 依赖自动安装失败（离线/权限/索引不可用？）请手动执行：python3 -m pip install --break-system-packages -r $REQ"
      fi
    fi
  fi
fi

# ── 5) systemd 单元 ─────────────────────────────────────────────
PORT="${PdsTz_PORT:-18810}"
UNIT_SRC="$PREFIX/systemd/pdstz.service"
[ -f "$UNIT_SRC" ] || UNIT_SRC="$PREFIX/scripts/systemd/pdstz.service"
USE_SYSTEMD=0
if [ "$NO_SYSTEMD" = "0" ] && command -v systemctl >/dev/null 2>&1 && [ -d /run/systemd/system ] \
   && [ "$(id -u)" = "0" ] && [ -f "$UNIT_SRC" ]; then
  if [ "$DRY_RUN" = "1" ]; then
    say "[dry-run] 写入 /etc/systemd/system/pdstz.service（WorkingDirectory=$PREFIX）并 enable"
  else
    sed "s#/opt/pdstz#$PREFIX#g" "$UNIT_SRC" > /etc/systemd/system/pdstz.service
    if [ ! -f /etc/default/pdstz ]; then
      {
        printf '# PdsTz 运行环境覆盖（由 install-linux.sh 生成）\n'
        printf '# PdsTz_PORT=18810\n'
        printf '# PdsTz_PG_DSN=postgres://pdstz:pdstz@127.0.0.1:5433/pdstz?sslmode=disable\n'
      } > /etc/default/pdstz
    fi
    systemctl daemon-reload
    systemctl enable pdstz.service >/dev/null 2>&1 || warn "systemctl enable pdstz.service 失败"
    USE_SYSTEMD=1
    say "已安装 systemd 单元 pdstz.service"
  fi
elif [ "$NO_SYSTEMD" = "1" ]; then
  say "已按 --no-systemd 跳过 systemd 配置"
else
  say "跳过 systemd 配置（非 root 或缺少 systemctl），可用 $PREFIX/start-linux.sh --daemon 启动"
fi

# ── 6) 启动与健康检查 ───────────────────────────────────────────
STARTED=0
HEALTH_FAILED=0
if [ "$NO_START" = "1" ] || [ "$DRY_RUN" = "1" ]; then
  [ "$DRY_RUN" = "1" ] && say "[dry-run] 安装完成后将启动服务并检查 http://127.0.0.1:$PORT/api/health"
else
  say "启动 PdsTz 服务..."
  if [ "$USE_SYSTEMD" = "1" ]; then
    if systemctl restart pdstz.service; then
      STARTED=1
    else
      warn "systemctl restart pdstz.service 失败，请查看 journalctl -u pdstz -n 50"
      HEALTH_FAILED=1
    fi
  else
    if ( cd "$PREFIX" && sh "$PREFIX/start-linux.sh" --daemon ); then
      STARTED=1
    else
      warn "start-linux.sh --daemon 返回非 0"
      HEALTH_FAILED=1
    fi
  fi
  if [ "$STARTED" = "1" ] && ! command -v curl >/dev/null 2>&1; then
    warn "缺少 curl，跳过健康检查"
  elif [ "$STARTED" = "1" ]; then
    code=""
    i=0
    while [ "$i" -lt 30 ]; do
      code="$(curl -s -o /dev/null -m 2 -w '%{http_code}' "http://127.0.0.1:$PORT/api/health" 2>/dev/null || true)"
      if [ "$code" = "200" ] || [ "$code" = "401" ]; then
        break
      fi
      sleep 1
      i=$((i + 1))
    done
    if [ "$code" = "200" ] || [ "$code" = "401" ]; then
      say "健康检查通过：http://127.0.0.1:$PORT/api/health -> $code"
    else
      warn "健康检查未通过（HTTP ${code:-无响应}），日志：$PREFIX/data/pdstz.log"
      HEALTH_FAILED=1
    fi
  fi
fi

# ── 7) 收尾检查 ─────────────────────────────────────────────────
if [ "$DRY_RUN" = "1" ]; then
  say "dry-run 完成，未修改系统"
  exit 0
fi

if [ -f "$PREFIX/precheck-linux.sh" ]; then
  say "运行安装后检查：$PREFIX/precheck-linux.sh"
  sh "$PREFIX/precheck-linux.sh" --root "$PREFIX" || true
fi

[ "$HEALTH_FAILED" = "1" ] && exit 1
exit 0
