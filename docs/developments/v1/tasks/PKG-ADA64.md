# PKG-ADA64 · Android ARM64 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-ADA64](../requirements.md) · [架构 §3、3.1、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-ADA64@2 |
| 范围 | android-arm64 |
| 环境 | 固定 NDK、最低 API、arm64-v8a 真机和 Vulkan |
| 交付 | `skia-<标签>-android-arm64.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/android-arm64.json、tests/consumer/android-arm64/ |

**目标集合**　`android-arm64`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-03](BLD-03.md) 提供单根归档、内容清单与 SHA-256 计算器。
- [BLD-04](BLD-04.md) 提供可按目标执行的消费样例和结果协议。

## 实施顺序

1. 选择 arm64-v8a 的 libc++ 链接方式和 Vulkan 依赖，按目标 API 生成消费样例。
2. 检查 AArch64 对象、最终原生库及 APK 内 ABI，真机运行并核实 Vulkan 设备。
3. 用正式组包入口导出 android-arm64，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤通过 CMake 导入目标 `SkiaFactory::skia` 接入，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-ADA64.1 | 打开 `skia-<标签>-android-arm64.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-ADA64.2 | `android-arm64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-ADA64.3 | 错误 API 导入或重复 libc++ 依赖必须可定位，真机未运行时保留缺口。 |
| PKG-ADA64.4 | 逐目标核对 Vulkan 的编入情况与实测结论。声明支持的后端须实机提交并读回正确像素。未声明项写清缺口，禁止借用其他切片或 CPU 结果。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
