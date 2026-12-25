# 消费方缓存交接与联合回退

[补丁方案](skia-patch-management.md) · [交接工具](../scripts/atomvm_handoff.py) · [工作流指南](github-actions.md)

GitHub Actions 在编译节点保留原始 ZIP、可信生产库存和输入身份。交付节点按本批选定范围将下载包附至 GitHub Release。消费方在采用时分别核对两套清单，不能用收到的安装目录为自身生成批准依据。

| 文件 | 工厂 | 消费方 |
| --- | --- | --- |
| `cache-manifest.json` | `packages` 列出名称、版本、triplet、ABI、字节数和 SHA-256 | `cache_files` 把每个相对 ZIP 路径绑定到摘要 |
| `dependency-sbom.json` | 保存 CONTROL、许可证和原生 ZIP 身份 | 保存包特性、来源、安装库存和 `cache_file`、`cache_sha256` |
| 原始 ZIP | 按完整 ABI 分桶 | 从同一批逐字节复制，禁止解包后重新压缩 |

1. 从受审的产品提交调用消费方批准工具，使用独立生产库存生成另一目录。两个目录中的清单各自绑定本目录的 SBOM。
2. 以原始构建记录的预期摘要核对身份。逐项比较两套清单、实际 ZIP 和 CONTROL。相同 ABI 的不同 ZIP 立即停止交接。
3. 从新安装树只读恢复，确认导入内容及运行结果。只在所有检查通过后原子更新包含配方、补丁锁、依赖锁、两份清单与 ABI 库存的活动引用。
4. 撤回时按补丁锁、配方和 ABI 找出受影响组合，重新核验完整的上一组合并恢复到新树。中断或混配时保留原引用。修复使用新修订。
