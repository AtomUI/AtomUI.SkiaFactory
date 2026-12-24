# VC-LNX64 · Linux x64 缓存签收

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-VC-LNX64](../requirements.md) · [架构 §5.2–5.4、7](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | VC-LNX64@1 |
| 范围 | Linux x64 |
| 环境 | Linux x86_64、Clang、指定标准库及系统依赖 |
| 交付 | 配置 `linux-x64` 的完整只读缓存和独立签收记录 |
| 计划写入 | profiles/cache/linux-x64.json、tests/cache/linux-x64/ |

## 直接前置

- [VCP-04](VCP-04.md) 提供缓存发布与回退规程。

## 实施顺序

1. 记录 glibc 与系统库来源并在不同安装路径比较 ABI，普通包不得含 TSan 插桩。
2. 在隔离环境按真实配方生成完整依赖闭包，核对原始 ZIP、清单和 SBOM，使用本地渠道重取。
3. 官方 CMake manifest 集成从空树仅用只读源恢复，检查实际文件后分别运行 Debug 与 Release 样例。

## 验收点

| ID | 必须观察到的结果 |
| --- | --- |
| VC-LNX64.1 | 独立索引绑定配置、变体和完整包集合，下载后摘要、完整 ABI、安装文件与候选一致。 |
| VC-LNX64.2 | 两种配置都能以 --only-binarycaching 完成恢复并链接运行。移除必要包后停止，不能从全局环境补齐。 |
| VC-LNX64.3 | 换用不匹配的系统库必须拒绝，不能关闭编译器追踪换取命中。 |

本卡只签收所列缓存配置。其他配置和同名平台开发包的验证记录不能代用。
