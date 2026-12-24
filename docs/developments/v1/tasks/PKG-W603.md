# PKG-W603 · 浏览器 6.0.3 开发包

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-PKG-W603](../requirements.md) · [架构 §3、3.3、4、7.1、7.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | PKG-W603@2 |
| 范围 | browser-wasm-emscripten-6.0.3 |
| 环境 | Emscripten 6.0.3、.NET SDK 11.0.100 版本带、WebGL 2 浏览器 |
| 交付 | `skia-<标签>-wasm-emscripten-6.0.3.tar.gz` 与该归档验证记录 |
| 计划写入 | profiles/wasm-emscripten-6.0.3.json、tests/consumer/wasm-emscripten-6.0.3/ |

**目标集合**　`wasm-emscripten-6.0.3`。每个切片各有一项独立签收判据。

## 直接前置

- [BLD-03](BLD-03.md) 提供单根归档、内容清单与 SHA-256 计算器。
- [BLD-06](BLD-06.md) 提供按版本隔离的 wasm32 构建及浏览器验证入口。

## 实施顺序

1. 从工具本身读取版本，固定标准异常指令及匹配的运行库。清空旧工具链缓存引用。
2. 核对 wasm32 单线程 SIMD 与异常指令，使用指定工具链最终链接，浏览器中执行 Ganesh 和 WebGL 2 读回。
3. 用正式组包入口导出 browser-wasm-emscripten-6.0.3，按最终归档摘要关联每个目标的链接和运行记录。对反例先验证拒绝行为再交付。

## 验收点

按[首次接入契约](../../../architecture.md#43-从下载到首次绘制)，将最终归档解压并移到含空格的新路径，隐藏源码和构建树。每个目标均须按 `README.md` 的步骤使用随包构建入口和浏览器页面，运行 `examples/minimal/`，不得修改样例或手动补宏和库路径。

| ID | 必须观察到的结果 |
| --- | --- |
| PKG-W603.1 | 打开 `skia-<标签>-wasm-emscripten-6.0.3.tar.gz`，验证标准附件名与同名目录、源码锁、传递头、许可、目标清单与实际库。逐目标核对 `build-info.json`、`args.gn`、`defines.txt`、实际编译参数与公开链接要求。 |
| PKG-W603.2 | `wasm-emscripten-6.0.3` 在空消费目录按匹配工具链编译并链接，只用归档和声明的系统依赖。浏览器启动，WebGL 2 实际绘制，读回像素与夹具一致。 |
| PKG-W603.3 | 混入旧异常指令、共享内存线程对象或以包名推断错误工具版本时拒绝。 |

每个目标须在对应执行环境核验最终归档。缺少必需设备时保留该项缺口，其他目标的实测仍可单独登记。
