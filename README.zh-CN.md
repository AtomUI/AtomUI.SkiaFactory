<h1 align="center">
  <img src="docs/diagrams/skiafactory-banner.svg" width="100%" alt="AtomUI.SkiaFactory">
</h1>

<p align="center">
  <a href="README.md">English</a> · <strong>简体中文</strong>
  &nbsp; | &nbsp;
  <a href="#快速开始">快速开始</a> · <a href="#平台矩阵">平台矩阵</a> ·
  <a href="#接入平台开发包">开发包接入</a> · <a href="#vcpkg-二进制缓存">vcpkg</a> ·
  <a href="#参与开发">参与开发</a>
</p>

**AtomUI.SkiaFactory** 为原生应用和 Web 应用构建并验证 Skia 二进制依赖。
Skia 消费方统一维护 Graphite 和 Vulkan 补丁，SkiaFactory 按固定提交单向同步。

[总体架构设计](docs/architecture.md) · [关键模块设计](docs/module-design.md) · [GitHub Actions](docs/github-actions.md) · [补丁维护方案](docs/skia-patch-management.md)

| 项目需求 | 选择 | 包含内容 |
| --- | --- | --- |
| 为指定平台的应用接入 Skia | [平台开发包](#接入平台开发包) | Release 静态库、头文件、构建记录、许可证和最小绘制样例 |
| 为 vcpkg 工程恢复固定版本的依赖 | [二进制缓存](#vcpkg-二进制缓存) | 原生 vcpkg ZIP、缓存清单和软件物料清单（SBOM） |

## 快速开始

**[Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4)** · [manifest.json](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/manifest.json) · [SHA256SUMS](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/SHA256SUMS)

本次发行包含 13 个平台 SDK 和 5 个 vcpkg 缓存包，共用同一份 [Skia m148 · e7c90ecca9](https://github.com/google/skia/commit/e7c90ecca9444fe09598f1630ab7cee2c0ee027a) 源码。独立 SDK 使用 GN 配方，产品缓存由 vcpkg 端口应用消费方锁定的 22 项补丁。

1. 直接链接静态库时，点击[平台矩阵](#平台矩阵)中的 RID 下载 SDK。恢复产品依赖时，按配置选择 [vcpkg 缓存](#vcpkg-二进制缓存)。
2. 对照总清单核对目标、文件大小和 SHA-256。使用命令行安装时，按[安装指南](docs/consumption.md)固定标签和清单摘要。

## 平台矩阵

[交付矩阵](docs/developments/v1/deliverables.md)覆盖 **13 个归档、18 个构建目标**。
每个 RID 对应一个 `.tar.gz` 归档。iOS、tvOS 和 Mac Catalyst 的归档各含多个目标。

| 平台 | SDK 下载（RID） | 包内目标 | GPU 后端 |
| --- | --- | --- | --- |
| Linux | [`linux-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-linux-x64.tar.gz)、[`linux-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-linux-arm64.tar.gz) | x86_64 或 arm64 | Graphite / Vulkan |
| Windows | [`win-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-windows-x64.tar.gz)、[`win-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-windows-arm64.tar.gz) | x64 或 ARM64 | Graphite / Dawn |
| macOS | [`osx-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-macos-arm64.tar.gz)、[`osx-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-macos-x64.tar.gz) | arm64 或 x86_64 | Graphite / Metal |
| Android | [`android-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-android-arm64.tar.gz)、[`android-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-android-x64.tar.gz) | arm64-v8a 或 x86_64 | Graphite / Vulkan |
| iOS、tvOS | [`ios`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-ios.tar.gz)、[`tvos`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-tvos.tar.gz) | 真机 arm64<br>模拟器 arm64、x86_64 | Graphite / Metal |
| Mac Catalyst | [`maccatalyst`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-maccatalyst.tar.gz) | arm64 和 x86_64 | Graphite / Metal |
| WebAssembly | [`browser-wasm-emscripten-3.1.56`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-wasm-emscripten-3.1.56.tar.gz)<br>[`browser-wasm-emscripten-6.0.3`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-wasm-emscripten-6.0.3.tar.gz) | wasm32 | Ganesh / WebGL 2 |

所有原生目标均保留 CPU 光栅化。`features` 列出编入的功能。`verification` 为空表示没有随清单提供设备验证记录。Windows 的 D3D11 和 D3D12 分别验证。

## 使用 GitHub Actions 打包

在 [Platform packages](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/platform.yml) 点击 **Run workflow**。使用默认分支和 `mode=package`，GitHub Actions 负责编译、组包与上传，无需开发机运行构建或测试。

| 目的 | 工作流与输入 |
| --- | --- |
| 构建完整版本 | **Platform packages** 默认 `target=all`，同时构建 13 个 SDK 和 5 个缓存 |
| 构建平台组或单个架构 | `target=linux` 构建两个架构，`target=linux-x64` 只构建一个。Apple 多切片包始终保留全部切片 |
| 只构建某个缓存 | [vcpkg binary caches](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/cache.yml) 选择 `profile=linux-x64-tsan` |
| 仅预览或试构建 | `mode=plan` 列出输入与缺项。`mode=artifacts` 只上传 Actions 工件 |

**补包时沿用工厂提交和 `revision`。** 选择缺失项或重新选择 `all`，工作流跳过草稿中已有的包。成功的包可跨运行累计，全部 18 个归档核对通过后才公开统一的 Release。单包可以先从 Actions 工件下载。已发布版本保持原样，变更输入或替换内容须增加修订号。详见[补包与恢复](docs/github-actions.md#3-补包与恢复)。

## 接入平台开发包

1. 选定发行标签，从可信渠道取得并保存 `manifest.json` 的 SHA-256 摘要。下载前核对目标、最低系统版本、工具链和 ABI。即使同为 arm64，iOS 模拟器和 iPhone 真机也需要不同的库切片。
2. 对照清单校验归档大小和 SHA-256。解压后按随包 `README.md` 的说明，使用目标 SDK 运行 `examples/minimal/` 中的样例。
3. 桌面和 Android 工程将 `CMAKE_PREFIX_PATH` 指向解压后的包根目录。假设已有 CMake 目标 `app`，在定义该目标后添加以下两行。

```cmake
find_package(SkiaFactory CONFIG REQUIRED)
target_link_libraries(app PRIVATE SkiaFactory::skia)
```

导入目标会传递头文件搜索路径、公共宏和链接依赖。iOS、tvOS 和 Mac Catalyst 使用随包 Xcode 工程，选择运行目标后由 Xcode 匹配 XCFramework 切片。
Web 项目使用与归档匹配的 Emscripten 版本，在浏览器中运行 WebGL 2 样例。详见[接入步骤](docs/architecture.md#43-从下载到首次绘制)和[回退流程](docs/architecture.md#62-信任与故障处理)。

## vcpkg 二进制缓存

[`windows-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-windows-x64.tar.gz) · [`linux-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-linux-x64.tar.gz) · [`linux-x64-tsan`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-linux-x64-tsan.tar.gz) · [`macos-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-macos-arm64.tar.gz) · [`macos-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-macos-x64.tar.gz)

Linux x64 普通版和线程检查器（TSan）版分别打包。每种配置都要分别验证 Debug 和 Release。

Windows x64 缓存使用节点上最新的稳定版 Visual Studio，搭配 clang-cl 23.1.5。Intel Mac 缓存使用 Xcode 自带的 Apple Clang。工具链变化可能改变包 ABI。恢复前请比对 `manifest.json` 中的 `caches[profile].toolchain` 和 `skia_abi`。

按项目的[批准索引](docs/cache.md#2-组装发行与批准)选择版本和变体，在空安装目录中使用 `--only-binarycaching` 从只读缓存恢复。
缺包时恢复会停止。请按[缓存要求](docs/architecture.md#5-vcpkg-依赖缓存)核对 triplet、启用的功能和包 ABI。

## 参与开发

在仓库根目录用 **Python 3.10 或更高版本**运行以下只读命令。第一条校验台账，第二条查看 iOS 开发包的前置任务与验收点。

```sh
python3 -B tools/progress.py --check
python3 -B tools/progress.py --task PKG-IOS
```

- [工程原理规范](docs/engineering-standards.md)说明构建隔离、资源管理和交付检查。
- [工具链清单](manifests/toolchains.json)和[工具链准备指南](docs/engineering-standards.md#24-工具链选择与准备)说明如何选择和核验工具。构建产物应放在仓库外。
- [研发实施计划](docs/developments/v1/plan.md)和[仓库工作规范](AGENTS.md)说明任务分工与复核流程。实际进展见[任务台账](docs/developments/v1/progress.md)。
