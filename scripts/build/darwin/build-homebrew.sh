#!/bin/bash
# Darwin 构建 (Homebrew + 官方 meson, 绕开 Nix/Xcode 下载问题)
#
# 用系统 Xcode 的 clang + Homebrew 依赖直接编译 mpv 的 libmpv.dylib.
# 参数通过环境变量传入:
#   MPV_VERSION   mpv 版本 tag (默认 v0.40.0)
#   DARWIN_ARCH   目标架构 arm64 / x86_64 (默认 arm64)
#   DARWIN_VARIANT audio / video (默认 video)
#   DARWIN_FLAVOR  default / full / encodersgpl (默认 default)
#   OUT_DIR       产物输出目录
#   DEST_DIR      依赖 dylib 收集目录 (随 libmpv 一起分发)

set -euo pipefail

MPV_VERSION="${MPV_VERSION:-v0.40.0}"
DARWIN_ARCH="${DARWIN_ARCH:-arm64}"
DARWIN_VARIANT="${DARWIN_VARIANT:-video}"
DARWIN_FLAVOR="${DARWIN_FLAVOR:-default}"
OUT_DIR="${OUT_DIR:-$PWD/out}"
DEST_DIR="${DEST_DIR:-$PWD/deps-dist}"

MPV_SRC="$PWD/mpv-src"
BUILD_DIR="$PWD/mpv-build"

echo "=== Darwin build config ==="
echo "mpv=$MPV_VERSION arch=$DARWIN_ARCH variant=$DARWIN_VARIANT flavor=$DARWIN_FLAVOR"
echo "out=$OUT_DIR deps=$DEST_DIR"

mkdir -p "$OUT_DIR" "$DEST_DIR"

# --- 1. 下载 mpv 源码 ---------------------------------------------------
if [ ! -d "$MPV_SRC/.git" ]; then
  rm -rf "$MPV_SRC"
  echo "Downloading mpv $MPV_VERSION ..."
  git -c advice.detachedHead=false clone -q --depth 1 -b "$MPV_VERSION" \
    https://github.com/mpv-player/mpv.git "$MPV_SRC"
fi

# --- 2. 检查 Homebrew 依赖 ---------------------------------------------
# 关键依赖 (meson 会自动通过 pkg-config 找到)
BREW_PKGS="ffmpeg libass lua"
if [ "$DARWIN_VARIANT" = "video" ]; then
  BREW_PKGS="$BREW_PKGS libplacebo dav1d fribidi freetype harfbuzz uchardet"
fi

for p in $BREW_PKGS; do
  if ! brew list "$p" >/dev/null 2>&1; then
    echo "Missing brew package: $p"
    echo "Please install: brew install $p"
    exit 1
  fi
done

# --- 3. meson 参数 -----------------------------------------------------
# mpv 0.40: libass/libplacebo 自动检测 (无开关), docs 选项不存在.
# 依赖由 Homebrew 提供, meson 通过 pkg-config 自动找到.
MESON_ARGS=(
  "-Dlibmpv=true"
  "-Dcplayer=false"
  "-Dgpl=false"
  "-Dbuild-date=false"
  "-Dmanpage-build=disabled"
  "-Dlua=enabled"
  "-Duchardet=disabled"
  "-Dvulkan=disabled"
  "-Djpeg=disabled"
  "-Dzlib=disabled"
)

if [ "$DARWIN_VARIANT" = "video" ]; then
  MESON_ARGS=(
    "-Dlibmpv=true"
    "-Dcplayer=false"
    "-Dgpl=false"
    "-Dbuild-date=false"
    "-Dmanpage-build=disabled"
    "-Dlua=enabled"
    "-Duchardet=enabled"
    "-Dvulkan=disabled"
    "-Djpeg=enabled"
    "-Dzlib=enabled"
  )
fi

# encodersgpl 启用 GPL (Homebrew ffmpeg 通常已带 GPL 编码器)
if [ "$DARWIN_FLAVOR" = "encodersgpl" ]; then
  NEW_ARGS=()
  for arg in "${MESON_ARGS[@]}"; do
    if [ "$arg" = "-Dgpl=false" ]; then
      NEW_ARGS+=("-Dgpl=true")
    else
      NEW_ARGS+=("$arg")
    fi
  done
  MESON_ARGS=("${NEW_ARGS[@]}")
fi

# --- 4. 配置 + 编译 ----------------------------------------------------
echo "Configuring meson ..."
rm -rf "$BUILD_DIR"
meson setup "$BUILD_DIR" "$MPV_SRC" "${MESON_ARGS[@]}"

echo "Building libmpv ..."
meson compile -C "$BUILD_DIR"

# --- 5. 收集 libmpv.dylib ----------------------------------------------
echo "Collecting libmpv.dylib ..."
find "$BUILD_DIR" -name 'libmpv*.dylib' -type f -o -name 'libmpv*.dylib' -type l | while read -r f; do
  cp -a "$f" "$OUT_DIR/" 2>/dev/null || true
done

# 处理符号链接
find "$BUILD_DIR" -name 'libmpv*.dylib*' -exec cp -a {} "$OUT_DIR/" \; 2>/dev/null || true

# --- 6. 打包依赖 dylib (分发携带) --------------------------------------
echo "Collecting Homebrew dependency dylibs ..."
for lib in libavcodec libavformat libavutil libswscale libswresample libavfilter libass; do
  for prefix in "$(brew --prefix)/lib" "$(brew --prefix ffmpeg)/lib"; do
    find "$prefix" -maxdepth 1 -name "${lib}*.dylib" -exec cp -a {} "$DEST_DIR/" \; 2>/dev/null || true
  done
done

echo "=== Darwin build done ==="
ls -la "$OUT_DIR"
ls -la "$DEST_DIR"
