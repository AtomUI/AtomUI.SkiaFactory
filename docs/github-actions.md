# AtomUI.SkiaFactory GitHub Actions 工作流与运行指南

[总体架构](architecture.md) · [关键模块设计](module-design.md) · [补丁维护](skia-patch-management.md) · [交付矩阵](developments/v1/deliverables.md)

**选择范围 → GitHub Actions 编译和组包 → 自动创建 GitHub Release → 从 Assets 下载。** 维护者只需启动一次工作流。CI 工件用于作业间传递和失败排查，用户的下载入口是 [Releases](https://github.com/AtomUI/AtomUI.SkiaFactory/releases)。

[工作流定义](../.github/workflows/)负责调度，[共用入口](../scripts/actions/__main__.py)负责执行与校验。产品签收沿用原任务卡和台账。

## 1. 默认全平台打包与按需选择

在 **Actions → Platform packages → Run workflow** 中选择默认分支。保持 `target=all` 和 `mode=package` 构建 13 个平台包、18 个目标，或改选平台组或 RID。全部选定包成功后，`downloads` 作业自动创建一个 Release，上传原始包，在运行摘要列出下载链接。开发者无需下载到本机测试、另开发布流程或手动上传。

![GitHub Actions 如何把选定的目标编译成 GitHub Release 下载包？](diagrams/actions-platform.svg)

### 1.1 手动输入

| 参数 | 类型与默认值 | 语义 |
| --- | --- | --- |
| `target` | 单选，默认 `all` | 全平台、平台组或精确 RID。单包只调度该 RID 所需的构建目标 |
| `mode` | 单选，默认 `package` | `plan` 只展开矩阵和检查配置，`package` 编译、组包并重开校验，`verify` 在出包后追加目标环境验证 |
| `revision` | 正整数，默认 `1` | 新批次的发行修订。首次省略修订后缀，后续使用 `-r2` 等。下载标签由发布作业自动创建 |
| `reuse_lock` | 可选，默认空 | 格式为 `<run_id>/<artifact_id>/<sha256>`。指定原批次的运行、冻结输入工件与锁摘要。补包时沿用该锁，修订与配方必须匹配 |

GitHub 的 [`choice` 输入](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatchinputs)每次只能选择一项。工作流把 `all` 放在首项并显式设为默认值。选择平台组时，由矩阵生成器一次展开组内所有 RID。以下为 `platform.yml` 的平台参数定义。

```yaml
on:
  workflow_dispatch:
    inputs:
      target:
        description: "打包范围（全部平台、平台组或单个 RID）"
        type: choice
        default: all
        options:
          - all
          - linux
          - windows
          - macos
          - android
          - wasm
          - linux-x64
          - linux-arm64
          - win-x64
          - win-arm64
          - osx-arm64
          - osx-x64
          - android-arm64
          - android-x64
          - ios
          - tvos
          - maccatalyst
          - browser-wasm-emscripten-3.1.56
          - browser-wasm-emscripten-6.0.3
```

通过 GitHub CLI 触发时，以下命令依次使用默认全平台范围、选择 Windows 两种架构、只构建 Windows x64，以及构建 iOS 并验证全部切片。

```sh
gh workflow run platform.yml -f mode=package
gh workflow run platform.yml -f target=windows -f mode=package
gh workflow run platform.yml -f target=win-x64 -f mode=package
gh workflow run platform.yml -f target=ios -f mode=verify
```

下拉框选项随工作流文件提交。维护时按[平台目录](../manifests/platforms.json)和[平台组映射](../scripts/actions/matrix.py)更新选项，代码检查逐项比对。省略 `target` 时使用默认值 `all`。显式传入空字符串、未知名称、大小写错误、切片 ID 或附件别名时拒绝执行，禁止把错误输入回退成全平台构建。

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

`all` 展开为 **13 个 RID、18 个构建目标**。例如 `windows` 生成两份归档，`win-arm64` 只生成一份，`ios` 的三个目标合成一份。每个 XCFramework 的每个传递库都必须覆盖同一组切片。缺少任一切片时该 RID 失败。

## 2. 工作流划分

消费方产品依赖选择 **vcpkg binary caches**。选择 `linux-x64` 构建 m148 的普通版，`linux-x64-tsan` 生成独立变体。两者都使用固定消费方端口。**Platform packages** 的通用 Linux 配方是 m160，不能替代产品缓存。

工作流放在 `.github/workflows/`。使用 [`workflow_dispatch` 的单选输入](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatchinputs)提供操作入口，使用 [`workflow_call`](https://docs.github.com/en/actions/how-tos/reuse-automations/reuse-workflows)复用验证与回读逻辑。手动入口随默认分支部署。只对仓库检查设置自动触发，手动打包授权本次构建和下载 Release，输入更新另行触发。

| 文件 | 触发与输入 | 主要产出 |
| --- | --- | --- |
| [`checks.yml`](../.github/workflows/checks.yml) | PR、主分支推送、手动 | 工作流语法、矩阵与清单一致性、台账校验、隔离测试和实际执行数 |
| [`patches.yml`](../.github/workflows/patches.yml) | 手动选择 `update`、`locked` 或 `check`，更新需完整的消费方提交 | 只读同步快照及候选声明、补丁锁、差异报告。复核后由维护者成对提交 |
| [`platform.yml`](../.github/workflows/platform.yml) | 手动，按第 1 节选择范围 | 冻结输入、各 RID 的开发包、组包回执、批次索引和下载 Release |
| [`cache.yml`](../.github/workflows/cache.yml) | 手动选择缓存配置、修订号和验证模式 | 按配置封装原始 ZIP、变体清单、SBOM 和发行清单，附至下载 Release |
| [`verify.yml`](../.github/workflows/verify.yml) | 构建工作流调用，或手动指定已有候选和验证范围 | 按目标、后端或缓存变体关联的验证记录，可单独补做设备检查 |
| [`candidate.yml`](../.github/workflows/candidate.yml) | 手动选择平台整版或缓存配置，传入已复核的工件索引 | 只读重取、核对签收和生成候选清单，输出供审批的摘要 |
| [`publish.yml`](../.github/workflows/publish.yml) | 手动指定候选、目标仓库、标签、清单摘要及发布操作 | 创建或续传同一草稿，审批后发布，触发独立回读 |
| [`audit.yml`](../.github/workflows/audit.yml) | 发布后调用或手动指定版本 | 只读核对真实渠道上的标签、提交、证明、清单与附件，输出逐项差异 |

GitHub Actions 负责调度、环境隔离和传递文件。平台解析、完整性判断、组包和摘要校验集中在仓库 Python 入口。所有构建、检查与交付命令在 Actions 节点执行。工作流不改写任务台账、复核人或签收结果。

### 工作流之间传递什么

| 交接 | 传递内容 | 接收方校验 |
| --- | --- | --- |
| 构建 → 验证 | 工件引用、候选类型、RID 或缓存配置、目标集合 | 从受信运行重取原件，重新计算摘要。只接受属于该候选的目标和后端 |
| 验证 → 组装 | 每个候选的回执、[验证记录](../schemas/verification.json)或缓存恢复记录、对应的复核提交 | 从记录反查原件与实际执行环境。缺少必验记录时列出差异，保留已完成的其他证据 |
| 组装 → 发布 | 候选索引引用、预期清单摘要、标签、构建器提交和签收依据 | 先核验签收，再逐附件复算。手填的标签、仓库和摘要须与受审记录一致 |
| 发布 → 回读 | 仓库、固定标签、预期提交、清单及附件摘要 | 从发行渠道重新获取，禁止以构建目录或发布作业的本地副本代替 |

跨运行引用沿用 `reuse_lock` 的三段格式，摘要取该次交接的锁、索引或清单原始字节。多次运行的索引显式列出每个 RID 对应的工件与证明。工件 ID 用于查找，签收记录和批准索引用于判定可信版本。生产者与验证者各自保存实际执行记录。

## 3. 平台开发包的作业契约

### 3.1 按 RID 展开矩阵

1. **选择。** 读取 [`load_platforms`](../scripts/targets.py) 与[工具链清单](../manifests/toolchains.json)，把选择值展开为去重的 RID 集合。每个矩阵成员包含完整目标集合、构建宿主、工具链档案和受审配方位置。先过滤再调度，禁止启动无关平台的作业。
2. **冻结。** 从受审的源码声明与目标配方读取输入。调度前将工厂提交、发行修订及清单与配方摘要写入 `batch.json`。构建节点重算并比对批次锁，再用 [`resolve.freeze`](../scripts/resolve.py) 核验源码提交、归档摘要、Dawn 和补丁顺序。批次由源码、构建器、共同配方摘要和发行修订共同标识，另存每个目标的配方、工具及 SDK 身份。选择范围、运行编号和时间不参与共同配方摘要。单包只准备自身依赖。
3. **构建。** 以 [动态作业矩阵](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations)为每个 RID 调用同一份构建逻辑，配置 `fail-fast: false`。单目标直接调用 [`build.build`](../scripts/build.py)。Apple 多目标包在匹配的 Mac 节点按切片隔离构建，再按平台变体合并、逐库核验。
4. **组包。** 从实际编译记录、文件库存、许可证和样例生成 [`package.assemble`](../scripts/package.py) 所需的 `build_info`、`build_records`、`files` 和 `run_note`。核对所选 RID 和目标集合，重开归档并复算文件名、字节数、归档摘要和包内构建记录摘要。
5. **交付。** 所有选定归档通过完整性检查后，发布作业核对批次和目标集合，创建草稿、附包、公开并回读。单个目标失败不影响其余目标继续打包，整次运行报告失败，成功工件留在 Actions 中，禁止公开残缺的 Release。

**选择与执行分离。** 例如只选 `ios` 时，矩阵只有一个出包作业。它包含 `ios-arm64`、`ios-simulator-arm64`、`ios-simulator-x64` 三个构建目录，分别保留有效参数和宏。验证阶段才按三种执行环境分派。不能用运行成功的一片覆盖另外两片。

**配置检查。** `plan` 模式输出每个 RID 的任务 ID、目标、宿主、工具清单和缺失输入，不下载源码。平台配方路径以[各平台任务卡](developments/v1/deliverables.md#1-平台开发包)为准。正式出包从所选工厂提交获取配方及样例，缺少所选平台的最低部署要求、功能、依赖来源或编译配置时，在编译前明确失败。禁止用开发参考的版本号填充产品输入。

### 3.2 单包交付与跨次复用

每次运行的工件名包含用途、RID、运行 ID 和尝试序号，避免重试覆盖。工件内的归档保持[标准命名](architecture.md#41-版本与文件布局)，不加入运行编号。以下为选择 `win-x64` 时的内容示例。

```text
skia-package-win-x64-<run_id>-<attempt>/
├── skia-m160-8545bf8ac9-windows-x64.tar.gz
├── receipt.json
└── SHA256SUMS
```

单包校验文件只列该归档。回执记录 RID、实际目标、标签、字节数、归档与构建记录的摘要、冻结输入引用。运行结束后汇总工件 ID 和回执摘要到 `candidate-index.json`，只用于定位候选。单包流程创建仅含所选包的下载 Release。单包不生成整版 `manifest.json`，不向正式下载器提供不完整清单。

**跨次复用示例。** 首次选择 `all`，其中 Windows ARM64 构建失败，其余 12 包保留。再次选择 `win-arm64`，在同一构建器提交上用 `reuse_lock` 指向第一次的冻结输入。补包验证并签收后，组装器从明确列出的两次运行取回 13 个原始归档。每个 RID 恰好出现一次。修订、构建器、源码、共同配方或目标输入不匹配时拒绝混用。

工作流按仓库、运行 ID、尝试序号和工件 ID 精确读取 [Actions 工件](https://docs.github.com/en/actions/tutorials/store-and-share-data)，复核来源工作流、提交和内部文件摘要。传输容器摘要与内部归档摘要分别记录。进入签收的候选按内容摘要保存在受控的只读存储中，保留至发布、消费和回退引用全部解除。工件过期后只允许从可核验的留存副本恢复相同字节。重新编译产生的不同字节重新验证、签收。

## 4. 消费方补丁与 vcpkg 缓存

**补丁同步。** [同步入口](../manifests/atomvm/README.md)只读取得固定提交。`--update` 生成候选，`--check --input` 复核差异，`--locked` 使用同一工厂提交中受审的声明和锁。仓库外只读快照按锁摘要隔离。生产作业禁止自动更新锁、读取邻近工作区或回退到通用平台配方。私有配方和补丁原件只进入受控存储。

**缓存生产。** `cache.yml` 的 `profile` 可单选 `linux-x64`、`linux-x64-tsan`、`windows-x64`、`macos-arm64`、`macos-x64` 或 `all`。这里的值是配置选择键，按配方映射到实际平台档案和变体。每种配置独立调用 [配方预检](../scripts/cache_recipe.py)、[构建与封存](../scripts/cache_build.py)和[缓存清单组装](../scripts/cache_catalog.py)。Linux 两种变体分别验证，只有包 ABI 与 ZIP 摘要都相同的附件可以共用。共用发行清单时先固化变体集合和清单摘要，再由各配置独立签收。

**独立恢复。** 从空安装树按 [只读缓存契约](cache.md#3-从空安装树恢复)使用 `--only-binarycaching`，分别编译、链接、运行 Debug 和 Release。核对原始 ZIP、CONTROL、安装字节、传递依赖和 SBOM。工厂与消费方分别保存自己的元数据，用同一批 ZIP 交叉核对。缺包禁止回退源码编译。

**产品验证。** [PAT-02](developments/v1/tasks/PAT-02.md) 约束产品构建输入，[PAT-03](developments/v1/tasks/PAT-03.md) 约束元数据交接，[PAT-04](developments/v1/tasks/PAT-04.md) 约束行为验证，[PAT-05](developments/v1/tasks/PAT-05.md) 核对升级证据。Linux 两种配置各验 8 项，Windows 两个后端各验 5 项，两种 Mac 架构各验 5 项，按[逐后端矩阵](developments/v1/deliverables.md#21-skia-消费方的产品缓存验收)归属。缓存按配置发布，独立于平台整版。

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

## 6. 下载 Release 与整版采用

### 6.1 默认下载流程

1. [发布作业](../scripts/actions/download_release.py)只接受默认分支上手动启动的打包运行。`plan`、PR 和日常代码检查没有发布权限。其他分支可以生成工件，不能公开下载版本。
2. 校验同一次运行的索引、工厂提交、锁、各包回执、包名、大小和 SHA-256。以 `build-<类型>-<选择范围>-<运行 ID>` 命名，标签指向构建提交。Release 的 **Assets** 只附下载包，摘要放在说明内。平台包保持原始文件名，缓存包按配置保留各自的原生 ZIP 和元数据。
3. 标签被占用或附件冲突时停止。续传只允许补齐同一草稿的缺件，公开后不替换附件。创建后核对远端标签、附件集合、大小和摘要。修订后启动新的运行，使用新标签。
4. 若产品要求额外证明，可独立触发目标验证或使用已签收的整版流程。运行在 GPU、模拟器、真机或浏览器上的结果分别记录。以下准入条件用于正式采用，不要求普通下载用户执行这些步骤。

#### 恢复一次上传

草稿刚创建时，GitHub 列表可能短暂不可见。发布器会有限次重读同一条记录，不重复创建。若构建期间默认分支的工作流文件已改变，给早期提交创建 Release 可能触发 [GitHub 的工作流权限检查](https://docs.github.com/en/rest/releases/releases#create-a-release)。遇到 403 时先核对来源提交、附件摘要和当前权限。维护者可以为已核对的原提交建立同名草稿，保持原始说明与摘要不变，然后仅重跑 `downloads`。已公开的同名标签、异字节附件或不匹配的草稿均拒绝续传。不得改用新提交挂接旧包。

首次 m148 Linux 两个下载版均按这一路径恢复。GitHub Actions 完成原件上传、公开和远端核对，下载见[缓存指南](cache.md#m148-linux-x64-下载)。

### 6.2 已签收候选的准入

复核人按[任务台账](developments/v1/progress.md)和对应的验收记录确认具体候选。组装器从受信的复核提交读取任务定义、状态、候选摘要和逐项结论。构建器提交标识生成附件的代码，复核提交标识签收依据，两者分别固定。运行成功不能自动关闭任务。

| 类型 | 汇总条件 | 交付内容 |
| --- | --- | --- |
| 平台整版 | 13 项 `PKG-*` 均已签收，归档摘要与原件一致，18 个唯一目标齐全且必验检查通过 | 13 个归档、`manifest.json`、`SHA256SUMS` 和下载表 |
| 缓存发行 | 选定的 `VC-*` 对应当前发行清单摘要和变体，独立恢复、行为验证及复核通过 | `release-manifest.json`、各变体的缓存清单、SBOM 和原始 ZIP |

平台汇总调用 [`scripts.assemble`](../scripts/assemble.py) 生成清单，重算归档集合并按 `--check` 的规则比较输出字节，对同批原始归档逐项重取。生成候选后按 [REL-04](developments/v1/tasks/REL-04.md) 签收其清单摘要，正式发布时再核对该签收。缓存发布独立读取对应配置的签收。两条路径都禁止在汇总或发布阶段重新编译、换包或压缩原件。

### 6.3 权限与回退

1. **默认只读。** 检查、构建、验证只授予 `contents: read`，跨运行读工件按需增加 `actions: read`。跨仓库同步使用仅可读取指定来源的授权。第三方 Action 固定完整提交，参数经白名单校验。外部 PR 只跑隔离检查，不能接触私有快照、设备、签名或发布凭据。[权限配置](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#permissions)与[工作流安全规范](https://docs.github.com/en/actions/reference/security/secure-use)约束执行环境。
2. **单独授权。** `publish.yml` 从受保护的工作流版本运行。只读预检列出目标仓库、标签、构建器提交、清单摘要和附件差异。通过[发布环境审批](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)后，仅实际写入作业取得目标仓库的 `contents: write` 或等效发布授权。该作业不执行工件内的脚本。相同仓库和标签串行，禁止取消正在上传的发布。
3. **草稿与续传。** 复用 [发布器](../scripts/release.py) 的候选和传输接口。先上传草稿，已有附件逐项核对，只补相同候选的缺件。标签占用、附件异字节或权限范围错误均停止。确认[不可变发行](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases)后发布，标签指向构建器提交。
4. **回读与撤回。** `audit.yml` 从正式渠道重取全部附件并重新计算摘要。发现回归时停止采用该版本，按授权登记撤回，恢复前一个已验证的标签和清单。缓存同步恢复配方、依赖锁、批准索引与对应缓存。原标签和附件保持不变，修复另发新修订。

## 7. 验收范围

| 顺序 | 交付重点 | 必须证明的行为 |
| --- | --- | --- |
| 1 | 选择器、配置检查、矩阵与工作流语法 | 保持默认值或省略 `target` 均与显式 `all` 一致，覆盖 13 个 RID、18 个目标。逐一检查 5 个平台组和 13 个单包选项。未知值、显式空值和漂移的下拉框均失败 |
| 2 | Linux x64 从源码到单包 | 在干净节点用受审配方准备依赖，生成真实构建记录和组包输入。仅下载一个标准归档，在独立目录重开并核对摘要 |
| 3 | 其余平台适配和独立验证 | 覆盖全部目标，单独验证 Catalyst 目标映射、Apple 依赖切片、两套浏览器运行库及 Windows 两个后端。缺件不出包，缺设备保留验证缺口 |
| 4 | 补丁同步与缓存交接 | 先以 Linux 普通版和 TSan 验证相同输入摘要下的不同 ABI，再逐配置验证恢复。缺锁、错变体或混用元数据时拒绝 |
| 5 | 多次运行汇总、受控发布与回读 | 用隔离服务演练 12 包加 1 补包、摘要不符、未授权写入、草稿中断及回退。真实渠道写入单独授权 |

## 8. 部署与操作

### 8.1 运行节点

将工作流与 [Python 入口](../scripts/actions/) 一起合入默认分支。首次部署可先运行 `plan`，确认任务、配方和节点选择。缺配方或样例的目标在托管节点报告缺项，不占用设备。`plan` 不探测远端硬件，也不承诺节点可用。

| 用途 | 节点或环境 | 所需输入 |
| --- | --- | --- |
| 检查、计划、索引、候选与渠道操作 | `ubuntu-latest` | 从工具链清单读取 Python 系列，按 [依赖表](../schemas/requirements.txt) 安装 JSON Schema 校验器 |
| Android 双架构开发包 | `ubuntu-24.04` | 固定 NDK 27.3.13750724、API 28 与共享 libc++。ARM64 和 x64 使用各自的编译器驱动和目标库 |
| Linux ARM64 平台包 | `ubuntu-24.04-arm` | 使用 AArch64 宿主工具，依据冻结的 Ubuntu 索引读取 arm64 sysroot，逐库核对 ELF 机器类型 |
| Linux x64 平台包、普通与 TSan 缓存 | `ubuntu-24.04` | 从公开来源按摘要取回 Skia、GN、依赖与 sysroot。受审配方和随包样例必须进入同一工厂提交 |
| macOS 与 Windows 产品缓存 | `macos-26`、`macos-26-intel`、`windows-2025-vs2026` | 逐配置核对宿主、编译器、Xcode 或 Visual Studio 与 SDK 的受审版本。镜像标签仅负责调度 |
| 其他平台包 | `skia-build-linux`、`skia-build-windows`、`skia-build-macos` | 选择与配方宿主一致的节点。`SF_SDK_ROOT/<目标 ID>` 存放对应 SDK，`SF_ASSET_CACHE` 可指向仓库外按 SHA-256 保存的资源缓存 |
| 补丁同步 | `self-hosted`、`skia-patches` | `SF_PATCH_CACHE` 指向独立快照存储。`SF_MIRROR`、`SF_REGISTRY_MIRROR`、`SF_SKIA_ARCHIVE` 可指定只读输入。检查候选时挂载生成候选所用的快照 |
| 独立验证 | `skia-verify-platform-<目标 ID>` 或 `skia-verify-cache-<配置>` | 例如 `skia-verify-platform-windows-arm64`、`skia-verify-platform-ios-simulator-x64`。绑定相应设备和 SDK，设备独占时只运行一个作业 |
| 构建下载 | 默认分支上的 `downloads` 作业 | 自动使用当前仓库的 `GITHUB_TOKEN` 上传附件。无需另行触发或提供管理凭据 |
| 经签收的正式发行 | `skia-release` 环境 | 默认分支保护、审核人、不可变发行和只读环境密钥 `SKIA_POLICY_READER`。它仅用于[查询不可变发行策略](https://docs.github.com/en/rest/repos/repos#check-if-immutable-releases-are-enabled-for-a-repository)，授予目标仓库 Administration 只读权限。实际上传使用该作业的 `GITHUB_TOKEN` |

自管节点提供 Git、Bash、`python`、符合清单的 Python 3.12、`jsonschema`、GitHub CLI 和对应 SDK。构建节点还需 `psutil==7.2.2`。`SF_JOBS` 限制 Ninja 并行数，默认 2。`SF_JOB_MIB` 按实测的单任务峰值设置，默认 1536 MiB。小内存 Apple Silicon 节点限制为一个编译任务并预留 1280 MiB，其余节点预留 4096 MiB，构建目录至少预留 8192 MiB 空间。工作目录在 `RUNNER_TEMP` 下按作业新建。只将可信分支和标签授权给 `skia-build` 和 `skia-verify` 环境。`skia-preflight` 只在托管节点报告缺项，不配置凭据。

**平台输入。** `profiles/<target_name>.json` 声明 RID、源码身份、依赖归档和许可证、GN 工具身份、公共参数、目标参数、库列表、公开头、样例摘要、ABI、功能及接入要求。样例从 `tests/consumer/<target_name>/` 读取。Linux 的 `sysroot.packages` 按归档摘要解包。其他 SDK 的 `sdk_inventory` 指定 `files` 和 `files_sha256`，`sdk_tools` 为非 LLVM 编译器及归档器提供相对路径、版本与摘要。多切片包在 `slices` 中逐目标填写差异项，使用同一源树的公共头和同一套依赖库。具体约束见[平台构建](../scripts/actions/platform.py)和[Apple 组装](../scripts/package_apple.py)。

**缓存输入。** `profiles/cache/<配置>.json` 记录 `profile`、`variant`、`lock_sha256` 和 `recipe`。`recipe` 固定产品里程碑，节点将消费方检查器核验的工具、系统库和编译选项写入仓库外的派生锁。提交、triplet、特性及补丁顺序从消费方锁读取。云端通过 `ACCESS_TOKEN` 只读取固定消费方提交，构建进程仅接收核验过的输入和本次报告。`SF_OFFLINE=1` 只允许从本地取得已有的锁定补丁快照。二进制恢复始终禁止缺包时源码编译。

**验证入口。** Linux 运行随包 CMake 样例，再用 `SF_VULKAN_DEVICE` 指定的渲染节点核对 Vulkan。其余设备和缓存配置使用节点预装的 `SF_PROBE` 绝对路径。验证进程按顺序传入候选类型、目标 ID 或缓存配置、已移动的包目录或空树恢复后的安装目录、回执路径。探针成功退出并将含 `results` 数组的 JSON 写到标准输出，诊断信息写到标准错误。探针来自受控节点，禁止从下载工件选择可执行入口。

- 平台记录遵循[验证格式](../schemas/verification.json)。原生目标分别报告结构、链接、CPU 和对应 GPU。浏览器报告结构、链接和 WebGL 2，并按[浏览器验证入口](../scripts/wasm.py)核验 SDK 与运行库。
- 缓存记录按[逐后端矩阵](developments/v1/deliverables.md#21-skia-消费方的产品缓存验收)逐配置、逐点返回。每条包含 `profile`、`manifest_sha256`、`configuration`、`point`（验收点末段数字）、`status`、`executed`、`exit_status`、`environment`、`device`、`backend`、`actual_backend`、`submitted`、`readback`。Debug 和 Release 都需要完整观察。恢复、行为核对与最终人工复核各自独立。

### 8.2 工件交接

每次上传后的步骤摘要给出三段引用。按用途复制整串，保留运行 ID、工件 ID 和内部文件 SHA-256。传输 ZIP 的摘要由下载入口另行核对。

| 操作 | 传入的引用 |
| --- | --- |
| 补包 | `reuse_lock` 使用 `lock` 的 `batch.json` 引用。选择同一工厂提交并填写原修订号 |
| 补验 | `verify.yml` 选择原构建器提交，`index` 填 `candidate-index.json` 引用，`scope` 选 `all`、包名对应的 RID 或一个目标 ID |
| 复核补丁 | `patches.yml` 的 `check` 使用 `update` 生成的 `patches.lock.json` 引用，留空则检查当前提交中的声明与锁 |
| 组装 | `candidate.yml` 的 `indexes` 和 `proofs` 分别填写一份或多份索引、逐目标 `verification.json` 引用，多项用英文逗号分隔。缓存还需填写单个 `profile` |
| 发布与回读 | `candidate` 使用 `candidate.json` 引用，`manifest` 填已签收的发行清单摘要。`repository` 填当前仓库全名，`tag` 与清单一致。`draft` 只准备草稿，`publish` 核验后发布并调用回读 |

[GitHub 传输入口](../scripts/actions/channel.py)拒绝覆盖原附件。回读通过 [gh release verify-asset](https://cli.github.com/manual/gh_release_verify-asset) 逐一核验证明，并上传 `audit.json`。Actions 工件受保留期限制，签收原件需另行留存。引用过期时读取失败，禁止通过重编译补造旧版本。

### 8.3 在云端查看结果

在 GitHub Actions 运行摘要查看选择范围、失败原因、Release 和附件链接。作业下载失败时先看对应步骤与目标，核对原始摘要再重试。日常出包无需运行本机命令。

流程图由[生成脚本](diagrams/actions-platform.py)维护。
