# Skia 消费方的补丁维护方案

**方案版本 1.0 · 待评审**　适用于 Skia 消费方的 1.0 版本与 AtomUI.SkiaFactory v1

[补丁来源](#1-补丁来源与职责) · [选用规则](#2-各构建入口选用哪些补丁) · [行为验证](#3-逐项验证定制行为) · [构建与交付](#4-从配方到可验证的二进制) · [变更与回退](#5-补丁变更升级与回退) · [接入缺口](#6-接入缺口与实施顺序)

AtomUI.SkiaFactory 为 Skia 消费方构建可追溯的二进制依赖。消费方直接调用补丁公开的接口，也依赖录制失败、缓存持有和图集分配等运行行为。仅凭 Skia 版本、构建成功或一张正确的样例图，无法判断一个包能否满足这些要求。

**建议保留 Skia 消费方的 overlay port 作为产品补丁的唯一维护位置。** SkiaFactory 从指定的只读提交取得配方，核对补丁、构建二进制并提供验证材料。Skia 消费方使用自己的依赖审计和渲染用例决定能否采用。两个仓库通过提交和摘要关联，避免维护两套补丁。

第 1、2 节给出核查依据和适用边界。第 3 至 6 节说明建议采用的验证与维护流程。跨仓库分工和接口待双方维护者评审。当前交付规则仍以[架构设计](architecture.md)、[工程原理规范](engineering-standards.md)和[任务卡](developments/v1/tasks/)为准。

## 1. 补丁来源与职责

### 1.1 核查基线

本次核查使用的 Skia 消费方仓库提交为 `8dfc15d4d67e82e9b4f435c1add83020ba485cbb`。下表用于复核此次调查。正式构建从选定提交重新解析全部输入，禁止把表中的值写成构建器默认值。

| 核查项 | 基线值 |
| --- | --- |
| vcpkg registry 的 reference 和 baseline | `9eec002df1cd109f8f104cd966a763daf9751489` |
| Skia 端口 | 版本 `148`，`port-version` 为 `1` |
| Skia 源码 | `e7c90ecca9444fe09598f1630ab7cee2c0ee027a` |
| Windows 使用的 Dawn 端口修订 | `d641a1d08b2048314c6e245b66614f6deb4aacc7` |
| 产品补丁 | 22 项。001–014 继承自 vcpkg，015–022 由 Skia 消费方定制 |
| Linux x64 审计锁 | 普通版与 TSan 版各 27 个包。两份锁中的 Skia 补丁相同，Skia 的 features 和包 ABI 不同 |

本次逐项比对了端口的应用顺序、来源记录、22 个文件的 SHA-256 和两份 Linux 锁中的补丁记录。该结果只说明这些输入一致。尚未用 SkiaFactory 构建这份配方，也未对实际归档、缓存恢复或 GPU 行为作出验收结论。

### 1.2 谁决定什么

下表中的路径相对于 Skia 消费方仓库中选定的提交。SkiaFactory 的输入和产物规则见[构建顺序](architecture.md#23-构建顺序)与[缓存配方](architecture.md#51-配方与依赖来源)。

| 责任方 | 维护入口 | 变更和复核责任 |
| --- | --- | --- |
| Skia 消费方渲染维护者 | `docs/render/skia.md` §3.3、`src/render/skia/graphite/`、相关测试 | 描述需要的行为、默认行为、调用点和最小反例，判断上游实现是否等价 |
| Skia 消费方依赖维护者 | `cmake/dependencies/ports/skia/` 下的 `portfile.cmake`、`patches/`、`atomvm-provenance.json` | 管理源码、补丁原件、顺序、摘要和端口配置。按 `docs/engineering/dependencies-vcpkg.md` §6.2 管理 Dawn 和 ABI 输入 |
| SkiaFactory 构建维护者 | [输入冻结](developments/v1/tasks/DEF-02.md)、[工作区准备](developments/v1/tasks/BLD-01.md)、[缓存配方](developments/v1/tasks/VCP-01.md) | 固定实际消费的提交，核对差异，隔离构建，保存补丁应用与实际参数证据。发现冲突退回配方维护者 |
| Skia 消费方与独立复核人 | `third_party/dependencies.lock.json`、`cmake/dependencies/locks/linux-x64-clang-tsan.json`、`tools/dependencies/` | 核查来源、恢复库存和运行结果，审批具体版本与变体。保持前一份可用组合可回退 |

产品补丁只在所属端口修改。SkiaFactory 可在仓库外暂存经核验的源文件，禁止将补丁复制到本仓库长期维护、修改共享下载缓存或直接修补已安装的头文件。Dawn 和 ICU 的补丁由各自端口管理，分别计入依赖身份。

**清单与设计说明需要交叉核对。** 本次基线中，Skia 消费方的 `docs/render/skia.md` §3.3 行为表未单列 017、021，端口与两份 Linux 锁均包含这两项。建议由渲染维护者补齐说明。构建方应保留端口中的两项并核对其行为，禁止根据说明表删减补丁。若行为要求与实现相互矛盾，暂停受影响的候选，交由对应维护者裁定。

## 2. 各构建入口选用哪些补丁

| 用途 | 此基线的选择规则 | 应用者与边界 |
| --- | --- | --- |
| Skia 消费方的产品依赖缓存 | 按 Skia 端口 `PATCHES` 原序应用 001–022 | 由 vcpkg 执行端口。SkiaFactory 先核对输入，禁止在端口执行前再应用一次 |
| Skia 消费方的 Linux 独立 GN 试验 | 先 002，再按序应用 015–022，共 9 项 | 见 `tools/dependencies/skia.py` 与 `tests/feasibility/linux/support/build/skia_gn.py`。016 的上下文依赖 002 引入的 `ImageProvider` 头。试验使用的第三方依赖与产品配方有差异 |
| GM/DM 上游工具试验 | 仅启用上游工具时追加 `atomvm-skia-test-compat` 端口的 `001-analytic-gradients-vector.patch` | 单独构建并隔离结果。禁止进入产品库、开发包或产品依赖缓存 |
| SkiaFactory 通用平台开发包 | 使用该次平台发行经审定的源码与有序补丁清单 | 按[平台矩阵](architecture.md#3-平台矩阵)独立验证。不能从 Linux GN 试验推导其他目标的补丁选择或与 Skia 消费方的兼容性 |

补丁编号只在所属端口和修订内有意义。后续版本按受审配方显式展开，禁止按文件名排序、编号范围或目录文件总数猜测。新补丁需要分别说明产品、直接 GN 和测试工具是否选用，以及它依赖哪些前序改动。

Skia 消费方当前通过 `cmake/dependencies/skia.cmake` 中的 `unofficial::skia::skia` 接入 vcpkg 包，通用开发包导出 `SkiaFactory::skia`。平台开发包按 Release 交付，消费方的缓存覆盖 Debug 和 Release。若将来让产品直接使用平台包，应另行评审目标接口、传递依赖、宏和 ABI，并在产品工程验证。

## 3. 逐项验证定制行为

以下为本次基线的复核清单。001–014 按 registry 原件核对来源和内容，结合实际功能验证编译与链接。015–022 还需验证下列行为。各行给出应取得的观察，实际结论必须关联具体候选和执行环境。

| 编号 | Skia 消费方依赖的行为 | 最小复核方法 |
| --- | --- | --- |
| 015 | `fGraphicsPipelineCacheCapacity` 控制全局图形管线缓存容量 | 分别使用默认值、小容量和产品容量预编译同一组管线。检查默认行为、淘汰和再次使用时的命中情况 |
| 016 | `fRefuseInlinePipelineCompilation` 允许帧路径拒绝内联编译，失败的 `snap()` 不消耗录制 ID | 分别触发未命中、编译尚未完成和资源分配失败。核对拒绝原因、未发生帧内编译、恢复后 ID 连续。关闭拒绝选项也要核对失败后的顺序 |
| 017 | Vulkan 内存分配器能取得 `GetPhysicalDeviceProperties2` 分派 | 使用匹配的 Vulkan 1.1 及 VMA 配置创建设备，核对分派非空，并实际分配、提交和读回 |
| 018 | Vulkan 持久管线缓存的 `SkData` 持有原始字节 | 在存储回调中保留引用，在 `syncPipelineData` 返回后读取。核对长度及内容，最后释放引用 |
| 019 | DrawPass 分配失败可恢复 | 强制顶点或实例缓冲分配失败。检查待绘制列表清空、录制报告失败、后续成功录制不重放失败内容 |
| 020 | `PaintOptions::setClipShaders` 可从公开头调用，反向裁剪只预编译 `kSrcOut` | 只用已安装的公开头编译裁剪用例。核对预编译变体和实际反向裁剪像素，排除其余 14 个无效混合变体 |
| 021 | Vulkan 可对整批提交计时，保留原有完成语义 | 用含多条录制的批次核对两端时间戳、完成回调和原生提交次数。关闭时不创建计时查询。已请求计时但提交失败时，计时回调恰好收到一次空结果 |
| 022 | 未缓存路径图集和两类裁剪图集遵守 `fMaxPathAtlasTextureSize` | 设备允许时，将上限设为 1024，核对未缓存路径、PathKey、SaveRecord 的页边长分别为 1024、1024、512。再检查默认值、最小边长、向下取整到 2 的幂和超大遮罩回退后的像素 |

可从 Skia 消费方的 `src/render/skia/graphite/boundary.cpp` 核对 015、016、020、022 的调用，从 `src/render/skia/graphite/vulkan/submission.cpp` 核对 021 的回调。现有测试入口包括 `tests/render/skia/graphite/cache/graphite_pipeline_refusal_tests.cpp`、`tests/render/gpu/graphite/fusion/fusion_manifest.cpp` 和 `tests/render/gpu/conformance/graphite_oversized_path_tests.cpp`。复核时对照断言，缺少观察项应列明缺口。

应用补丁的范围和运行验证的范围分别记录。例如，端口可在 macOS 应用含 Vulkan 代码的补丁，Vulkan 行为仍需在实际 Vulkan 环境验证。Windows 的 Dawn D3D11、D3D12 和 macOS 的 Metal 分别留证。CPU 回退、缺设备或未执行均不得计作 GPU 通过。

## 4. 从配方到可验证的二进制

### 4.1 固定输入并对照来源

1. **选定配方。** 固定 Skia 消费方仓库与完整提交、SkiaFactory 提交、平台、变体及根 features。按该提交读取 `vcpkg.json`、`vcpkg-configuration.json`、端口、triplet、工具链和系统依赖规则。重试使用这份快照，不重新读取活动分支或相邻工作区。
2. **核对源码。** 比较端口实际的仓库、`REF`、`SHA512` 与来源记录。按端口声明验证原始归档，再对同一份字节计算 SkiaFactory 需要的 SHA-256。从归档读取里程碑和 `DEPS`，核对实际 Dawn 端口修订。两个摘要各自保留算法和来源。
3. **核对补丁。** 逐项比较端口的实际 `PATCHES`、`atomvm-provenance.json` 的 `patches` 和磁盘原件。检查路径在对应端口的 `patches/` 内，顺序从 1 连续递增，每项只出现一次。以原始字节重算 SHA-256，同时拒绝未登记文件、越界路径、缺项、错序和同名异内容。动态条件无法确定时停止解析。
4. **区分复现和更新。** 复现已批准版本时，将来源、补丁和实际端口文件逐项与对应的依赖锁比对。准备新版本时，旧锁用于列出差异，新增、重写、移除和顺序变化均须有审阅依据。新候选通过独立消费验证后再由 Skia 消费方更新审计锁，禁止用新算出的摘要自行批准变更。

SkiaFactory 读取来源记录时，按 `order` 核对实际应用位置，将 `file` 转为相对配方根的 `path`，保留 `sha256`。例如 `patches/016-graphite-refuse-inline-compile.patch` 在以 Skia 消费方仓库为根的输入中对应 `cmake/dependencies/ports/skia/patches/016-graphite-refuse-inline-compile.patch`。原记录的 `reason`、`impact`、`upstream` 留在权威配方，可由提交与路径追溯。

### 4.2 应用与编译

**一次构建只由一个入口应用补丁。** vcpkg 构建保留受审端口的原始行为，记录实际端口、源码解包和逐项应用结果。独立 GN 构建在仓库外的新工作目录中按冻结顺序应用，核对每一步的退出状态及修改范围。任一补丁失败，报告目标、序号、路径、期望与实际值，废弃本次未完成的源树。禁止跳过失败项、自动反向应用或在污染的目录上继续。

补丁之外，以下输入也会改变产品行为或 ABI。验证者须检查实际的编译命令、导出配置及消费工程，不能只检查配方文字。

| 配置 | 必须核对的输入与结果 |
| --- | --- |
| 桌面产品共用 | Graphite 与 CPU 光栅，`SK_DISABLE_SDF_TEXT`，关闭 Ganesh 和 X11。按产品清单选择 FreeType、HarfBuzz、ICU，避免重复依赖。Debug 取消 `GPU_TEST_UTILS`，库与消费方选中的 `SK_DEBUG` 或 `SK_RELEASE` 一致 |
| Linux x64 | Vulkan、系统 FreeType 来源、glibc 与标准库。普通版和 TSan 版分别核对。根 feature `skia-tsan` 选择 Skia 的 `tsan`，两种构建配置均核对插桩和链接运行库 |
| Windows x64 | 按 Skia 的 `DEPS` 锁定 Dawn。核对 clang-cl、`clang_win`、`is_trivial_abi=false`、链接器、CRT、SDK 及两个 D3D 后端 |
| macOS arm64、x64 | 分别核对 Metal、目标架构、SDK、部署下限与标准库。两个架构各自运行消费工程 |

### 4.3 交付与采用

**平台开发包。** 以 `build-info.json` 记录实际应用的有序补丁、构建参数和公开接入要求。用归档 SHA-256 关联各目标的包外验证记录。按[开发包契约](architecture.md#4-开发包契约)签收，独立于 Skia 消费方的缓存批准。

**Skia 消费方的缓存。** 保留 vcpkg 原始 ZIP，核对完整依赖集合、包 ABI、`CONTROL`、安装文件、许可和 SBOM。SkiaFactory 的配方摘要、Skia 消费方的依赖输入摘要和 vcpkg 实际包 ABI 分别保留。即使两个变体的输入摘要相同，也要比较根 features、实际 Skia features 和每包 ABI。只有包 ABI 与 ZIP SHA-256 同时相同的包才可共享。

**清单交接建议。** 由 SkiaFactory 保存发行清单与原始附件。由 Skia 消费方的批准工具在独立目录中使用同一批已验证 ZIP 和可信构建库存生成消费方清单与 SBOM。逐包比对路径、ABI、大小和 SHA-256，关联两套清单的摘要及各自的输入身份。禁止用待验证安装树生成自身的信任依据，禁止把两种格式的同名文件写到同一目录。

**独立恢复。** 在空安装树中通过 Skia 消费方的 CMake 入口，使用批准的只读源与 `--only-binarycaching`。检查实际加载的头文件、`unofficial::skia::skia`、传递库及安装库存。分别链接和运行 Debug、Release 的消费样例与受影响的行为用例。缺包、错误变体或来源不符时停止。记录候选摘要、平台、设备、实际执行数和结果。缓存配置签收、产品批准及正式发布分别判定。

## 5. 补丁变更、升级与回退

### 5.1 变更处理

| 情况 | 维护者的处理 | 复核依据 |
| --- | --- | --- |
| 新增定制 | 先在 Skia 消费方仓库中记录最小失败场景和公开接口的限制，按该仓库规则取得新增补丁授权。提交最小改动、回归用例、来源记录和适用范围 | 在选定修订上先观察失败，再验证修复、默认行为与恢复路径。记录上游提交或后续计划 |
| 修改补丁、构建定义或依赖 | 在权威配方更新受影响文件和摘要，核对前后补丁的依赖关系。按端口版本规则更新配方 | 重新计算输入身份和受影响包 ABI，重建受影响的候选，复核原始故障与实际消费者 |
| 补丁冲突或部分被上游吸收 | 保留可用旧版本。记录冲突位置、上游实现和仍缺少的行为，在新基线上重写最小差异 | 逐项对照公开接口、对象布局、失败语义和用例。能干净应用只说明文本匹配 |
| 上游完全吸收或需求撤销 | 记录对应上游提交或产品决定，同步移除端口引用、文件及来源登记，复核剩余顺序和 GN 选择 | 在移除补丁的候选上验证等价行为或确认调用点已移除。保留回归用例和历史版本 |

**以 016 为例。** 若新 Skia 已提供拒绝内联编译的选项，还要复核缓存未命中、编译任务进行中、拒绝原因和失败录制 ID。若上游只满足部分行为，保留最小差异。若 002 也被上游吸收，须重新核对 016 的头文件上下文和 GN 选择。任何一种结论都要能回到对应的源文件和实测结果。

### 5.2 升级 Skia

升级从旧、新两个确定的提交开始。对每个补丁记录保留、重写或移除的理由，比较 Skia 和 Dawn 修订、端口差异、GN 默认值、编译器与 ABI。通用包升级不会自动改变 Skia 消费方选用的版本。

Skia 消费方的 `tools/dependencies/lock.py` 中 `check_skia_upgrade` 定义了修订变化时需要的检查。按本次基线，复核人应收到以下四组绑定新修订的结果。

| 范围 | 检查标识 |
| --- | --- |
| 补丁与源码 | `patch-application`、`source-behavior-review`、`manifest-expansion`、`patch-behavior` |
| 渲染原型 | `prototype-3.2.1`、`prototype-3.2.3`、`prototype-upgrade-matrix` |
| 着色器兼容性 | `sksl1-corpus`、`sksl1-pixels` |
| 几何鲁棒性 | `geometry-robustness-regression-corpus`、`geometry-robustness-generated-corpus`、`geometry-reference-digest-review` |

升级时以选定提交的检查器和行为规范为准。逐项保留命令、退出状态、日志摘要和结论。缺项、重复、错版或未通过时暂停采用该修订。只改补丁而未换 Skia 提交时，仍按变更影响复验，不能借用旧二进制的结论。

### 5.3 发布与回退

发布前由独立复核人核对原始附件、清单摘要、适用范围和消费结果。正式发布另行授权。补丁或字节发生变化时生成新修订，不覆盖原附件或移动原标签。

发生回归时，先停止选用受影响版本，按配方提交、补丁摘要及包 ABI 查明涉及的变体与平台。将 Skia 消费方的配方、依赖锁、批准索引及缓存一起切回上一份已验证组合，在独立安装树恢复并复核原场景。切换失败时保留当前可用目录。平台开发包使用自身的旧标签与可信清单独立回退。详见[发布与回退](architecture.md#6-发布与回退)。

## 6. 接入缺口与实施顺序

本节对照 SkiaFactory 编写方案时的本地实现。部分脚本尚未纳入版本库。以下事项是接口差异及建议的处理顺序，正式任务状态见[任务台账](developments/v1/progress.md)。

| 顺序 | 已核实的差异 | 建议的实现与拒绝条件 |
| --- | --- | --- |
| 1. 导入产品配方 | 通用 `manifests/skia.json` 使用 m160 开发参考，补丁数组为空。`scripts/cache_recipe.py` 可检查已声明的补丁摘要，尚未对照 Skia 消费方端口实际执行的列表 | 从 Skia 消费方的固定提交提取有序清单。即使文件都在，漏掉 016、交换 002 与 016、替换 021 内容或混入测试补丁时都应拒绝 |
| 2. 对接构建输入 | 直接读取 Skia 消费方仓库的根目录时缺少 `recipe.json`。产品从 `cmake/dependencies/triplets/` 显式选择 triplet，现有预检只从配置的 `overlay-triplets` 查找 | 将派生的配方锁放在仓库外，允许显式传入经过核验的产品 triplet 目录。保持两份 vcpkg 根清单原始字节不变，拒绝其他目录的同名 triplet |
| 3. 传递必要环境 | `scripts/cache_build.py` 的环境筛选会移除 `ATOMVM_DEPENDENCY_IDENTITY`、Linux 的 `ATOMVM_HOST_SYSTEM_REPORT` 和 Windows 的 `ATOMVM_CLANG_CL_ROOT` | 复用 Skia 消费方的输入核验入口，只传递该平台已核验的文件或工具根。缺失或与本次身份不符时，在调用 vcpkg 前拒绝 |
| 4. 验证批准格式 | SkiaFactory 缓存清单使用 `packages`，Skia 消费方的 `tools/dependencies/restore.py` 读取 `cache_files`，还要核对 SBOM 中的 `cache_file` 和 `cache_sha256` | 按第 4.3 节分别生成并核验两套元数据，用真实消费工具读取。缺 ZIP、错误 ABI、SBOM 不匹配及混用两份清单均须拒绝 |
| 5. 分配置交付 | 共享工具的夹具未覆盖 Skia 消费方的实际产品依赖及补丁行为 | 建议先用 [Linux x64](developments/v1/tasks/VC-LNX64.md) 与 [Linux TSan](developments/v1/tasks/VC-TSAN.md) 验证同源不同 ABI 的选择和回退。再分别核对 [Windows x64](developments/v1/tasks/VC-WNX64.md)、[macOS arm64](developments/v1/tasks/VC-MCA64.md) 和 [macOS x64](developments/v1/tasks/VC-MCX64.md) |

### 评审决定

| 待确认事项 | 建议 | 决定方 |
| --- | --- | --- |
| 首次采用哪个提交 | 在构建节点核实能按完整提交取回端口、补丁、工具链输入和相应锁文件后，再指定首个配方版本 | Skia 消费方依赖维护者 |
| 谁生成和批准元数据 | SkiaFactory 生成构建及分发记录，Skia 消费方使用自己的批准工具核对相同 ZIP 并独立批准 | 双方依赖与发行维护者 |
| 通用开发包是否承诺与 Skia 消费方兼容 | 首次接入沿用 vcpkg 消费路径。通用包继续独立验收，额外接入场景单独评审 | Skia 消费方渲染维护者与 SkiaFactory 平台维护者 |

若评审决定改变现有交付边界或冻结判据，先按[进度登记规则](developments/v1/plan.md#5-进度登记规则)评估影响并修订相应定义。
