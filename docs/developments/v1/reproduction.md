# 研发工具与候选复验

日常构建和补包使用 [GitHub Actions](../../github-actions.md)。下列命令供云端作业在仓库根目录复验单项工具。使用[工具链清单](../../../manifests/toolchains.json)选定的 Python 3.12 和仓库外的虚拟环境。示例使用 POSIX shell。所有样例中的文件路径均由调用者提供。进度见[任务台账](progress.md)，以下命令不会登记结果或发布产物。

```sh
work=$(mktemp -d)
python3.12 -m venv "$work/venv"
py="$work/venv/bin/python"
"$py" -m pip install -r schemas/requirements.txt
```

## 平台和包名

[平台目录](../../../manifests/platforms.json)按 RID 列出目标名、工具链配置及各独立目标。未冻结的最低版本为 `null`。发行时必须按配方填入真实值，不得把待定值当作支持承诺。

```sh
"$py" -B -m scripts.targets
"$py" -B -m scripts.targets --tag m148-e7c90ecca9-r4
"$py" -B -m unittest discover -s tests/contracts/targets -v
```

上述示例使用 [Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4) 的公开标签。自动化脚本按 RID 读取输出中的完整附件名。选包时还需核对实际 ABI、平台变体和最低部署要求。

## 源码冻结与重试

[平台来源清单](../../../manifests/skia.json)与消费方锁共同固定 Skia m148。它绑定归档、里程碑、Dawn 修订、工具配方和有序补丁。实际发行以公开渠道记录为准。源码准备时只读取归档中的里程碑头和依赖声明，不执行上游程序。

```sh
url=$("$py" -c 'import json; print(json.load(open("manifests/skia.json"))["archive_url"])')
curl --fail --location --output "$work/skia.tar.gz" "$url"
"$py" -B -m scripts.resolve --archive "$work/skia.tar.gz" > "$work/frozen.json"
"$py" -B -m scripts.resolve --lock "$work/frozen.json" --archive "$work/skia.tar.gz" > "$work/retry.json"
cmp "$work/frozen.json" "$work/retry.json"
"$py" -B -m unittest discover -s tests/contracts/resolve -v
```

首次冻结读取 Git HEAD 和当前解析器文件摘要。重试时直接使用冻结文件，不再次跟随分支。显式 `--ref` 用于检查所选引用与冻结提交是否一致。指定 `--prepare <仓库内配方> --ref <里程碑、分支、标签或完整提交>` 及相应的归档可以预览新输入。归档、依赖和补丁仍须独立审定。未提交的工作区以任务快照定位，正式构建须使用能定位全部生效源码的提交。

## 包元数据

[本地格式定义](../../../schemas/)与平台目录共同约束必需字段、目标、身份及运行证据。各文件使用 UTF-8。将下面的路径变量指向待检查文件。

```sh
"$py" -B -m scripts.contracts manifest "$manifest"
"$py" -B -m scripts.contracts build-info "$build_info"
"$py" -B -m scripts.contracts verification "$verification"
"$py" -B -m unittest discover -s tests/contracts/package -v
```

单文件校验只检查该文件承载的事实。跨文件复核使用 `scripts.contracts.validate_asset(manifest, rid, build_info_bytes)`，传入归档中未改写的构建记录字节。格式合格不能证明已实际编译、运行或具备发布资格。

## 目标构建和独立消费

在 Linux x64 上按[工具链清单](../../../manifests/toolchains.json)准备编译器、运行库、GN、Ninja 和 CMake。先核对宿主与目标。不要把其他平台的测试成功数合入当前结果。

- `scripts.toolchains` 接受工具名、仓库外缓存、独立工作目录和可选的本机工具路径。GN 的身份文件须包含 `exact`、`revision`、`sha256`，分别表示版本数字、上游完整修订与可执行文件摘要。使用上游选定修订的 GN 工具，不复用未经核验的系统默认值。
- [最小 GN 工程](../../../tests/build/README.md)说明如何生成工具表和执行静态库构建用例。[归档夹具](../../../tests/packaging/archive/README.md)说明组包与重开检查。两者都需要提供实际工具路径。缺少工具而跳过的执行项不能算通过。
- 对独立消费测试，`CMAKE`、`NINJA`、`CXX` 指向对应可执行文件。`CXXFLAGS` 指定所选标准库和运行库加载路径。归档测试的工具表可用 `flags` 字符串数组给出同样的参数。
- 以下命令按任务择一使用。浏览器用例采用工具响应、对象记录和读回夹具，不代表真实浏览器平台通过。

```sh
"$py" -B -m scripts.toolchains ninja --cache "$work/assets" --workdir "$work" --preinstalled "$NINJA" --offline
"$py" -B -m unittest discover -s tests/toolchains -v
"$py" -B -m unittest discover -s tests/consumer/common -v
"$py" -B -m unittest discover -s tests/consumer/browser -v
```

## 交付工具与缓存

使用[开发包指南](../../consumption.md)核对受信下载与离线回退。发行检查先运行 `python -B -m scripts.assemble --help` 确定参数，输出目录应在仓库外。`--check` 对已有输出重新计算并比对。本地[发布演练](../../../tests/release/transport/README.md)不接受真实发布凭据。

vcpkg 配方预检见[配方锁说明](../../../manifests/cache/README.md)，两个小型本地 port 的原生 ZIP 及离线恢复演练见[构建测试说明](../../../tests/cache/build/README.md)。使用 `SKIAFACTORY_VCPKG_ROOT` 选择受信工具根。测试中禁止传入发布凭据或打印宿主完整环境。

[同步测试](../../../tests/cache/sync/README.md)覆盖普通与 TSan 两个变体的共享与隔离。[缓存使用指南](../../cache.md)介绍固定批准索引和一致回退。本地发行样例使用模拟传输，真实候选要对对应平台做独立验证。

## 共享任务的候选标识

任务台账中的 `sha256:<摘要>` 标识当前任务交付文件和直接使用的本地输入。对下表列出的文件和目录展开普通文件，排除 `__pycache__`，去重后按仓库相对路径的正斜线表示升序排列。每行是原始文件字节的 SHA-256 小写十六进制值、两个 ASCII 空格、相对路径及 LF。对所有行串接后的 UTF-8 字节再计算一次 SHA-256。任务定义由结果里的 `plan` 独立绑定。台账、结果及后续无关任务的改动不改变该快照。

| 任务 | 纳入快照的路径 |
| --- | --- |
| DEF-01 | `manifests/platforms.json`、`scripts/targets.py`、`tests/contracts/targets`、`manifests/toolchains.json` |
| DEF-02 | `manifests/skia.json`、`scripts/resolve.py`、`tests/contracts/resolve`、`manifests/toolchains.json` |
| DEF-03 | `schemas/build-info.json`、`schemas/manifest.json`、`schemas/requirements.txt`、`schemas/verification.json`、`scripts/contracts.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`tests/contracts/package` |
| GET-01 | `schemas/build-info.json`、`schemas/manifest.json`、`schemas/requirements.txt`、`schemas/verification.json`、`scripts/contracts.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`tools/download.py`、`tests/download`、`tests/contracts/package/test_contracts.py` |
| BLD-04 | `schemas/build-info.json`、`schemas/manifest.json`、`schemas/requirements.txt`、`schemas/verification.json`、`scripts/contracts.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`scripts/verify.py`、`tests/consumer/common` |
| BLD-01 | `scripts/fetch.py`、`scripts/workspace.py`、`scripts/toolchains.py`、`scripts/resolve.py`、`manifests/skia.json`、`manifests/toolchains.json`、`tests/toolchains` |
| REL-02 | `scripts/release.py`、`tests/release/transport` |
| REL-01 | `schemas/build-info.json`、`schemas/manifest.json`、`schemas/requirements.txt`、`schemas/verification.json`、`scripts/contracts.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`tools/download.py`、`tests/contracts/package/test_contracts.py`、`scripts/assemble.py`、`tests/release/catalog` |
| BLD-02 | `scripts/build.py`、`scripts/targets.py`、`manifests/platforms.json`、`tests/build`、`scripts/fetch.py`、`scripts/workspace.py`、`scripts/toolchains.py`、`scripts/resolve.py`、`manifests/skia.json`、`manifests/toolchains.json` |
| VCP-01 | `scripts/cache_recipe.py`、`manifests/cache`、`manifests/toolchains.json`、`scripts/resolve.py`、`tests/cache/recipe` |
| BLD-06 | `schemas/build-info.json`、`schemas/manifest.json`、`schemas/requirements.txt`、`schemas/verification.json`、`scripts/contracts.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`scripts/verify.py`、`scripts/wasm.py`、`tests/consumer/browser` |
| BLD-03 | `schemas/build-info.json`、`schemas/manifest.json`、`schemas/requirements.txt`、`schemas/verification.json`、`scripts/contracts.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`scripts/verify.py`、`tests/consumer/common`、`scripts/package.py`、`scripts/templates`、`tests/packaging/archive`、`scripts/resolve.py`、`scripts/build.py` |
| REL-03 | `schemas/build-info.json`、`schemas/manifest.json`、`schemas/requirements.txt`、`schemas/verification.json`、`schemas/cache`、`scripts/contracts.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`tools/download.py`、`tests/contracts/package/test_contracts.py`、`scripts/assemble.py`、`tests/release/catalog`、`scripts/package.py`、`scripts/resolve.py`、`scripts/templates`、`docs/consumption.md`、`tests/consumer/install` |
| VCP-02 | `scripts/cache_build.py`、`schemas/cache`、`tests/cache/build`、`scripts/cache_recipe.py`、`scripts/resolve.py`、`manifests/toolchains.json` |
| VCP-03 | `scripts/cache_catalog.py`、`scripts/cache_recipe.py`、`scripts/contracts.py`、`scripts/resolve.py`、`scripts/targets.py`、`tools/download.py`、`tools/cache_sync.py`、`tests/cache/sync`、`schemas/cache`、`schemas/requirements.txt` |
| VCP-04 | `scripts/cache_catalog.py`、`scripts/cache_recipe.py`、`scripts/contracts.py`、`scripts/resolve.py`、`scripts/targets.py`、`tools/download.py`、`tools/cache_sync.py`、`schemas/cache`、`schemas/requirements.txt`、`scripts/release.py`、`scripts/cache_build.py`、`manifests/toolchains.json`、`tests/release/cache`、`docs/cache.md` |
| PAT-01 | `scripts/atomvm_sync.py`、`scripts/atomvm_patches.py`、`scripts/cache_recipe.py`、`scripts/contracts.py`、`scripts/resolve.py`、`scripts/workspace.py`、`scripts/targets.py`、`scripts/build.py`、`scripts/toolchains.py`、`scripts/fetch.py`、`tools/download.py`、`schemas/atomvm`、`schemas/requirements.txt`、`manifests/atomvm/README.md`、`manifests/toolchains.json`、`manifests/platforms.json`、`tests/build/fixture`、`tests/cache/patches` |
| BLD-05 | `scripts/actions/common.py`、`scripts/resolve.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`.github/workflows/checks.yml`、`.github/actions/setup/action.yml`、`schemas/requirements.txt`、`scripts/package_apple.py`、`tests/packaging/apple` |
| PAT-02 | `scripts/actions/common.py`、`scripts/resolve.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`.github/workflows/checks.yml`、`.github/actions/setup/action.yml`、`schemas/requirements.txt`、`scripts/atomvm_sync.py`、`scripts/atomvm_patches.py`、`scripts/cache_recipe.py`、`scripts/contracts.py`、`tools/download.py`、`scripts/actions/matrix.py`、`manifests/atomvm`、`schemas/atomvm`、`tools/progress.py`、`scripts/atomvm_build.py`、`scripts/cache_build.py`、`scripts/toolchains.py`、`scripts/fetch.py`、`scripts/actions/product.py`、`scripts/actions/cache.py`、`scripts/cache_catalog.py`、`profiles/cache`、`tests/cache/atomvm_build`、`tests/cache/recipe`、`tests/cache/build`、`schemas/cache`、`.github/actions/consumer/action.yml`、`.github/workflows/platform.yml`、`.github/workflows/cache.yml` |
| PAT-03 | `scripts/actions/common.py`、`scripts/resolve.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`.github/workflows/checks.yml`、`.github/actions/setup/action.yml`、`schemas/requirements.txt`、`scripts/atomvm_sync.py`、`scripts/atomvm_patches.py`、`scripts/cache_recipe.py`、`scripts/contracts.py`、`tools/download.py`、`scripts/actions/matrix.py`、`manifests/atomvm`、`schemas/atomvm`、`tools/progress.py`、`scripts/atomvm_build.py`、`scripts/cache_build.py`、`scripts/toolchains.py`、`scripts/fetch.py`、`scripts/actions/product.py`、`scripts/actions/cache.py`、`scripts/cache_catalog.py`、`profiles/cache`、`tests/cache/atomvm_build`、`tests/cache/recipe`、`tests/cache/build`、`schemas/cache`、`.github/actions/consumer/action.yml`、`.github/workflows/platform.yml`、`.github/workflows/cache.yml`、`scripts/atomvm_handoff.py`、`scripts/atomvm_changes.py`、`tests/cache/atomvm_handoff`、`docs/atomvm-cache-handoff.md` |
| PAT-04 | `scripts/actions/common.py`、`scripts/resolve.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`.github/workflows/checks.yml`、`.github/actions/setup/action.yml`、`schemas/requirements.txt`、`scripts/atomvm_sync.py`、`scripts/atomvm_patches.py`、`scripts/cache_recipe.py`、`scripts/contracts.py`、`tools/download.py`、`scripts/actions/matrix.py`、`manifests/atomvm`、`schemas/atomvm`、`tools/progress.py`、`scripts/atomvm_verify.py`、`scripts/actions/verification.py`、`scripts/verify.py`、`scripts/wasm.py`、`scripts/actions/cache.py`、`tests/cache/atomvm_verify` |
| PAT-05 | `scripts/actions/common.py`、`scripts/resolve.py`、`scripts/targets.py`、`manifests/toolchains.json`、`manifests/platforms.json`、`.github/workflows/checks.yml`、`.github/actions/setup/action.yml`、`schemas/requirements.txt`、`scripts/atomvm_sync.py`、`scripts/atomvm_patches.py`、`scripts/cache_recipe.py`、`scripts/contracts.py`、`tools/download.py`、`scripts/actions/matrix.py`、`manifests/atomvm`、`schemas/atomvm`、`tools/progress.py`、`scripts/atomvm_changes.py`、`tests/cache/atomvm_changes`、`docs/atomvm-upgrade.md`、`.github/actions/consumer/action.yml` |

PAT-01 的[单向同步和复核步骤](../../../manifests/atomvm/README.md)使用独立的调查快照和隔离 Git 夹具。复核时分别核对工具源码快照、Skia 消费方的配方提交与生成锁的摘要。结果中的候选只标识共享工具源码快照。

PAT-01 签收时，`manifests/atomvm/README.md` 的 SHA-256 为 `241b0ba164dbdddb2293fc72ae8676cc95732f66799788b742d223d316918fd5`。该说明文件随后修订了措辞和示例。复核原候选时，请用签收时的文件核对这一行，其余输入按上表逐项核验。

REL-03 签收时，`docs/consumption.md` 的 SHA-256 为 `f7e524286c1d9206af9ab72faa9fabc12dab0d2949ae25f66bd1103d80d6ded7`。该指南随后调整了开篇说明。复核原候选时，从提交 `3486d432370a7d233e453b5a66d6d41845e763adc0d4fe2ba66184509e4ec450` 读取该文件，按上表核对其余输入。

## GitHub Actions 复验入口

**[Skia m148-e7c90ecca9-r4](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/tag/m148-e7c90ecca9-r4)** 的 13 个 SDK 和 5 个缓存包由[同一次构建](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/52203316743)生成。按 [manifest.json](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/manifest.json) 选包，对照 [SHA256SUMS](https://github.com/AtomUI/AtomUI.SkiaFactory/releases/download/m148-e7c90ecca9-r4/SHA256SUMS) 和[发布后回读记录](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/52214278647)复核 20 个附件。两套 WebAssembly 的[浏览器复验](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/52213198101)使用本版原始归档。

以下记录按各自的工厂提交追溯，验证结论只适用于当时的候选。

- [Apple 组装](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51781049505/job/160080351278)使用工厂提交 `5510b57` 的 macOS 节点、Xcode、lipo 和实际 Mach-O 夹具。该结论只覆盖公共组装器。
- [产品输入、变体、补丁重试与行为检查](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51786845527/job/160098842313)和[消费方清单及升级检查](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51786845527/job/160098842745)使用当时的工厂提交 `9fdef9a`。私有来源锁定消费方提交 `5b8afe778e37f4c3c5bc6b62d321414fe9a1cd33`。各卡只引用对应作业的实际结果。
- 重放时在 GitHub Actions 选择对应提交的检查运行。比较 [PAT-03 交接](../../atomvm-cache-handoff.md)和 [PAT-05 变更判定](../../atomvm-upgrade.md)的场景。测试专用端口、模拟设备观察和模拟升级记录只验证共享工具。真实平台签收和下载 Release 的状态分别追踪。

### 历史记录 · Linux 平台包的云端原件

[打包运行](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51783543431)先上传原件，发布步骤在草稿可见后以相同摘要续传。[原生回读作业](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51785596003)分别从真实渠道取得 x64 和 ARM64 包，检查架构、移动目录、实际链接并运行 CPU 绘制。该批开发包使用当时的 m160 基线，结果仅适用于原归档。下载可用性、设备实测和产品批准分别记录。

### 历史记录 · 消费方 m148 下载版本

[普通版构建记录](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51786845689)和 [TSan 构建记录](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51786929428)的构建器提交为 `9fdef9a`，消费方配方提交为 `5b8afe7`。旧候选使用包内 `release-manifest.json` 的 SHA-256 标识。当前发行包的大小和摘要见[缓存下载表](../../cache.md#从-github-release-下载)。消费方的测试与可视化工具附加特性未启用。产品采用仍须核对实际的受信库存和设备观察。

云端供给受限时分别看 [Windows 宿主版本](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51782635773)、[Intel Mac 编译器](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51783102317)和[Apple Silicon 调度记录](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51787088655)。禁止用不同架构、工具或更换配方的结果替代。

### 历史记录 · Android 平台包的云端原件

[Android 构建作业](https://github.com/AtomUI/AtomUI.SkiaFactory/actions/runs/51792418031)在两个独立构建目录使用 NDK 27.3.13750724、Android API 28 和共享 libc++，生成 arm64-v8a 与 x86_64 两个归档。两个附件对应工厂提交 `1019b3e`。该运行提供编译、组包与回读结论，设备验收按各任务原定义单独记录。
