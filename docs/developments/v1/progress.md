# v1 研发任务台账

[实施计划](plan.md) · [需求来源](requirements.md) · [交付和验收矩阵](deliverables.md)

此表是任务状态、执行人和候选的唯一登记处。点击任务 ID 查看步骤和判据。责任角色负责组织实施，执行人栏留空表示尚未领取。表内的 `—` 表示尚无记录。阻塞时在末栏写明影响及解除条件。完成要求见[登记规则](plan.md#5-进度登记规则)。

| 任务 | 成果 | 阶段 | 责任角色 | 状态 | 执行人 | 候选 | 复核 | 阻塞与解除条件 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| [DEF-01](tasks/DEF-01.md) | 平台矩阵与目录契约 | M0 | 架构维护者 | 待开始 | — | — | — | — |
| [DEF-02](tasks/DEF-02.md) | 修订解析与来源冻结 | M0 | 依赖维护者 | 待开始 | — | — | — | — |
| [DEF-03](tasks/DEF-03.md) | 开发包与验证记录格式 | M0 | 契约维护者 | 待开始 | — | — | — | — |
| [BLD-01](tasks/BLD-01.md) | 下载校验与隔离工作区 | M1 | 依赖维护者 | 待开始 | — | — | — | — |
| [BLD-02](tasks/BLD-02.md) | 统一目标构建入口 | M1 | 构建维护者 | 待开始 | — | — | — | — |
| [BLD-03](tasks/BLD-03.md) | 平台归档组装与许可检查 | M1 | 组包维护者 | 待开始 | — | — | — | — |
| [BLD-04](tasks/BLD-04.md) | 包外消费与像素验证器 | M1 | 验证维护者 | 待开始 | — | — | — | — |
| [BLD-05](tasks/BLD-05.md) | Apple 多切片组装器 | M1 | Apple 构建维护者 | 待开始 | — | — | — | — |
| [BLD-06](tasks/BLD-06.md) | 浏览器工具链隔离与探针 | M1 | Web 构建维护者 | 待开始 | — | — | — | — |
| [PKG-LNX64](tasks/PKG-LNX64.md) | Linux x64 开发包 | M2 | Linux 平台维护者 | 待开始 | — | — | — | — |
| [PKG-LNA64](tasks/PKG-LNA64.md) | Linux ARM64 开发包 | M2 | Linux 平台维护者 | 待开始 | — | — | — | — |
| [PKG-WNX64](tasks/PKG-WNX64.md) | Windows x64 开发包 | M2 | Windows 平台维护者 | 待开始 | — | — | — | — |
| [PKG-WNA64](tasks/PKG-WNA64.md) | Windows ARM64 开发包 | M2 | Windows 平台维护者 | 待开始 | — | — | — | — |
| [PKG-MCA64](tasks/PKG-MCA64.md) | macOS ARM64 开发包 | M2 | macOS 平台维护者 | 待开始 | — | — | — | — |
| [PKG-MCX64](tasks/PKG-MCX64.md) | macOS x64 开发包 | M2 | macOS 平台维护者 | 待开始 | — | — | — | — |
| [PKG-ADA64](tasks/PKG-ADA64.md) | Android ARM64 开发包 | M2 | Android 平台维护者 | 待开始 | — | — | — | — |
| [PKG-ADX64](tasks/PKG-ADX64.md) | Android x64 开发包 | M2 | Android 平台维护者 | 待开始 | — | — | — | — |
| [PKG-IOS](tasks/PKG-IOS.md) | iOS 开发包 | M2 | iOS 平台维护者 | 待开始 | — | — | — | — |
| [PKG-TV](tasks/PKG-TV.md) | tvOS 开发包 | M2 | tvOS 平台维护者 | 待开始 | — | — | — | — |
| [PKG-CAT](tasks/PKG-CAT.md) | Mac Catalyst 开发包 | M2 | Mac 平台维护者 | 待开始 | — | — | — | — |
| [PKG-W310](tasks/PKG-W310.md) | 浏览器 3.1.56 开发包 | M2 | 浏览器 平台维护者 | 待开始 | — | — | — | — |
| [PKG-W603](tasks/PKG-W603.md) | 浏览器 6.0.3 开发包 | M2 | 浏览器 平台维护者 | 待开始 | — | — | — | — |
| [GET-01](tasks/GET-01.md) | 按可信清单选包和原子安装 | M3 | 消费工具维护者 | 待开始 | — | — | — | — |
| [REL-01](tasks/REL-01.md) | 清单汇总与整版拒绝规则 | M3 | 发行维护者 | 待开始 | — | — | — | — |
| [REL-02](tasks/REL-02.md) | 不可变发布、续传与撤回演练 | M3 | 发行维护者 | 待开始 | — | — | — | — |
| [REL-03](tasks/REL-03.md) | 消费指南与独立下载验收 | M3 | 文档维护者 | 待开始 | — | — | — | — |
| [VCP-01](tasks/VCP-01.md) | 冻结独立的 vcpkg 配方 | M4 | 依赖维护者 | 待开始 | — | — | — | — |
| [VCP-02](tasks/VCP-02.md) | 原生缓存生产和库存审计 | M4 | 依赖维护者 | 待开始 | — | — | — | — |
| [VCP-03](tasks/VCP-03.md) | 版本索引、去重与只读同步 | M4 | 消费工具维护者 | 待开始 | — | — | — | — |
| [VCP-04](tasks/VCP-04.md) | 缓存发布演练与恢复指南 | M4 | 发行维护者 | 待开始 | — | — | — | — |
| [VC-LNX64](tasks/VC-LNX64.md) | Linux x64 缓存签收 | M4 | Linux 缓存维护者 | 待开始 | — | — | — | — |
| [VC-TSAN](tasks/VC-TSAN.md) | Linux x64 TSan 缓存签收 | M4 | Linux 缓存维护者 | 待开始 | — | — | — | — |
| [VC-WNX64](tasks/VC-WNX64.md) | Windows x64 缓存签收 | M4 | Windows 缓存维护者 | 待开始 | — | — | — | — |
| [VC-MCA64](tasks/VC-MCA64.md) | macOS ARM64 缓存签收 | M4 | macOS 缓存维护者 | 待开始 | — | — | — | — |
| [VC-MCX64](tasks/VC-MCX64.md) | macOS x64 缓存签收 | M4 | macOS 缓存维护者 | 待开始 | — | — | — | — |
| [REL-04](tasks/REL-04.md) | 组装并验收完整平台发行候选 | M5 | 发行维护者 | 待开始 | — | — | — | — |

阶段按交付物归组。每行只计一次，平台和目标的实际签收数由 [progress.py](../../../tools/progress.py) 根据任务结果计算。复核栏在签收时填写复核人，发布授权由发布者另行核实。历史失败与复验按实施计划留存。
