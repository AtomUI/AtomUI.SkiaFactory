# PKG-IOS · iOS 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-IOS](../requirements.md) · [架构 §3、3.2、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-IOS@2 |
| 范围 | ios |
| 环境 | Mac、Xcode、iOS SDK、真机与两种模拟器架构、签名条件 |
| 交付 | `skia-<标签>-ios.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/ios.json、tests/consumer/ios/ |

**目标集合**　`ios-arm64`、`ios-simulator-arm64`、`ios-simulator-x64`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-05](BLD-05.md) 提供按库生成 XCFramework 的组装器。
- [BLD-04](BLD-04.md) 提供可按目标执行的消费样例和结果协议。

## 实施顺序

1. 真机 arm64 单独保留，模拟器 arm64 和 x86_64 合并。主库与全部依赖各生成一份 XCFramework。
2. 校验每个 Info.plist 的 iOS 与 simulator 标记。每个目标安装独立样例并记录 Metal 设备。
3. 用正式组包入口导出 ios，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤用随包 Xcode 工程接入 XCFramework，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-IOS.1 | 打开 `skia-<标签>-ios.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-IOS.2 | `ios-arm64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-IOS.3 | `ios-simulator-arm64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-IOS.4 | `ios-simulator-x64` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。在目标环境运行 CPU 样例，前景与背景像素均匹配，核对实际运行架构。 |
| PKG-IOS.5 | 调换两个 arm64 库或删除任一传递库的模拟器架构均须拒绝。 |
| PKG-IOS.6 | 逐目标核对 Metal 的编入情况与实测结论。声明支持的后端须实机提交并读回正确像素。未声明项写清缺口，禁止借用其他切片或 CPU 结果。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
