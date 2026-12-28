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

**AtomUI.SkiaFactory** builds and verifies Skia binaries for native apps and the web.
Skia consumers maintain their Graphite and Vulkan patches. SkiaFactory reads them from a pinned commit.

[System architecture](docs/architecture.md) · [Module design](docs/module-design.md) · [GitHub Actions](docs/github-actions.md) · [Patch maintenance](docs/skia-patch-management.md)

| Goal | Choose | Contents |
| --- | --- | --- |
| Link Skia into an app | [Platform package](#using-a-platform-package) | Release static libraries, headers, build metadata, licenses and a minimal drawing example |
| Restore vcpkg dependencies | [Binary cache](#vcpkg-binary-cache) | Native vcpkg ZIPs, a cache manifest and a software bill of materials (SBOM) |

## Quick start

**[Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4)** · [manifest.json](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/manifest.json) · [SHA256SUMS](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/SHA256SUMS)

This release includes 13 platform SDKs and five vcpkg cache bundles built from [Skia m148 · e7c90ecca9](https://github.com/google/skia/commit/e7c90ecca9444fe09598f1630ab7cee2c0ee027a).
The standalone SDKs use GN. The vcpkg port applies the consumer’s 22 pinned patches to the product builds.

1. For static linking, select the RID in the [platform table](#platforms) to download the SDK. To restore product dependencies, choose a [vcpkg cache](#vcpkg-binary-cache) by configuration.
2. Check the target, file size and SHA-256 against the manifest. For command-line installation, pin the tag and manifest digest as shown in the [installation guide](docs/consumption.md).

## Platforms

The [delivery matrix](docs/developments/v1/deliverables.md) covers **13 archives and 18 build targets**.
Each RID selects one `.tar.gz` archive. The iOS, tvOS and Mac Catalyst archives each contain multiple targets.

| Platform | SDK download (RID) | Targets per archive | GPU backend |
| --- | --- | --- | --- |
| Linux | [`linux-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-linux-x64.tar.gz), [`linux-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-linux-arm64.tar.gz) | x86_64 or arm64 | Graphite / Vulkan |
| Windows | [`win-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-windows-x64.tar.gz), [`win-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-windows-arm64.tar.gz) | x64 or ARM64 | Graphite / Dawn |
| macOS | [`osx-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-macos-arm64.tar.gz), [`osx-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-macos-x64.tar.gz) | arm64 or x86_64 | Graphite / Metal |
| Android | [`android-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-android-arm64.tar.gz), [`android-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-android-x64.tar.gz) | arm64-v8a or x86_64 | Graphite / Vulkan |
| iOS, tvOS | [`ios`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-ios.tar.gz), [`tvos`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-tvos.tar.gz) | Device (arm64)<br>Simulator (arm64, x86_64) | Graphite / Metal |
| Mac Catalyst | [`maccatalyst`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-maccatalyst.tar.gz) | arm64 and x86_64 | Graphite / Metal |
| WebAssembly | [`browser-wasm-emscripten-3.1.56`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-wasm-emscripten-3.1.56.tar.gz)<br>[`browser-wasm-emscripten-6.0.3`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/skia-m148-e7c90ecca9-r4-wasm-emscripten-6.0.3.tar.gz) | wasm32 | Ganesh / WebGL 2 |

All native targets support CPU rasterization. `features` lists compiled capabilities.
An empty `verification` array means the manifest carries no device results. Windows D3D11 and D3D12 are verified separately.

## Build with GitHub Actions

Open [Platform packages](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/platform.yml) and choose **Run workflow**. Keep the default branch and `mode=package`. GitHub Actions builds, packages and uploads the binaries. No local build or test is required.

| Goal | Workflow and inputs |
| --- | --- |
| Build a complete version | **Platform packages** defaults to `target=all` for all 13 SDKs and five caches |
| Build a family or one architecture | `target=linux` builds both architectures. `target=linux-x64` builds just one. Apple bundles include all slices |
| Build a single cache | Open [vcpkg binary caches](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/cache.yml) and select `profile=linux-x64-tsan` |
| Preview or build without publishing | `mode=plan` lists inputs and gaps. `mode=artifacts` uploads only Actions artifacts |

**To fill gaps, keep the factory commit and `revision` unchanged.** Select the missing targets or rerun `all`. The workflow skips packages already in the draft. Successful packages accumulate across runs. The release goes public once all 18 archives pass inspection. Individual packages are available earlier as Actions artifacts. Published files stay fixed. Increment the revision for changed inputs or replacement bytes. See the [recovery guide](docs/github-actions.md#3-补包与恢复).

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

[`windows-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-windows-x64.tar.gz) · [`linux-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-linux-x64.tar.gz) · [`linux-x64-tsan`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-linux-x64-tsan.tar.gz) · [`macos-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-macos-arm64.tar.gz) · [`macos-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-macos-x64.tar.gz)

Linux x64 has separate regular and ThreadSanitizer (TSan) bundles. Each configuration requires independent Debug and Release checks.

Windows x64 caches use the latest stable Visual Studio available on the runner with clang-cl 23.1.5.
Intel Mac caches use Apple Clang from Xcode. Check `caches[profile].toolchain` and `skia_abi` in
`manifest.json` before restoring either cache. A different toolchain can change the package ABI.

Use the project's [approved index](docs/cache.md#2-组装发行与批准) to select the version and variant. Restore into an empty install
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

- The [engineering standards](docs/engineering-standards.md) cover build isolation, resource management and delivery checks.
- The [toolchain manifest](manifests/toolchains.json) and [setup guide](docs/engineering-standards.md#24-工具链选择与准备) cover tool selection and verification. Keep build outputs outside the checkout.
- The [development plan](docs/developments/v1/plan.md) and [repository guidelines](AGENTS.md) describe task ownership and review. See the [task tracker](docs/developments/v1/progress.md) for progress.
