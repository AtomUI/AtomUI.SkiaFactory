# v1 研发任务台账

[实施计划](plan.md) · [需求来源](requirements.md) · [交付和验收矩阵](deliverables.md)

此表是任务状态、执行人和候选的唯一登记处。点击任务 ID 查看步骤和判据。责任角色负责组织实施，执行人栏留空表示尚未领取。表内的 `—` 表示尚无记录。阻塞时在末栏写明影响及解除条件。完成要求见[登记规则](plan.md#5-进度登记规则)。

| 任务 | 成果 | 阶段 | 责任角色 | 状态 | 执行人 | 候选 | 复核 | 阻塞与解除条件 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [DEF-01](tasks/DEF-01.md) | 平台矩阵与目录契约 | M0 | 架构维护者 | 完成 | Codex-Targets | sha256:ae7fcef8c37e33612ecdc40cc83f5f99ae7ac60c735376d5a8c22c09135fb8d8 | Codex-Review | — |
| [DEF-02](tasks/DEF-02.md) | 修订解析与来源冻结 | M0 | 依赖维护者 | 完成 | Codex-Sources | sha256:efff31eea66cde0d7899f969cf0a6f07fd373fcd7f1febfed32d0c4ecea671a2 | Codex-Review | — |
| [DEF-03](tasks/DEF-03.md) | 开发包与验证记录格式 | M0 | 契约维护者 | 完成 | Codex-Schemas | sha256:9db75ac6eb81c9d100ea049e7abe660172b9bbdc767efbe216a464f0e4b90b2d | Codex-Review | — |
| [BLD-01](tasks/BLD-01.md) | 下载校验与隔离工作区 | M1 | 依赖维护者 | 完成 | Codex-Assets | sha256:ceaa2ff0bd65871adaa7a63c0ee050c382a6979e49758b4c7634b4ee47373044 | Codex-Review | — |
| [BLD-02](tasks/BLD-02.md) | 统一目标构建入口 | M1 | 构建维护者 | 完成 | Codex-Build | sha256:06234417f2b6f8e03d8b9644b8e9fdab147825913c84191968e9e3dd49087c7f | Codex-Review | — |
| [BLD-03](tasks/BLD-03.md) | 平台归档组装与许可检查 | M1 | 组包维护者 | 完成 | Codex-Package | sha256:c27a1f55752e5766f9330cfae68a40e66c5ce2b56d1a44aed57bc2be8c767169 | Codex-Review | — |
| [BLD-04](tasks/BLD-04.md) | 包外消费与像素验证器 | M1 | 验证维护者 | 完成 | Codex-Consumer | sha256:d86ff328fe509d8d7b1b6a135585591d3f2edf51b5124da5fd04b5b3888df734 | Codex-Review | — |
| [BLD-05](tasks/BLD-05.md) | Apple 多切片组装器 | M1 | Apple 构建维护者 | 待复核 | Codex | sha256:90bd420d9c821ffc0c1d936a2c75bd781c03c18075b437f6871744985d7a4649 | — | — |
| [BLD-06](tasks/BLD-06.md) | 浏览器工具链隔离与探针 | M1 | Web 构建维护者 | 完成 | Codex-Web | sha256:09b2e5a8c73d7a88b74f184bd3f51178085402064668646667747e75d2326071 | Codex-Review | — |
| [PKG-LNX64](tasks/PKG-LNX64.md) | Linux x64 开发包 | M2 | Linux 平台维护者 | 进行中 | Codex-Linux | 218c3888ed1b4575534c4841bbf0ad8618f6abab32941e0b86efafd9a034b985 | — | — |
| [PKG-LNA64](tasks/PKG-LNA64.md) | Linux ARM64 开发包 | M2 | Linux 平台维护者 | 阻塞 | Codex | 0fa8f4ef879251b1588caf7ddfca2c16b90ea0fb23701cd4915e51aa4022fc7a | — | 托管 ARM64 节点已出包并通过 CPU 消费。签收还需可用的 ARM64 硬件 Vulkan 节点提交并读回同一归档。 |
| [PKG-WNX64](tasks/PKG-WNX64.md) | Windows x64 开发包 | M2 | Windows 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-WNA64](tasks/PKG-WNA64.md) | Windows ARM64 开发包 | M2 | Windows 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-MCA64](tasks/PKG-MCA64.md) | macOS ARM64 开发包 | M2 | macOS 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-MCX64](tasks/PKG-MCX64.md) | macOS x64 开发包 | M2 | macOS 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-ADA64](tasks/PKG-ADA64.md) | Android ARM64 开发包 | M2 | Android 平台维护者 | 阻塞 | Codex | 7fb062bcdd23a84f4010385761598c63427c25d57e2c3f07cc382a37e6fcf6a8 | — | 云端已发布 arm64-v8a 归档。签收还需匹配的 Android 运行环境、ABI 反例和物理 Vulkan 设备验证。 |
| [PKG-ADX64](tasks/PKG-ADX64.md) | Android x64 开发包 | M2 | Android 平台维护者 | 阻塞 | Codex | 89481bcf91c4af08e4fd40f9a7194cd1e5b64caa4ddd7a69f9713313bbc68063 | — | 云端已发布 x86_64 归档。签收还需匹配的 Android 运行环境、ABI 反例和物理 Vulkan 设备验证。 |
| [PKG-IOS](tasks/PKG-IOS.md) | iOS 开发包 | M2 | iOS 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-TV](tasks/PKG-TV.md) | tvOS 开发包 | M2 | tvOS 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-CAT](tasks/PKG-CAT.md) | Mac Catalyst 开发包 | M2 | Mac 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-W310](tasks/PKG-W310.md) | 浏览器 3.1.56 开发包 | M2 | 浏览器 平台维护者 | 进行中 | Codex | — | — | — |
| [PKG-W603](tasks/PKG-W603.md) | 浏览器 6.0.3 开发包 | M2 | 浏览器 平台维护者 | 进行中 | Codex | — | — | — |
| [GET-01](tasks/GET-01.md) | 按可信清单选包和原子安装 | M3 | 消费工具维护者 | 完成 | Codex-Download | sha256:865a391d77057f0fca7ef329c5c1bc2c79f5c97131237150ecea31825dd7a38c | Codex-Review | — |
| [REL-01](tasks/REL-01.md) | 清单汇总与整版拒绝规则 | M3 | 发行维护者 | 完成 | Codex-Catalog | sha256:fb1ee7d8739999757a75fb9ea7992e86de8de07501f4d9a406485fb9060f6ad9 | Codex-Review | — |
| [REL-02](tasks/REL-02.md) | 不可变发布、续传与撤回演练 | M3 | 发行维护者 | 完成 | Codex-Release | sha256:12f425a8ce49f8d6a857545d120e847cae3d51265e90f31b8d6e244324d09921 | Codex-Review | — |
| [REL-03](tasks/REL-03.md) | 消费指南与独立下载验收 | M3 | 文档维护者 | 完成 | Codex-Guide | sha256:8ac61c311978fd174891c8e4331e88163a655b552f02f6925abfd66898f18505 | Codex-Review | — |
| [VCP-01](tasks/VCP-01.md) | 冻结独立的 vcpkg 配方 | M4 | 依赖维护者 | 完成 | Codex-Recipe | sha256:18ac9ca1820a4c21d3a7950978a155ce3f41520e2d2185ae70e074142dae5812 | Codex-Review | — |
| [VCP-02](tasks/VCP-02.md) | 原生缓存生产和库存审计 | M4 | 依赖维护者 | 完成 | Codex-Cache | sha256:791e4e317011f2957bdadf8d05df2f37c58465eea086ea35a0f52978a999aa43 | Codex-Review | — |
| [VCP-03](tasks/VCP-03.md) | 版本索引、去重与只读同步 | M4 | 消费工具维护者 | 完成 | Codex-Sync | sha256:96ecbf5d65573aa6583d4821912db67870be8daee83e40b3aefdbc4b87f665f8 | Codex-Review | — |
| [VCP-04](tasks/VCP-04.md) | 缓存发布演练与恢复指南 | M4 | 发行维护者 | 完成 | Codex-CacheGuide | sha256:e325a26e461087d8185056811bf66ae03acf545f5a1d3a84171606b1eec1da81 | Codex-Review | — |
| [PAT-01](tasks/PAT-01.md) | 按固定提交单向同步 Skia 消费方的配方与补丁 | M4 | 依赖维护者 | 完成 | Codex-PAT | sha256:d02a72bec42f8c3ff702795f23762ccd691c75f6a8a11a592208b02d91fbd95f | Codex-PAT-Review | — |
| [PAT-02](tasks/PAT-02.md) | 接通产品 triplet 和受控构建环境 | M4 | 构建维护者 | 待复核 | Codex | sha256:f9526de23e227f5a9a3962b8ec2f310b7b541abd4715ec2853485aec3db04f9d | — | — |
| [PAT-03](tasks/PAT-03.md) | 交接两套缓存元数据并演练回退 | M4 | 缓存维护者 | 待复核 | Codex | sha256:d3339665c3e333126d0d61839da0c9d7b41d08e0670d6a1422de3b9b1e72646b | — | — |
| [PAT-04](tasks/PAT-04.md) | 接入 Skia 消费方的补丁行为验证 | M4 | 验证维护者 | 待复核 | Codex | sha256:4e8a5545c882fb99951b769ba3e93863fe7fe1e961b545d12619dbc7bd6306f9 | — | — |
| [PAT-05](tasks/PAT-05.md) | 核验补丁变更与 Skia 升级依据 | M4 | 依赖维护者 | 待复核 | Codex | sha256:85be88b05809b542b605c436749ac41f8ade4f758d9dc6f9a2bca1f77d6d87a4 | — | — |
| [VC-LNX64](tasks/VC-LNX64.md) | Linux x64 缓存签收 | M4 | Linux 缓存维护者 | 阻塞 | Codex | 12a941de0ce72dc7879fb9769b0f12adda03ac5d460b9e8055f2d70ac763bd18 | — | m148 普通版下载包已发布。产品签收需独立批准库存、空树恢复及对应 Vulkan 实机观察，前置共享任务待复核。 |
| [VC-TSAN](tasks/VC-TSAN.md) | Linux x64 TSan 缓存签收 | M4 | Linux 缓存维护者 | 阻塞 | Codex | ef72edae38fad0168db604cb4c28c35fc3a741fa616e79ff632e3fd3e7834872 | — | m148 TSan 版下载包已发布。产品签收需独立批准库存、空树恢复及对应 Vulkan 实机观察，前置共享任务待复核。 |
| [VC-WNX64](tasks/VC-WNX64.md) | Windows x64 缓存签收 | M4 | Windows 缓存维护者 | 阻塞 | Codex | — | — | 消费方锁定 Visual Studio 18.9.3、MSVC 14.51.36231，云端提供 18.13.0、14.52.37025。需匹配的 Windows 节点和 SDK，再按锁构建。 |
| [VC-MCA64](tasks/VC-MCA64.md) | macOS ARM64 缓存签收 | M4 | macOS 缓存维护者 | 阻塞 | Codex | — | — | GitHub 托管 macOS ARM64 节点连续未获调度，需取得匹配 Xcode 26.6 和 SDK 26.5 的可用云端节点后重建。 |
| [VC-MCX64](tasks/VC-MCX64.md) | macOS x64 缓存签收 | M4 | macOS 缓存维护者 | 阻塞 | Codex | — | — | Intel 托管节点没有合格的 LLVM 23.1.5。需供应受审的 macOS x64 工具与 Xcode 26.6、SDK 26.5。 |
| [REL-04](tasks/REL-04.md) | 组装并验收完整平台发行候选 | M5 | 发行维护者 | 待开始 | — | — | — | — |

[补丁维护](plan.md#21-补丁接入顺序)归入 M4。PAT 跟踪共享工具，VC 跟踪各配置的实际验收。[按补丁和后端查验收点](deliverables.md#21-skia-消费方的产品缓存验收)。

阶段按交付物归组。每行只计一次，平台和目标的实际签收数由 [progress.py](../../../tools/progress.py) 根据任务结果计算。复核栏在签收时填写复核人，发布授权由发布者另行核实。历史失败与复验按实施计划留存。
