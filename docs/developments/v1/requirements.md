# v1 需求与验收归属

[实施计划](plan.md) · [任务台账](progress.md) · [交付矩阵](deliverables.md)

## 1. 来源和适用范围

[工作流交付契约](../../github-actions.md)对应 §6.1。PKG 与 VC 各自提供原件，REL-01 的清单契约绑定 RID、目标、配置与附件，REL-02 覆盖隔离写入、补包、标签冲突及渠道回读。REL-04 独立汇总平台签收候选。云端构建、下载版本与设备验收分别追溯。

- [总体架构设计](../../architecture.md)定义交付边界、平台矩阵和发布条件。文档基线 SHA-256 为 `17850d4a965fbb0100b85f7d27cef38cba7807c04a4f85594c97e9ead59af7af`。
- 架构维护者负责范围与版本，任务负责人负责实现和验收准备，复核人核对实际对象。每行一个独立需求范围。精确的可观察判据与必要失败情形由链接的任务卡定义。
- [关键模块设计](../../module-design.md)将总体架构的输入、输出和失败边界对应到模块接口。共享工具、平台包、缓存配置和产品采用分别判定。工具版本、供给与签收责任见[外部输入](deliverables.md#3-外部输入与解除条件)。

| 架构章节 | 分类 | 纳入或排除的内容 |
| --- | --- | --- |
| §1、§2.1 | 交付需求 | 两类产物采用共同的 m148 基线与版本标签，配置和验收相互独立。生产者、消费方、异常处理和回退责任见交付表 |
| §2.2、§2.3、§2.4 | 强制约束 | 文件归属、入口权限、输入冻结、宿主与目标隔离、缓存身份、并发及清理 |
| §3、§3.1、§3.2、§3.3 | 平台需求 | 逐 RID 验收。公共构建和判据只做一次，目标运行各自取证 |
| §4.1 至 §4.4 | 公开契约 | 总清单按 `assets`、`caches` 分列，校验文件覆盖 18 个归档与总清单。规范包名、随包入口、可重定位样例、有效编译参数、公开链接要求、许可证、摘要和消费选择 |
| §5.1 至 §5.4 | 缓存需求 | 唯一配方、四种桌面平台配置与 Linux TSan、按版本总清单选包，独立准入及只读恢复 |
| §6.1、§6.2 | 工具需求和流程约束 | 默认分支可构建全量或单项，多次运行合入同一草稿。13 个 SDK、5 个缓存和两份公共文件全部核对后仅公开一次。整版签收、批准采用和撤回单独记录 |
| §7.1、§7.2 | 分阶段验收 | 结构、链接、目标执行、错误和恢复路径，按候选身份核对，不跨架构、后端或变体复用 |
| §7.3 | 变更约束 | 源码变动沿依赖复核，归档变更重绑摘要，纯文字修订只核对文档 |
| §1、§7.2 | 排除 | 下游应用认证、未声明的运行能力不计入本次交付。不能将未测能力写成支持 |

工具链选择以[工程原理规范 §2.4](../../engineering-standards.md#24-工具链选择与准备)和[工具链清单](../../../manifests/toolchains.json)为准。BLD-01 负责预装探测、缓存与按需下载，BLD-02 负责按宿主和目标使用已核验的组件，VCP-01 负责严格配方匹配。各卡片的定义版本以当前文件为准。清单登记的版本与附件不构成构建或平台验收结果。

[开发包契约](../../architecture.md#4-开发包契约)由 DEF-01、DEF-03 固定命名和字段，BLD-02 采集生效参数，BLD-03 组包，BLD-04 提供移动目录后的接入验证。每个 PKG 任务的首项核对真实归档，其后各目标项按 README 独立接入。REL-01、REL-03、REL-04 分别核对发布表、使用指南和整版候选。各项仍由下表中的唯一任务签收。

[版本发布演练](../../../tests/actions/test_download_release.py)独立覆盖单选、部分成功、重复续传、同名冲突、两类原件汇总、公开后拒绝重写、全量回读与单配置恢复。[工作流契约](../../../tests/actions/test_workflows.py)核对默认范围、写权限和版本队列。夹具结果不替代真实平台或渠道验收。

### 1.1 补丁方案的适用范围

补丁管理和产品消费要求依据[《Skia 消费方的补丁维护方案》](../../skia-patch-management.md)，本次规划引用的文档 SHA-256 为 `95cc2a9b225303951c897e51c6f45937d747fc8c0dc34174caeed9b84eba6a3b`。消费方统一维护补丁，SkiaFactory 按完整提交单向同步。生产配方及批准元数据的交接按[外部输入与解除条件](deliverables.md#3-外部输入与解除条件)核实。

| 方案章节 | 分类 | 验收归属和边界 |
| --- | --- | --- |
| §1、§2 选用规则 | 引用主定义与强制约束 | PAT-01.1–.5 核对端口、来源和用途，保留 017、021 的说明差异。独立 GN、GM/DM 为产品选择的隔离对照，不单独发行或替代产品验证 |
| §2.1、§2.2 | 同步与锁文件 | PAT-01.6–.8 核对只读来源、显式更新、确定性生成、成对审阅和跨版本混用拒绝。禁止将补丁副本纳入版本库或回写来源 |
| §2.3 | 离线缓存 | PAT-01.9–.11 验证离线零请求、损坏与缺件、并发和中断恢复。缓存对象为同步输入，vcpkg ZIP 恢复由 VCP 和 VC 各卡负责 |
| §2.4 | 版本更新 | PAT-01.12–.13 核对候选差异、旧运行隔离、回退与清理。平台和产品对齐同一上游提交，补丁仅变更时递增公共修订号。变更是否满足产品采用条件由 PAT-05 和相应 VC 卡判定 |
| §3 | 行为要求 | PAT-04 交付用例选择与判定工具。[配置与后端矩阵](deliverables.md#21-skia-消费方的产品缓存验收)将 015–022 的真实观察逐项归入 VC 卡 |
| §4.1、§4.2 | 构建要求 | PAT-01 冻结输入，PAT-02 核实实际调用及应用顺序。各 VC 卡的第 4、5 点核对真实来源与配置 |
| §4.3 | 交付要求 | PAT-03 核对同一批 ZIP 的两套元数据。各 VC 卡第 1、2、6 点覆盖原始库存、空树只读恢复和产品消费。通用包的有序补丁、build-info.json 和包外验证沿用 DEF-02、BLD-01、BLD-03 与各 PKG 卡的首项 |
| §5.1、§5.2 | 条件性要求 | PAT-05 覆盖复现、变更和升级三条路径。各 VC 卡第 4 点核实当前修订的实际材料。新增补丁授权、上游化、产品锁更新由 Skia 消费方负责 |
| §5.3 | 恢复要求与发布流程 | PAT-03 验证联合回退，VC 各自第 7 点验证具体组合。通用平台回退归 GET-01、REL-02、REL-03。下载 Release 随默认分支的打包请求授权，正式采用和撤回单独授权 |
| §6 | 产品接入契约 | PAT-01 固定输入，PAT-02 核对 triplet 和环境，PAT-03 校验两套清单。五张 VC 卡分别验证独立恢复。[外部输入](deliverables.md#3-外部输入与解除条件)列出供给责任。产品直接接入平台包须另行评审 |

下表中“补丁方案”引用上述固定版本，其余章节号引用架构设计。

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
| R-PAT-01 | 补丁方案 §1、2、2.1–2.4、4.1、6 | 固定提交单向同步、来源声明与锁、分用途的有序补丁、离线快照、换版与回退 | [PAT-01](tasks/PAT-01.md) | PAT-01.1、PAT-01.2、PAT-01.3、PAT-01.4、PAT-01.5、PAT-01.6、PAT-01.7、PAT-01.8、PAT-01.9、PAT-01.10、PAT-01.11、PAT-01.12、PAT-01.13 |
| R-PAT-02 | 补丁方案 §2、4.1、4.2、6 | 使用原始产品清单的构建入口、输入身份及补丁应用记录 | [PAT-02](tasks/PAT-02.md) | PAT-02.1、PAT-02.2、PAT-02.3、PAT-02.4、PAT-02.5 |
| R-PAT-03 | 补丁方案 §4.3、5.3、6 | 同一批 ZIP 的清单比对工具、独立的批准目录及联合回退演练 | [PAT-03](tasks/PAT-03.md) | PAT-03.1、PAT-03.2、PAT-03.3、PAT-03.4 |
| R-PAT-04 | 补丁方案 §1.2、3、4.2、4.3 | 逐补丁的消费检查入口与运行结果核验器 | [PAT-04](tasks/PAT-04.md) | PAT-04.1、PAT-04.2、PAT-04.3、PAT-04.4 |
| R-PAT-05 | 补丁方案 §1.2、4.1、5.1–5.3 | 配方差异清单、受影响项及升级依据检查入口 | [PAT-05](tasks/PAT-05.md) | PAT-05.1、PAT-05.2、PAT-05.3、PAT-05.4、PAT-05.5 |
| R-VC-LNX64 | §5.2–5.4、7 及补丁方案 §3–6 | 配置 `linux-x64` 的只读恢复、产品交接与 Vulkan 补丁行为 | [VC-LNX64](tasks/VC-LNX64.md) | VC-LNX64.1、VC-LNX64.2、VC-LNX64.3、VC-LNX64.4、VC-LNX64.5、VC-LNX64.6、VC-LNX64.7、VC-LNX64.8、VC-LNX64.9、VC-LNX64.10、VC-LNX64.11、VC-LNX64.12、VC-LNX64.13、VC-LNX64.14、VC-LNX64.15 |
| R-VC-TSAN | §5.2–5.4、7 及补丁方案 §3–6 | 配置 `linux-x64-tsan` 的只读恢复、产品交接与 Vulkan 补丁行为 | [VC-TSAN](tasks/VC-TSAN.md) | VC-TSAN.1、VC-TSAN.2、VC-TSAN.3、VC-TSAN.4、VC-TSAN.5、VC-TSAN.6、VC-TSAN.7、VC-TSAN.8、VC-TSAN.9、VC-TSAN.10、VC-TSAN.11、VC-TSAN.12、VC-TSAN.13、VC-TSAN.14、VC-TSAN.15 |
| R-VC-WNX64 | §5.2–5.4、7 及补丁方案 §3–6 | 配置 `windows-x64` 的只读恢复、产品交接与 Dawn D3D11、Dawn D3D12 补丁行为 | [VC-WNX64](tasks/VC-WNX64.md) | VC-WNX64.1、VC-WNX64.2、VC-WNX64.3、VC-WNX64.4、VC-WNX64.5、VC-WNX64.6、VC-WNX64.7、VC-WNX64.8、VC-WNX64.9、VC-WNX64.10、VC-WNX64.11、VC-WNX64.12、VC-WNX64.13、VC-WNX64.14、VC-WNX64.15、VC-WNX64.16、VC-WNX64.17 |
| R-VC-MCA64 | §5.2–5.4、7 及补丁方案 §3–6 | 配置 `macos-arm64` 的只读恢复、产品交接与 Metal 补丁行为 | [VC-MCA64](tasks/VC-MCA64.md) | VC-MCA64.1、VC-MCA64.2、VC-MCA64.3、VC-MCA64.4、VC-MCA64.5、VC-MCA64.6、VC-MCA64.7、VC-MCA64.8、VC-MCA64.9、VC-MCA64.10、VC-MCA64.11、VC-MCA64.12 |
| R-VC-MCX64 | §5.2–5.4、7 及补丁方案 §3–6 | 配置 `macos-x64` 的只读恢复、产品交接与 Metal 补丁行为 | [VC-MCX64](tasks/VC-MCX64.md) | VC-MCX64.1、VC-MCX64.2、VC-MCX64.3、VC-MCX64.4、VC-MCX64.5、VC-MCX64.6、VC-MCX64.7、VC-MCX64.8、VC-MCX64.9、VC-MCX64.10、VC-MCX64.11、VC-MCX64.12 |
| R-REL-04 | §1、4、6、7 | 13 个实际归档、两份清单及候选签收结论 | [REL-04](tasks/REL-04.md) | REL-04.1、REL-04.2、REL-04.3、REL-04.4 |

## 3. 判据依据与保留缺口

- 复用上游 [m160-8545bf8ac9 的归档表](https://github.com/AvaloniaUI/skia-builder/releases/tag/m160-8545bf8ac9) 和既有 13 个包的内层库与架构核对记录。只沿用 RID、目标名和切片的核对方法。上游哈希、功能、体积、工具链和成功记录均不作为本项目的合格结果。
- [Apple 多目标框架规则](https://developer.apple.com/documentation/xcode/creating-a-multi-platform-binary-framework-bundle) 用于区分设备和模拟器。[两套浏览器构建配置](https://github.com/AvaloniaUI/skia-builder/blob/m160-8545bf8ac9/README.md#webassembly-and-emscripten-versions) 提示需要分开检查异常指令和运行库符号，实际通过条件按本项目的 §3.3。
- [vcpkg 文件缓存语义](https://learn.microsoft.com/en-us/vcpkg/reference/binarycaching) 用于设计只读恢复反例。[GitHub 不可变发行规则](https://docs.github.com/en/code-security/concepts/supply-chain-security/immutable-releases) 用于约束已发布标签和附件的处理。
- 补丁验收复用方案 §1.1 所列的 Skia 消费方仓库提交 `8dfc15d4d67e82e9b4f435c1add83020ba485cbb`、两份 Linux 锁、§3 的调用点和 §5.2 的升级检查器。基线的 22 项产品补丁、9 项 GN 选择和每锁 27 个包用于检验解析与差异识别。生产候选从指定提交和实际安装库存确定，不能以固定数量替代逐项核对。
- 方案 §3 的判据是功能、顺序、资源边界和恢复行为。021 核对时间戳与回调语义，不设 GPU 耗时门槛。若选定提交的接口、补丁行为或升级检查集合变化，先核实对应项并按定义变更规则处理，不得删点或直接沿用旧结果。
- 需要在派发前确认具体平台最低版本、启用模块和可声明的后端。缺失的能力声明或工具不能降低必验范围。架构未规定构建耗时、吞吐或包大小阈值，观测数据只用于诊断。
