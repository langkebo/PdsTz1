#!/bin/sh
# precheck-linux.sh — PdsTz Linux 安装前/运行前检查脚本
#
# 用法：
#   ./scripts/precheck-linux.sh [--root <PdsTz安装目录>]
#
# 检查项：
#   1. 运行环境：Linux、必需命令（python3/psql/curl/tar/ss）、可选命令（go/node/systemctl）
#   2. 交付文件：pdstz 二进制（或可构建）、config.json、webui/dist、skills
#   3. 数据库：读取 config.json 的 database.dsn 或 PdsTz_PG_DSN，psql select 1
#   4. 端口：主端口 18810 是否可用（或已是 PdsTz），其余端口仅提示
#   5. 目录权限：data 可写、.drt_config.json 权限提示
#
# 返回码：有 FAIL 时非 0；仅 WARN 时返回 0。
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$SCRIPT_DIR/pdstz" ] || [ -f "$SCRIPT_DIR/go.mod" ]; then
  ROOT="$SCRIPT_DIR"
else
  ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
fi
while [ $# -gt 0 ]; do
  case "$1" in
    --root)
      [ $# -ge 2 ] || { echo "--root 需要目录参数" >&2; exit 2; }
      ROOT="$(cd "$2" && pwd)"
      shift 2
      ;;
    -h|--help)
      sed -n '2,16p' "$0"
      exit 0
      ;;
    *)
      echo "未知参数：$1（--help 查看用法）" >&2
      exit 2
      ;;
  esac
done

PASS=0
WARN=0
FAIL=0
ok()   { PASS=$((PASS + 1)); printf '[ OK ] %s\n' "$*"; }
warn() { WARN=$((WARN + 1)); printf '[WARN] %s\n' "$*"; }
fail() { FAIL=$((FAIL + 1)); printf '[FAIL] %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

echo "== PdsTz Linux 安装前检查 =="
echo "检查目录：$ROOT"
echo

# 1) 操作系统
if [ "$(uname -s)" = "Linux" ]; then
  ok "操作系统：Linux $(uname -m)"
else
  fail "当前不是 Linux（$(uname -s)），本检查/交付包仅面向 Linux"
fi

# 2) 必需/可选命令
for c in python3 psql curl tar ss; do
  if have "$c"; then
    ok "命令可用：$c"
  else
    fail "缺少必需命令：$c"
  fi
done
if have go; then
  ok "命令可用：go（$(go version | awk '{print $3}')）"
else
  warn "未找到 go：仅当需要现场编译 pdstz 时才需要"
fi
if have node; then
  ok "命令可用：node（$(node --version 2>/dev/null || echo '?')）"
else
  warn "未找到 node：不影响后端，仅 DSH 纯 Node 宿主/前端构建需要"
fi
if have systemctl; then
  ok "命令可用：systemctl"
else
  warn "未找到 systemctl：无法用 systemd 托管，可用 scripts/start-linux.sh --daemon 手动启动"
fi
if have python; then
  ok "命令可用：python（MCP 宿主同时兼容 python/python3）"
else
  warn "未找到 python 别名：部分旧脚本会回退 python3，建议安装 python-is-python3"
fi
if have setsid; then
  ok "命令可用：setsid（后台进程组隔离）"
else
  warn "未找到 setsid：后台服务将退回普通 nohup，停止时可能残留子进程"
fi

# 3) 交付文件
if [ -x "$ROOT/pdstz" ]; then
  ok "pdstz 二进制存在且可执行：$ROOT/pdstz"
elif [ -f "$ROOT/pdstz" ]; then
  fail "pdstz 存在但不可执行（请 chmod +x $ROOT/pdstz）"
elif have go && [ -f "$ROOT/go.mod" ]; then
  warn "未找到 pdstz 二进制，但源码可用；start-linux.sh 会自动构建"
else
  fail "未找到 pdstz 二进制：$ROOT/pdstz"
fi

if [ -f "$ROOT/config.json" ]; then
  ok "配置文件存在：$ROOT/config.json"
elif [ -f "$ROOT/config.json.example" ]; then
  warn "缺少 config.json（可 cp config.json.example config.json 后按需修改 database.dsn）"
else
  warn "缺少 config.json 且无 config.json.example"
fi

if [ -d "$ROOT/server/webui/dist" ]; then
  ok "webui/dist 存在（已内嵌二进制，仍保留为静态资源备份）"
elif [ -d "$ROOT/webui/dist" ]; then
  ok "webui/dist 存在（交付包布局）"
else
  warn "未找到 webui/dist：若二进制已带 embedui 构建则不影响运行"
fi

if [ -d "$ROOT/skills" ]; then
  ok "skills 目录存在（$(find "$ROOT/skills" -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ') 个技能）"
else
  warn "未找到 skills 目录：技能列表将为空"
fi

# 3.5) Python 运行依赖（MCP / 报告）
PYBIN="$(command -v python3 || true)"
if [ -n "$PYBIN" ]; then
  for mod in mcp httpx requests urllib3 openpyxl pandas; do
    if "$PYBIN" -c "import $mod" >/dev/null 2>&1; then
      ok "Python 依赖可用：$mod"
    else
      case "$mod" in
        mcp|httpx)
          fail "Python 依赖缺失：$mod（MCP 服务不可用；运行 python3 -m pip install --break-system-packages -r $ROOT/requirements-linux.txt）"
          ;;
        *)
          warn "Python 依赖缺失：$mod（部分 MCP/报告技能不可用；运行 python3 -m pip install --break-system-packages -r $ROOT/requirements-linux.txt）"
          ;;
      esac
    fi
  done
else
  fail "缺少 python3，无法检查/运行 MCP 服务"
fi

# 3.6) C2（vshell）与 DSH 运行时资产
if [ -x "$ROOT/c2-vshell/vshell" ]; then
  ok "C2 vshell 可执行：$ROOT/c2-vshell/vshell"
else
  warn "未找到可执行 c2-vshell/vshell：C2 将 configured=false（Linux 用 vshell 替代 DesShell）"
fi
if [ -f "$ROOT/c2-vshell/conf/setting.conf" ]; then
  ok "vshell 配置存在：c2-vshell/conf/setting.conf"
else
  warn "未找到 c2-vshell/conf/setting.conf：vshell 无法读取端口/账号"
fi

if [ -f "$ROOT/scripts/dsh-linux/dsh-host.mjs" ]; then
  ok "DSH 纯 Node 宿主脚本存在：scripts/dsh-linux/dsh-host.mjs"
  if [ -f "$ROOT/dsh-linux/node_modules/@deepseek-ai/dsh-desktop-host/lib/index.js" ]; then
    ok "DSH 运行时存在：dsh-linux"
  else
    fail "DSH 运行时缺失：dsh-linux（执行 python3 scripts/dsh-linux/extract_asar.py resources dsh-linux）"
  fi
  if [ -d "$ROOT/dsh-home/profiles/desktop" ]; then
    ok "DSH profile 存在：dsh-home/profiles/desktop"
  else
    fail "DSH profile 缺失：dsh-home/profiles/desktop"
  fi
  if [ -f "$ROOT/dsh-home-seed/bot/state.json" ]; then
    ok "DSH 出厂种子存在：dsh-home-seed"
  else
    warn "DSH 出厂种子缺失（dsh-home-seed/bot/state.json）：首次启动不会生成预设 Bot 团队"
  fi
  if [ -f "$ROOT/resources/runtime/primary-runtime/dependencies/pnpm/bin/pnpm.mjs" ]; then
    ok "DSH pnpm 运行时存在"
  else
    warn "DSH pnpm 运行时缺失：resources/runtime/primary-runtime/dependencies/pnpm（插件市场/安装器不可用）"
  fi
  if [ -f "$ROOT/scripts/fix-pnpm-link.mjs" ]; then
    ok "DSH pnpm 链接修复脚本存在"
  else
    warn "缺少 scripts/fix-pnpm-link.mjs：profile 内 pnpm 链接无法自动修复"
  fi
  arch=$(uname -m | sed 's/x86_64/x64/; s/aarch64/arm64/')
  if [ -f "$ROOT/dsh-linux/node_modules/@deepseek-ai/node-addon-system-linux-$arch/package.json" ]; then
    ok "DSH Linux 原生包存在：node-addon-system-linux-$arch"
  else
    warn "缺少 node-addon-system-linux-$arch（运行 python3 scripts/dsh-linux/ensure-linux-addons.py 补齐；否则 Bot 会话恢复/模型选择会报 Cannot find module）"
  fi
  if [ -f "$ROOT/scripts/dsh-linux/fix-dsh-linux.mjs" ] && [ -f "$ROOT/scripts/src-tools/reframe-sessions.mjs" ]; then
    ok "DSH Linux 会话迁移脚本存在：fix-dsh-linux.mjs / reframe-sessions.mjs"
  else
    warn "缺少 DSH Linux 会话迁移/重分帧脚本（scripts/dsh-linux/fix-dsh-linux.mjs 或 scripts/src-tools/reframe-sessions.mjs）"
  fi
else
  warn "未包含 DSH 宿主脚本（scripts/dsh-linux/dsh-host.mjs）：DSH 功能不可用（可用完整包或执行 extract_asar.py）"
fi

# 3.7) workflow-pipeline Linux 外部工具
resolve_tool() {
  for cand in "$@"; do
    if [ -x "$cand" ]; then
      printf '%s' "$cand"
      return 0
    fi
    if command -v "$cand" >/dev/null 2>&1; then
      command -v "$cand"
      return 0
    fi
  done
  return 1
}
if tool=$(resolve_tool /opt/fscan/fscan fscan_linux fscan); then
  ok "workflow 工具可用：fscan（$tool）"
else
  warn "未找到 fscan：workflow A 线端口扫描不可用（建议安装到 /opt/fscan/fscan 或 PATH）"
fi
if tool=$(resolve_tool /opt/EHole_magic/ehole_linux ehole_linux ehole); then
  ok "workflow 工具可用：EHole（$tool）"
else
  warn "未找到 ehole_linux：workflow 指纹识别不可用（建议安装到 /opt/EHole_magic/ehole_linux）"
fi
if tool=$(resolve_tool "$ROOT/mcp-servers/workflow-pipeline/spray_linux" \
    "$ROOT/resources/workflow/A线-workflow-pipeline/spray_linux" \
    /opt/workflow-pipeline/A线-workflow-pipeline/spray_linux spray_linux spray); then
  ok "workflow 工具可用：spray_linux（$tool）"
else
  warn "未找到 spray_linux：workflow 密码喷洒不可用（可从交付包 mcp-servers/workflow-pipeline/spray_linux 取得）"
fi

# 4) 数据库可达性
DSN="${PdsTz_PG_DSN:-}"
if [ -z "$DSN" ] && [ -f "$ROOT/config.json" ]; then
  DSN=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1], encoding='utf-8')); print((d.get('database') or {}).get('dsn',''))" "$ROOT/config.json" 2>/dev/null || true)
fi
if [ -z "$DSN" ]; then
  if [ -f "$ROOT/config.json.example" ] || [ -f "$ROOT/scripts/config.linux.example.json" ]; then
    warn "尚未生成 config.json（install-linux.sh / start-linux.sh 会自动从模板生成）"
  else
    fail "未配置数据库 DSN（config.json database.dsn 或环境变量 PdsTz_PG_DSN）"
  fi
elif have psql; then
  if psql "$DSN" -tAc "select 1" >/dev/null 2>&1; then
    ok "PostgreSQL 可达"
  else
    fail "PostgreSQL 不可达：$DSN（请确认 PG 已启动、库/用户已创建、端口正确）"
  fi
else
  warn "缺少 psql，跳过数据库连通性检查"
fi

# 5) 端口占用检查
PORT="${PdsTz_PORT:-18810}"
if have ss; then
  if ss -ltn 2>/dev/null | grep -q ":$PORT "; then
    code=$(curl -s -o /dev/null -m 3 -w '%{http_code}' "http://127.0.0.1:$PORT/api/health" 2>/dev/null || true)
    if [ "$code" = "200" ] || [ "$code" = "401" ]; then
      warn "端口 :$PORT 已有 PdsTz 服务在运行（health=$code）"
    else
      fail "端口 :$PORT 被其他程序占用（health=${code:-无响应}），请设置 PdsTz_PORT 或释放端口"
    fi
  else
    ok "端口 :$PORT 空闲"
  fi
  for p in 8095 8096 18812 18813; do
    if ss -ltn 2>/dev/null | grep -q ":$p "; then
      warn "端口 :$p 已被占用（vshell/免登录代理/代理池/DSH 将复用或跳过，请确认是否符合预期）"
    fi
  done
else
  warn "缺少 ss，跳过端口占用检查"
fi

# 6) 目录权限与敏感文件
if mkdir -p "$ROOT/data" 2>/dev/null && [ -w "$ROOT/data" ]; then
  ok "data 目录可写：$ROOT/data"
else
  fail "data 目录不可写：$ROOT/data"
fi

for p in "$ROOT/mcp-servers/pentrack/.drt_config.json" "$ROOT/resources/pentrack/.drt_config.json"; do
  [ -f "$p" ] || continue
  mode=$(stat -c '%a' "$p" 2>/dev/null || true)
  if [ "$mode" = "600" ]; then
    ok ".drt_config.json 权限 600：$p"
  else
    warn ".drt_config.json 权限为 ${mode:-?}（应 600）：$p"
  fi
done

echo
echo "== 检查结果：OK=$PASS WARN=$WARN FAIL=$FAIL =="
[ "$FAIL" -eq 0 ]
