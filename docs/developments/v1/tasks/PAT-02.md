# PAT-02 · 接通产品 triplet 和受控构建环境

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md#2-共享交付与独立缓存) · [需求 R-PAT-02](../requirements.md#2-需求到任务) · [补丁方案 §2、4.1、4.2、6](../../../skia-patch-management.md) · [架构 §2.4、5.1–5.3](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PAT-02@1 |
| 范围 | 共享 |
| 环境 | Python 3.12、受审 vcpkg、可观测子进程参数和环境的隔离端口夹具 |
| 交付 | 使用原始产品清单的构建入口、输入身份及补丁应用记录 |
| 计划写入 | `scripts/atomvm_build.py`、`scripts/cache_recipe.py`、`scripts/cache_build.py`、`tests/cache/atomvm_build/` |

## 直接前置

- [PAT-01](PAT-01.md) 提供固定的端口来源、补丁序列和快照位置。
- [VCP-02](VCP-02.md) 提供原生 vcpkg 构建器与安装库存审计接口。

## 实施顺序

1. 以产品根没有 `recipe.json`、只在配置外提供 triplet 的输入复现失败。保留根文件，允许在仓库外指定派生锁和经过核验的 triplet 目录。
2. 复用 Skia 消费方在 `tools/dependencies/inputs.py` 中定义的输入核验规则，显式关联平台、宿主与目标工具、根 features 及系统报告。检查实际传给 vcpkg 的参数、环境和端口选择。
3. 用最小端口触发补丁冲突和重试，复验通用配方原有的严格校验。按运行实例隔离构建树。

## 验收点

| ID | 必须观察到的结果 |
| --- | --- |
| PAT-02.1 | 在产品根无派生锁的情况下仍能从 `cmake/dependencies/triplets/` 选中固定的宿主和目标 triplet。`vcpkg.json` 与 `vcpkg-configuration.json` 字节保持不变。替换同名 triplet、chainload 文件或来源不明的 registry 时拒绝。 |
| PAT-02.2 | 子进程仅取得核验后的 `ATOMVM_DEPENDENCY_IDENTITY` 和平台所需的 `ATOMVM_HOST_SYSTEM_REPORT`（Linux）或 `ATOMVM_CLANG_CL_ROOT`（Windows）。缺失、版本不符或文件被替换在启动前停止，其他平台和无关环境变量不得串入。 |
| PAT-02.3 | 分别保留工厂配方摘要、产品输入摘要、根与包 features、变体和实际包 ABI。普通版与 TSan 输入摘要相同时仍能判别 Skia 包。保留编译器追踪，工具、系统库来源或有效标志漂移不能命中原身份。 |
| PAT-02.4 | 通过 vcpkg 由受审端口唯一应用补丁，记录实际解包、顺序、退出状态与修改范围。构建前预打、二次应用、跳过或自动反向处理均被识别。复用 ZIP 须能追溯原构建与补丁身份。 |
| PAT-02.5 | 注入中途失败，报告目标、序号、路径、期望和实际值。隔离失败树，原资产和可用版本不变，按同一冻结输入从干净目录重试成功。通用构建仍拒绝不合格 SDK 和关闭编译器追踪的配方。 |

按[补丁任务的候选与复核规则](../plan.md#补丁任务的候选与复核)签收工具。真实配置的运行与恢复结果分别登记在对应的 VC 卡。
