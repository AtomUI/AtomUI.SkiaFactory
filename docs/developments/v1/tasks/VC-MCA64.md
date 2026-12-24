# VC-MCA64 · macOS ARM64 缓存签收

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-VC-MCA64](../requirements.md) · [架构 §5.2–5.4、7](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | VC-MCA64@1 |
| 范围 | macOS ARM64 |
| 环境 | Apple Silicon、SDK 与部署目标 |
| 交付 | 配置 `macos-arm64` 的完整只读缓存和独立签收记录 |
| 计划写入 | profiles/cache/macos-arm64.json、tests/cache/macos-arm64/ |

## 直接前置

- [VCP-04](VCP-04.md) 提供缓存发布与回退规程。

## 实施顺序

1. 核对 arm64 库、系统框架和本机运行架构，隔离旧安装树。
2. 在隔离环境按真实配方生成完整依赖闭包，核对原始 ZIP、清单和 SBOM，使用本地渠道重取。
3. 官方 CMake manifest 集成从空树仅用只读源恢复，检查实际文件后分别运行 Debug 与 Release 样例。

## 验收点

| ID | 必须观察到的结果 |
| --- | --- |
| VC-MCA64.1 | 独立索引绑定配置、变体和完整包集合，下载后摘要、完整 ABI、安装文件与候选一致。 |
| VC-MCA64.2 | 两种配置都能以 --only-binarycaching 完成恢复并链接运行。移除必要包后停止，不能从全局环境补齐。 |
| VC-MCA64.3 | 仅提供 Intel 库时拒绝错误架构，不能通过转译执行替代。 |

本卡只签收所列缓存配置。其他配置和同名平台开发包的验证记录不能代用。
