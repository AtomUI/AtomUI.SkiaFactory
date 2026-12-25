# vcpkg 缓存发行、恢复与回退

## 从 GitHub Release 下载

### m148 Linux x64 下载

| 变体 | 下载 | 文件字节数 | 下载包 SHA-256 |
| --- | --- | ---: | --- |
| 普通版 | [原始包](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/build-cache-linux-x64-51786845689/vcpkg-5b8afe778e-linux-x64-r1.tar.gz) | 261423810 | `02c2ddb12f2c04db1354240a5aa40926fe6689a496d304844b0d0f0d37f16fb6` |
| TSan | [原始包](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/build-cache-linux-x64-tsan-51786929428/vcpkg-5b8afe778e-linux-x64-tsan-r1.tar.gz) | 277362760 | `6c4e0d0bbddcb07c83d2634eb8208899bd3a3f7395aa77355700fbd36d2dfa8b` |

[普通版构建](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51786845689)与 [TSan 构建](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51786929428)使用同一工厂提交 `9fdef9a` 和消费方提交 `5b8afe7`。两份包分别包含 24 个原生 vcpkg ZIP，Skia 端口按顺序应用 22 项补丁。没有选择测试和可视化工具的附加根特性。下载包的摘要、内部发行清单摘要和各原生 ZIP 的 ABI 用途不同。产品批准使用另行记录。

打开 [vcpkg binary caches](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/workflows/cache.yml)，选择默认分支、`package` 和所需的 `profile`。GitHub Actions 使用[固定配方](../manifests/atomvm/source.json)构建完整依赖，逐配置生成可下载的 `.tar.gz`。所选配置全部打包成功后，工作流自动创建 [Release](https://github.com/AtomUI/AtomUI.SkiaFactory/releases)，每个配置在 Assets 中对应一个下载包。发布说明列出 SHA-256。

下载包内按 ABI 前两位分目录保存原始 ZIP，并带有 `release-manifest.json`、`cache-manifest.json` 和 `dependency-sbom.json`。归档文件名按消费方配方修订、配置和发行修订区分。普通版与 TSan 不可互换。消费方批准使用时按[双清单交接](atomvm-cache-handoff.md)验证实际安装库存。下文的分件同步和批准索引适用于已独立签收的版本。
开发包与缓存分别交付。单个缓存配置通过验收后即可准备自己的发行，
无需等待其他平台或获取平台开发包。

## 1. 准备候选

1. 从固定提交取得配方、registry、宿主与目标 triplet、补丁及根 features。
   取得实际编译器、SDK、标准库、CRT 和系统输入的观测值。
   按[配方契约](../manifests/cache/README.md)使用
   `scripts.cache_recipe.freeze` 核对真实工具和脚本，生成冻结身份。
2. 使用 `scripts.cache_build.build` 构建，在仓库外的独立目录收集原生 ZIP。
   使用 `scripts.cache_build.seal` 按安装库存核对包集合、ABI、CONTROL、
   字节和许可证，生成 `cache-manifest.json` 及 `dependency-sbom.json`。
3. 保存当前配方提交和冻结身份。从新工作目录将封存路径交给
   `build(..., restore_cache=sealed)`。确认 vcpkg 以
   `--only-binarycaching` 从只读源恢复，没有编译任何 port，核对安装字节
   并链接运行独立消费样例。将实际结果关联到封存的原始字节。
4. 离线场景还须准备已验证的 vcpkg 工具、配套脚本、registry 对象、
   辅助资产和解析库存。按[同步演练](../tests/cache/sync/README.md)准备
   等值离线输入及其摘要。

## 2. 组装发行与批准

使用 `scripts.cache_catalog.assemble` 传入仓库、完整配方提交、构建器提交、
平台档案、修订号和变体的封存目录与冻结身份。保存输出的
`release-manifest.json`，以及函数列出的原始 ZIP 和变体元数据附件。
标签格式为 `vcpkg-<配方提交前10位>-<平台档案>-r<修订号>`。

发布者先核对候选和授权，再上传草稿。重新读取草稿并逐项匹配完整提交、
附件名、大小和 SHA-256 后方可发布。续传只上传缺件，已有附件一旦与候选
不同就停止。实际渠道的标签、证明和附件需要单独回读。已发布附件保持原样，
修正用新修订号。具体边界见[发布与回退](architecture.md#6-发布与回退)。

消费方核对来源和发布证明后，固定下表中的批准索引。配方和冻结身份
与索引同时保存。在选择缓存前确认它们匹配发行清单和变体。

| 索引字段 | 取值 |
| --- | --- |
| `repository`、`tag` | 已经核对的仓库和不可变标签 |
| `profile`、`variant` | 实际使用的目标档案和变体 |
| `manifest_sha256` | `release-manifest.json` 的完整 SHA-256 |
| `cache_manifest_sha256` | 所选变体的缓存清单完整 SHA-256 |

## 3. 从空安装树恢复

用 `tools.cache_sync.sync` 读取批准索引并同步选定变体。输入为已批准的
HTTPS 附件入口、索引和仓库外的缓存根。同步器校验清单、物料清单及 ZIP，
封存通过后才切换活动缓存路径。完全离线时传入
`offline=True` 和 `local_inputs`，缺件立即停止。

对于官方 CMake manifest 集成，从 `binary_sources(approved_cache)` 得到
`VCPKG_BINARY_SOURCES` 的只读值，以 `--only-binarycaching` 安装到独立的
空安装树。使用 `scripts.cache_build.build` 的调用方也可直接传入
`restore_cache=approved_cache`，由其设置上述限制。保持原搭配的配方与工具链，
从实际安装库存复核 ABI 后再使用库。

缺包时先核对仓库、标签、变体、triplet 与 features，再比较实际计算的包 ABI
与清单中的 ZIP 路径及摘要。工具或系统版本变化会改变 ABI，须选择相符的
已批准缓存，或由具备权限的构建者准备候选。普通恢复不得回退到源码构建。
完全离线的工具、registry 或辅助资产不完整时，在离线同步前补齐经核验的文件。

## 4. 回退为同一份已批准组合

发现缺陷时暂停采用有问题的版本。回退时一起选回先前批准的配方提交、
冻结身份和批准索引。核对三者对应同一标签、变体和输入摘要，再恢复到
独立的新安装树，复核实际包 ABI 并运行消费样例。应用继续使用此前可用的
安装树，直到回退组合验证通过。缺失批准索引、已撤回或混用另一份配方的组合
不可采用。历史发行保持可追溯，修复版本单独发布。

## 5. 本机演练

用 `SKIAFACTORY_VCPKG_ROOT` 指定符合工具链清单的 vcpkg 安装。
在 Linux x64 将 CC、CXX 和 PATH 指向已核验的 LLVM、CMake、Ninja 与 ZIP 工具。
在仓库根运行以下测试。

```sh
python3 -B -m unittest discover -s tests/release/cache -v
```

演练生成轻量本地 overlay port，实际运行 vcpkg 构建、封存和从空树恢复。
模拟渠道用内存提供附件，验证单配置发行、批准缺失、撤回以及联合回退。
消费样例编译并运行，读出所恢复的包版本。演练使用合成提交标识和禁用
registry 的本地配方，结论只覆盖这个受控配置。
