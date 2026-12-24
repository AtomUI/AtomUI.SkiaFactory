# Linux x64 开发包的 glibc 基线调研

2026-12-24 · [平台矩阵](../../architecture.md#3-平台矩阵) · [Linux x64 任务](tasks/PKG-LNX64.md)

**建议将 glibc 2.34 作为首个 Linux x64 候选的验证目标。** 这一选择保留当前 LLVM 运行库，能把桌面发行版的验证范围扩展到 Ubuntu 22.04、Debian 12 和 RHEL 9。它仍需完整 Skia 开发包的独立验收，当前不写入正式支持声明。ARM64 要在相应目标环境另行确定。

## 同类项目如何选

| 来源 | 采用的基线或构建环境 | 对本项目的意义 |
| --- | --- | --- |
| [AvaloniaUI 的 Skia m160 配方](https://github.com/AvaloniaUI/skia-builder/blob/m160-8545bf8ac9/README.md) | Ubuntu 20.04、glibc 2.31、Clang 20 与 GCC 11 的 libstdc++ | 提供了较低基线的同类静态库案例，C++ 运行库与本项目不同 |
| [rust-skia 的桌面预编译要求](https://github.com/rust-skia/rust-skia/blob/master/README.md) | Linux x64 与 ARM64 列出 glibc 2.31、GLIBCXX 3.4.28 | 发行时还要说明 C++ 运行库要求，不能只列 glibc |
| [JetBrains 的 Skia m159 构建](https://github.com/JetBrains/skia/blob/m159-5955d74787/.github/workflows/build_for_skiko.yml) | Linux 构建使用 Ubuntu 20.04 容器 | 托管节点与目标系统可以分开选择，容器版本本身不能证明最终包的要求 |
| [Qt 6.10 桌面预编译包](https://doc.qt.io/qt-6/whatsnew610.html) | 转到 RHEL 9，glibc 下限由 2.28 提升至 2.34 | 有现代桌面图形库采用 2.34 的先例 |
| [PyPA 的 manylinux 构建镜像](https://github.com/pypa/manylinux) | 提供 2.28 和 2.34 等不同版本的目标环境 | 可借鉴最低环境与较新环境分开验证的做法。还要检查 x86-64 指令集，避免系统包引入超出目标的指令 |

若选 2.39，会排除默认安装的 [Ubuntu 22.04](https://launchpad.net/ubuntu/+source/glibc/2.35-0ubuntu3.7) 和 [Debian 12](https://packages.debian.org/bookworm/libc6)。[Ubuntu 24.04](https://packages.ubuntu.com/noble/libc6) 可以用作新环境的回归目标。以上只比较 glibc 版本，不保证 GPU 驱动、标准库和所有传递依赖都满足要求。

## 本地最小验证

使用开发参考提交 `8545bf8ac90e133321053bad6cce3f8c33788984` 的 skcms 颜色管理模块，宿主为 Ubuntu 26.04.1 x86_64，glibc 2.43。编译器和动态 C++ 运行库来自 [LLVM 23.1.5 官方 Linux x64 预编译包](https://github.com/llvm/llvm-project/releases/tag/llvmorg-23.1.5)。

1. 用锁定的 GN、Ninja 与 Clang 生成静态库。单独链接 `libskcms.a` 时，缺少 HSW 和 SKX 两个实现，按 GN 声明的依赖补入对应的两个对象后才成功。正式包应由导入目标提供完整链接关系，不能让用户猜测缺少的对象。
2. 使用 libc++ 链接一个调用 `skcms_sRGB_profile()` 并检查非空结果的程序。通过 `readelf --version-info` 核对程序和动态库所需的版本。程序、`libc++.so.1` 与 `libunwind.so.1` 引用了 `GLIBC_2.34`，`libc++abi.so.1` 最高引用 `GLIBC_2.18`。
3. 保持同一个可执行文件和 LLVM 运行库，分别用各环境的动态加载器及配套 libc、libm、libgcc_s 运行。Ubuntu 库取自签名索引对应的发行包，UBI 库取自校验过的官方 amd64 镜像层。两组 UBI 探针额外使用同一份宿主 libatomic，其最高 glibc 需求为 2.14。使用独立库路径并禁用加载器缓存。

| glibc | 运行库来源 | 同一程序的结果 |
| --- | --- | --- |
| 2.28 | UBI 8 micro | 加载失败，缺少 2.33 和 2.34 符号 |
| 2.31 | Ubuntu 20.04 | 加载失败，缺少 2.33 和 2.34 符号 |
| 2.34 | UBI 9 micro | 成功取得 sRGB 配置 |
| 2.35 | Ubuntu 22.04 | 成功取得 sRGB 配置 |
| 2.39 | Ubuntu 24.04 | 成功取得 sRGB 配置 |

这次检查使用同一 Linux 内核和不同用户态运行库，只证明这个链接组合的启动与指定调用。静态库的最终要求还取决于应用选入的对象、链接器、启动文件和运行库。不能由这组数据推断整包支持，也不能推断其他构建方式无法做到 2.31。

## 正式确定下限的条件

- 在明确的最低环境或等效目标 sysroot 中构建，区分宿主工具和目标头、库、启动文件。冻结工具、系统输入、CPU 指令集及 Skia 功能。
- 从移动后的实际归档按随包指南链接最小样例，审计最终 ELF 的版本需求、间接动态依赖、平台最低版本与加载路径。用要求更高版本的反例确认检查器会拒绝。
- 在最低环境实际运行 CPU 与声明的 GPU 路径，再用同一摘要的产物在较新系统回归。Vulkan 的设备、驱动和读回单独核验。
- 如果必须覆盖 glibc 2.31，应同时调整目标 sysroot、启动文件、C++ 运行库和随包依赖，重新验收。禁止仅修改清单中的版本值。
