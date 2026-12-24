<h1 align="center">
  <img src="docs/diagrams/skiafactory-banner.svg" width="100%" alt="AtomUI.SkiaFactory">
</h1>

<p align="center">
  <strong>English</strong> · <a href="README.zh-CN.md">简体中文</a>
  &nbsp; | &nbsp;
  <a href="#quick-start">Quick start</a> · <a href="#platforms">Platforms</a> ·
  <a href="#using-a-platform-package">Integration</a> · <a href="#vcpkg-binary-cache">vcpkg</a> ·
  <a href="#contributing">Contributing</a>
</p>

**AtomUI.SkiaFactory** builds and verifies Skia static libraries for native apps and the web.
Some Skia consumers rely on custom Graphite and Vulkan behavior.
The [Skia patch maintenance proposal](docs/skia-patch-management.md) explains how to
track those changes and verify them when upgrading Skia.

> [!NOTE]
> **v1 is in development.** Platform packages and cache configurations are still
> [awaiting verification](docs/developments/v1/progress.md). You can explore the target
> matrix locally. The integration examples below require a verified release.

| Goal | Choose | Contents |
| --- | --- | --- |
| Link Skia into an app | [Platform package](#using-a-platform-package) | Release static libraries, headers, build metadata, licenses and a minimal drawing example |
| Restore vcpkg dependencies | [Binary cache](#vcpkg-binary-cache) | Native vcpkg ZIPs, a cache manifest and a software bill of materials (SBOM) |

## Quick start

Choose a target in the [delivery matrix](docs/developments/v1/deliverables.md) and look up
its package requirements from the repository root. This read-only example for Apple silicon
runs offline with **Python 3.10+**.

```sh
python3 -B tools/progress.py --task PKG-MCA64
```

The first check shows the expected archive name. The runtime identifier (RID) `osx-arm64`
maps to `macos-arm64` in the filename. For example, the [naming convention](docs/architecture.md#41-版本与文件布局)
gives `skia-m160-8545bf8ac9-macos-arm64.tar.gz` for the sample tag `m160-8545bf8ac9`.
For a published version, read `assets[RID].name` from its `manifest.json`.

## Platforms

The [v1 plan](docs/developments/v1/deliverables.md) covers **13 archives and 18 build targets**.
Each RID selects one `.tar.gz` archive. The iOS, tvOS and Mac Catalyst archives each contain multiple targets.

| Platform | RID | Targets per archive | Planned GPU backend |
| --- | --- | --- | --- |
| Linux | `linux-x64`, `linux-arm64` | x86_64 or arm64 | Graphite / Vulkan |
| Windows | `win-x64`, `win-arm64` | x64 or ARM64 | Graphite / Dawn |
| macOS | `osx-arm64`, `osx-x64` | arm64 or x86_64 | Graphite / Metal |
| Android | `android-arm64`, `android-x64` | arm64-v8a or x86_64 | Graphite / Vulkan |
| iOS, tvOS | `ios`, `tvos` | Device (arm64)<br>Simulator (arm64, x86_64) | Graphite / Metal |
| Mac Catalyst | `maccatalyst` | arm64 and x86_64 | Graphite / Metal |
| WebAssembly | `browser-wasm-emscripten-3.1.56`<br>`browser-wasm-emscripten-6.0.3` | wasm32 | Ganesh / WebGL 2 |

The plan includes CPU rasterization on every native target. In the release manifest,
`features` lists what was compiled in. Check `verification` for drawing and pixel readback
results on your target. On Windows, D3D11 and D3D12 have separate results.

## Using a platform package

1. Pin the release tag and a trusted SHA-256 digest for `manifest.json`. Check the target,
   minimum OS, toolchain and ABI before downloading. An arm64 iPhone and an arm64 iOS
   simulator require different slices.
2. Verify the archive size and SHA-256 against the manifest. Extract it and follow the bundled
   `README.md` to run `examples/minimal/` with your target SDK.
3. On desktop and Android, set `CMAKE_PREFIX_PATH` to the extracted package root. For an existing
   CMake target named `app`, add these lines after defining the target.

```cmake
find_package(SkiaFactory CONFIG REQUIRED)
target_link_libraries(app PRIVATE SkiaFactory::skia)
```

The imported target supplies include paths, public definitions and link dependencies.
For iOS, tvOS and Mac Catalyst, choose the run destination in the bundled Xcode project.
Xcode selects the matching XCFramework slice.
For the web, use the matching Emscripten version and run the WebGL 2 example in a browser.
See the [integration steps](docs/architecture.md#43-从下载到首次绘制) and [rollback procedure](docs/architecture.md#62-信任与故障处理).

## vcpkg binary cache

Cache releases follow the consuming project's pinned recipe. The five planned configurations are
Windows x64, Linux x64, Linux x64 with ThreadSanitizer (TSan), macOS arm64 and macOS x64.
Each configuration must pass separate Debug and Release checks.

Use the project's approved index to select the version and variant. Restore into an empty install
tree from the read-only cache with `--only-binarycaching`. A missing package stops the restore.
Check the triplet, features and package ABI against the [cache requirements](docs/architecture.md#5-vcpkg-依赖缓存).

## Contributing

Check the tracker from the repository root with **Python 3.10+**. Both commands are read-only.
The second shows the prerequisites and acceptance criteria for the iOS package.

```sh
python3 -B tools/progress.py --check
python3 -B tools/progress.py --task PKG-IOS
```

The detailed guides and tracker are in Simplified Chinese.

- [Architecture](docs/architecture.md) and [engineering standards](docs/engineering-standards.md) explain build isolation, package contents and release criteria.
- The [toolchain manifest](manifests/toolchains.json) and [setup guide](docs/engineering-standards.md#24-工具链选择与准备) cover tool selection and verification. Keep build outputs outside the checkout.
- [Development plan](docs/developments/v1/plan.md) and [repository guidelines](AGENTS.md) describe task ownership and review.
