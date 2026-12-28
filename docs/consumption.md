# 使用 Skia 预编译包

从 **[Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4)** 下载平台 SDK 或 [vcpkg 缓存](cache.md)。本页的 Linux x64 示例固定使用该版的标签和清单摘要。

## 选包与校验

1. 下载 [manifest.json](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/manifest.json) 和 [SHA256SUMS](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/SHA256SUMS)。本版总清单的 SHA-256 为 `3dfb261916f953cf71e4a5a2048911d8666ab0639310b5cbfb747948875ca111`。自动化安装时固定版本和可信清单摘要。
2. 在发行页下载表选择平台与架构，打开总清单核对 RID、真机或模拟器、最低系统版本、工具链与 ABI。以 `manifest.json` 的 `assets[RID].name` 确定附件名。比如 `osx-arm64` 匹配文件名中的 `macos-arm64`。需要 Intel 库时选择 `osx-x64`，不能只更改归档名称。
3. 手动下载时，先将归档大小与 `assets[RID].size` 比较，再核对其 SHA-256。在 Linux 可对指定归档运行 `sha256sum "<归档文件>"`，在 macOS 使用 `shasum -a 256 "<归档文件>"`，在 PowerShell 使用 `Get-FileHash -Algorithm SHA256 "<归档文件>"`。同时核对可信清单的摘要，校验值不符时重新获取准确的附件。
4. 阅读 `features` 确认编入能力，再查看 `verification` 中对应目标、检查项、后端和结论。只有该目标实际通过的检查才能作为运行依据。包内 `build-info.json` 的 `build` 说明产物的编译方式，`usage` 描述消费方的必要参数和依赖。

## 命令行安装和回退

安装工具需要 Python 3.12 和 `schemas/requirements.txt` 中的依赖。在仓库根目录使用 `python -m pip install -r schemas/requirements.txt` 准备独立 Python 环境。手动安装可按上一节校验归档后在仓库外解压。

通用命令中的尖括号表示需要替换的参数。

```sh
python -m tools.download --base-url "<发行下载基础地址>" --tag "<固定标签>" --rid "<RID>" --manifest-sha256 "<可信清单摘要>" --root "<仓库外安装根>"
```

以下示例安装 [`linux-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-linux-x64.tar.gz) 开发包。

```sh
python -m tools.download \
  --base-url https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download \
  --tag m148-e7c90ecca9-r4 \
  --rid linux-x64 \
  --manifest-sha256 3dfb261916f953cf71e4a5a2048911d8666ab0639310b5cbfb747948875ca111 \
  --root "$HOME/.cache/skiafactory"
```

基础地址以 `/releases/download` 结尾，安装根位于构建器源码之外。成功后工具输出完整包目录，包根包含 `README.md`、`build-info.json` 和 `examples/minimal/`。如果装过旧版，使用旧版的固定标签和可信摘要再次执行同一命令即可切回，已有缓存时可追加 `--offline`。离线缺件时，现用版本继续可读，待能联网后再执行固定版本的安装命令。

摘要不符或附件缺失时，停止使用该次下载，核对标签、RID、基础地址和可信清单。不要把新清单摘要附给旧标签，也不要把其他平台的文件复制到已安装目录。

## 从包根运行样例

| 目标 | 选择条件 | 首次接入 |
| --- | --- | --- |
| Windows、Linux、macOS | 使用与清单目标架构、CRT、标准库及最低系统匹配的工具链 | 从包根按 README 构建 CMake 样例 |
| Android | 使用对应 API 级别以及 `arm64-v8a` 或 `x86_64` 的 NDK 工具链 | 由 README 指定 Android 工具链、ABI 和目标设备。将样例部署至匹配环境执行 |
| iOS、tvOS、Mac Catalyst | 选择相应系统、真机或模拟器及架构 | 在 Xcode 打开 `examples/minimal/` 内工程，选择目标。XCFramework 自动选片，真机签名按随包 README 配置 |
| WebAssembly | SDK 10.0.100 版本带使用 Emscripten 3.1.56，SDK 11.0.100 版本带使用 Emscripten 6.0.3 | 核实编译器实际版本后，在样例目录执行 `build.sh`，按 README 用本地服务打开生成页面，检查 WebGL 2 绘制 |

对于桌面平台，可从已解压包根执行以下命令。编译器与目标匹配，终端可以调用 CMake 和相应构建器。以 README 记录的运行输出或图像核对结果。

```sh
cmake -S "examples/minimal" -B "example build" -DCMAKE_BUILD_TYPE=Release
cmake --build "example build" --config Release
ctest --test-dir "example build" -C Release --output-on-failure
```

将包用于自己的 CMake 工程时，把 `CMAKE_PREFIX_PATH` 指向解压目录，使用导入目标继承头文件路径、宏与链接要求。平台系统库或 SDK 的外部前置条件仍按该包的 `usage` 和 README 准备。

```cmake
find_package(SkiaFactory CONFIG REQUIRED)
target_link_libraries(app PRIVATE SkiaFactory::skia)
```

架构、目标系统或 Emscripten 版本不匹配时，改用下载表所示的正确归档和工具链。切换后使用新构建目录，避免已有 CMake 缓存继续选择旧库。

## m148 各平台样例

- **Windows** 使用实际目标的 MSVC 开发环境和静态 Release CRT（`/MT`）。CMake 样例把 `resources/icudtl.dat` 复制到程序目录。应用分发时也要携带该文件。
- **macOS** 按包选择 `CMAKE_OSX_ARCHITECTURES=arm64` 或 `x86_64`。桌面 CMake 样例会核对蓝色背景和绿色前景像素。
- **iOS、tvOS、Mac Catalyst** 在 `examples/minimal/` 打开 `Drawing.xcodeproj`。选择与归档匹配的设备、模拟器或 Catalyst 运行目标。真机需选择签名团队。工程引用随包静态 XCFramework，不依赖构建机路径。
- **WebAssembly** 在匹配的 Emscripten 环境中进入 `examples/minimal/`，执行 `bash build.sh`，通过 HTTP 访问 `index.html`。样例检查 setjmp、异常处理、Skia Ganesh 的 WebGL 2 绘制和红色像素读回。3.1.56 使用旧版异常指令，6.0.3 使用标准异常指令。两者不能混合链接。使用 .NET 10 的 3.1.56 工具包时，按 `build.sh` 一同编译 `workload_sjlj.c`。它补齐[该工作负载缺少的两个 setjmp 入口](https://github.com/dotnet/runtime/issues/129266)，只用于此版本。

迁移已有工程时，将下载地址和清单摘要一起更新到 [Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4)。重新核对最低系统、工具链和 ABI，使用同一份 m148 归档内的头文件及静态库重新构建。缓存批准索引还需固定[版本总清单摘要](cache.md#2-组装发行与批准)。
