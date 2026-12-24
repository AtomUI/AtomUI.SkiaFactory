# PKG-W310 · 浏览器 3.1.56 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-W310](../requirements.md) · [架构 §3、3.3、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-W310@2 |
| 范围 | browser-wasm-emscripten-3.1.56 |
| 环境 | Emscripten 3.1.56、.NET SDK 10.0.100 版本带、WebGL 2 浏览器 |
| 交付 | `skia-<标签>-wasm-emscripten-3.1.56.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/wasm-emscripten-3.1.56.json、tests/consumer/wasm-emscripten-3.1.56/ |

**目标集合**　`wasm-emscripten-3.1.56`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-03](BLD-03.md) 提供单根归档、内容清单与 SHA-256 计算器。
- [BLD-06](BLD-06.md) 提供按版本隔离的 wasm32 构建及浏览器验证入口。

## 实施顺序

1. 锁定旧版异常指令和目标系统库，验证 setjmp 所需符号。缺失时仅可采用受审依赖。
2. 链接 wasm32 单线程 SIMD 样例。实际触发相关符号的调用路径并用 Ganesh 和 WebGL 2 绘制。
3. 用正式组包入口导出 browser-wasm-emscripten-3.1.56，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤使用随包构建入口和浏览器页面，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-W310.1 | 打开 `skia-<标签>-wasm-emscripten-3.1.56.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-W310.2 | `wasm-emscripten-3.1.56` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。浏览器启动，WebGL 2 实际绘制，读回像素与夹具一致。 |
| PKG-W310.3 | 强制使用标准异常指令对象、缺失 setjmp 符号或错误 Emscripten 版本时不能交付。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
