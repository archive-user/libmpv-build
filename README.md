# libmpv-build

统一的 libmpv 多平台构建框架，服务于 [media-kit](https://github.com/archive-user/media-kit)。

## 目标

把分散在 5 个仓库中的 libmpv 构建能力，收敛为一套可复现、可审计、统一命名的构建流程：

- **可复现**：所有依赖与 vendor 构建脚本锁定到不可变 commit / sha256
- **可检测**：定时检查上游改动，先验证再升级
- **可回滚**：失败时沿用上一份成功的 manifest
- **统一管理**：一个地方定义 flavor / variant / 产物命名

## 架构

```
config/manifest.yaml    依赖版本与校验和 (唯一事实源)
config/flavors.yaml     功能档位与产物命名规则
config/platforms.yaml   平台 → vendor 脚本 / runner / 产物路径

scripts/configlib.py      配置加载与策略校验
scripts/fetch.py          按 manifest 拉取并校验依赖
scripts/apply_patches.py  分层补丁应用
scripts/build.py          调用 vendor 脚本并收集产物
scripts/package.py        统一命名 + sha256 清单
scripts/upgrade_check.py  上游变更检测

patches/                  common → dep → platform 三层补丁目录
vendors/                  5 个现有构建项目 (git submodule)
.github/workflows/        build / upgrade-check / validate
```

## 快速开始

### 本地

```bash
# 1. 初始化 vendor 项目
git submodule update --init --recursive

# 2. 校验配置
python scripts/configlib.py validate

# 3. 拉取依赖（先 dry-run 看计划）
python scripts/fetch.py --platform android --flavor default --dry-run
python scripts/fetch.py --platform android --flavor default

# 4. 构建
python scripts/build.py --platform android --flavor default --arch arm64-v8a

# 5. 打包
python scripts/package.py --format aar --os android --arch arm64-v8a \
  --variant video --flavor default --version v0.0.1 --input .build-staging
```

### GitHub Actions

在 Actions 页运行 **Build libmpv**，选择平台 / variant / flavor / 架构。
勾选 `publish_release` 会把产物发布到同名 tag 的 Release。

定时构建：`schedule` 每周一 02:00 UTC 触发，用于持续验证配置仍然可用。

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

1. **依赖层**：`manifest.yaml` 中每个依赖按平台锁定到 commit 或 sha256，
   `fetch.py` 在 checkout / 下载后校验，不一致立即失败。
2. **构建脚本层**：`platforms.yaml` 中锁定 5 个 vendor 项目的 commit，
   CI  checkout 到固定 ref，避免 vendor 改动破坏构建。
3. **升级层**：`upgrade-check.yml` 每天检查上游，把 pending 的浮动引用解析为
   commit 并创建 PR；PR 合并前必须过 `validate.yml`。
4. **补丁层**：`patches/` 按 `common → 依赖 → 平台` 分层，确保同一补丁在
   多个平台复用且应用顺序确定。

## 已知限制

- `manifest.yaml` 中所有依赖均已锁定到不可变 commit / sha256；`validate`
  零告警。新增依赖时若暂无法锁定，可标记 `pin_status: pending`，CI 会告警
  但不阻塞，随后运行 `upgrade_check.py --mode deps --pin` 自动补全。
- `libmpv-linux-build` 上游仍处于 Developing 状态，本框架提供统一入口，
  实际构建能力需补齐该仓库。
- darwin 使用 Nix，GitHub 托管的 macOS runner 需要安装 Nix，构建较慢；
  生产环境建议自托管 runner 或按需裁剪 target。
- media-kit 当前没有 ohos libs 包，OHOS 产物需后续接入。
