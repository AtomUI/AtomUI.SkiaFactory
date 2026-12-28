# AtomUI.SkiaFactory GitHub Actions 工作流与运行指南

**同一版本只创建一个 GitHub Release。** GitHub Actions 负责编译、组包、补包、核对和公开下载。默认一次调度 13 个平台开发包和 5 个 vcpkg 产品缓存。开发机无需下载源码依赖、编译、测试或上传附件。

[总体架构](architecture.md) · [关键模块](module-design.md) · [补丁维护](skia-patch-management.md) · [交付矩阵](developments/v1/deliverables.md) · [Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4)

![GitHub Actions 如何将多次构建的原件汇入同一版本并补齐缺件？](diagrams/actions-platform.svg)

## 1. 选择构建范围

在 [Platform packages](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/platform.yml) 中点击 **Run workflow**。使用默认分支，保留 `target=all`、`mode=package` 和对应修订号即可构建整个版本。只补缓存时打开 [vcpkg binary caches](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/cache.yml)。

| 输入 | 选择与效果 |
| --- | --- |
| `target` | `all` 同时启动平台和缓存矩阵。指定平台组或 RID 时只启动所选 SDK，不触发缓存构建 |
| `profile` | 缓存入口默认 `all` 选择五个配置。单选 `linux-x64`、`linux-x64-tsan`、`windows-x64`、`macos-arm64` 或 `macos-x64` |
| `revision` | 正整数。`1` 省略后缀，`2` 生成 `-r2`，依此类推。平台和缓存共享这个修订号 |
| `reuse_lock` | 可填写旧运行摘要中 `lock` 的 `run_id/artifact_id/sha256`，用于重新核对原提交、配方和版本。选定范围可以改变 |
| `mode=plan` | 只读列出版本、任务、切片、工具、节点和缺失输入。没有构建、草稿或公开附件 |
| `mode=artifacts` | 试构建，产物只保存在本次运行的 Actions Artifacts 中 |
| `mode=package` | 默认。按完整版本检查已有附件，构建缺件，成功原件加入同一草稿。归档和清单全部通过核对后自动公开 |
| `mode=verify` | 沿用 `package` 交付流程，并为本次新生成的原件调度独立设备验证。仅补验已有包时用 `verify.yml` |

只有默认分支的手动 `package` 或 `verify` 进入发布作业。其他分支不能写 Release 或获取私有消费方提交。推送和 PR 触发仓库检查，均不发布。

### 1.1 常用操作

以下命令与网页操作等效，只向 GitHub 提交请求。例子相互独立。

```sh
gh workflow run platform.yml --ref main -f mode=plan
gh workflow run platform.yml --ref main -f target=all -f revision=1
gh workflow run platform.yml --ref main -f target=linux -f revision=1
gh workflow run platform.yml --ref main -f target=linux-arm64 -f revision=1
gh workflow run cache.yml --ref main -f profile=linux-x64-tsan -f revision=1
gh workflow run platform.yml --ref main -f target=android-x64 -f mode=artifacts
```

### 1.2 选择、构建与验证矩阵

| 单包可选 RID | 平台组或直接选择 | 构建宿主与工具 | 目标环境及后端 |
| --- | --- | --- | --- |
| `linux-x64`、`linux-arm64` | `linux` | Linux，匹配的 Clang、libc++ 与 sysroot | 对应原生架构，CPU 与 Vulkan |
| `win-x64`、`win-arm64` | `windows` | Windows，clang-cl、MSVC ABI、Windows SDK | 对应原生架构，CPU，Dawn 的 D3D11、D3D12 分开记录 |
| `osx-arm64`、`osx-x64` | `macos` | macOS，LLVM 与 Xcode SDK | Apple Silicon 与 Intel Mac 分别验证 CPU、Metal |
| `android-arm64`、`android-x64` | `android` | Linux，固定 NDK、API、libc++ | arm64-v8a 真机及 x86_64 匹配环境，CPU 与 Vulkan |
| `ios` | `ios` | macOS，Xcode 与 iOS SDK | 真机 arm64、模拟器 arm64 和 x86_64，逐切片验证 |
| `tvos` | `tvos` | macOS，Xcode 与 tvOS SDK | Apple TV arm64、模拟器 arm64 和 x86_64，逐切片验证 |
| `maccatalyst` | `maccatalyst` | macOS，Xcode 与 Catalyst SDK | arm64 和 x86_64 独立验证，禁止以 macOS 库替代 |
| `browser-wasm-emscripten-3.1.56`、`browser-wasm-emscripten-6.0.3` | `wasm` | Linux，两套 Emscripten 与配套 .NET SDK 隔离 | 各自完成最终链接、异常指令和运行库检查、浏览器 WebGL 2 读回 |

`all` 的平台矩阵展开为 **13 个 RID、18 个构建目标**。例如 `windows` 生成两份归档，`win-arm64` 只生成一份，`ios` 的三个目标合成一份。每个 XCFramework 的每个传递库都必须覆盖同一组切片。缺少任一切片时该 RID 失败。

## 2. 版本与下载页

[来源清单](../manifests/skia.json)与[消费方锁](../manifests/atomvm/patches.lock.json)共同固定 **m148** 和完整上游提交 `e7c90ecca9444fe09598f1630ab7cee2c0ee027a`。两者的仓库、里程碑、提交、归档地址、SHA-256 和 Dawn 修订必须一致。平台 SDK 按通用 GN 配方构建，产品缓存由固定端口按顺序应用 22 项 Skia 补丁。工厂提交、消费方提交、工具链、平台目录、来源、补丁锁与两类配方共同限定一个版本。

| 公开信息 | m148 完整发行版 |
| --- | --- |
| 标题与标签 | **[Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4)** · `m148-e7c90ecca9-r4`，标签指向[工厂提交 ab9bcff](https://github.com/AtomUI/AtomUI.SkiaFactory/commit/ab9bcff3727d66130720f2b9c4baffa849cd55d1b2f56aee9e08906f55ae43f9) |
| 英文正文 | 上游提交和下载表，随后列出构建信息、包内容、文档与校验文件。运行 ID 只用于追溯 |
| Desktop、Mobile、WebAssembly | 13 个 `skia-<tag>-<target_name>.tar.gz`。表中列出平台、架构、图形后端、直链和实际大小 |
| vcpkg Binary Packages | 5 个 `vcpkg-<tag>-<profile>.tar.gz`，表中区分普通版与 ThreadSanitizer。包内保留原始 ZIP 和三份元数据 |
| [manifest.json](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/manifest.json) | `assets` 按 RID 收录 SDK，`caches` 按配置收录产品缓存。包含源码、构建器与消费方提交、配方摘要、附件长度和 SHA-256 |
| [SHA256SUMS](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/SHA256SUMS) | 18 个归档和 `manifest.json` 共 19 行，按文件名排序，不对校验文件自身计算摘要 |

发布器核对 **20 个自有附件**。GitHub 提供的源码下载链接不计入。[全量构建](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/52203316743)和[发布后回读](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/52214278647)记录了该版本的组包与远端校验结果。

## 3. 补包与恢复

1. **查看运行摘要。** `plan` 列出所选范围。`reserve` 按版本核对既有草稿，只把缺件交给编译矩阵。选定包已经存在时跳过编译。尚无成功原件时不创建空草稿。
2. **保留成功原件。** 各任务独立完成，`index` 列出成功包及缺件。`downloads` 核对工件来源、锁、回执和归档，首次成功时创建草稿。部分任务失败仍可归入其余成功包。可先从运行摘要下载单包工件，内含原始归档和回执。
3. **补缺失项。** 保持同一工厂提交和修订号，选择缺失的 RID、平台组、缓存配置或 `all`。例如 Linux x64 已有，选择 `linux` 只编译 arm64。可附原 `reuse_lock`。工件过期时不能再引用它，同一提交仍可根据草稿核对已存原件。
4. **处理冲突。** 两类写入按 `skia-version-<tag>` 排队。草稿记录共同输入摘要和已登记的文件大小、摘要。已登记的同名附件只能接受相同字节。上传中断保留原工件，在 **Resume version uploads** 选类型、原修订号和原运行的 `index` 引用。恢复入口仅处理同仓库默认分支的手动构建与受管草稿。它核对原工厂提交、共同输入摘要、回执和实际字节，按草稿 ID 补传。草稿更新显式保留标签与目标提交。外来附件、未完成上传、不同提交、不同锁或摘要冲突会使工作流停止。禁止手工改草稿正文或覆盖上传。
5. **公开齐全版本。** 最后一个缺件到达后，发布器从草稿逐件重取 18 个归档，检查完整 RID 和切片集合、缓存库存及元数据，生成两份公共文件。核对 20 个附件后公开原草稿，复核标签提交与附件摘要。若仅汇总中断，可再次选择已有包触发汇总。
6. **更新或回退。** 发布后不再接受补件。相同上游提交的配方、构建器、补丁、工具链或附件变化需要递增 `revision` 并重建整版。更换上游提交时同步更新两类输入锁并从修订 1 开始。回退时重新选择已验证版本与对应批准索引。

## 4. 工作流分工

| 文件 | 职责 |
| --- | --- |
| [checks.yml](../.github/workflows/checks.yml) | 检查契约、台账、矩阵、组包与隔离发布演练。手动 `prepare=source-pins` 从消费方源码锁提取平台依赖信息，`prepare=sdk-pins` 核对 GN、Dawn、Apple、Windows 和 .NET 工作负载的来源 |
| [platform.yml](../.github/workflows/platform.yml) | 全量构建、平台组或单 RID 的手动入口 |
| [cache.yml](../.github/workflows/cache.yml) | 仅构建产品缓存，可按单配置补包 |
| [publish.yml](../.github/workflows/publish.yml) | 两个入口复用的计划、草稿核对、编译、索引和发布作业。本流程仅 `reserve` 和 `downloads` 具备当前仓库写权限 |
| [recover.yml](../.github/workflows/recover.yml) | 与版本发布共用写入队列，仅续传已存在的草稿。保留原构建提交，不执行下载代码，不重新编译 |
| [patches.yml](../.github/workflows/patches.yml) | 对固定提交执行补丁检查、候选更新或锁定同步 |
| [verify.yml](../.github/workflows/verify.yml) | 使用原索引独立验证指定目标、切片或配置 |
| [candidate.yml](../.github/workflows/candidate.yml) | 根据独立签收结果汇总平台整版候选或单个缓存配置，只交接工件 |
| [audit.yml](../.github/workflows/audit.yml) | 按公开版本标签只读回验，接受可选的可信总清单摘要，输出 `audit.json` |

发布作业只读取原件，不运行其中的程序。设备验证、产品批准和整版研发签收各自保留证据。发布清单的 `verification` 未附实测记录时为空数组。

### 消费方补丁与 vcpkg 缓存

**补丁同步。** [同步入口](../manifests/atomvm/README.md)只读取得固定提交。`--update` 生成候选，`--check --input` 复核差异，`--locked` 使用同一工厂提交中受审的声明和锁。仓库外只读快照按锁摘要隔离。生产作业禁止自动更新锁、读取邻近工作区或回退到通用平台配方。私有配方和补丁原件只进入受控存储。

**缓存生产。** `cache.yml` 的 `profile` 可单选 `linux-x64`、`linux-x64-tsan`、`windows-x64`、`macos-arm64`、`macos-x64` 或 `all`。这里的值是配置选择键，按配方映射到实际平台档案和变体。每种配置独立调用 [配方预检](../scripts/cache_recipe.py)、[构建与封存](../scripts/cache_build.py)和[缓存清单组装](../scripts/cache_catalog.py)。Linux 两种变体分别验证，只有包 ABI 与 ZIP 摘要都相同的附件可以共用。每份缓存归档保留对应配置的清单。

**独立恢复。** 从空安装树按 [只读缓存契约](cache.md#3-从空安装树恢复)使用 `--only-binarycaching`，分别编译、链接、运行 Debug 和 Release。核对原始 ZIP、CONTROL、安装字节、传递依赖和 SBOM。工厂与消费方分别保存自己的元数据，用同一批 ZIP 交叉核对。缺包禁止回退源码编译。

**产品验证。** [PAT-02](developments/v1/tasks/PAT-02.md) 约束产品构建输入，[PAT-03](developments/v1/tasks/PAT-03.md) 约束元数据交接，[PAT-04](developments/v1/tasks/PAT-04.md) 约束行为验证，[PAT-05](developments/v1/tasks/PAT-05.md) 核对升级证据。Linux 两种配置各验 8 项，Windows 两个后端各验 5 项，两种 Mac 架构各验 5 项，按[逐后端矩阵](developments/v1/deliverables.md#21-skia-消费方的产品缓存验收)归属。缓存配置独立签收，与平台归档共用一个下载页。

## 5. 节点、资源与验证

| 作业 | 节点选择与隔离 | 通过依据 |
| --- | --- | --- |
| 仓库检查、选择和汇总 | 隔离的托管节点，按清单选 Python 和依赖 | 数据闭合、有效矩阵、用例实际执行数量与退出码 |
| 编译、组包 | 根据目标配方选择 Linux、Windows 或 macOS 节点，按宿主架构核对工具 | 真实库、完整切片、许可证、实际编译参数、公开配置和可重开的归档 |
| 独立消费 | 目标机、模拟器或浏览器。移动解压路径并隐藏生产者源码和构建树 | 只按随包 README 链接运行，确认架构、实际头库和前景、背景像素 |
| GPU 与移动设备 | 由受控节点提供对应设备、驱动、SDK 和签名环境。真实设备与签名资源独占 | 指定后端与实际后端一致，有真实提交和读回。CPU 回退不能替代 GPU |
| 发行和回读 | 独立的受保护发布作业和只读检查作业 | 原始字节、发布提交、标签和渠道证明逐项匹配 |

托管节点与自管节点共用[工具链规则](engineering-standards.md#24-工具链选择与准备)。匹配的预装工具优先，其次是已验证缓存，再取官方二进制。SDK、sysroot 和编译器不匹配时停止对应作业。按可用物理内存、磁盘和实测峰值同时限制矩阵并发与 Ninja 并发。工作区按运行、尝试、目标、配置和变体隔离。

验证结果绑定原归档或缓存清单摘要、目标、环境和实际工具。缺设备时标明具体缺口并保留候选，可单独运行 `verify.yml` 对原件补验。零用例、跳过、错误后端和错误架构均不能满足必验项。单包编译完成只代表该次构建和已执行的检查。

## 6. 部署与操作

### 6.1 运行节点

将工作流与 [Python 入口](../scripts/actions/) 一起合入默认分支。首次部署可先运行 `plan`，确认任务、配方和节点选择。缺配方或样例的目标在托管节点报告缺项，不占用设备。`plan` 不探测远端硬件，也不承诺节点可用。

| 用途 | 节点或环境 | 所需输入 |
| --- | --- | --- |
| 检查、计划、索引、候选与渠道操作 | `ubuntu-latest` | 从工具链清单读取 Python 系列，按 [依赖表](../schemas/requirements.txt) 安装 JSON Schema 校验器 |
| Android 双架构开发包 | `ubuntu-24.04` | 固定 NDK 27.3.13750724、API 28 与共享 libc++。ARM64 和 x64 使用各自的编译器驱动和目标库 |
| Linux ARM64 平台包 | `ubuntu-24.04-arm` | 使用 AArch64 宿主工具，依据冻结的 Ubuntu 索引读取 arm64 sysroot，逐库核对 ELF 机器类型 |
| Linux x64 平台包、普通与 TSan 缓存 | `ubuntu-24.04` | 从公开来源按摘要取回 Skia、GN、依赖与 sysroot。受审配方和随包样例必须进入同一工厂提交 |
| macOS 与 Windows 产品缓存 | `macos-26`、`macos-26-intel`、`windows-2025-vs2026` | 逐配置核对宿主、编译器、Xcode 或 Visual Studio 与 SDK 的受审版本。镜像标签仅负责调度 |
| Windows 双架构 SDK | `windows-2025-vs2026` | 使用 x64 宿主的 LLVM 23.1.5、MSVC 14.52.37025、Windows SDK 10.0.26100.0。按目标链接探针并逐库检查 COFF 架构，Dawn 同时启用 D3D11、D3D12 |
| macOS 双架构 SDK | `macos-15` | Apple Silicon 宿主，LLVM 23.1.5、Xcode 16.4、SDK 15.5。分别指定目标架构，部署下限为 macOS 11 |
| iOS、tvOS 和 Mac Catalyst | `macos-15-intel` | Xcode 16.4 预装工具、iOS 和 tvOS 18.5、macOS 15.5 SDK。设备和模拟器选用独立 SDK，Catalyst 明确使用 `macabi` 目标。每个依赖都生成 XCFramework |
| WebAssembly | `ubuntu-24.04` | 分别从 .NET 10.0.100 与 11.0.100 的 wasm-tools 取 SDK、Node、Cache 三个固定工作负载包，在独立目录核对 `emcc` 和 `em++` 的实际版本 |
| 补丁同步 | `self-hosted`、`skia-patches` | `SF_PATCH_CACHE` 指向独立快照存储。`SF_MIRROR`、`SF_REGISTRY_MIRROR`、`SF_SKIA_ARCHIVE` 可指定只读输入。检查候选时挂载生成候选所用的快照 |
| 独立验证 | `skia-verify-platform-<目标 ID>` 或 `skia-verify-cache-<配置>` | 例如 `skia-verify-platform-windows-arm64`、`skia-verify-platform-ios-simulator-x64`。绑定相应设备和 SDK，设备独占时只运行一个作业 |
| 构建下载 | 默认分支上的 `reserve` 与 `downloads` 作业 | 自动使用当前仓库的 `GITHUB_TOKEN` 上传附件。无需另行触发或提供管理凭据 |

自管节点提供 Git、Bash、`python`、符合清单的 Python 3.12、`jsonschema`、GitHub CLI 和对应 SDK。构建节点还需 `psutil==7.2.2`。`SF_JOBS` 限制 Ninja 并行数，默认 2。`SF_JOB_MIB` 按实测的单任务峰值设置，默认 1536 MiB。小内存 Apple Silicon 节点限制为一个编译任务并预留 1280 MiB，其余节点预留 4096 MiB，构建目录至少预留 8192 MiB 空间。工作目录在 `RUNNER_TEMP` 下按作业新建。只将可信分支和标签授权给 `skia-build` 和 `skia-verify` 环境。`skia-preflight` 只在托管节点报告缺项，不配置凭据。

**产品缓存节点。** 默认使用上表的托管节点。仓库变量 `SKIA_CACHE_WINDOWS_X64`、`SKIA_CACHE_MACOS_X64`、`SKIA_CACHE_MACOS_ARM64` 可分别指定一个受审的 GitHub Actions 节点标签。仅限默认分支手动调度。节点选择与[缓存配方](../profiles/cache/)分开，实际版本写入输入身份与缓存清单。补包操作见[第 3 节](#3-补包与恢复)。

| vcpkg 配置 | 工具链选择 |
| --- | --- |
| `windows-x64` | `vswhere -latest` 选择当前节点具备 x64 C++ 工具的最新稳定版 Visual Studio。使用该实例的 MSVC STL、CRT 和 Windows SDK，编译器与链接器保持 clang-cl 与 lld-link 23.1.5。实际 VS、MSVC、SDK 目录和服务版本逐项核验 |
| `macos-x64` | Intel 原生节点，使用 Xcode 26.6 提供的 Apple Clang、macOS SDK 26.5 和 SDK libc++，目标为 macOS 14.0 及以上 |
| `macos-arm64` | Apple Silicon 节点，使用 LLVM 23.1.5、Xcode 26.6 和 macOS SDK 26.5 |

两种 x64 缓存都按实际工具链重新计算身份。下载后比较 `manifest.json` 中的 `caches[profile].toolchain` 和 `skia_abi`，逐 ZIP 核对包内清单。生成缓存不会更新消费方的批准版本。旧的 ABI 不匹配时需由消费方评审并同步工具链。

**平台输入。** `profiles/<target_name>.json` 声明 RID、源码身份、依赖归档和许可证、GN 工具身份、公共参数、目标参数、库列表、公开头、样例摘要、ABI、功能及接入要求。样例从 `tests/consumer/<target_name>/` 读取。Linux 的 `sysroot.packages` 按归档摘要解包。Android 以 `sdk_inventory` 和 `sdk_tools` 逐项校验。其余平台从[宿主配方](../profiles/hosted.json)读取 GN 与 Dawn 来源，按固定组合核对宿主和 SDK，记录实际工具路径对应的版本与摘要。Windows、Apple 移动端和浏览器的 GN 构建调整在 [profiles/gn](../profiles/gn/) 按文件固定摘要，写入包内 `patches`，与消费方的产品补丁序列分离。多切片包在 `slices` 中逐目标填写差异项，使用同一源树的公共头和同一套依赖库。具体约束见[平台构建](../scripts/actions/platform.py)和[Apple 组装](../scripts/package_apple.py)。

**缓存输入。** `profiles/cache/<配置>.json` 记录 `profile`、`variant`、`lock_sha256` 和 `recipe`。`recipe` 固定产品里程碑，节点将消费方检查器核验的工具、系统库和编译选项写入仓库外的派生锁。提交、triplet、特性及补丁顺序从消费方锁读取。云端通过 `ACCESS_TOKEN` 只读取固定消费方提交，构建进程仅接收核验过的输入和本次报告。`SF_OFFLINE=1` 只允许从本地取得已有的锁定补丁快照。二进制恢复始终禁止缺包时源码编译。

**验证入口。** Linux 运行随包 CMake 样例，再用 `SF_VULKAN_DEVICE` 指定的渲染节点核对 Vulkan。其余设备和缓存配置使用节点预装的 `SF_PROBE` 绝对路径。验证进程按顺序传入候选类型、目标 ID 或缓存配置、已移动的包目录或空树恢复后的安装目录、回执路径。探针成功退出并将含 `results` 数组的 JSON 写到标准输出，诊断信息写到标准错误。探针来自受控节点，禁止从下载工件选择可执行入口。

- 平台记录遵循[验证格式](../schemas/verification.json)。原生目标分别报告结构、链接、CPU 和对应 GPU。浏览器报告结构、链接和 WebGL 2，并按[浏览器验证入口](../scripts/wasm.py)核验 SDK 与运行库。
- 缓存记录按[逐后端矩阵](developments/v1/deliverables.md#21-skia-消费方的产品缓存验收)逐配置、逐点返回。每条包含 `profile`、`manifest_sha256`、`configuration`、`point`（验收点末段数字）、`status`、`executed`、`exit_status`、`environment`、`device`、`backend`、`actual_backend`、`submitted`、`readback`。Debug 和 Release 都需要完整观察。恢复、行为核对与最终人工复核各自独立。

### 6.2 工件交接

每次上传后的步骤摘要给出三段引用。按用途复制整串，保留运行 ID、工件 ID 和内部文件 SHA-256。传输 ZIP 的摘要由下载入口另行核对。

| 操作 | 传入的引用 |
| --- | --- |
| 补包 | `reuse_lock` 使用 `lock` 的 `batch.json` 引用。选择同一工厂提交并填写原修订号 |
| 补验 | `verify.yml` 选择原构建器提交，`index` 填 `candidate-index.json` 引用，`scope` 选 `all`、包名对应的 RID 或一个目标 ID |
| 复核补丁 | `patches.yml` 的 `check` 使用 `update` 生成的 `patches.lock.json` 引用，留空则检查当前提交中的声明与锁 |
| 组装 | `candidate.yml` 的 `indexes` 和 `proofs` 分别填写一份或多份索引、逐目标 `verification.json` 引用，多项用英文逗号分隔。缓存还需填写单个 `profile` |
| 发布后回读 | `audit.yml` 的 `tag` 填公开版本标签，`manifest` 可填可信的 `manifest.json` 摘要。回读不依赖 Actions 工件保留期 |

### 6.3 浏览器样例链接

在 `checks.yml` 中选择 `prepare=wasm-link`，`index_ref` 填入同时包含两份 WebAssembly 原件的索引引用。作业分别从归档提取随包样例，按各自的 SDK 最终链接并执行 setjmp 探针，在 Chrome 中通过 SwiftShader 运行 WebGL 2 绘制并核对读回像素。`prepare=wasm-sample` 另在隔离目录用当前提交的样例连接原 SDK，供修订样例时定位问题。后者不能用作原归档的样例签收证据。软件渲染结果只覆盖实际浏览器路径，不能据此声明硬件 GPU 通过。

### 6.4 渠道验证

[发布器](../scripts/actions/download_release.py)按版本核对标签、工厂提交、20 个附件和清单映射。`audit.yml` 重取全部原件并重算摘要。启用 GitHub 不可变发行时还会调用 `gh release verify` 和 `gh release verify-asset`。报告的 `immutable` 表示实际渠道状态。没有渠道证明时，文件一致性不能代替来源证明。产品采用需要按[阶段判定](developments/v1/deliverables.md#4-阶段判定)复核。

流程图由[生成脚本](diagrams/actions-platform.py)维护。
