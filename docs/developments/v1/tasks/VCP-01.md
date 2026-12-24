# VCP-01 · 冻结独立的 vcpkg 配方

[进度与负责人](../progress.md) · [交付矩阵](../deliverables.md) · [需求 R-VCP-01](../requirements.md) · [架构 §1、5.1、5.2](../../../architecture.md)

| 定义项 | 约定 |
| --- | --- |
| 定义版本 | VCP-01@2 |
| 范围 | 共享 |
| 环境 | vcpkg manifest、registry、工具及端口来源 |
| 交付 | 可审计的缓存配置与身份计算器 |
| 计划写入 | manifests/cache/、scripts/cache_recipe.py |

## 直接前置

- [DEF-02](DEF-02.md) 提供源码与配方锁。

## 实施顺序

1. 选定唯一配方提交，读取 reference、baseline、两类 triplet 与根 features。
2. 对照[工具链清单](../../../../manifests/toolchains.json)核实 vcpkg 工具及配套脚本，逐项核对配方锁定的 SDK、CRT、标准库、补丁、Dawn 来源及系统依赖，区分普通和 TSan 配置。
3. 将批准索引与 ABI 输入隔离，保留工具追踪。

## 验收点

| ID | 必须观察到的结果 |
| --- | --- |
| VCP-01.1 | 配方缺项或系统依赖来源冲突时停止，不能采用用户默认 registry。 |
| VCP-01.2 | 改变受追踪工具使原身份失效，仅改变下载地址不改变 ABI。变体相同输入摘要时仍可区分实际功能。 |
| VCP-01.3 | 给出通用包可用但与缓存配方不匹配的预装工具集或 SDK 时，不得采用该组合。没有精确匹配项时停止并指出冲突字段。 |

使用本卡的最小适用输入进行验收。夹具只证明共享逻辑，正式产物按交付矩阵另验。
