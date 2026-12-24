# PKG-LNA64 · Linux ARM64 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-LNA64](../requirements.md) · [架构 §3、3.1、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-LNA64@2 |
| 范围 | linux-arm64 |
| 环境 | aarch64 Linux 设备、匹配的 sysroot 和 Vulkan 驱动 |
| 交付 | `skia-<标签>-linux-arm64.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/linux-arm64.json、tests/consumer/linux-arm64/ |

**目标集合**　`linux-arm64`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-03](BLD-03.md) 提供单根归档、内容清单与 SHA-256 计算器。
- [BLD-04](BLD-04.md) 提供可按目标执行的消费样例和结果协议。

## 实施顺序

1. 锁定 aarch64 工具和目标 sysroot，将宿主 GN、Ninja 与目标依赖分离。
2. 核对每个静态库的 ELF 机器类型，原生 aarch64 样例读取 CPU 与 Vulkan 输出。
3. 用正式组包入口导出 linux-arm64，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤通过 CMake 导入目标 `SkiaFactory::skia` 接入，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-LNA64.1 | 打开 `skia-<标签>-linux-arm64.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-LNA64.2 | `linux-arm64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-LNA64.3 | 混入 x86_64 对象或错误架构的依赖库时在组包阶段定位并拒绝。 |
| PKG-LNA64.4 | 逐目标核对 Vulkan 的编入情况与实测结论。声明支持的后端须实机提交并读回正确像素。未声明项写清缺口，禁止借用其他切片或 CPU 结果。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
