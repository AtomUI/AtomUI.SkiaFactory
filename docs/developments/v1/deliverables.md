# v1 交付与验收矩阵

[实施计划](plan.md) · [进度台账](progress.md) · [需求归属](requirements.md)

## 1. 平台开发包

每行由对应平台维护者生成，独立复核人按包外消费工程验收。表内目标链接到该卡的逐目标验收点，首项检查归档，末项覆盖平台特有的错误或能力声明。目标在安装后的真实执行环境核对。共享构建程序的自测与目标的实际消费分开签收。

| RID | 归档目标名 | 唯一生产任务 | 目标与验收 ID |
| --- | --- | --- | --- |
| `linux-x64` | `linux-x64` | [PKG-LNX64](tasks/PKG-LNX64.md) | `linux-x64` [PKG-LNX64.2](tasks/PKG-LNX64.md#验收点) |
| `linux-arm64` | `linux-arm64` | [PKG-LNA64](tasks/PKG-LNA64.md) | `linux-arm64` [PKG-LNA64.2](tasks/PKG-LNA64.md#验收点) |
| `win-x64` | `windows-x64` | [PKG-WNX64](tasks/PKG-WNX64.md) | `windows-x64` [PKG-WNX64.2](tasks/PKG-WNX64.md#验收点) |
| `win-arm64` | `windows-arm64` | [PKG-WNA64](tasks/PKG-WNA64.md) | `windows-arm64` [PKG-WNA64.2](tasks/PKG-WNA64.md#验收点) |
| `osx-arm64` | `macos-arm64` | [PKG-MCA64](tasks/PKG-MCA64.md) | `macos-arm64` [PKG-MCA64.2](tasks/PKG-MCA64.md#验收点) |
| `osx-x64` | `macos-x64` | [PKG-MCX64](tasks/PKG-MCX64.md) | `macos-x64` [PKG-MCX64.2](tasks/PKG-MCX64.md#验收点) |
| `android-arm64` | `android-arm64` | [PKG-ADA64](tasks/PKG-ADA64.md) | `android-arm64` [PKG-ADA64.2](tasks/PKG-ADA64.md#验收点) |
| `android-x64` | `android-x64` | [PKG-ADX64](tasks/PKG-ADX64.md) | `android-x64` [PKG-ADX64.2](tasks/PKG-ADX64.md#验收点) |
| `ios` | `ios` | [PKG-IOS](tasks/PKG-IOS.md) | `ios-arm64` [PKG-IOS.2](tasks/PKG-IOS.md#验收点)<br>`ios-simulator-arm64` [PKG-IOS.3](tasks/PKG-IOS.md#验收点)<br>`ios-simulator-x64` [PKG-IOS.4](tasks/PKG-IOS.md#验收点) |
| `tvos` | `tvos` | [PKG-TV](tasks/PKG-TV.md) | `tvos-arm64` [PKG-TV.2](tasks/PKG-TV.md#验收点)<br>`tvos-simulator-arm64` [PKG-TV.3](tasks/PKG-TV.md#验收点)<br>`tvos-simulator-x64` [PKG-TV.4](tasks/PKG-TV.md#验收点) |
| `maccatalyst` | `maccatalyst` | [PKG-CAT](tasks/PKG-CAT.md) | `maccatalyst-arm64` [PKG-CAT.2](tasks/PKG-CAT.md#验收点)<br>`maccatalyst-x64` [PKG-CAT.3](tasks/PKG-CAT.md#验收点) |
| `browser-wasm-emscripten-3.1.56` | `wasm-emscripten-3.1.56` | [PKG-W310](tasks/PKG-W310.md) | `wasm-emscripten-3.1.56` [PKG-W310.2](tasks/PKG-W310.md#验收点) |
| `browser-wasm-emscripten-6.0.3` | `wasm-emscripten-6.0.3` | [PKG-W603](tasks/PKG-W603.md) | `wasm-emscripten-6.0.3` [PKG-W603.2](tasks/PKG-W603.md#验收点) |

按[首次接入契约](../../architecture.md#43-从下载到首次绘制)，每个目标均须从可移动的最终包按随包 README 跑通最小样例，并逐项核对实际构建参数和公开接入要求。每包交付到独立的仓库外候选目录，名称采用 `skia-<标签>-<归档目标名>.tar.gz`。候选身份取最终文件的 SHA-256。平台签收后由 REL-04 读取同一批真实字节和验证记录，禁止按目录里恰好存在的文件数判断齐套。

## 2. 共享交付与独立缓存

下表的直接消费方依赖对应产物，具体输入在各任务卡中列出。共享工具由复核人对独立夹具重现，真实缓存由相应架构的消费工程核对。所有工具入口和拟写路径均属于研发计划。

| 阶段 | 责任任务 | 交付物 | 直接消费方 |
| --- | --- | --- | --- |
| M0 | [DEF-01](tasks/DEF-01.md) | 平台目录和 RID 校验器 | DEF-03、BLD-02 |
| M0 | [DEF-02](tasks/DEF-02.md) | 源码与配方锁 | BLD-01、REL-02、VCP-01、PAT-01 |
| M0 | [DEF-03](tasks/DEF-03.md) | 开发包清单、构建记录及验证记录的字段约束 | BLD-03、BLD-04、GET-01、REL-01 |
| M1 | [BLD-01](tasks/BLD-01.md) | 核验后的资产集合与独立工作目录 | BLD-02、VCP-02、PAT-01 |
| M1 | [BLD-02](tasks/BLD-02.md) | 可复用的目标构建器与实际编译参数记录 | BLD-03、BLD-06 |
| M1 | [BLD-03](tasks/BLD-03.md) | 单根归档、内容清单与 SHA-256 计算器 | BLD-05、REL-03、PKG-LNX64、PKG-LNA64、PKG-WNX64、PKG-WNA64、PKG-MCA64、PKG-MCX64、PKG-ADA64、PKG-ADX64、PKG-W310、PKG-W603 |
| M1 | [BLD-04](tasks/BLD-04.md) | 可按目标执行的消费样例和结果协议 | BLD-06、PKG-LNX64、PKG-LNA64、PKG-WNX64、PKG-WNA64、PKG-MCA64、PKG-MCX64、PKG-ADA64、PKG-ADX64、PKG-IOS、PKG-TV、PKG-CAT、PAT-04 |
| M1 | [BLD-05](tasks/BLD-05.md) | 按库生成 XCFramework 的组装器 | PKG-IOS、PKG-TV、PKG-CAT |
| M1 | [BLD-06](tasks/BLD-06.md) | 按版本隔离的 wasm32 构建及浏览器验证入口 | PKG-W310、PKG-W603 |
| M3 | [GET-01](tasks/GET-01.md) | 按 RID 安装及回退工具 | REL-03、VCP-03 |
| M3 | [REL-01](tasks/REL-01.md) | 发行清单构建器和完整性检查器 | REL-03 |
| M3 | [REL-02](tasks/REL-02.md) | 发布工具与演练规程 | VCP-04、REL-04 |
| M3 | [REL-03](tasks/REL-03.md) | 开发者指南和安装样例 | REL-04 |
| M4 | [VCP-01](tasks/VCP-01.md) | 可审计的缓存配置与身份计算器 | VCP-02、PAT-01 |
| M4 | [VCP-02](tasks/VCP-02.md) | 原生 ZIP、缓存清单和物料清单生成器 | VCP-03、PAT-02 |
| M4 | [VCP-03](tasks/VCP-03.md) | 按变体选择的下载工具与缓存发行清单生成器 | VCP-04、PAT-03 |
| M4 | [VCP-04](tasks/VCP-04.md) | 缓存发布与回退规程 | VC-LNX64、VC-TSAN、VC-WNX64、VC-MCA64、VC-MCX64、PAT-03 |
| M4 | [PAT-01](tasks/PAT-01.md) | 固定提交的单向同步工具、来源声明与锁文件、仓库外只读快照、分用途补丁清单和换版差异 | PAT-02、PAT-04、PAT-05 |
| M4 | [PAT-02](tasks/PAT-02.md) | 使用原始产品清单的构建入口、输入身份及补丁应用记录 | PAT-03、VC-LNX64、VC-TSAN、VC-WNX64、VC-MCA64、VC-MCX64 |
| M4 | [PAT-03](tasks/PAT-03.md) | 同一批 ZIP 的清单比对工具、独立的批准目录及联合回退演练 | VC-LNX64、VC-TSAN、VC-WNX64、VC-MCA64、VC-MCX64 |
| M4 | [PAT-04](tasks/PAT-04.md) | 逐补丁的消费检查入口与运行结果核验器 | VC-LNX64、VC-TSAN、VC-WNX64、VC-MCA64、VC-MCX64 |
| M4 | [PAT-05](tasks/PAT-05.md) | 配方差异清单、受影响项及升级依据检查入口 | VC-LNX64、VC-TSAN、VC-WNX64、VC-MCA64、VC-MCX64 |
| M5 | [REL-04](tasks/REL-04.md) | 13 个实际归档、两份清单及候选签收结论 | 发行维护者核对整版候选 |
| M4 | [VC-LNX64](tasks/VC-LNX64.md) | 配置 `linux-x64` 的完整只读缓存和独立签收记录 | Skia 消费方在对应架构独立恢复和验证 |
| M4 | [VC-TSAN](tasks/VC-TSAN.md) | 配置 `linux-x64-tsan` 的完整只读缓存和独立签收记录 | Skia 消费方在对应架构独立恢复和验证 |
| M4 | [VC-WNX64](tasks/VC-WNX64.md) | 配置 `windows-x64` 的完整只读缓存和独立签收记录 | Skia 消费方在对应架构独立恢复和验证 |
| M4 | [VC-MCA64](tasks/VC-MCA64.md) | 配置 `macos-arm64` 的完整只读缓存和独立签收记录 | Skia 消费方在对应架构独立恢复和验证 |
| M4 | [VC-MCX64](tasks/VC-MCX64.md) | 配置 `macos-x64` 的完整只读缓存和独立签收记录 | Skia 消费方在对应架构独立恢复和验证 |

配置候选绑定独立 `release-manifest.json` 摘要和变体。ZIP 按完整 ABI 和内容摘要去重。四种桌面配置及 Linux x64 TSan 分别核对两种构建配置，变体间不得共享签收状态。

**PAT-01 交接边界。** [来源与选用检查](tasks/PAT-01.md#验收点)覆盖 .1–.5，单向同步和锁一致性覆盖 .6–.8，离线缓存与并发覆盖 .9–.11，换版、回退和清理覆盖 .12–.13。PAT-02 读取同一受审提交中的来源声明、锁文件及其对应的仓库外快照。PAT-04 读取用途与补丁身份。PAT-05 复核新旧锁及变更依据。补丁快照的离线命中与下表的 vcpkg 二进制恢复分别验收。

### 2.1 Skia 消费方的产品缓存验收

[补丁方案 §3](../../skia-patch-management.md#3-逐项验证定制行为)定义各项预期行为。下表单元格为对应任务的验收点后缀，例如 VC-LNX64 行的 .8 对应 VC-LNX64.8。每一项均须在同一候选的 **Debug 和 Release** 下分别运行。Windows 两行使用同一张卡、两组独立的验收点。

| 任务 | 实际后端 | 015 容量 | 016 拒绝编译 | 017 分派 | 018 所有权 | 019 分配失败 | 020 裁剪 | 021 计时 | 022 图集 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [VC-LNX64](tasks/VC-LNX64.md#验收点) | Vulkan | .8 | .9 | .13 | .14 | .10 | .11 | .15 | .12 |
| [VC-TSAN](tasks/VC-TSAN.md#验收点) | Vulkan | .8 | .9 | .13 | .14 | .10 | .11 | .15 | .12 |
| [VC-WNX64](tasks/VC-WNX64.md#验收点) | Dawn D3D11 | .8 | .9 | — | — | .10 | .11 | — | .12 |
| [VC-WNX64](tasks/VC-WNX64.md#验收点) | Dawn D3D12 | .13 | .14 | — | — | .15 | .16 | — | .17 |
| [VC-MCA64](tasks/VC-MCA64.md#验收点) | Metal | .8 | .9 | — | — | .10 | .11 | — | .12 |
| [VC-MCX64](tasks/VC-MCX64.md#验收点) | Metal | .8 | .9 | — | — | .10 | .11 | — | .12 |

017、018、021 的运行行为依赖 Vulkan。“—”表示该后端没有此运行项，端口中的补丁仍按完整配方应用。表中的每个后缀对应任务卡的一行，结果只登记在原任务。每个候选记录实际设备、架构、变体、构建配置、请求与实际后端及执行数。链接成功或 CPU 回退不能证明 GPU 通过。

| 每张 VC 卡 | 适用范围与核对方式 |
| --- | --- |
| .1–.3 | 保留原始 ZIP、CONTROL、许可证、完整依赖与安装文件审计、只读恢复、缺包失败及本配置特有的拒绝路径 |
| .4 | 对照 PAT-01 的来源声明、锁摘要及有序清单，核对 PAT-02 的实际构建记录与 PAT-05 的差异判定。复现逐项对照批准锁，同修订变更核查受影响的重建与回归，升级另核对[四组检查](../../skia-patch-management.md#52-升级-skia)。材料不全不得采用或更新产品锁 |
| .5 | 在实际编译命令核对 [§4.2](../../skia-patch-management.md#42-应用与编译) 中的桌面共用项与卡片所列平台差异。核对 Graphite 和 CPU、SK_DISABLE_SDF_TEXT、关闭 Ganesh 和 X11、FreeType、HarfBuzz 与 ICU 来源及 Debug 取消 GPU_TEST_UTILS |
| .6 | 用消费方批准工具从可信构建库存核对独立元数据，禁止用待验安装树生成信任依据。经产品 CMake 入口以只读源和 `--only-binarycaching` 恢复，在实际安装树核对公开头、传递库、`SK_DEBUG` 或 `SK_RELEASE` 与 CPU 前景和背景像素。可与 .2 共用一次有效执行 |
| .7 | 用隔离渠道演练联合回退。首次交付尚无历史版本时用两份经核验的隔离组合演练，分别标明版本，不能据此宣称正式渠道已回退 |

## 3. 外部输入与解除条件

以下是启动或签收条件，尚未取得的输入不影响其他独立工作。供应方与复核人应在领取时标明可用环境和版本。

| 供应方 | 需取得的输入 | 接收与停止条件 | 影响 |
| --- | --- | --- | --- |
| 发行与依赖维护者 | 精确 Skia 提交、配方、功能、补丁、构建器提交和可追溯依赖归档 | 以消费方 m148 锁核对来源摘要、许可和 Dawn 修订，逐目标核对实际输入 | DEF-02、BLD-01、真实构建 |
| 平台维护者 | 工具版本、链接器、标准库、最低部署要求、目标 SDK 和设备 | 按[工具链清单](../../../manifests/toolchains.json)优先核验预装项，区分宿主与目标。只在实际运行的架构登记通过 | 所属平台卡和缓存卡 |
| Apple 平台维护者 | Xcode、设备和模拟器 SDK、签名条件，真机及模拟器执行环境 | 各库的平台变体、架构和运行结果必须一一对应。缺目标时列明具体切片 | BLD-05 及 Apple 包 |
| 浏览器维护者 | 两套 Emscripten、配套 .NET SDK 工具、浏览器 | 查工具实际版本并完成各自最小最终链接。版本不符不得代用 | 对应版本的浏览器包 |
| 缓存维护者 | 固定 vcpkg 工具、脚本和 registry、消费配方及资产 | 确认宿主和目标 triplet、ABI、系统输入和可信摘要 | VCP、VC 各任务 |
| Skia 消费方依赖维护者 | 可从构建节点只读取回的完整配方提交、registry、端口、triplet、平台输入、受审差异或批准锁 | 产品输入固定为[消费方提交](../../../manifests/atomvm/source.json)和[补丁锁](../../../manifests/atomvm/patches.lock.json)。固定提交无法读取时停止，禁止自动换源。Linux 普通版与 TSan 分别提供库存及插桩范围。样本提交仅供复核方法使用 | PAT-01、PAT-02、PAT-05 及相应 VC |
| 双方依赖与发行维护者 | 确认元数据生成与批准职责，提供可用的消费方读取入口 | 以同一批 ZIP 交叉核对清单。未定接口可用夹具试验，未确认的部分不得签收 | PAT-02、PAT-03 和 VC 的交接与恢复 |
| Skia 消费方 Windows 维护者 | 可用的 Windows CPU 消费样例及匹配字体管理器入口 | 方案基线的 `tests/conformance/dependencies/skia_consumer.cpp` 在 Windows 分支显式 `#error`。需在选定提交上确认已补齐或提供等价的真实消费入口，分别在 Debug 和 Release 编译、运行并核对像素 | VC-WNX64.6，不阻塞其他平台 |
| Skia 消费方渲染与平台维护者 | 核实 017、021 的设计说明，提供可执行的行为断言、平台环境和升级时绑定新修订的有效结果 | 对照实际调用和设备。缺失或冲突交回负责方。缺少某一架构或后端只阻塞依赖该结果的配置 | PAT-04、PAT-05 及对应 VC |
| 仓库维护者 | 允许发布的目标仓库、明确授权的标签与写权限 | 只在真实发布时供给。演练使用隔离服务，不访问真实写入口 | 发布和发布后核对 |

## 4. 阶段判定

默认分支上的手动打包请求授权 GitHub Actions 将成功原件加入同一版本草稿。默认全量、单个平台组、单 RID 和单缓存配置共用相同的版本身份。逐件核对来源、归档摘要、目标和配置，确认补包不替换已有原件。仅当 13 个 SDK 覆盖 18 个目标、5 个缓存齐备，且 `manifest.json` 与 `SHA256SUMS` 完整匹配时才公开一个下载 Release。核对标签指向实际构建提交，自有附件共 20 个。下表的产品验收、整版放行和批准使用独立记录。

| 阶段 | 核对人 | 依据与可观察结果 |
| --- | --- | --- |
| 计划覆盖 | 计划维护者 | 来源分类、每项需求的唯一任务、验收 ID、前置与交付物对应；核对 13 个 RID 和 18 个目标。保留未落实的外部输入 |
| 研发验收 | 任务复核人 | 对同一定义和候选读取全部适用点、反例与复核意见。共享入口使用源码快照，归档使用文件摘要 |
| 平台发布前 | 发行维护者 | 核对 REL-04 实际清单摘要、源修订、全部目标的首次绘制、下载表、规范包名、构建记录、权限及拟用标签。任何必需项缺失均不能放行 |
| 缓存发布前 | 缓存维护者 | 逐配置核对 VC 当前定义、发行清单摘要、批准元数据、空树恢复、适用补丁行为和回退。共享夹具不得替代真实结果 |
| 产品采用 | Skia 消费方维护者 | 按配方、依赖锁、批准索引及变体核查真实产品验证结果，再决定采用。研发签收不自动授予产品批准 |
| 正式发布后 | 渠道复核人 | 从实际渠道重新读取指定标签、提交、证明和每份附件摘要。平台版对照两份清单，缓存逐变体复核元数据和 ZIP。缺项或错版先暂停采用并保留前一已验证版本 |

经签收的整版正式发行、撤回和批准使用按单独授权执行。正式交付结论须能关联渠道和版本，任务统计不自动产生发布结论。
