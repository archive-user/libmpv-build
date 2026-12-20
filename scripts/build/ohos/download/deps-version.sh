#!/bin/bash

set -eu

# OpenHarmony SDK version
V_SDK=6.0-Release

# FFmpeg
V_MBEDTLS=3.6.4
V_DAV1D=1.5.1

# fontconfig
V_LIBXML2=v2.15.1

# libass
V_FRIBIDI=v1.0.16
V_FREETYPE=VER-2-13-3
V_HARFBUZZ=11.4.5
V_FONTCONFIG=2.17.1

# libplacebo
V_DOVI_TOOLS=2.3.1
V_LCMS=lcms2.17
V_SHADERC=v2025.4

# mpv
V_FFMPEG=n8.0
V_LIBASS=0.17.4
V_LIBPLACEBO=v7.351.0
V_LUA=5.2.4
# mpv 固定到原项目 (2026-06-02 快照) 验证过的提交, 不能直接用 feat-ohos-support 分支头:
# 2026-06-26 起的提交 (a19d8c2 "feat: support hwdec" 等) 依赖 FFmpeg 的
# AVOHCodecFrameDescriptor / AVOHCodecDeviceContext.output_mode / native_window_owned
# 以及 AV_OHCODEC_OUTPUT_MODE_SURFACE, 而上游 FFmpeg (master / release-8.0 / release-8.1)
# 的 libavutil/hwcontext_oh.h 只有 native_window 一个成员, 这些 API 只存在于私有分支,
# 直接拉分支头会报 "unknown type name 'AVOHCodecFrameDescriptor'".
V_MPV=9d8dc55248d7fa325a891c7f52520d6bb2ac92d8
