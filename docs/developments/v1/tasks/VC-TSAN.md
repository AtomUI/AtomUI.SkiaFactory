# VC-TSAN · Linux x64 TSan 缓存签收

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-VC-TSAN](../requirements.md) · [架构 §5.2–5.4、7](../../../architecture.md) · [补丁方案 §3–6](../../../skia-patch-management.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | VC-TSAN@1 |
| 范围 | Linux x64 TSan |
| 环境 | Linux x86_64、Clang、TSan 运行库、系统 FreeType 和 Vulkan 设备 |
| 交付 | 配置 `linux-x64-tsan` 的完整只读缓存、交给 Skia 消费方的材料及独立签收记录 |
| 计划写入 | profiles/cache/linux-x64-tsan.json、tests/cache/linux-x64-tsan/ |

## 直接前置

- [VCP-04](VCP-04.md) 提供缓存发布与回退规程。
- [PAT-02](PAT-02.md) 提供按固定产品配方生成缓存的构建入口和应用记录。
- [PAT-03](PAT-03.md) 提供两套清单的交接工具和联合回退步骤。
- [PAT-04](PAT-04.md) 提供按配置、后端和补丁选择的行为检查入口。
- [PAT-05](PAT-05.md) 提供复现、补丁变更和源码升级的判定入口。

## 实施顺序

1. 核对插桩覆盖的实际包和链接运行库，检查 Debug 与 Release 均使用选中变体。
2. 在隔离环境按真实配方生成完整依赖闭包，核对原始 ZIP、清单和 SBOM，使用本地渠道重取。
3. 官方 CMake manifest 集成从空树仅用只读源恢复，检查实际文件后分别运行 Debug 与 Release 样例。
4. 按[产品缓存验收矩阵](../deliverables.md#21-skia-消费方的产品缓存验收)核对实际端口、安装树和消费方清单。使用 `x64-linux-atomvm-clang`，对每个指定后端分别执行[方案 §3](../../../skia-patch-management.md#3-逐项验证定制行为)中的适用用例。
5. 每项行为均须在 Debug 和 Release 上观察。核对原生执行架构、设备、请求与实际后端、提交和像素读回。回落 CPU、无设备、零用例、跳过或跨候选借用均不能通过。

## 验收点

| ID | 必须观察到的结果 |
| --- | --- |
| VC-TSAN.1 | 独立索引绑定配置、变体和完整包集合，下载后摘要、完整 ABI、安装文件与候选一致。 |
| VC-TSAN.2 | 两种配置都能以 --only-binarycaching 完成恢复并链接运行。移除必要包后停止，不能从全局环境补齐。 |
| VC-TSAN.3 | 根摘要相同时错误选取普通 Skia 仍须失败。与普通变体的 ZIP 共享只对 ABI 和字节均相同的包成立。 |
| VC-TSAN.4 | 核对实际配方提交、端口、源码与有序补丁，逐项比对应用记录和可信库存。按本次变更类型核实复现一致性或受审差异与复验范围。若升级 Skia，须收齐绑定新修订的四组升级结果才可采用。 |
| VC-TSAN.5 | 按[矩阵第 5 点](../deliverables.md#21-skia-消费方的产品缓存验收)核对桌面共用编译选项。系统报告、glibc、标准库与 FreeType 来源一致。根 feature `skia-tsan` 确实选中 Skia `tsan`。两种配置的 Skia 均开启 `-fsanitize=thread` 并保留帧指针，消费者链接对应运行库，其余包按配方核对插桩边界。 |
| VC-TSAN.6 | 对同一批 ZIP 用 Skia 消费方的实际工具核对两套清单和 SBOM。通过其 CMake 入口从空树只读恢复，核对实际头文件、静态库和 `unofficial::skia::skia` 的来源、两种配置的宏和链接参数，分别运行 CPU 样例并断言前景和背景像素。混用清单或加载全局库必须失败。 |
| VC-TSAN.7 | 在隔离目录演练候选撤回，按受影响的配方、锁、索引与缓存联合回退并复验原场景。混配或中断不能覆盖旧目录。 |
| VC-TSAN.8 | Vulkan · 015　分别使用默认、小容量和产品容量预编译同一组管线，核对容量配置、淘汰和再次使用时的命中。 |
| VC-TSAN.9 | Vulkan · 016　未命中和编译未完成时拒绝帧内编译，报告原因。资源分配失败及关闭拒绝选项时也核对失败 snap 不消耗录制 ID，恢复后顺序连续。 |
| VC-TSAN.10 | Vulkan · 019　强制顶点或实例缓冲分配失败，待绘制列表清空并报告录制失败。下一次成功录制不重放失败内容。 |
| VC-TSAN.11 | Vulkan · 020　仅用安装的公开头调用 setClipShaders，反向裁剪只预编译 kSrcOut，排除另外 14 个变体并核对反向裁剪像素。 |
| VC-TSAN.12 | Vulkan · 022　核对未缓存路径、PathKey、SaveRecord 页边长。设备允许时上限 1024 对应 1024、1024、512，另验默认值、最小边长、向下取整到 2 的幂和超大遮罩回退像素。 |
| VC-TSAN.13 | Vulkan · 017　在匹配的 Vulkan 1.1 与 VMA 环境核对 GetPhysicalDeviceProperties2 分派非空，实际分配、提交和读回成功。 |
| VC-TSAN.14 | Vulkan · 018　存储回调保留 SkData 引用，syncPipelineData 返回后仍可读取相同长度和字节，最后释放引用。 |
| VC-TSAN.15 | Vulkan · 021　多条录制同批提交，核对起止时间戳、原生提交次数和完成回调。关闭计时无查询，已请求计时但提交失败时恰好回调一次空结果。 |

本卡只签收所列缓存配置。其他配置和同名平台开发包的验证记录不能代用。
