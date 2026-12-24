# REL-04 · 组装并验收完整平台发行候选

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-REL-04](../requirements.md) · [架构 §1、4、6、7](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | REL-04@2 |
| 范围 | 共享 |
| 环境 | 各平台签收后的原始归档和验证记录、只读模拟服务 |
| 交付 | 13 个实际归档、两份清单及候选签收结论 |
| 计划写入 | scripts/prepare_release.py、tests/release/candidate/ |

## 直接前置

- [REL-02](REL-02.md) 提供发布工具与演练规程。
- [REL-03](REL-03.md) 提供开发者指南和安装样例。
- [PKG-LNX64](PKG-LNX64.md) 提供 `skia-<标签>-linux-x64.tar.gz` 与该归档验证记录。
- [PKG-LNA64](PKG-LNA64.md) 提供 `skia-<标签>-linux-arm64.tar.gz` 与该归档验证记录。
- [PKG-WNX64](PKG-WNX64.md) 提供 `skia-<标签>-windows-x64.tar.gz` 与该归档验证记录。
- [PKG-WNA64](PKG-WNA64.md) 提供 `skia-<标签>-windows-arm64.tar.gz` 与该归档验证记录。
- [PKG-MCA64](PKG-MCA64.md) 提供 `skia-<标签>-macos-arm64.tar.gz` 与该归档验证记录。
- [PKG-MCX64](PKG-MCX64.md) 提供 `skia-<标签>-macos-x64.tar.gz` 与该归档验证记录。
- [PKG-ADA64](PKG-ADA64.md) 提供 `skia-<标签>-android-arm64.tar.gz` 与该归档验证记录。
- [PKG-ADX64](PKG-ADX64.md) 提供 `skia-<标签>-android-x64.tar.gz` 与该归档验证记录。
- [PKG-IOS](PKG-IOS.md) 提供 `skia-<标签>-ios.tar.gz` 与该归档验证记录。
- [PKG-TV](PKG-TV.md) 提供 `skia-<标签>-tvos.tar.gz` 与该归档验证记录。
- [PKG-CAT](PKG-CAT.md) 提供 `skia-<标签>-maccatalyst.tar.gz` 与该归档验证记录。
- [PKG-W310](PKG-W310.md) 提供 `skia-<标签>-wasm-emscripten-3.1.56.tar.gz` 与该归档验证记录。
- [PKG-W603](PKG-W603.md) 提供 `skia-<标签>-wasm-emscripten-6.0.3.tar.gz` 与该归档验证记录。

## 实施顺序

1. 按各任务的实际归档摘要和同一来源冻结候选，拒绝组装时重新编译或重压缩。
2. 生成两份清单，用只读下载器逐项回读，关联 18 个目标的验证记录。
3. 逐项关联最终包内 README、示例与各目标的实际接入记录，模拟一次中断恢复并移交候选。正式发布另行授权。

## 验收点

| ID | 必须观察到的结果 |
| --- | --- |
| REL-04.1 | 候选含 13 个互不重名的原始归档，18 个目标都与同一源码和共同配方匹配，必验结果无缺失。 |
| REL-04.2 | 重取每个文件与候选字节一致，核对所有 SHA256SUMS 行，列明后端已测与未测范围。 |
| REL-04.3 | 替换一个包或验证记录后组装失败。未授权时真实写请求数为零。 |
| REL-04.4 | 从选包表追溯 13 个归档和 18 个目标的首次接入记录。缺任一目标、元数据与成品不符或示例仅在原构建树可运行时不可移交。 |

以完整候选清单摘要为验收身份。只有 13 个包均通过真实消费验证，才可移交完整候选。
