# VC-WNX64 · Windows x64 缓存签收

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-VC-WNX64](../requirements.md) · [架构 §5.2–5.4、7](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | VC-WNX64@1 |
| 范围 | Windows x64 |
| 环境 | Windows x64、MSVC ABI、clang-cl、固定 Windows SDK |
| 交付 | 配置 `windows-x64` 的完整只读缓存和独立签收记录 |
| 计划写入 | profiles/cache/windows-x64.json、tests/cache/windows-x64/ |

## 直接前置

- [VCP-04](VCP-04.md) 提供缓存发布与回退规程。

## 实施顺序

1. 分别确认 CRT、MSVC 工具集及导入目标，匹配 Dawn 和 Skia 源码。
2. 在隔离环境按真实配方生成完整依赖闭包，核对原始 ZIP、清单和 SBOM，使用本地渠道重取。
3. 官方 CMake manifest 集成从空树仅用只读源恢复，检查实际文件后分别运行 Debug 与 Release 样例。

## 验收点

| ID | 必须观察到的结果 |
| --- | --- |
| VC-WNX64.1 | 独立索引绑定配置、变体和完整包集合，下载后摘要、完整 ABI、安装文件与候选一致。 |
| VC-WNX64.2 | 两种配置都能以 --only-binarycaching 完成恢复并链接运行。移除必要包后停止，不能从全局环境补齐。 |
| VC-WNX64.3 | 混用 Debug 和 Release CRT 或不匹配 SDK 时恢复或链接明确失败。 |

本卡只签收所列缓存配置。其他配置和同名平台开发包的验证记录不能代用。
