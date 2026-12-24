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

**AtomUI.SkiaFactory** 为原生应用和 Web 应用构建并验证 Skia 静态库。
部分 Skia 消费方依赖 Graphite 和 Vulkan 的定制行为。
[Skia 补丁维护方案](docs/skia-patch-management.md)说明如何追溯这些改动，以及升级 Skia 时如何验证它们。

> [!NOTE]
> **v1 正在开发中。** [任务台账](docs/developments/v1/progress.md)中的平台开发包和缓存配置均待验收。
> 现在可以在本地查看构建目标和包名。下文的接入示例需等相应版本通过验证并发布后使用。

| 项目需求 | 选择 | 包含内容 |
| --- | --- | --- |
| 为指定平台的应用接入 Skia | [平台开发包](#接入平台开发包) | Release 静态库、头文件、构建记录、许可证和最小绘制样例 |
| 为 vcpkg 工程恢复固定版本的依赖 | [二进制缓存](#vcpkg-二进制缓存) | 原生 vcpkg ZIP、缓存清单和软件物料清单（SBOM） |

## 快速开始

在[交付矩阵](docs/developments/v1/deliverables.md)中选择目标，用 **Python 3.10 或更高版本**在仓库根目录查询开发包的验收要求。下面以 Apple 芯片的 Mac 为例，命令只读，可离线运行。

```sh
python3 -B tools/progress.py --task PKG-MCA64
```

第一项验收点列出了归档名称。运行时标识（RID）`osx-arm64` 在文件名中对应 `macos-arm64`。
按[命名规则](docs/architecture.md#41-版本与文件布局)，示例标签 `m160-8545bf8ac9` 对应的文件名是
`skia-m160-8545bf8ac9-macos-arm64.tar.gz`。下载正式版本时，从该版本的 `manifest.json` 读取 `assets[RID].name`。

## 平台矩阵

[v1 交付计划](docs/developments/v1/deliverables.md)覆盖 **13 个归档、18 个构建目标**。
每个 RID 对应一个 `.tar.gz` 归档。iOS、tvOS 和 Mac Catalyst 的归档各含多个目标。

| 平台 | RID | 包内目标 | 计划采用的 GPU 后端 |
| --- | --- | --- | --- |
| Linux | `linux-x64`、`linux-arm64` | x86_64 或 arm64 | Graphite / Vulkan |
| Windows | `win-x64`、`win-arm64` | x64 或 ARM64 | Graphite / Dawn |
| macOS | `osx-arm64`、`osx-x64` | arm64 或 x86_64 | Graphite / Metal |
| Android | `android-arm64`、`android-x64` | arm64-v8a 或 x86_64 | Graphite / Vulkan |
| iOS、tvOS | `ios`、`tvos` | 真机 arm64<br>模拟器 arm64、x86_64 | Graphite / Metal |
| Mac Catalyst | `maccatalyst` | arm64 和 x86_64 | Graphite / Metal |
| WebAssembly | `browser-wasm-emscripten-3.1.56`<br>`browser-wasm-emscripten-6.0.3` | wasm32 | Ganesh / WebGL 2 |

所有原生目标都计划保留 CPU 光栅化。发行清单中的 `features` 列出编入的功能，
`verification` 记录各目标和后端的绘制及像素读回结果。Windows 上的 D3D11 和 D3D12 分别验证。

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

缓存按使用方锁定的配方独立发行。计划覆盖 Windows x64、Linux x64、Linux x64 线程检查器（TSan）版、
macOS arm64 和 macOS x64 共五种配置。每种配置都要分别验证 Debug 和 Release。

按项目批准的索引选择版本和变体，在空安装目录中使用 `--only-binarycaching` 从只读缓存恢复。
缺包时恢复会停止。请按[缓存要求](docs/architecture.md#5-vcpkg-依赖缓存)核对 triplet、启用的功能和包 ABI。

## 参与开发

在仓库根目录用 **Python 3.10 或更高版本**运行以下只读命令。第一条校验台账，第二条查看 iOS 开发包的前置任务与验收点。

```sh
python3 -B tools/progress.py --check
python3 -B tools/progress.py --task PKG-IOS
```

- [架构设计](docs/architecture.md)和[工程原理规范](docs/engineering-standards.md)说明构建隔离、开发包内容和发布条件。
- [工具链清单](manifests/toolchains.json)和[工具链准备指南](docs/engineering-standards.md#24-工具链选择与准备)说明如何选择和核验工具。构建产物应放在仓库外。
- [研发实施计划](docs/developments/v1/plan.md)和[仓库工作规范](AGENTS.md)说明任务分工与复核流程。
