# Linux ARM64 开发包

GitHub Actions 在原生 ARM64 节点解析固定的 GN、LLVM 工具与 Ubuntu arm64 sysroot。依赖、头文件清单与平台无关的 CPU、Vulkan 样例沿用[共同的 Linux 输入](../linux-x64/)。交付时将实际样例原件放入包内，消费者无需访问源码仓库。

组包前逐库检查每个 ELF 对象的机器类型。包外消费必须使用 AArch64 进程和匹配的 libc++，Vulkan 结论还需实际 GPU 提交与像素读回。云端普通构建只证明归档可供下载。
