#!/usr/bin/env bash
# PdsTz cross-platform release builder.
#
# The default mode builds one target and embeds the already-exported frontend.
# `./build.sh --release` builds and packages all supported desktop/server targets.
#
# Environment variables:
#   PdsTz_TARGET_OS=linux             One target OS in single-target mode.
#   PdsTz_TARGET_ARCH=amd64           One target arch in single-target mode.
#   PdsTz_TARGETS=linux/amd64,...     Comma-separated targets for multi-target mode.
#   PdsTz_BUILD_VERSION=v0.3.3        Version embedded in the binary and archive name.
#   PdsTz_OUTPUT=/path/to/pdstz       Explicit binary path in single-target mode.
#   PdsTz_OUTPUT_DIR=dist             Directory for default binary paths.
#   PdsTz_PACKAGE=1                   Create a zip archive for each target.
#   PdsTz_PACKAGE_DIR=dist            Directory for release archives.
#   PdsTz_COMPRESS=off                UPX mode: off, auto, or required.
#   PdsTz_UPX_ARGS="--best --lzma"    Arguments passed to UPX.
#   PdsTz_SKIP_FRONTEND=1             Reuse server/webui/dist (for CI artifact builds).
#   PdsTz_SKIP_NPM_CI=1               Skip npm ci while rebuilding the frontend.
#   PdsTz_GOSUMDB=sum.golang.org      Go checksum database.
set -euo pipefail

cd "$(cd "$(dirname "$0")" && pwd)"

# shellcheck source=scripts/deploy-lib.sh
. ./scripts/deploy-lib.sh

usage() {
  if [ "$PdsTz_SCRIPT_LANG" = "zh" ]; then
    cat <<'EOF'
用法：
  ./build.sh                         编译当前系统当前架构
  ./build.sh --target linux/amd64   编译一个指定目标
  ./build.sh --release               编译并打包全部支持的目标

选项：
  --release              构建 Linux、macOS、Windows 的 amd64/arm64 目标并生成 zip
  --target OS/ARCH       设置单个目标，例如 windows/amd64
  --upx                  强制使用 UPX 压缩二进制（可能影响部分 Linux 环境兼容性）
  --no-compress          不使用 UPX，仅使用 Go linker 裁剪并压缩 zip
  --help                 显示帮助

多目标列表可通过 PdsTz_TARGETS 覆盖，例如：
  PdsTz_TARGETS=linux/amd64,windows/amd64 ./build.sh --release
EOF
  else
    cat <<'EOF'
Usage:
  ./build.sh                         Build for current OS/ARCH
  ./build.sh --target linux/amd64    Build for a specific target
  ./build.sh --release               Build and package all supported targets

Options:
  --release              Build amd64/arm64 targets for Linux, macOS, Windows and create zips
  --target OS/ARCH       Set a single target, e.g. windows/amd64
  --upx                  Require UPX binary compression (may affect some Linux environments)
  --no-compress          Skip UPX; use Go linker stripping and zip compression only
  --help                 Show this help

Override target list via PdsTz_TARGETS, e.g.:
  PdsTz_TARGETS=linux/amd64,windows/amd64 ./build.sh --release
EOF
  fi
}

RELEASE_TARGETS_DEFAULT="linux/amd64,linux/arm64,darwin/amd64,darwin/arm64,windows/amd64"
PdsTz_RELEASE="${PdsTz_RELEASE:-0}"
PdsTz_COMPRESS="${PdsTz_COMPRESS:-off}"
PdsTz_PACKAGE="${PdsTz_PACKAGE:-0}"

while [ "$#" -gt 0 ]; do
  case "$1" in
    --release)
      PdsTz_RELEASE=1
      PdsTz_PACKAGE=1
      shift
      ;;
    --target)
      [ "$#" -ge 2 ] || die_l "--target 需要 OS/ARCH 参数" "--target requires an OS/ARCH value"
      target_arg="$2"
      case "$target_arg" in
        */*)
          PdsTz_TARGET_OS="${target_arg%%/*}"
          PdsTz_TARGET_ARCH="${target_arg##*/}"
          PdsTz_TARGETS="$target_arg"
          ;;
        *) die_l "目标必须是 OS/ARCH，例如 linux/amd64" "Target must be OS/ARCH, e.g. linux/amd64" ;;
      esac
      shift 2
      ;;
    --no-compress)
      PdsTz_COMPRESS=0
      shift
      ;;
    --upx)
      PdsTz_COMPRESS=required
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *) die_l "未知参数：$1（使用 --help 查看用法）" "Unknown option: $1 (use --help for usage)" ;;
  esac
done

command -v go >/dev/null 2>&1 || die_l "未检测到 Go（项目需要 Go 1.26 或更高版本）" "Go not found (Go 1.26 or newer is required)"
PdsTz_GOSUMDB="${PdsTz_GOSUMDB:-sum.golang.org}"
if [ -z "${PdsTz_BUILD_VERSION:-}" ]; then
  if command -v git >/dev/null 2>&1 && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    PdsTz_BUILD_VERSION="$(git describe --tags --always --dirty)"
  else
    PdsTz_BUILD_VERSION="dev"
  fi
fi
# Release tags are commonly passed as v0.3.3; keep the binary version consistent.
PdsTz_BUILD_VERSION="${PdsTz_BUILD_VERSION#v}"
PdsTz_OUTPUT_DIR="${PdsTz_OUTPUT_DIR:-dist}"
PdsTz_PACKAGE_DIR="${PdsTz_PACKAGE_DIR:-$PdsTz_OUTPUT_DIR}"
PdsTz_UPX_ARGS="${PdsTz_UPX_ARGS:---best --lzma}"

if [ "${PdsTz_RELEASE}" = "1" ]; then
  PdsTz_TARGETS="${PdsTz_TARGETS:-$RELEASE_TARGETS_DEFAULT}"
else
  PdsTz_TARGET_OS="${PdsTz_TARGET_OS:-$(GOSUMDB="$PdsTz_GOSUMDB" go env GOOS)}"
  PdsTz_TARGET_ARCH="${PdsTz_TARGET_ARCH:-$(GOSUMDB="$PdsTz_GOSUMDB" go env GOARCH)}"
  PdsTz_TARGETS="${PdsTz_TARGETS:-${PdsTz_TARGET_OS}/${PdsTz_TARGET_ARCH}}"
fi

if [ "${PdsTz_SKIP_FRONTEND:-0}" = "1" ]; then
  [ -d server/webui/dist ] || die_l "PdsTz_SKIP_FRONTEND=1 但 server/webui/dist 不存在" "PdsTz_SKIP_FRONTEND=1 but server/webui/dist does not exist"
else
  command -v npm >/dev/null 2>&1 || die_l "未检测到 npm（前端静态构建需要 Node.js/npm）" "npm not found (Node.js/npm is required for static frontend build)"
  command -v rsync >/dev/null 2>&1 || die_l "未检测到 rsync" "rsync not found"
  info_l "构建前端静态资源" "Building static frontend assets"
  if [ "${PdsTz_SKIP_NPM_CI:-0}" != "1" ]; then
    (cd web && npm ci)
  fi
  (cd web && npm run build:static)
  info_l "同步前端资源到 server/webui/dist" "Syncing frontend assets to server/webui/dist"
  mkdir -p server/webui/dist
  rsync -a --delete web/out/ server/webui/dist/
fi

compress_binary() {
  binary="$1"
  goos="$2"
  case "$PdsTz_COMPRESS" in
    0|off|false|none)
      info_l "跳过 UPX：$binary" "Skipping UPX: $binary"
      return 0
      ;;
    auto|required|true|1) ;;
    *) die_l "PdsTz_COMPRESS 必须是 off、auto 或 required" "PdsTz_COMPRESS must be off, auto, or required" ;;
  esac

  if ! command -v upx >/dev/null 2>&1; then
    if [ "$PdsTz_COMPRESS" = "required" ]; then
      die_l "PdsTz_COMPRESS=required 但未检测到 upx" "PdsTz_COMPRESS=required but upx was not found"
    fi
    warn_l "未检测到 upx，保留 linker 压缩结果：$binary" "upx not found; keeping linker-stripped binary: $binary"
    return 0
  fi

  before=$(wc -c < "$binary" | tr -d ' ')
  upx_args="$PdsTz_UPX_ARGS"
  [ "$goos" = "darwin" ] && upx_args="$upx_args --force-macos"
  # shellcheck disable=SC2086
  if ! upx $upx_args -- "$binary"; then
    if [ "$PdsTz_COMPRESS" = "required" ]; then
      die_l "UPX 压缩失败：$binary" "UPX compression failed: $binary"
    fi
    warn_l "UPX 不支持该目标格式，保留未压缩二进制：$binary" "UPX does not support this target; keeping uncompressed binary: $binary"
    return 0
  fi
  after=$(wc -c < "$binary" | tr -d ' ')
  ok_l "UPX 压缩完成：$binary (${before} -> ${after} bytes)" "UPX compression complete: $binary (${before} -> ${after} bytes)"
}

package_binary() {
  binary="$1"
  goos="$2"
  goarch="$3"
  package_name="pdstz-${PdsTz_BUILD_VERSION}-${goos}-${goarch}"
  package_root="${PdsTz_PACKAGE_DIR}/${package_name}"
  archive="${PdsTz_PACKAGE_DIR}/${package_name}.zip"

  command -v zip >/dev/null 2>&1 || die_l "打包需要 zip" "zip is required for packaging"
  rm -rf "$package_root" "$archive"
  mkdir -p "$package_root"
  cp "$binary" "$package_root/"
  # 守护启动脚本是正式入口：页面上的一键更新要靠它在进程退出后重新拉起，
  # 直接跑 pdstz 本体的话更新完就再也起不来了。按目标系统只带对应的那一份。
  if [ "$goos" = "windows" ]; then
    cp start.bat "$package_root/"
  else
    cp start.sh "$package_root/"
    chmod +x "$package_root/start.sh"
  fi
  cp -R skills "$package_root/"
  cp config.example.json "$package_root/"
  if [ -f README.md ]; then cp README.md "$package_root/"; fi
  (cd "$PdsTz_PACKAGE_DIR" && zip -q -r -9 "$(basename "$archive")" "$(basename "$package_root")")
  rm -rf "$package_root"
  ok_l "Release 压缩包：$archive" "Release archive: $archive"
}

build_target() {
  target="$1"
  case "$target" in
    */*) ;;
    *) die_l "无效目标：$target（必须是 OS/ARCH）" "Invalid target: $target (must be OS/ARCH)" ;;
  esac
  goos="${target%%/*}"
  goarch="${target##*/}"
  case "$goos" in
    linux|darwin|windows) ;;
    *) die_l "不支持的系统：$goos（支持 linux、darwin、windows）" "Unsupported OS: $goos (supported: linux, darwin, windows)" ;;
  esac

  binary_name="pdstz"
  [ "$goos" = "windows" ] && binary_name="pdstz.exe"
  if [ -n "${PdsTz_OUTPUT:-}" ] && [ "$PdsTz_RELEASE" != "1" ]; then
    output="$PdsTz_OUTPUT"
  else
    output="${PdsTz_OUTPUT_DIR}/pdstz-${goos}-${goarch}/${binary_name}"
  fi
  mkdir -p "$(dirname "$output")"

  info_l "编译 ${goos}/${goarch}，版本 ${PdsTz_BUILD_VERSION}" "Building ${goos}/${goarch}, version ${PdsTz_BUILD_VERSION}"
  GOSUMDB="$PdsTz_GOSUMDB" \
  CGO_ENABLED=0 \
  GOOS="$goos" \
  GOARCH="$goarch" \
  go build \
    -tags embedui \
    -trimpath \
    -ldflags "-s -w -buildid= -X main.version=${PdsTz_BUILD_VERSION}" \
    -o "$output" \
    ./cmd/pdstz

  compress_binary "$output" "$goos"
  if command -v file >/dev/null 2>&1; then file "$output"; fi
  if [ "$PdsTz_PACKAGE" = "1" ]; then package_binary "$output" "$goos" "$goarch"; fi
  ok_l "编译完成：$output" "Build complete: $output"
}

write_checksums() {
  [ "$PdsTz_PACKAGE" = "1" ] || return 0
  checksum_file="$PdsTz_PACKAGE_DIR/SHA256SUMS"
  if command -v sha256sum >/dev/null 2>&1; then
    (cd "$PdsTz_PACKAGE_DIR" && for archive in *.zip; do sha256sum "$archive"; done > "$(basename "$checksum_file")")
  elif command -v shasum >/dev/null 2>&1; then
    (cd "$PdsTz_PACKAGE_DIR" && for archive in *.zip; do shasum -a 256 "$archive"; done > "$(basename "$checksum_file")")
  else
    warn_l "未检测到 sha256sum 或 shasum，跳过 SHA256SUMS" "Neither sha256sum nor shasum found; skipping SHA256SUMS"
    return 0
  fi
  ok_l "校验文件：$checksum_file" "Checksums written: $checksum_file"
}

mkdir -p "$PdsTz_OUTPUT_DIR"
if [ "$PdsTz_PACKAGE" = "1" ]; then mkdir -p "$PdsTz_PACKAGE_DIR"; fi

old_ifs="$IFS"
IFS=','
read -r -a targets <<< "$PdsTz_TARGETS"
IFS="$old_ifs"
[ "${#targets[@]}" -gt 0 ] || die_l "PdsTz_TARGETS 不能为空" "PdsTz_TARGETS cannot be empty"
for target in "${targets[@]}"; do
  target="${target//[[:space:]]/}"
  [ -n "$target" ] || continue
  build_target "$target"
done

if [ "$PdsTz_PACKAGE" = "1" ]; then
  write_checksums
  info_l "Release 包已生成于：$PdsTz_PACKAGE_DIR" "Release archives generated in: $PdsTz_PACKAGE_DIR"
fi
