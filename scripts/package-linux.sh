#!/bin/sh
# package-linux.sh — PdsTz Linux(Kali) 完整交付打包脚本
#
# 产出：output/pdstz-linux-<版本>.tar.gz
# 内容：
#   pdstz                          Linux 二进制（默认 go build -tags embedui）
#   webui/dist/                    前端静态资源备份（二进制已内嵌）
#   config.json.example            配置模板（数据库 DSN / vshell / DSH）
#   systemd/pdstz.service          systemd 单元模板（默认 /opt/pdstz）
#   install-linux.sh               一键安装/部署脚本（PG 初始化、依赖、systemd、健康检查）
#   start-linux.sh                 一键启动脚本
#   precheck-linux.sh              安装前/运行前检查脚本
#   egress-jail.sh                 L3 网络围栏脚本（可选）
#   requirements-linux.txt         Python 依赖清单
#   skills/                        技能目录
#   resources/proxy-pool/          代理池引擎
#   resources/pentrack/            pentrack MCP（剔除本机凭据/缓存）
#   resources/runtime/primary-runtime/{runtime.json,dependencies/pnpm}
#   mcp-servers/                   pentrack / vshell_mcp / workflow-pipeline（Linux 版）
#   c2-vshell/                     vshell ELF + conf + plugins（不含 db 数据/日志）
#   dsh-linux/ dsh-home/ dsh-home-seed/ scripts/dsh-linux/ scripts/fix-pnpm-link.mjs
#                                  DSH 纯 Node 运行时（可用 --without-dsh 跳过）
#
# 说明：交付包不包含 data/、日志、__pycache__、.pyc、.drt_config.json、
#       .credentials.yaml、*.exe（Windows PE）、dsh-home/dsh-runtimes（Windows 运行时缓存）。
#
# 用法：
#   ./scripts/package-linux.sh [--version 0.3.0] [--skip-build] [--without-dsh]
set -eu

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="${PdsTz_VERSION:-0.3.0}"
SKIP_BUILD=0
WITH_DSH=1
OUT_DIR="$ROOT/output"

while [ $# -gt 0 ]; do
  case "$1" in
    --version)
      [ $# -ge 2 ] || { echo "--version 需要版本号" >&2; exit 2; }
      VERSION="$2"
      shift 2
      ;;
    --skip-build)
      SKIP_BUILD=1
      shift
      ;;
    --without-dsh)
      WITH_DSH=0
      shift
      ;;
    -h|--help)
      sed -n '2,32p' "$0"
      exit 0
      ;;
    *)
      echo "未知参数：$1（--help 查看用法）" >&2
      exit 2
      ;;
  esac
done

say() { printf '[package-linux] %s\n' "$*"; }
[ "$(uname -s)" = "Linux" ] || { echo "仅支持在 Linux 上打包（当前 $(uname -s)）" >&2; exit 1; }

NAME="pdstz-linux-$VERSION"
STAGE="$OUT_DIR/$NAME"
TARBALL="$OUT_DIR/$NAME.tar.gz"

say "版本：$VERSION"
say "输出目录：$OUT_DIR"
say "包含 DSH 运行时：$([ "$WITH_DSH" = "1" ] && echo 是 || echo 否)"

# 1) 构建二进制
if [ "$SKIP_BUILD" = "0" ]; then
  say "构建 pdstz（go build -tags embedui）"
  if [ ! -d "$ROOT/server/webui/dist" ]; then
    echo "缺少 server/webui/dist，无法 embedui 构建；请先构建前端或加 --skip-build 复用已有二进制" >&2
    exit 1
  fi
  ( cd "$ROOT" && go build -tags embedui \
      -ldflags "-s -w -X main.version=$VERSION" \
      -o "$ROOT/pdstz.package.tmp" ./cmd/pdstz )
  mv "$ROOT/pdstz.package.tmp" "$ROOT/pdstz"
else
  say "跳过构建（--skip-build）"
  [ -x "$ROOT/pdstz" ] || { echo "未找到可执行文件 $ROOT/pdstz" >&2; exit 1; }
fi
[ -x "$ROOT/pdstz" ] || { echo "未找到可执行文件 $ROOT/pdstz" >&2; exit 1; }

# 2) 准备暂存目录
rm -rf "$STAGE"
mkdir -p "$STAGE/systemd" "$STAGE/webui" "$STAGE/resources" "$STAGE/mcp-servers"
say "收集交付文件 → $STAGE"

cp -p "$ROOT/pdstz" "$STAGE/pdstz"
chmod 755 "$STAGE/pdstz"

if [ -d "$ROOT/server/webui/dist" ]; then
  cp -a "$ROOT/server/webui/dist" "$STAGE/webui/dist"
fi

cp -p "$ROOT/scripts/config.linux.example.json" "$STAGE/config.json.example"
cp -p "$ROOT/scripts/systemd/pdstz.service" "$STAGE/systemd/pdstz.service"
for s in start-linux.sh precheck-linux.sh install-linux.sh egress-jail.sh; do
  if [ -f "$ROOT/scripts/$s" ]; then
    cp -p "$ROOT/scripts/$s" "$STAGE/$s"
    chmod 755 "$STAGE/$s"
  fi
done
if [ -f "$ROOT/scripts/requirements-linux.txt" ]; then
  cp -p "$ROOT/scripts/requirements-linux.txt" "$STAGE/requirements-linux.txt"
fi

if [ -d "$ROOT/skills" ]; then
  cp -a "$ROOT/skills" "$STAGE/skills"
fi
if [ -d "$ROOT/resources/proxy-pool" ]; then
  cp -a "$ROOT/resources/proxy-pool" "$STAGE/resources/proxy-pool"
fi

# pentrack MCP（剔除本机凭据/缓存，避免打进交付包）
if [ -d "$ROOT/resources/pentrack" ]; then
  cp -a "$ROOT/resources/pentrack" "$STAGE/resources/pentrack"
  rm -f "$STAGE/resources/pentrack/.drt_config.json" \
        "$STAGE/resources/pentrack/.drt-paths.json" \
        "$STAGE/resources/pentrack/.drt_project_map.json"
fi

# 仅保留 Linux DSH 需要的 pnpm 运行时（node/python 为 Windows PE，不打包）
if [ -d "$ROOT/resources/runtime/primary-runtime" ]; then
  PR="$STAGE/resources/runtime/primary-runtime"
  mkdir -p "$PR/dependencies"
  [ -f "$ROOT/resources/runtime/primary-runtime/runtime.json" ] && \
    cp -p "$ROOT/resources/runtime/primary-runtime/runtime.json" "$PR/runtime.json"
  if [ -d "$ROOT/resources/runtime/primary-runtime/dependencies/pnpm" ]; then
    cp -a "$ROOT/resources/runtime/primary-runtime/dependencies/pnpm" "$PR/dependencies/pnpm"
  fi
fi

for d in pentrack vshell_mcp workflow-pipeline; do
  [ -d "$ROOT/mcp-servers/$d" ] || continue
  cp -a "$ROOT/mcp-servers/$d" "$STAGE/mcp-servers/$d"
done

# C2：vshell 实际 ELF + conf + plugins（排除 db 数据/日志/备份）
if [ -e "$ROOT/c2-vshell/vshell" ]; then
  mkdir -p "$STAGE/c2-vshell/conf" "$STAGE/c2-vshell/db"
  cp -L "$ROOT/c2-vshell/vshell" "$STAGE/c2-vshell/vshell"
  chmod 755 "$STAGE/c2-vshell/vshell"
  for f in setting.conf server.pem server.key; do
    if [ -f "$ROOT/c2-vshell/conf/$f" ]; then
      cp -p "$ROOT/c2-vshell/conf/$f" "$STAGE/c2-vshell/conf/$f"
    fi
  done
  chmod 600 "$STAGE/c2-vshell/conf/setting.conf" 2>/dev/null || true
  chmod 600 "$STAGE/c2-vshell/conf/server.key" 2>/dev/null || true
  if [ -d "$ROOT/c2-vshell/plugins" ]; then
    cp -a "$ROOT/c2-vshell/plugins" "$STAGE/c2-vshell/plugins"
  fi
  # 清理插件内的临时产物/日志
  find "$STAGE/c2-vshell" -type f \( -name '*.log' -o -name 'nohup.out' -o -name '*.db' \) -delete 2>/dev/null || true
else
  say "警告：未找到 c2-vshell/vshell，交付包将不含 C2 后端"
fi

# DSH（Linux 纯 Node 宿主）：dsh-linux 运行时 + dsh-home profile + 出厂种子
if [ "$WITH_DSH" = "1" ]; then
  if [ -f "$ROOT/scripts/dsh-linux/ensure-linux-addons.py" ]; then
    python3 "$ROOT/scripts/dsh-linux/ensure-linux-addons.py" "$ROOT" \
      || say "警告：DSH Linux 原生包补齐失败（交付包可能缺少 node-addon-system-linux-x64；首次启动恢复 Bot 会话会报 Cannot find module）"
  fi
  if [ -f "$ROOT/scripts/dsh-linux/dsh-host.mjs" ] && [ -d "$ROOT/dsh-linux" ]; then
    mkdir -p "$STAGE/scripts"
    cp -a "$ROOT/scripts/dsh-linux" "$STAGE/scripts/dsh-linux"
    if [ -d "$ROOT/scripts/src-tools" ]; then
      mkdir -p "$STAGE/scripts/src-tools"
      for f in reframe-sessions.mjs fix-session-cwd.mjs; do
        [ -f "$ROOT/scripts/src-tools/$f" ] && cp -p "$ROOT/scripts/src-tools/$f" "$STAGE/scripts/src-tools/$f"
      done
    fi
    [ -f "$ROOT/scripts/fix-pnpm-link.mjs" ] && \
      cp -p "$ROOT/scripts/fix-pnpm-link.mjs" "$STAGE/scripts/fix-pnpm-link.mjs"
    cp -a "$ROOT/dsh-linux" "$STAGE/dsh-linux"
  else
    say "警告：DSH 宿主或运行时缺失（scripts/dsh-linux/dsh-host.mjs / dsh-linux），跳过 DSH 运行时打包"
  fi
  if [ -d "$ROOT/dsh-home" ]; then
    cp -a "$ROOT/dsh-home" "$STAGE/dsh-home"
    # 剔除本机凭据与运行时产生的状态/日志/Windows 运行时缓存
    rm -rf "$STAGE/dsh-home/.credentials.yaml" \
           "$STAGE/dsh-home/logs" \
           "$STAGE/dsh-home/evidence" \
           "$STAGE/dsh-home/coverage" \
           "$STAGE/dsh-home/storages" \
           "$STAGE/dsh-home/bot" \
           "$STAGE/dsh-home/dsh-runtimes" \
           "$STAGE/dsh-home/.desktop-bin"
    find "$STAGE/dsh-home" -type f -name '*.bak-*' -delete 2>/dev/null || true
  fi
  if [ -d "$ROOT/dsh-home-seed" ]; then
    cp -a "$ROOT/dsh-home-seed" "$STAGE/dsh-home-seed"
    find "$STAGE/dsh-home-seed" -type f -name '*.bak-*' -delete 2>/dev/null || true
  fi
else
  say "已按 --without-dsh 跳过 DSH 运行时"
fi

# 剔除敏感配置、Python 缓存、Windows PE（保留 spray_linux 等 Linux ELF）
find "$STAGE" -type d -name '__pycache__' -prune -exec rm -rf {} + 2>/dev/null || true
find "$STAGE" -type f \( \
    -name '.drt_config.json' -o -name '.drt_config.json.bak*' \
    -o -name '.drt-paths.json' -o -name '.drt_project_map.json' \
    -o -name '*.pyc' -o -name '.credentials.yaml' \
    -o -name '*.log' -o -name 'nohup.out' \
  \) -delete 2>/dev/null || true
find "$STAGE/mcp-servers" -type f -name '*.exe' -delete 2>/dev/null || true

# 写入版本与校验和
printf '%s\n' "$VERSION" > "$STAGE/VERSION"
( cd "$STAGE" && find . -type f ! -name SHA256SUMS -exec sha256sum {} + | sort -k2 > SHA256SUMS )

# 3) 打包
mkdir -p "$OUT_DIR"
rm -f "$TARBALL"
say "压缩归档（资产较大，请稍候）..."
tar -C "$OUT_DIR" -czf "$TARBALL" "$NAME"

say "打包完成：$TARBALL（$(du -h "$TARBALL" | awk '{print $1}')）"
say "一键部署："
say "  tar -xzf $(basename "$TARBALL") -C /opt && cd /opt/$NAME"
say "  sudo ./install-linux.sh --prefix /opt/pdstz"
