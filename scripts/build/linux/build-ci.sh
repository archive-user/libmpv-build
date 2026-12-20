#!/bin/bash
# Linux 构建 (对齐原项目 libmpv-linux-build/.github/workflows/build.yaml)
#
# 原项目的 CI 流程:
#   1. 写 ffmpeg_options / mpv_options
#   2. 跑 use-*-master 脚本 (记录各依赖要用的分支)
#   3. ./update  按记录的分支拉取源码
#   4. ./clean
#   5. ./build -j$(nproc)
#   6. 收集 libmpv.so.2 与头文件
#
# 本脚本需在 external/ 目录下执行.

set -euo pipefail

STAGING_DIR="${STAGING_DIR:-$PWD/../out}"
JOBS="${JOBS:-$(nproc)}"

echo "=== Linux build (jobs=$JOBS) ==="

# --- 1. ffmpeg 选项: 只启用需要的编解码器, 大幅缩短编译时间 ----------------
cat > ffmpeg_options <<'EOF'
--enable-small
--enable-libass
--disable-bzlib
--disable-outdevs
--disable-filters
--disable-muxers
--disable-encoders
--disable-decoders
--disable-demuxers
--disable-protocols
--enable-decoder=*sub*,movtext,*web*,aac*,ac3*,eac3*,alac*,ape,ass,av1*,ccaption,cfhd,cook,dca,dnxhd,exr,truehd,*yuv*,flv,flac,gif,h26[3-4]*,hevc*,hap,mp[1-3]*,prores,*[mj]peg*,mlp,mpl2,nellymoser,opus,pcm*,qtrle,*png*,tiff,rawvideo,rv*,sami,srt,ssa,v210*,vc1*,vorbis,vp[6-9]*,wm*,wrapped_avframe
--enable-demuxer=*sub*,*ac3,*ac,*avs*,*[mj]peg*,*vc*,*web*,au,ape,ass,av[1i],concat,dnxhd,dts*,*dash*,*flv,gif,hls,h264,kux,matroska,mov,mp3,mxf,obu,ogg,pcm*,rawvideo,rt*p,spdif,srt,v210*,wav,*pipe,image2
--enable-encoder=*_at,aac,gif,h26[3-4]*,av1*,hevc*,mjpeg*,*png,opus,pcm*,prores*,rawvideo,spdif,speedhq,*jpeg,*png,vp[8-9]*,wrapped_avframe
--enable-muxer=*jpeg,fifo,flv,gif,hls,h264,hevc,image2,mov,mp4,mpegts,matroska,null,pcm*,rawvideo,rt*,spdif,*pipe,*segment,webm,wav
--enable-protocol=cache,concat*,crypto*,data,fd,*file,ftp,h*,i*,pipe,rt*,s*,t*,u*
--enable-filter=*null*,afade,*fifo,*format,*resample,aeval,atempo,pan,crop,eq*,framerate,hw*,loudnorm,scale,volume,yadif*
EOF

# --- 2. mpv 选项: 只构建 libmpv, 不构建 cplayer -----------------------------
# 注意: mpv_options 的每一行都会被 mpv-config 当作 meson 参数透传, 不能写注释.
# manpage 对 libmpv 分发无用; 且新版 docutils 的 rst2man 不认 --output
# (报 "ambiguous option: --output"), 故直接关掉, 避免依赖 docutils 版本.
# sndio 在 Linux 上硬编码 USE_LIBBSD, 静态库引用 strlcpy/arc4random_buf;
# libbsd.a 的 getentropy 又引用 libmd 的 SHA512*. 两者都用 -l:xxx.a 静态链接,
# 不增加 libbsd.so/libmd.so 运行依赖.
# 注意: -Dc_link_args 是覆盖默认值(原本含 -lstdc++), 必须把 -lstdc++ 一起写回,
# 否则 libplacebo/libuchardet 的 C++ 符号会全部 undefined.
# 用 Python list 字面量传值, 避免 meson 对数组选项按逗号拆分.
cat > mpv_options <<'EOF'
-Dlibmpv=true
-Duchardet=enabled
-Dsndio=enabled
-Dcaca=disabled
-Djpeg=disabled
-Dlibbluray=disabled
-Dsixel=disabled
-Dmanpage-build=disabled
-Dc_link_args=['-lstdc++','-l:libbsd.a','-l:libmd.a']
EOF

# --- 3. 选择各依赖的版本 ----------------------------------------------------
# 跳过 self-update: 避免构建时被上游仓库改动影响 (保证可复现)
./use-sndio-master
./use-bzip2-master
./use-libxpresent-master
./use-uchardet-master
./use-rubberband-master
./use-ffmpeg-master
./use-libass-master
./use-libplacebo-master
./use-mpv-release

# --- 4. 拉取源码 ------------------------------------------------------------
./update --skip-selfupdate

# --- 5. 清理并编译 ----------------------------------------------------------
./clean
./build "-j${JOBS}"

# --- 6. 收集产物 ------------------------------------------------------------
mkdir -p "$STAGING_DIR"
if [ -f mpv/build/libmpv.so.2 ]; then
  # libmpv.so.2 是指向 libmpv.so.2.6.0 的符号链接; 必须解引用, 否则打包进去的是悬空链接
  # (原项目用 zip libmpv.so.2 也会跟随链接存真实内容)
  cp -aL mpv/build/libmpv.so.2 "$STAGING_DIR/"
fi
if [ -d mpv/build/include ]; then
  mkdir -p "$STAGING_DIR/include"
  cp -a mpv/build/include/mpv "$STAGING_DIR/include/" 2>/dev/null || true
fi

echo "=== Linux build done ==="
ls -la "$STAGING_DIR"
