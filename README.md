# libmpv-build

统一的 libmpv 多平台构建框架，服务于 [media-kit](https://github.com/archive-user/media-kit)。

## 完全自包含

本项目**不依赖**任何外部 archive-user 构建项目。5 个平台的构建脚本已全部内嵌到
`scripts/build/<platform>/`，构建时直接从上游（mpv/ffmpeg 等）拉取源码。

来源参考（仅作参考，运行时不依赖）：
- `libmpv-android-video-build` → `scripts/build/android/`
- `libmpv-darwin-build` → `scripts/build/darwin/`
- `libmpv-linux-build` → `scripts/build/linux/`
- `mpv-winbuild` → `scripts/build/windows/`
- `libmpv-ohos-build` → `scripts/build/ohos/`

## 目标

- **可复现**：所有上游依赖锁定到不可变 commit / sha256（`config/manifest.yaml`）
- **可检测**：定时检查上游改动，先验证再升级
- **统一管理**：一个地方定义 flavor / variant / 产物命名
- **独立构建**：clone 本仓库即可构建全部平台，无需 submodule 或外部项目

## 架构

```
config/
  manifest.yaml      依赖版本与校验和 (唯一事实源)
  flavors.yaml       功能档位与产物命名规则
  platforms.yaml     平台 → 内嵌脚本目录 / 工具链 / 产物路径

scripts/
  configlib.py       配置加载与策略校验
  fetch.py           按 manifest 拉取并校验依赖 (审计用途)
  apply_patches.py   分层补丁应用
  build.py           调用内嵌构建脚本并收集产物
  package.py         统一命名 + sha256 清单
  upgrade_check.py   上游变更检测

scripts/build/       内嵌的 5 个平台构建脚本 (完全自包含)
  android/  darwin/  linux/  windows/  ohos/

.github/workflows/   build / upgrade-check / validate
```

## 快速开始

### GitHub Actions（推荐）

在 Actions 页运行 **Build libmpv**，选择平台 / variant / flavor / 架构。
勾选 `publish_release` 会把产物发布到同名 tag 的 Release。

### 本地

```bash
# 1. 校验配置
python scripts/configlib.py validate

# 2. 查看某平台的构建命令（dry-run）
python scripts/build.py --platform android --flavor default --dry-run

# 3. 审计依赖（可选，验证 manifest 可拉取）
python scripts/fetch.py --platform android --flavor default --dry-run

# 4. 实际构建（需对应平台工具链）
python scripts/build.py --platform android --flavor default

# 5. 打包
python scripts/package.py --format aar --os android --arch arm64-v8a \
  --variant video --flavor default --version v0.0.1 --input .build-staging
```

## 功能档位

| flavor | 许可 | 可商用 | 说明 |
|---|---|---|---|
| `default` | LGPL-2.1 | 是 | 基础解码 |
| `full` | LGPL-2.1 | 是 | 含 uchardet / libpng |
| `encodersgpl` | GPL-2.1 | 否 | 含 libx264 / libvpx / libvorbis |

variant 关系：`audio ⊂ video`；flavor 关系：`default ⊂ full ⊂ encodersgpl`。

产物命名：

```
libmpv-{format}_{version}_{os}-{arch}-{variant}-{flavor}.{ext}
例: libmpv-libs_v0.0.1_macos-universal-video-default.tar.gz
```

## 上游防护机制

1. **依赖层**：`manifest.yaml` 中每个依赖锁定到 commit / sha256，
   `fetch.py` 校验失败立即中断。
2. **构建脚本层**：构建脚本已内嵌，不受外部项目改动影响。
3. **升级层**：`upgrade-check.yml` 定期检查上游是否有新提交，人工确认后
   更新 manifest；合并前必须过 `validate.yml`。
4. **补丁层**：内嵌脚本自带 patch 目录，构建时自动应用。

## 已知限制

- **meson 必须 >= 1.3.0**：mpv / libplacebo 主线的 `meson.build` 已声明
  `meson_version: '>=1.3.0'`，而 Ubuntu 22.04 的 apt 只有 0.61.2（直接使用会报
  `Meson version is 0.61.2 but project requires >=1.3.0`）。因此 Android / Linux /
  OHOS 三个 job 一律用 `pip install --upgrade meson`（与各原项目
  `pip3 install meson` 的做法一致），**不要**再从 apt 安装 meson。
- **Linux 需 `libbsd-dev`**：`use-sndio-master` 拉到的 sndio master 在 Linux 上
  `configure` 硬编码 `libbsd=yes`（不做探测），编译必然 `#include <bsd/bsd.h>`，
  因此 apt 列表必须包含 `libbsd-dev`（原项目列表里漏了这项）。
- **OHOS 的 mpv 固定在 `9d8dc55`**：mpv 的 `feat-ohos-support` 分支在 2026-06-26 之后
  （`a19d8c2 feat: support hwdec` 起）依赖 FFmpeg 的 `AVOHCodecFrameDescriptor` /
  `AVOHCodecDeviceContext.output_mode` / `native_window_owned` 与
  `AV_OHCODEC_OUTPUT_MODE_SURFACE`，而上游 FFmpeg（master / release-8.0 / release-8.1）的
  `libavutil/hwcontext_oh.h` 只有 `native_window` 一个成员，这些 API 只存在于私有分支。
  因此 OHOS 固定到原项目快照（2026-06-02）验证过的提交，见
  `scripts/build/ohos/download/deps-version.sh`。
- `libmpv-linux-build` 上游处于 Developing 状态，内嵌的 `external/build`
  是其实际入口，构建能力取决于该脚本完整度。
- Windows 构建使用上游 `shinchiro/mpv-winbuild-cmake` 作为交叉编译工具链
  （相当于编译器依赖，非 archive-user 项目）。
- darwin 使用 Nix 全静态构建。因 Nix 无法自动下载 Xcode，CI 中复用了原项目
  验证过的方法：把 `macos-15` runner 预装的 `Xcode_16.1.0.app` 用 `cp -a` +
  sqlite 注册进 Nix store（`xcode.nix` 的 `outputHash` 与注册 hash 一致）。
  这样产出全静态自包含库，适合 media-kit 分发。
- CI 的 `target_os=auto` 对 darwin 会一次构建三个目标（macOS / iOS /
  iOSSimulator），分别打包；显式指定某个系统时只构建该目标。
- media-kit 当前没有 ohos libs 包，OHOS 产物需后续接入。
