# PKG-MCX64 · macOS x64 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-MCX64](../requirements.md) · [架构 §3、3.1、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-MCX64@2 |
| 范围 | osx-x64 |
| 环境 | Intel Mac、锁定的 macOS SDK、Clang、Metal |
| 交付 | `skia-<标签>-macos-x64.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/macos-x64.json、tests/consumer/macos-x64/ |

**目标集合**　`macos-x64`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-03](BLD-03.md) 提供单根归档、内容清单与 SHA-256 计算器。
- [BLD-04](BLD-04.md) 提供可按目标执行的消费样例和结果协议。

## 实施顺序

1. 明确 Intel 指令集与部署下限，输出 macos-x64 库和依赖顺序。
2. 检查所有 Mach-O 库及消费样例均为 macOS x86_64，记录 Intel 设备及 Metal 实际读回。
3. 用正式组包入口导出 osx-x64，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤通过 CMake 导入目标 `SkiaFactory::skia` 接入，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-MCX64.1 | 打开 `skia-<标签>-macos-x64.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-MCX64.2 | `macos-x64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-MCX64.3 | 含 arm64 单架构依赖时失败，不将其他架构的测试结论计入本包。 |
| PKG-MCX64.4 | 逐目标核对 Metal 的编入情况与实测结论。声明支持的后端须实机提交并读回正确像素。未声明项写清缺口，禁止借用其他切片或 CPU 结果。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
