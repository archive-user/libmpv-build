#!/bin/bash

set -eu

ROOT_DIR=$(cd $(dirname "$0")/..; pwd)

. $ROOT_DIR/download/deps-version.sh

pushd $ROOT_DIR/libmpv

# mbedtls
if [ ! -d mbedtls ]; then
  echo "Downloading mbedtls..."
	mkdir mbedtls
	curl -fsSL https://github.com/Mbed-TLS/mbedtls/releases/download/mbedtls-$V_MBEDTLS/mbedtls-$V_MBEDTLS.tar.bz2 > mbedtls.tar.bz2
  tar -C mbedtls --strip-components=1 -jxf mbedtls.tar.bz2
  rm mbedtls.tar.bz2
else
  echo "mbedtls already exists, skipping."
fi

# dav1d
if [ ! -d dav1d ]; then
  echo "Downloading dav1d..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_DAV1D https://code.videolan.org/videolan/dav1d.git dav1d > /dev/null
else
  echo "dav1d already exists, skipping."
fi

# libxml2
if [ ! -d libxml2 ]; then
  echo "Downloading libxml2..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_LIBXML2 --recursive https://gitlab.gnome.org/GNOME/libxml2.git libxml2 > /dev/null
else
  echo "libxml2 already exists, skipping."
fi

# fribidi
if [ ! -d fribidi ]; then
  echo "Downloading fribidi..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_FRIBIDI https://github.com/fribidi/fribidi.git fribidi > /dev/null
else
  echo "fribidi already exists, skipping."
fi

# freetype
if [ ! -d freetype ]; then
  echo "Downloading freetype..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_FREETYPE https://gitlab.freedesktop.org/freetype/freetype.git freetype > /dev/null
else
  echo "freetype already exists, skipping."
fi

# harfbuzz
if [ ! -d harfbuzz ]; then
  echo "Downloading harfbuzz..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_HARFBUZZ https://github.com/harfbuzz/harfbuzz.git harfbuzz > /dev/null
else
  echo "harfbuzz already exists, skipping."
fi

# fontconfig
if [ ! -d fontconfig ]; then
  echo "Downloading fontconfig..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_FONTCONFIG https://gitlab.freedesktop.org/fontconfig/fontconfig.git fontconfig > /dev/null
else
  echo "fontconfig already exists, skipping."
fi

# dovi_tools
if [ ! -d dovi_tools ]; then
  echo "Downloading dovi_tools..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_DOVI_TOOLS https://github.com/quietvoid/dovi_tool.git dovi_tools > /dev/null
else
  echo "dovi_tools already exists, skipping."
fi

# lcms
if [ ! -d lcms ]; then
  echo "Downloading lcms..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_LCMS https://github.com/mm2/Little-CMS.git lcms > /dev/null
else
  echo "lcms already exists, skipping."
fi

# shaderc
if [ ! -d shaderc ]; then
  echo "Downloading shaderc..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_SHADERC https://github.com/google/shaderc.git shaderc > /dev/null
  cd shaderc
  ./utils/git-sync-deps > /dev/null
  cd ..
else
  echo "shaderc already exists, skipping."
fi

# ffmpeg
if [ ! -d ffmpeg ]; then
  echo "Downloading ffmpeg..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_FFMPEG https://github.com/FFmpeg/FFmpeg.git ffmpeg > /dev/null
else
  echo "ffmpeg already exists, skipping."
fi

# libass
if [ ! -d libass ]; then
  echo "Downloading libass..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_LIBASS https://github.com/libass/libass.git libass > /dev/null
else
  echo "libass already exists, skipping."
fi

# libplacebo
if [ ! -d libplacebo ]; then
  echo "Downloading libplacebo..."
  git -c advice.detachedHead=false clone -q --depth 1 -b $V_LIBPLACEBO --recursive https://code.videolan.org/videolan/libplacebo.git libplacebo > /dev/null
else
  echo "libplacebo already exists, skipping."
fi

# lua
if [ ! -d lua ]; then
  echo "Downloading lua..."
  mkdir lua
  curl -fsSL https://www.lua.org/ftp/lua-$V_LUA.tar.gz > lua.tar.gz
  tar -C lua --strip-components=1 -zxf lua.tar.gz
  rm lua.tar.gz
else
  echo "lua already exists, skipping."
fi

# mpv
if [ ! -d mpv ]; then
  echo "Downloading mpv..."
  if echo "$V_MPV" | grep -Eq '^[0-9a-f]{40}$'; then
    # V_MPV 固定为具体 commit 时不能用 clone -b, 改为 init + fetch 该 commit
    mkdir mpv
    git -C mpv init -q
    git -C mpv remote add origin https://github.com/ErBWs/mpv.git
    # 优先按 SHA 直接 fetch; 若服务端不允许 unadvertised object, 回退到拉分支再 checkout
    if ! git -C mpv fetch -q --depth 1 origin "$V_MPV"; then
      git -C mpv fetch -q --depth 50 origin feat-ohos-support
    fi
    git -c advice.detachedHead=false -C mpv checkout -q "$V_MPV"
  else
    git -c advice.detachedHead=false clone -q --depth 1 -b $V_MPV https://github.com/ErBWs/mpv.git mpv > /dev/null
  fi
else
  echo "mpv already exists, skipping."
fi

popd
