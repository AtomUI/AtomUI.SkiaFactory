# Linux x64 包外绘制与 ABI 验证

将 `main.cpp` 和 `drawing.hpp` 随包放入 `examples/minimal/`，用发行包生成的 CMake 接入
`SkiaFactory::skia`。以 LLVM Clang 23.1.5 和配方声明的 libc++ 环境，从含空格
的新解包目录构建运行。样例绘制 4×4 光栅表面，无需 GPU，读取左上角的蓝色和
矩形内的绿色。预期 ARGB 值为 `0xff0000ff` 与 `0xff00ff00`。JSON 的 `header`
字段记录实际使用的包内 `drawing.hpp`。验收还从编译器依赖记录核对
`SkCanvas.h` 等实际参与编译的 Skia 头文件均来自解包目录。

Vulkan 示例在包内的 `examples/minimal/vulkan/` 独立构建。使用随包提供的
Vulkan 1.4.347 头、`SkiaFactory::skia` 和系统 Vulkan loader，配置时从示例目录
逐级找到包根。使用与 CPU 示例一致的 Clang 和 libc++ 选项。

```sh
cmake -S examples/minimal/vulkan -B "vulkan build" -DCMAKE_BUILD_TYPE=Release
cmake --build "vulkan build"
"./vulkan build/vulkan" /dev/dri/renderD128
```

程序确认 Vulkan 物理设备与指定渲染节点的设备号一致。提交 Graphite 录制后同步读回并检查
相同的蓝色与绿色像素。成功返回 JSON，其中含实际 Vulkan 设备、设备号、
`submitted` 与 `readback`。没有符合条件的物理设备或任何绘制检查失败时返回非零。

在检验环境运行以下命令。按实际运行依赖闭包列出需交付或由工具链提供的动态库。
工具逐个检查输入中的 ELF 架构和动态版本需求。静态库的最终 glibc 版本约束由
已链接的消费者验证。

```sh
python3 -B tests/consumer/linux-x64/audit_abi.py --max-glibc 2.34 \
  /path/to/libskia.a /path/to/cpu-sample /path/to/vulkan /path/to/runtime-library.so
```

在支持较新 glibc 的隔离验证环境，可使用引用
`__isoc23_strtol@GLIBC_2.38` 的最小 C ELF 作为反例。最终验证需保留包摘要及
本机实际运行结果。

## 可选模块的包外回归

本目录的 `modules/` 工程通过公开的 `SkiaFactory::skia` 导入目标调用
PDF、JPEG 编解码回调、PNG、SkParagraph、ICU、HarfBuzz、FreeType、SVG
及 Skottie。用最终解包目录作为 CMake 前缀，并使用与 CPU 示例相同的
Clang 23.1.5、libc++ 和目标环境。

```sh
cmake -S tests/consumer/linux-x64/modules -B "/path/to/independent modules build" \
  -DCMAKE_PREFIX_PATH="/path/to/moved SDK" -DCMAKE_BUILD_TYPE=Release
cmake --build "/path/to/independent modules build" --parallel 2
"/path/to/independent modules build/skia-modules" /usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf
```

参数是验证环境中可读取的字体文件。完成后，程序打印通过的模块清单。
PDF 和 PNG 检查文件签名，文字检查布局尺寸，SVG 与 Skottie 检查绘制像素。
