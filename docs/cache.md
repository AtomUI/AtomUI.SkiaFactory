# vcpkg 缓存发行、恢复与回退

## 从 GitHub Release 下载

在 [Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4) 中按配置下载缓存包。下表的大小和 SHA-256 对应外层 `.tar.gz` 归档，可通过 [manifest.json](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/manifest.json) 和 [SHA256SUMS](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/SHA256SUMS) 核对。

| 下载配置 | 字节数 | 归档 SHA-256 |
| --- | ---: | --- |
| [`windows-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-windows-x64.tar.gz) | 548,609,333 | `0cb01d5411123bc22e5ea42f9efcb01cc65bd3476bc41c6ad691d81ee57e412d` |
| [`linux-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-linux-x64.tar.gz) | 261,422,207 | `5a3781e0e92151bc6364118c29dff65001498838a0761c748f2ab0b6fc5f8501` |
| [`linux-x64-tsan`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-linux-x64-tsan.tar.gz) | 277,348,489 | `fc0d014a31ada20ae05ef68cc74134985856e81c6d7b166c5fb81f09be087284` |
| [`macos-arm64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-macos-arm64.tar.gz) | 323,023,820 | `038930325e712e4951cdf18e64d3a02b36979ded0043563eb7845edb964236f3` |
| [`macos-x64`](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/vcpkg-m148-e7c90ecca9-r4-macos-x64.tar.gz) | 327,399,450 | `b9f22aa7a29c0e52884a2c8a9849fe907c461f78c5418ed754579149147e66ca` |

[Platform packages](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/platform.yml) 默认构建平台和缓存。只补一份缓存时，在 [vcpkg binary caches](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/cache.yml) 的默认分支选择 `package`、原 `revision` 和所需的 `profile`。成功的包归入同一草稿，版本齐全后公开。单个配置的验收和独立恢复可先使用对应的 Actions 工件。

归档内按 ABI 前两位分目录保存原始 ZIP，根目录附 `release-manifest.json`、`cache-manifest.json` 和 `dependency-sbom.json`。普通版与 TSan 分别核验。消费方按[双清单交接](atomvm-cache-handoff.md)核实安装库存。

### 确认 Windows 和 Intel Mac 的工具链

Windows x64 选用托管节点上最新的稳定版 Visual Studio。在隔离的构建目录中，工厂只更新 Windows 环境描述与 MSVC、SDK 版本声明。固定的消费方提交、只读快照和端口补丁均保留原样。消费方检查程序和 vcpkg 读取同一份派生配置，分别核对版本、实际工具和依赖输入。`toolchain` 中的 `vs`、`toolset`、`sdk`、`servicing` 分别记录 VS 版本、MSVC 工具集、SDK 目录和服务版本。`pins_sha256` 标识派生的 CMake 配置。

Intel Mac 使用固定 Xcode 的 Apple Clang 在 x86_64 节点上构建，配套 SDK 和最低部署版本随配方核验。独立 macOS x64 SDK 仍可由 Apple Silicon 上的上游 LLVM 交叉构建。两种缓存都在 `toolchain` 中提供编译器版本与可执行文件摘要。

首次使用时比对 `caches[profile].toolchain` 和包内 `release-manifest.json` 对应变体的 `toolchain`。下载版本与本机工程的工具链、配方或包 ABI 不一致时停止恢复。切换到匹配的已批准输入，再从空安装树恢复。

## 1. 准备候选

1. 从固定提交取得配方、registry、宿主与目标 triplet、补丁及根 features。
   取得实际编译器、SDK、标准库、CRT 和系统输入的观测值。
   按[配方契约](../manifests/cache/README.md)使用
   `scripts.cache_recipe.freeze` 核对真实工具和脚本，生成冻结身份。
2. 使用 `scripts.cache_build.build` 构建，在仓库外的独立目录收集原生 ZIP。
   使用 `scripts.cache_build.seal` 按安装库存核对包集合、ABI、CONTROL、
   字节和许可证，生成 `cache-manifest.json` 及 `dependency-sbom.json`。
3. 保存当前配方提交和冻结身份。从新工作目录将封存路径交给
   `build(..., restore_cache=sealed)`。确认 vcpkg 以
   `--only-binarycaching` 从只读源恢复，没有编译任何 port，核对安装字节
   并链接运行独立消费样例。将实际结果关联到封存的原始字节。
4. 离线场景还须准备已验证的 vcpkg 工具、配套脚本、registry 对象、
   辅助资产和解析库存。按[同步演练](../tests/cache/sync/README.md)准备
   等值离线输入及其摘要。

## 2. 组装发行与批准

使用 `scripts.cache_catalog.assemble` 传入仓库、完整配方提交、构建器提交、
平台档案、修订号和变体的封存目录与冻结身份。保存输出的
`release-manifest.json`，以及函数列出的原始 ZIP 和变体元数据附件。
包内清单的 `tag` 格式为 `vcpkg-<配方提交前10位>-<平台档案>-r<修订号>`，标识配方与配置。公开链接统一使用 Skia 标签。

发布者先核对候选和授权，再上传草稿。重新读取草稿并逐项匹配完整提交、
附件名、大小和 SHA-256 后方可发布。续传只上传缺件，已有附件一旦与候选
不同就停止。实际渠道的标签、证明和附件需要单独回读。已发布附件保持原样，
修正用新修订号。具体边界见[发布与回退](architecture.md#6-发布与回退)。

消费方核对来源和发布证明后，固定下表中的批准索引。配方和冻结身份
与索引同时保存。在选择缓存前确认它们匹配发行清单和变体。

| 索引字段 | 取值 |
| --- | --- |
| `repository`、`tag` | `AtomUI/AtomUI.SkiaFactory`、`m148-e7c90ecca9-r4` |
| `version_manifest_sha256` | 本版 [manifest.json](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/manifest.json) 的 SHA-256 为 `3dfb261916f953cf71e4a5a2048911d8666ab0639310b5cbfb747948875ca111` |
| `profile`、`variant` | 实际使用的目标档案和变体 |
| `manifest_sha256` | `release-manifest.json` 的完整 SHA-256 |
| `cache_manifest_sha256` | 所选变体的缓存清单完整 SHA-256 |

## 3. 从空安装树恢复

用 `tools.cache_sync.sync` 读取批准索引并同步选定变体。输入为已批准的
HTTPS 附件入口、索引和仓库外的缓存根。同步器先取总清单，再按 `caches[profile]` 下载所选的一个归档。同步器核对大小、摘要、消费方与工厂提交、清单、SBOM 及 ZIP，封存通过后才切换活动缓存路径。仅在包内清单声明完整离线输入时才可完全离线，此时传入
`offline=True` 和 `local_inputs`，缺件立即停止。

对于官方 CMake manifest 集成，从 `binary_sources(approved_cache)` 得到
`VCPKG_BINARY_SOURCES` 的只读值，以 `--only-binarycaching` 安装到独立的
空安装树。使用 `scripts.cache_build.build` 的调用方也可直接传入
`restore_cache=approved_cache`，由其设置上述限制。保持原搭配的配方与工具链，
从实际安装库存复核 ABI 后再使用库。

缺包时先核对仓库、标签、变体、triplet 与 features，再比较实际计算的包 ABI
与清单中的 ZIP 路径及摘要。工具或系统版本变化会改变 ABI，须选择相符的
已批准缓存，或由具备权限的构建者准备候选。普通恢复不得回退到源码构建。
完全离线的工具、registry 或辅助资产不完整时，在离线同步前补齐经核验的文件。

## 4. 回退为同一份已批准组合

发现缺陷时暂停采用有问题的版本。回退时一起选回先前批准的配方提交、
冻结身份和批准索引。核对三者对应同一标签、变体和输入摘要，再恢复到
独立的新安装树，复核实际包 ABI 并运行消费样例。应用继续使用此前可用的
安装树，直到回退组合验证通过。缺失批准索引、已撤回或混用另一份配方的组合
不可采用。历史发行保持可追溯，修复版本单独发布。

## 5. 本机演练

用 `SKIAFACTORY_VCPKG_ROOT` 指定符合工具链清单的 vcpkg 安装。
在 Linux x64 将 CC、CXX 和 PATH 指向已核验的 LLVM、CMake、Ninja 与 ZIP 工具。
在仓库根运行以下测试。

```sh
python3 -B -m unittest discover -s tests/release/cache -v
```

演练生成轻量本地 overlay port，实际运行 vcpkg 构建、封存和从空树恢复。
模拟渠道用内存提供附件，验证单配置发行、批准缺失、撤回以及联合回退。
消费样例编译并运行，读出所恢复的包版本。演练使用合成提交标识和禁用
registry 的本地配方，结论只覆盖这个受控配置。
