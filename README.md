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

**Linux x64 · Skia m148 consumer cache**　[Regular](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/build-cache-linux-x64-51786845689/vcpkg-5b8afe778e-linux-x64-r1.tar.gz) · [TSan](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/build-cache-linux-x64-tsan-51786929428/vcpkg-5b8afe778e-linux-x64-tsan-r1.tar.gz)　|　[Standalone m160 SDKs for x64 and ARM64](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/build-platform-linux-51783543431) · [Standalone Android SDKs](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/build-platform-android-51792418031)

1. Open [GitHub Releases](https://github.com/AtomUI/AtomUI.SkiaFactory/releases). Under **Assets**, choose the download for your architecture and configuration.
2. To request a new build, open [vcpkg binary caches](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/cache.yml) for the patched **Skia m148** product dependencies, or [Platform packages](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/platform.yml) for a standalone SDK.
3. Choose **Run workflow**, keep the default branch and `mode=package`, then select the scope. GitHub Actions compiles the selection and posts a release with the packages attached. The run summary links directly to the downloads.

For Linux x64 choose `profile=linux-x64` for the product cache, or `target=linux-x64` for a standalone SDK. The two packages have different build inputs and CMake interfaces. See the [workflow guide](docs/github-actions.md) for details.

## Platforms

The [delivery matrix](docs/developments/v1/deliverables.md) covers **13 archives and 18 build targets**.
Each RID selects one `.tar.gz` archive. The iOS, tvOS and Mac Catalyst archives each contain multiple targets.

| Platform | RID | Targets per archive | GPU backend |
| --- | --- | --- | --- |
| Linux | `linux-x64`, `linux-arm64` | x86_64 or arm64 | Graphite / Vulkan |
| Windows | `win-x64`, `win-arm64` | x64 or ARM64 | Graphite / Dawn |
| macOS | `osx-arm64`, `osx-x64` | arm64 or x86_64 | Graphite / Metal |
| Android | `android-arm64`, `android-x64` | arm64-v8a or x86_64 | Graphite / Vulkan |
| iOS, tvOS | `ios`, `tvos` | Device (arm64)<br>Simulator (arm64, x86_64) | Graphite / Metal |
| Mac Catalyst | `maccatalyst` | arm64 and x86_64 | Graphite / Metal |
| WebAssembly | `browser-wasm-emscripten-3.1.56`<br>`browser-wasm-emscripten-6.0.3` | wasm32 | Ganesh / WebGL 2 |

All native targets include CPU rasterization. In the release manifest,
`features` lists what was compiled in. Check `verification` for drawing and pixel readback
results on your target. On Windows, D3D11 and D3D12 have separate results.

## Build with GitHub Actions

Open **Actions → Platform packages → Run workflow**. The default builds all 13 archives.
Choose a family such as `windows` or a single RID such as `win-arm64` to narrow the run.
Apple bundles always include all their slices. Use `plan` to check inputs without fetching Skia.
Run from the default branch. GitHub Actions compiles the selected targets, packages them and creates a [GitHub Release](https://github.com/AtomUI/AtomUI.SkiaFactory/releases) with the downloads under **Assets**. No local build or test is required.

Product caches use the consumer’s pinned Skia m148 and patches. Generic platform packages have a separate recipe. The entire selection must succeed before the workflow creates a release.

```sh
gh workflow run platform.yml -f mode=plan
gh workflow run platform.yml -f target=win-arm64 -f mode=package
```

See the [workflow guide](docs/github-actions.md) for runner requirements, device verification and rebuilding a missing package with the original lock.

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

Cache releases follow the consuming project's pinned recipe. The five configurations are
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

- The [engineering standards](docs/engineering-standards.md) cover build isolation, resource management and delivery checks.
- The [toolchain manifest](manifests/toolchains.json) and [setup guide](docs/engineering-standards.md#24-工具链选择与准备) cover tool selection and verification. Keep build outputs outside the checkout.
- The [development plan](docs/developments/v1/plan.md) and [repository guidelines](AGENTS.md) describe task ownership and review. See the [task tracker](docs/developments/v1/progress.md) for progress.
