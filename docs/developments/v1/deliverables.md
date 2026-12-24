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
| M0 | [DEF-02](tasks/DEF-02.md) | 源码与配方锁 | BLD-01、REL-02、VCP-01 |
| M0 | [DEF-03](tasks/DEF-03.md) | 开发包清单、构建记录及验证记录的字段约束 | BLD-03、BLD-04、GET-01、REL-01 |
| M1 | [BLD-01](tasks/BLD-01.md) | 核验后的资产集合与独立工作目录 | BLD-02、VCP-02 |
| M1 | [BLD-02](tasks/BLD-02.md) | 可复用的目标构建器与实际编译参数记录 | BLD-03、BLD-06 |
| M1 | [BLD-03](tasks/BLD-03.md) | 单根归档、内容清单与 SHA-256 计算器 | BLD-05、REL-03、PKG-LNX64、PKG-LNA64、PKG-WNX64、PKG-WNA64、PKG-MCA64、PKG-MCX64、PKG-ADA64、PKG-ADX64、PKG-W310、PKG-W603 |
| M1 | [BLD-04](tasks/BLD-04.md) | 可按目标执行的消费样例和结果协议 | BLD-06、PKG-LNX64、PKG-LNA64、PKG-WNX64、PKG-WNA64、PKG-MCA64、PKG-MCX64、PKG-ADA64、PKG-ADX64、PKG-IOS、PKG-TV、PKG-CAT |
| M1 | [BLD-05](tasks/BLD-05.md) | 按库生成 XCFramework 的组装器 | PKG-IOS、PKG-TV、PKG-CAT |
| M1 | [BLD-06](tasks/BLD-06.md) | 按版本隔离的 wasm32 构建及浏览器验证入口 | PKG-W310、PKG-W603 |
| M3 | [GET-01](tasks/GET-01.md) | 按 RID 安装及回退工具 | REL-03、VCP-03 |
| M3 | [REL-01](tasks/REL-01.md) | 发行清单构建器和完整性检查器 | REL-03 |
| M3 | [REL-02](tasks/REL-02.md) | 发布工具与演练规程 | VCP-04、REL-04 |
| M3 | [REL-03](tasks/REL-03.md) | 开发者指南和安装样例 | REL-04 |
| M4 | [VCP-01](tasks/VCP-01.md) | 可审计的缓存配置与身份计算器 | VCP-02 |
| M4 | [VCP-02](tasks/VCP-02.md) | 原生 ZIP、缓存清单和物料清单生成器 | VCP-03 |
| M4 | [VCP-03](tasks/VCP-03.md) | 按变体选择的下载工具与缓存发行清单生成器 | VCP-04 |
| M4 | [VCP-04](tasks/VCP-04.md) | 缓存发布与回退规程 | VC-LNX64、VC-TSAN、VC-WNX64、VC-MCA64、VC-MCX64 |
| M5 | [REL-04](tasks/REL-04.md) | 13 个实际归档、两份清单及候选签收结论 | 发行维护者核对整版候选 |
| M4 | [VC-LNX64](tasks/VC-LNX64.md) | 配置 `linux-x64` 的完整只读缓存和独立签收记录 | 对应目标的 C++ 工程独立恢复 |
| M4 | [VC-TSAN](tasks/VC-TSAN.md) | 配置 `linux-x64-tsan` 的完整只读缓存和独立签收记录 | 对应目标的 C++ 工程独立恢复 |
| M4 | [VC-WNX64](tasks/VC-WNX64.md) | 配置 `windows-x64` 的完整只读缓存和独立签收记录 | 对应目标的 C++ 工程独立恢复 |
| M4 | [VC-MCA64](tasks/VC-MCA64.md) | 配置 `macos-arm64` 的完整只读缓存和独立签收记录 | 对应目标的 C++ 工程独立恢复 |
| M4 | [VC-MCX64](tasks/VC-MCX64.md) | 配置 `macos-x64` 的完整只读缓存和独立签收记录 | 对应目标的 C++ 工程独立恢复 |

配置候选绑定独立 `release-manifest.json` 摘要和变体。ZIP 按完整 ABI 和内容摘要去重。四种桌面配置及 Linux x64 TSan 分别核对两种构建配置，变体间不得共享签收状态。

## 3. 外部输入与解除条件

以下是启动或签收条件，尚未取得的输入不影响其他独立工作。供应方与复核人应在领取时标明可用环境和版本。

| 供应方 | 需取得的输入 | 接收与停止条件 | 影响 |
| --- | --- | --- | --- |
| 发行与依赖维护者 | 精确 Skia 提交、配方、功能、补丁、构建器提交和可追溯依赖归档 | 对照来源摘要、许可、Dawn 修订。首版输入尚待冻结 | DEF-02、BLD-01、真实构建 |
| 平台维护者 | 工具版本、链接器、标准库、最低部署要求、目标 SDK 和设备 | 按[工具链清单](../../../manifests/toolchains.json)优先核验预装项，区分宿主与目标。只在实际运行的架构登记通过 | 所属平台卡和缓存卡 |
| Apple 平台维护者 | Xcode、设备和模拟器 SDK、签名条件，真机及模拟器执行环境 | 各库的平台变体、架构和运行结果必须一一对应。缺目标时列明具体切片 | BLD-05 及 Apple 包 |
| 浏览器维护者 | 两套 Emscripten、配套 .NET SDK 工具、浏览器 | 查工具实际版本并完成各自最小最终链接。版本不符不得代用 | 对应版本的浏览器包 |
| 缓存维护者 | 固定 vcpkg 工具、脚本和 registry、消费配方及资产 | 确认宿主和目标 triplet、ABI、系统输入和可信摘要 | VCP、VC 各任务 |
| 仓库维护者 | 允许发布的目标仓库、明确授权的标签与写权限 | 只在真实发布时供给。演练使用隔离服务，不访问真实写入口 | 发布和发布后核对 |

## 4. 阶段判定

| 阶段 | 核对人 | 依据与可观察结果 |
| --- | --- | --- |
| 计划覆盖 | 计划维护者 | 来源分类、每项需求的唯一任务、验收 ID、前置与交付物对应；核对 13 个 RID 和 18 个目标。保留未落实的外部输入 |
| 研发验收 | 任务复核人 | 对同一定义和候选读取全部适用点、反例与复核意见。共享入口使用源码快照，归档使用文件摘要 |
| 平台发布前 | 发行维护者 | 核对 REL-04 实际清单摘要、源修订、全部目标的首次绘制、下载表、规范包名、构建记录、权限及拟用标签。任何必需项缺失均不能放行 |
| 缓存发布前 | 缓存维护者 | 逐个核对选定 VC 任务的清单、变体和空树恢复结果。单配置单独移交 |
| 正式发布后 | 渠道复核人 | 从实际渠道重新读取指定标签、提交、证明和每份附件摘要。平台版对照两份清单，缓存逐变体复核元数据和 ZIP。缺项或错版先暂停采用并保留前一已验证版本 |

真实发布、撤回和渠道回读按单独授权执行。正式交付结论须能关联渠道和版本，任务统计不自动产生发布结论。
