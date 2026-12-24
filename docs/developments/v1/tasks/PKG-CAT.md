# PKG-CAT · Mac Catalyst 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-CAT](../requirements.md) · [架构 §3、3.2、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-CAT@2 |
| 范围 | maccatalyst |
| 环境 | Xcode、Mac Catalyst SDK 支持、arm64 和 Intel Mac |
| 交付 | `skia-<标签>-maccatalyst.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/maccatalyst.json、tests/consumer/maccatalyst/ |

**目标集合**　`maccatalyst-arm64`、`maccatalyst-x64`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-05](BLD-05.md) 提供按库生成 XCFramework 的组装器。
- [BLD-04](BLD-04.md) 提供可按目标执行的消费样例和结果协议。

## 实施顺序

1. 以 Catalyst 目标三元组编译两套库。只合并 Catalyst 变体，逐库生成 XCFramework。
2. 核对 iOS 平台的 maccatalyst 变体、arm64 和 x86_64，分别执行对应应用与 Metal 读回。
3. 用正式组包入口导出 maccatalyst，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤用随包 Xcode 工程接入 XCFramework，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-CAT.1 | 打开 `skia-<标签>-maccatalyst.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-CAT.2 | `maccatalyst-arm64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-CAT.3 | `maccatalyst-x64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-CAT.4 | 混入同架构 macOS 库、iOS 真机库或缺一架构时拒绝。 |
| PKG-CAT.5 | 逐目标核对 Metal 的编入情况与实测结论。声明支持的后端须实机提交并读回正确像素。未声明项写清缺口，禁止借用其他切片或 CPU 结果。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
