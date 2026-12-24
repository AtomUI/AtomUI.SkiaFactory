# v1 需求与验收归属

[实施计划](plan.md) · [任务台账](progress.md) · [交付矩阵](deliverables.md)

## 1. 来源和适用范围

- 首版范围以[架构设计 v1](../../architecture.md)和本次要求的完整 13 个 RID 为准。规划基线的文档 SHA-256 为 `60c3f2b507ffbc07f268ebaec814da3dec532429b846cf47d15142d5fa246c31`。首次规划时仓库尚无提交。此摘要标识设计文本，不是可交付的构建候选。
- 架构维护者负责范围与版本，任务负责人负责实现和验收准备，复核人核对实际对象。每行一个独立需求范围。精确的可观察判据与必要失败情形由链接的任务卡定义。
- 规划时核对了设计、配图和本地归档清单。仓库尚无实际发行配方、预编译候选或已执行的产品验收。工具版本、供给与签收责任见[外部输入](deliverables.md#3-外部输入与解除条件)。

| 架构章节 | 分类 | 纳入或排除的内容 |
| --- | --- | --- |
| §1、§2.1 | 交付需求 | 两类发行独立。生产者、消费方、异常处理和回退责任见交付表 |
| §2.2、§2.3、§2.4 | 强制约束 | 文件归属、入口权限、输入冻结、宿主与目标隔离、缓存身份、并发及清理 |
| §3、§3.1、§3.2、§3.3 | 平台需求 | 逐 RID 验收。公共构建和判据只做一次，目标运行各自取证 |
| §4.1 至 §4.4 | 公开契约 | 规范包名、随包入口、可重定位样例、有效编译参数、公开链接要求、许可证、摘要和消费选择 |
| §5.1 至 §5.4 | 缓存需求 | 唯一配方、四种桌面平台配置与 Linux TSan、独立准入及只读恢复 |
| §6.1、§6.2 | 工具需求和流程约束 | 研发负责授权边界、草稿续传与回退演练。外部发布和真实渠道核对单独授权 |
| §7.1、§7.2 | 分阶段验收 | 结构、链接、目标执行、错误和恢复路径，按候选身份核对，不跨架构、后端或变体复用 |
| §7.3 | 变更约束 | 源码变动沿依赖复核，归档变更重绑摘要，纯文字修订只核对文档 |
| §1、§7.2 | 排除 | 下游应用认证、未声明的运行能力不计入本次交付。不能将未测能力写成支持 |

工具链选择以[工程原理规范 §2.4](../../engineering-standards.md#24-工具链选择与准备)和[工具链清单](../../../manifests/toolchains.json)为准。BLD-01 负责预装探测、缓存与按需下载，BLD-02 负责按宿主和目标使用已核验的组件，VCP-01 负责严格配方匹配。各卡片的定义版本以当前文件为准。清单登记的版本与附件不构成构建或平台验收结果。

[开发包契约](../../architecture.md#4-开发包契约)由 DEF-01、DEF-03 固定命名和字段，BLD-02 采集生效参数，BLD-03 组包，BLD-04 提供移动目录后的接入验证。每个 PKG 任务的首项核对真实归档，其后各目标项按 README 独立接入。REL-01、REL-03、REL-04 分别核对发布表、使用指南和整版候选。各项仍由下表中的唯一任务签收。

## 2. 需求到任务

| 需求 | 依据章节 | 独立验收范围 | 唯一责任任务 | 验收点 |
| --- | --- | --- | --- | --- |
| R-DEF-01 | §1、2.2、3、4.1 | 平台目录和 RID 校验器 | [DEF-01](tasks/DEF-01.md) | DEF-01.1、DEF-01.2、DEF-01.3、DEF-01.4 |
| R-DEF-02 | §2.1、2.3、4.1 | 源码与配方锁 | [DEF-02](tasks/DEF-02.md) | DEF-02.1、DEF-02.2、DEF-02.3 |
| R-DEF-03 | §2.4、4、7.2 | 开发包清单、构建记录及验证记录的字段约束 | [DEF-03](tasks/DEF-03.md) | DEF-03.1、DEF-03.2、DEF-03.3、DEF-03.4 |
| R-BLD-01 | §2.1、2.3、2.4 | 核验后的资产集合与独立工作目录 | [BLD-01](tasks/BLD-01.md) | BLD-01.1、BLD-01.2、BLD-01.3、BLD-01.4、BLD-01.5 |
| R-BLD-02 | §2.3、2.4、3.1、4.4 | 可复用的目标构建器与实际编译参数记录 | [BLD-02](tasks/BLD-02.md) | BLD-02.1、BLD-02.2、BLD-02.3、BLD-02.4、BLD-02.5、BLD-02.6 |
| R-BLD-03 | §2.1、4 | 单根归档、内容清单与 SHA-256 计算器 | [BLD-03](tasks/BLD-03.md) | BLD-03.1、BLD-03.2、BLD-03.3、BLD-03.4 |
| R-BLD-04 | §3、4.3、4.4、7.1、7.2 | 可按目标执行的消费样例和结果协议 | [BLD-04](tasks/BLD-04.md) | BLD-04.1、BLD-04.2、BLD-04.3、BLD-04.4 |
| R-BLD-05 | §3.2、4.1、7.1 | 按库生成 XCFramework 的组装器 | [BLD-05](tasks/BLD-05.md) | BLD-05.1、BLD-05.2 |
| R-BLD-06 | §3.3、7.1 | 按版本隔离的 wasm32 构建及浏览器验证入口 | [BLD-06](tasks/BLD-06.md) | BLD-06.1、BLD-06.2 |
| R-PKG-LNX64 | §3、3.1、4、7.1、7.2 | `linux-x64` 完整归档、逐目标消费及失败路径 | [PKG-LNX64](tasks/PKG-LNX64.md) | PKG-LNX64.1、PKG-LNX64.2、PKG-LNX64.3、PKG-LNX64.4 |
| R-PKG-LNA64 | §3、3.1、4、7.1、7.2 | `linux-arm64` 完整归档、逐目标消费及失败路径 | [PKG-LNA64](tasks/PKG-LNA64.md) | PKG-LNA64.1、PKG-LNA64.2、PKG-LNA64.3、PKG-LNA64.4 |
| R-PKG-WNX64 | §3、3.1、4、7.1、7.2 | `win-x64` 完整归档、逐目标消费及失败路径 | [PKG-WNX64](tasks/PKG-WNX64.md) | PKG-WNX64.1、PKG-WNX64.2、PKG-WNX64.3、PKG-WNX64.4 |
| R-PKG-WNA64 | §3、3.1、4、7.1、7.2 | `win-arm64` 完整归档、逐目标消费及失败路径 | [PKG-WNA64](tasks/PKG-WNA64.md) | PKG-WNA64.1、PKG-WNA64.2、PKG-WNA64.3、PKG-WNA64.4 |
| R-PKG-MCA64 | §3、3.1、4、7.1、7.2 | `osx-arm64` 完整归档、逐目标消费及失败路径 | [PKG-MCA64](tasks/PKG-MCA64.md) | PKG-MCA64.1、PKG-MCA64.2、PKG-MCA64.3、PKG-MCA64.4 |
| R-PKG-MCX64 | §3、3.1、4、7.1、7.2 | `osx-x64` 完整归档、逐目标消费及失败路径 | [PKG-MCX64](tasks/PKG-MCX64.md) | PKG-MCX64.1、PKG-MCX64.2、PKG-MCX64.3、PKG-MCX64.4 |
| R-PKG-ADA64 | §3、3.1、4、7.1、7.2 | `android-arm64` 完整归档、逐目标消费及失败路径 | [PKG-ADA64](tasks/PKG-ADA64.md) | PKG-ADA64.1、PKG-ADA64.2、PKG-ADA64.3、PKG-ADA64.4 |
| R-PKG-ADX64 | §3、3.1、4、7.1、7.2 | `android-x64` 完整归档、逐目标消费及失败路径 | [PKG-ADX64](tasks/PKG-ADX64.md) | PKG-ADX64.1、PKG-ADX64.2、PKG-ADX64.3、PKG-ADX64.4 |
| R-PKG-IOS | §3、3.2、4、7.1、7.2 | `ios` 完整归档、逐目标消费及失败路径 | [PKG-IOS](tasks/PKG-IOS.md) | PKG-IOS.1、PKG-IOS.2、PKG-IOS.3、PKG-IOS.4、PKG-IOS.5、PKG-IOS.6 |
| R-PKG-TV | §3、3.2、4、7.1、7.2 | `tvos` 完整归档、逐目标消费及失败路径 | [PKG-TV](tasks/PKG-TV.md) | PKG-TV.1、PKG-TV.2、PKG-TV.3、PKG-TV.4、PKG-TV.5、PKG-TV.6 |
| R-PKG-CAT | §3、3.2、4、7.1、7.2 | `maccatalyst` 完整归档、逐目标消费及失败路径 | [PKG-CAT](tasks/PKG-CAT.md) | PKG-CAT.1、PKG-CAT.2、PKG-CAT.3、PKG-CAT.4、PKG-CAT.5 |
| R-PKG-W310 | §3、3.3、4、7.1、7.2 | `browser-wasm-emscripten-3.1.56` 完整归档、逐目标消费及失败路径 | [PKG-W310](tasks/PKG-W310.md) | PKG-W310.1、PKG-W310.2、PKG-W310.3 |
| R-PKG-W603 | §3、3.3、4、7.1、7.2 | `browser-wasm-emscripten-6.0.3` 完整归档、逐目标消费及失败路径 | [PKG-W603](tasks/PKG-W603.md) | PKG-W603.1、PKG-W603.2、PKG-W603.3 |
| R-GET-01 | §4.2、6.2 | 按 RID 安装及回退工具 | [GET-01](tasks/GET-01.md) | GET-01.1、GET-01.2 |
| R-REL-01 | §4、7.1 | 发行清单构建器和完整性检查器 | [REL-01](tasks/REL-01.md) | REL-01.1、REL-01.2、REL-01.3 |
| R-REL-02 | §6.1、6.2、7.1 | 发布工具与演练规程 | [REL-02](tasks/REL-02.md) | REL-02.1、REL-02.2、REL-02.3 |
| R-REL-03 | §1、4、6.2、7.1 | 开发者指南和安装样例 | [REL-03](tasks/REL-03.md) | REL-03.1、REL-03.2、REL-03.3 |
| R-VCP-01 | §1、5.1、5.2 | 可审计的缓存配置与身份计算器 | [VCP-01](tasks/VCP-01.md) | VCP-01.1、VCP-01.2、VCP-01.3 |
| R-VCP-02 | §5.3、5.4 | 原生 ZIP、缓存清单和物料清单生成器 | [VCP-02](tasks/VCP-02.md) | VCP-02.1、VCP-02.2 |
| R-VCP-03 | §5.3、5.4、6.2 | 按变体选择的下载工具与缓存发行清单生成器 | [VCP-03](tasks/VCP-03.md) | VCP-03.1、VCP-03.2、VCP-03.3 |
| R-VCP-04 | §5.4、6、7 | 缓存发布与回退规程 | [VCP-04](tasks/VCP-04.md) | VCP-04.1、VCP-04.2 |
| R-VC-LNX64 | §5.2–5.4、7 | 配置 `linux-x64` 的完整只读缓存和独立签收记录 | [VC-LNX64](tasks/VC-LNX64.md) | VC-LNX64.1、VC-LNX64.2、VC-LNX64.3 |
| R-VC-TSAN | §5.2–5.4、7 | 配置 `linux-x64-tsan` 的完整只读缓存和独立签收记录 | [VC-TSAN](tasks/VC-TSAN.md) | VC-TSAN.1、VC-TSAN.2、VC-TSAN.3 |
| R-VC-WNX64 | §5.2–5.4、7 | 配置 `windows-x64` 的完整只读缓存和独立签收记录 | [VC-WNX64](tasks/VC-WNX64.md) | VC-WNX64.1、VC-WNX64.2、VC-WNX64.3 |
| R-VC-MCA64 | §5.2–5.4、7 | 配置 `macos-arm64` 的完整只读缓存和独立签收记录 | [VC-MCA64](tasks/VC-MCA64.md) | VC-MCA64.1、VC-MCA64.2、VC-MCA64.3 |
| R-VC-MCX64 | §5.2–5.4、7 | 配置 `macos-x64` 的完整只读缓存和独立签收记录 | [VC-MCX64](tasks/VC-MCX64.md) | VC-MCX64.1、VC-MCX64.2、VC-MCX64.3 |
| R-REL-04 | §1、4、6、7 | 13 个实际归档、两份清单及候选签收结论 | [REL-04](tasks/REL-04.md) | REL-04.1、REL-04.2、REL-04.3、REL-04.4 |

## 3. 判据依据与保留缺口

- 复用上游 [m160-8545bf8ac9 的归档表](https://github.com/AvaloniaUI/skia-builder/releases/tag/m160-8545bf8ac9) 和既有 13 个包的内层库与架构核对记录。只沿用 RID、目标名和切片的核对方法。上游哈希、功能、体积、工具链和成功记录均不作为本项目的合格结果。
- [Apple 多目标框架规则](https://developer.apple.com/documentation/xcode/creating-a-multi-platform-binary-framework-bundle) 用于区分设备和模拟器。[两套浏览器构建配置](https://github.com/AvaloniaUI/skia-builder/blob/m160-8545bf8ac9/README.md#webassembly-and-emscripten-versions) 提示需要分开检查异常指令和运行库符号，实际通过条件按本项目的 §3.3。
- [vcpkg 文件缓存语义](https://learn.microsoft.com/en-us/vcpkg/reference/binarycaching) 用于设计只读恢复反例。[GitHub 不可变发行规则](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) 用于约束已发布标签和附件的处理。
- 需要在派发前确认具体平台最低版本、启用模块和可声明的后端。缺失的能力声明或工具不能降低必验范围。架构未规定构建耗时、吞吐或包大小阈值，观测数据只用于诊断。
