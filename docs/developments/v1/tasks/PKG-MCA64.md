# PKG-MCA64 · macOS ARM64 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-MCA64](../requirements.md) · [架构 §3、3.1、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-MCA64@2 |
| 范围 | osx-arm64 |
| 环境 | Apple Silicon、锁定的 macOS SDK、Clang、Metal |
| 交付 | `skia-<标签>-macos-arm64.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/macos-arm64.json、tests/consumer/macos-arm64/ |

**目标集合**　`macos-arm64`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-03](BLD-03.md) 提供单根归档、内容清单与 SHA-256 计算器。
- [BLD-04](BLD-04.md) 提供可按目标执行的消费样例和结果协议。

## 实施顺序

1. 冻结部署下限和 SDK，输出 macos-arm64 静态库，记录 Foundation、Metal 等实际框架依赖。
2. 检查 Mach-O 目标为 macOS arm64，用原生进程链接并执行 Metal 离屏读回。
3. 用正式组包入口导出 osx-arm64，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤通过 CMake 导入目标 `SkiaFactory::skia` 接入，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-MCA64.1 | 打开 `skia-<标签>-macos-arm64.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-MCA64.2 | `macos-arm64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-MCA64.3 | 同为 arm64 的 Catalyst 对象或错误部署下限必须被识别。 |
| PKG-MCA64.4 | 逐目标核对 Metal 的编入情况与实测结论。声明支持的后端须实机提交并读回正确像素。未声明项写清缺口，禁止借用其他切片或 CPU 结果。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
